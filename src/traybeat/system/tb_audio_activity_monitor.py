from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from importlib import import_module
from typing import Protocol, cast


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
        ignored_stream_names: Iterable[str] | None = None,
        poll_interval: float = 0.5,
        activation_delay: float = 2.0,
    ) -> None:

        if poll_interval <= 0:
            raise ValueError("poll_interval must be greater than zero")

        if activation_delay < 0:
            raise ValueError("activation_delay must not be negative")

        self._callback: Callable[[bool], None] = callback
        self._poll_interval: float = poll_interval
        self._activation_delay: float = activation_delay

        ignored_names: set[str] = set()

        if ignored_stream_names is not None:
            for name in ignored_stream_names:
                normalized = name.strip().casefold()
                if normalized:
                    ignored_names.add(normalized)

        self._ignored_names: frozenset[str] = frozenset(ignored_names)

        self._stop_event = threading.Event()
        self._lifecycle_lock = threading.Lock()
        self._state_lock = threading.Lock()

        self._thread: threading.Thread | None = None
        self._foreign_stream_active: bool = False
        self._pending_activation_since: float | None = None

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

    def start(self) -> None:
        """Start background monitoring."""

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
                client: _PulseClient | None = None

                try:
                    client = self._create_pulse_client()

                    # Verify the connection.
                    client.server_info()

                    while not self._stop_event.is_set():
                        streams = client.sink_input_list()

                        active = self._has_active_foreign_stream(streams)

                        self._update_status(active)

                        self._stop_event.wait(self._poll_interval)

                except Exception:
                    self._logger.exception("Audio monitoring failed. Reconnecting.")

                    self._update_status(False)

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
            if self._is_ignored_stream(stream):
                continue

            if stream.corked:
                continue

            if stream.mute:
                continue

            return True

        return False

    def _is_ignored_stream(self, stream: _SinkInput) -> bool:
        """Check whether a stream matches an ignored name."""

        candidates = (
            stream.name,
            stream.proplist.get("application.name", ""),
            stream.proplist.get("media.name", ""),
        )

        return any(candidate.casefold() in self._ignored_names for candidate in candidates)

    def _dump_state(self, newState: bool) -> None:
        try:
            self._logger.debug(f"new state={newState}")
            client = self._create_pulse_client()
            try:
                streams = client.sink_input_list()
                for stream in streams:
                    app_name = (stream.proplist.get("application.name", ""),)
                    self._logger.debug(f"{app_name}: mute={stream.mute} corked={stream.corked}")
            finally:
                client.close()
        except Exception:
            self._logger.error("Failed to  close Pulse client.", exc_info=True)

    # ---------------------------------------------------------
    # Status handling
    # ---------------------------------------------------------
    def _update_status(self, active: bool) -> None:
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

            if elapsed < self._activation_delay:
                return

            self._foreign_stream_active = active
            self._pending_activation_since = None
            should_call_callback = True

        if should_call_callback:
            try:
                self._dump_state(callback_value)
                self._callback(callback_value)

            except Exception:
                self._logger.exception("Audio activity callback failed.")
