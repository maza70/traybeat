from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Mapping
from fnmatch import fnmatchcase
from importlib import import_module
from typing import Protocol, cast

from traybeat.lib.tb_const import APP_NAME
from traybeat.lib.tb_i_core import TB_Config


class _SinkInput(Protocol):
    """Typed interface for a pulsectl sink input."""

    name: str
    mute: bool | int
    corked: bool
    proplist: Mapping[str, str]


class _PulseClient(Protocol):
    """Typed interface for a pulsectl client."""

    def server_info(self) -> object: ...

    def sink_input_list(self) -> list[_SinkInput]: ...

    def close(self) -> None: ...


class TB_AudioActivityMonitor:
    """
    Monitor foreign audio streams through pulsectl.

    The callback is called only when the overall audio activity
    changes between active and inactive.
    """

    _logger = logging.getLogger(__name__)

    def __init__(
        self,
        callback: Callable[[bool], None],
        config: TB_Config,
        poll_interval: float = 0.5,
    ) -> None:

        if poll_interval <= 0:
            raise ValueError("poll_interval must be greater than zero")

        self._callback: Callable[[bool], None] = callback
        self._monitor_active: bool = False
        self._monitored_app_names: list[str] = list()
        self._pause_delay: float = config.mute_delay_sec
        self._resume_delay: float = config.resume_delay_sec
        self._poll_interval: float = 0.5
        self._stop_event = threading.Event()
        self._lifecycle_lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._foreign_stream_active: bool = False
        self._pending_activation_since: float | None = None
        self.update(config, False)

        if self._monitor_active and TB_AudioActivityMonitor.is_audio_system_available():
            self._logger.warning("Can't activate audio activity monitor, your audiosystem is not supported!")

    # ---------------------------------------------------------
    # Public API
    # ---------------------------------------------------------

    @staticmethod
    def is_audio_system_available() -> bool:
        """
        Check whether a PulseAudio-compatible audio server
        is accessible through pulsectl.
        """

        client: _PulseClient | None = None

        try:
            client = TB_AudioActivityMonitor._create_pulse_client()

            client.server_info()
            client.sink_input_list()

            return True

        except Exception:
            TB_AudioActivityMonitor._logger.debug(
                "No accessible PulseAudio-compatible audio server.",
                exc_info=True,
            )
            return False

        finally:
            if client is not None:
                try:
                    client.close()
                except Exception:
                    TB_AudioActivityMonitor._logger.debug("Failed to close Pulse client.")

    def update(self, config: TB_Config, check_state: bool):
        if config.mute_delay_sec < 0:
            raise ValueError("activation delay must not be negative")
        if config.resume_delay_sec < 0:
            raise ValueError("resume delay must not be negative")

        self._pause_delay = config.mute_delay_sec
        self._resume_delay = config.resume_delay_sec
        monitored_app_names: list[str] = list()
        if len(config.mute_on_foreign_audio):
            for name in config.mute_on_foreign_audio:
                normalized = name.strip().casefold()
                if normalized:
                    monitored_app_names.append(normalized)
        self._monitored_app_names = monitored_app_names
        active = len(config.mute_on_foreign_audio) > 0
        if check_state and self._monitor_active != active:
            self._monitor_active = active
            self._logger.info("Monitor state changed!")
            # monitor state changed
            self.stop()
            self._monitor_active = active
            self.start()
        else:
            self._monitor_active = active

    def start(self) -> None:
        """Start background monitoring."""
        if not self._monitor_active:
            self._logger.info("Audio activity monitor is deactive.")
            return
        else:
            app_names = ", ".join(self._monitored_app_names)
            self._logger.info(f"Audio activity monitor is activated and mute/unmute traybeat if detect foreign audio stream like: [{app_names}].")

        with self._lifecycle_lock:
            if self._thread is not None and self._thread.is_alive():
                return

            if not self.is_audio_system_available():
                raise RuntimeError("No accessible PulseAudio-compatible audio server.")

            self._stop_event.clear()

            self._thread = threading.Thread(
                target=self._monitor_loop,
                name="TB_AudioActivityMonitor",
                daemon=True,
            )

            self._thread.start()

    def stop(self) -> None:
        """Stop background monitoring."""
        if not self._monitor_active:
            return

        with self._lifecycle_lock:
            thread = self._thread

            if thread is None:
                return

            self._stop_event.set()

        if thread is not threading.current_thread():
            thread.join()

    @property
    def foreign_stream_active(self) -> bool:
        """Return the last observed foreign audio activity state."""

        with self._state_lock:
            return self._foreign_stream_active

    @property
    def is_running(self) -> bool:
        """Return whether the monitoring thread is running."""

        with self._lifecycle_lock:
            return self._thread is not None and self._thread.is_alive()

    # ---------------------------------------------------------
    # Pulse client
    # ---------------------------------------------------------

    @staticmethod
    def _create_pulse_client() -> _PulseClient:
        """Create a connected pulsectl client."""

        module = import_module("pulsectl")

        pulse_factory = cast(
            Callable[[str], object],
            module.Pulse,
        )

        return cast(
            _PulseClient,
            pulse_factory("TB_AudioActivityMonitor"),
        )

    # ---------------------------------------------------------
    # Monitoring
    # ---------------------------------------------------------

    def _monitor_loop(self) -> None:
        """Main background monitoring loop."""

        try:
            while not self._stop_event.is_set():
                if not self._monitor_active:
                    # monitor ist deactive
                    self._stop_event.wait(self._poll_interval)
                    continue

                client: _PulseClient | None = None
                try:
                    client = self._create_pulse_client()
                    # Verify the connection.
                    client.server_info()
                    while not self._stop_event.is_set():
                        streams = client.sink_input_list()
                        active = self._has_active_foreign_stream(streams)
                        self._update_status(client, active)
                        self._stop_event.wait(self._poll_interval)
                except Exception:
                    self._logger.exception("Audio monitoring failed. Reconnecting.")
                    self._update_status(None, False)
                    self._stop_event.wait(self._poll_interval)
                finally:
                    if client is not None:
                        try:
                            client.close()
                        except Exception:
                            self._logger.debug(
                                "Failed to close Pulse client.",
                                exc_info=True,
                            )

        finally:
            with self._lifecycle_lock:
                if self._thread is threading.current_thread():
                    self._thread = None

    # ---------------------------------------------------------
    # Stream detection
    # ---------------------------------------------------------

    def _has_active_foreign_stream(
        self,
        streams: list[_SinkInput],
    ) -> bool:
        """Check whether at least one foreign stream is active."""

        for stream in streams:
            app_name = stream.proplist.get("application.name", "")

            if app_name.casefold() == APP_NAME or not self._is_app_monitored(app_name, stream) or stream.corked or stream.mute:
                continue

            return True

        return False

    def _is_app_monitored(self, app_name: str, stream: _SinkInput) -> bool:
        """Check whether a stream matches an ignored name."""
        return any(fnmatchcase(app_name.casefold(), pattern) for pattern in self._monitored_app_names)

    def _dump_state(self, client: _PulseClient | None, newState: bool) -> None:
        try:
            if client is None:
                return
            self._logger.info(f"foreign audio={newState}")
            streams = client.sink_input_list()
            for stream in streams:
                app_name = (stream.proplist.get("application.name", ""),)
                self._logger.debug(f"[{app_name}] is mute={stream.mute} is corked={stream.corked}")

        except Exception:
            self._logger.error("Failed to  close Pulse client.", exc_info=True)

    # ---------------------------------------------------------
    # Status handling
    # ---------------------------------------------------------
    def _update_status(self, client: _PulseClient | None, active: bool) -> None:
        """Invoke the callback only after a stable status change."""

        should_call_callback = False
        callback_value = active

        with self._state_lock:
            current_time = time.monotonic()

            if active == self._foreign_stream_active:
                self._pending_activation_since = None
                return

            if self._pending_activation_since is None:
                self._pending_activation_since = current_time

            elapsed = current_time - self._pending_activation_since

            if active and elapsed < self._pause_delay:
                return
            if not active and elapsed < self._resume_delay:
                return

            self._foreign_stream_active = active
            self._pending_activation_since = None
            should_call_callback = True

        if should_call_callback:
            try:
                self._dump_state(client, callback_value)
                self._callback(callback_value)

            except Exception:
                self._logger.exception("Audio activity callback failed.")

    @staticmethod
    def display_apps():
        client = TB_AudioActivityMonitor._create_pulse_client()
        try:
            print("== Current playing Applications ==")
            streams = client.sink_input_list()
            for stream in streams:
                app_name = stream.proplist.get("application.name", "")
                print(f"'{app_name}'  [stream(is mute={stream.mute} is corked={stream.corked})]")
        finally:
            client.close()
