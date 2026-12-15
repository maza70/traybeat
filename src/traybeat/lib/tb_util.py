import inspect
import os
import shutil
import sys
import threading
import traceback
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from gi.repository import Gio, GLib  # type: ignore

from traybeat.gui.tb_resource import TB_Resource


@dataclass
class ImageInfo:
    mimetype: str
    data: bytes


class TB_Util:
    @staticmethod
    def trim(text: str, max_len: int) -> str:
        """trim a text to the maximum length inclusive the three points."""
        if len(text) <= max_len:
            return text
        return text[: max_len - 3] + "..."

    @staticmethod
    def http_image(url: str | None) -> ImageInfo:

        if url is None:
            return ImageInfo(
                mimetype="image/png",
                data=TB_Resource.get_bytes("png", "cover_webradio.png"),
            )

        request = Request(
            url,
            headers={
                "User-Agent": ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"),
                "Accept": "image/webp,image/apng,image/svg+xml,image/*,*/*;q=0.8",
            },
        )
        with urlopen(request, timeout=15) as response:
            return ImageInfo(mimetype=response.headers.get_content_type(), data=response.read())

    @staticmethod
    def copy_to_clipboard(text: str) -> bool:
        """Copy text to the clipboard via KDE's Klipper (no extra packages)."""
        try:
            bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            bus.call_sync(
                "org.kde.klipper",
                "/klipper",
                "org.kde.klipper.klipper",
                "setClipboardContents",
                GLib.Variant("(s)", (text,)),
                None,
                Gio.DBusCallFlags.NONE,
                2000,
                None,
            )
            return True
        except GLib.Error:
            return False

    @staticmethod
    def del_directory_content(directory: Path):
        for item in directory.iterdir():
            if item.is_file() or item.is_symlink():
                item.unlink()
            elif item.is_dir():
                shutil.rmtree(item)

    @staticmethod
    def get_package_format() -> str:
        if os.environ.get("FLATPAK_ID"):
            return "flatpak"

        if os.environ.get("APPIMAGE"):
            return "appimage"

        return "system"

    @staticmethod
    def dump_threads() -> None:
        print("\n" + "=" * 70)
        print("ACTIVE THREADS")
        print("=" * 70)

        frames = sys._current_frames()  # type: ignore

        for thread in threading.enumerate():
            print(f"\nThread:    {thread.name}")
            print(f"Class:     {type(thread).__name__}")
            print(f"Module:    {type(thread).__module__}")
            print(f"Ident:     {thread.ident}")
            print(f"Native ID: {thread.native_id}")
            print(f"Daemon:    {thread.daemon}")
            print(f"Alive:     {thread.is_alive()}")

            ident = thread.ident
            frame = frames.get(ident) if ident is not None else None

            if frame is not None:
                print("Stack:")
                traceback.print_stack(frame)
            else:
                print("No Python stack available.")

    @staticmethod
    def log_memory(stage: str = "") -> None:
        """Log current resident memory usage and caller information."""
        try:
            frame = inspect.currentframe()
            caller = frame.f_back if frame else None

            if caller:
                filename = caller.f_code.co_filename
                function = caller.f_code.co_name
                lineno = caller.f_lineno
                caller_info = f"{filename}:{lineno} ({function})"
            else:
                caller_info = "unknown"

            with open("/proc/self/status", encoding="utf-8") as f:
                for line in f:
                    if line.startswith("VmRSS:"):
                        print(
                            f"[RAM] {stage}: {line.split(':')[1].strip()} | Caller: {caller_info}",
                            flush=True,
                        )
                        return
        except OSError:
            pass
        finally:
            del frame  # type: ignore

    @staticmethod
    def is_url(value: str) -> bool:
        parsed = urlparse(value)

        if parsed.scheme in ("http", "https"):
            return True
        return False
