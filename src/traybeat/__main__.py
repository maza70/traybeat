import argparse
import asyncio
import fcntl
import logging
import os
import sys
import types
from pathlib import Path

from traybeat.core.core import Core
from traybeat.core.tb_app_image import TB_AppImage
from traybeat.lib.tb_const import APP_NAME, APP_VERSION, TEMP_PATH
from traybeat.lib.tb_i_core import TB_StartupConfig
from traybeat.system.tb_audio_activity_monitor import TB_AudioActivityMonitor


def acquire_single_instance_lock():
    lock_path = Path(TEMP_PATH, "traybeat.lock")
    fh = open(lock_path, "w")
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fh.close()
        return None

    fh.write(str(os.getpid()))
    fh.flush()
    return fh


async def run() -> None:

    parser = argparse.ArgumentParser(
        formatter_class=argparse.RawTextHelpFormatter,
    )

    parser.description = f"TrayBeat {APP_VERSION}:\nA small system tray controled webradio and m3u playlist player."
    parser.epilog = "Copyright (C) 2026 Matthias Zartmann <mail-traybeat@ma-za.de>"
    parser.prog = APP_NAME

    parser.add_argument(
        "-l",
        "--logfile",
        help="Instead of logging to the console, log is written to this file.",
    )
    parser.add_argument(
        "-t",
        "--tracelevel",
        choices=["DEBUG", "INFO", "WARN", "ERROR", "FATAL"],
        default="INFO",
        help="Set tracelevel (Standard: %(default)s).",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=0,
        help="Internal webserver port (Standard: %(default)s = choose a free port).",
    )

    parser.add_argument(
        "--bind",
        type=str,
        default="127.0.0.1",
        help="Internal webserver binding address (Standard: %(default)s).",
    )
    parser.add_argument(
        "--ws_port",
        type=int,
        default=0,
        help="Internal websocket port (Standard: %(default)s = choose a free port).",
    )

    parser.add_argument(
        "--ws_bind",
        type=str,
        default="127.0.0.1",
        help="Internal websocket server binding address (Standard: %(default)s).",
    )
    parser.add_argument(
        "--icon_theme",
        type=str,
        choices=["dark", "light"],
        default="dark",
        help="Set icon theme (Standard: %(default)s).",
    )
    parser.add_argument(
        "--install_appimage",
        action="store_true",
        help="Install the AppImage desktop entry for the current user.",
    )
    parser.add_argument(
        "--uninstall_appimage",
        action="store_true",
        help="Uninstall the AppImage desktop entry for the current user.",
    )
    parser.add_argument(
        "--mute_on_foreign_audio",
        nargs="+",
        metavar="PATTERN",
        help="Automatically mute/unmute traybeat when matching applications play audio."
        "\r\nSpecify one or more application name patterns (case-insensitive, wildcards supported)."
        "\nUse 'GET-NAMES' to display the names of all applications currently playing audio in the console."
        "\nExample: --mute_on_foreign_audio firefox virt*",
    )

    parser.add_argument("-p", "--play", action="store_true", help="Automatically plays the last station played.")
    args = parser.parse_args()
    startupConfig = TB_StartupConfig()
    if args.uninstall_appimage == True:
        installer = TB_AppImage()
        installer.uninstall()
        return
    if args.install_appimage == True:
        installer = TB_AppImage()
        installer.install()
        return

    if args.logfile is not None:
        startupConfig.logFile = Path(str(args.logfile).strip()).expanduser().absolute()
    if args.play == True:
        startupConfig.play = True
    if args.tracelevel is not None:
        startupConfig.traceLevel = args.tracelevel
    if args.port is not None:
        startupConfig.webserver_port = args.port
    if args.bind is not None:
        startupConfig.webserver_bind = args.bind
    if args.ws_port is not None:
        startupConfig.websocket_port = args.ws_port
    if args.ws_bind is not None:
        startupConfig.websocket_bind = args.ws_bind

    if args.mute_on_foreign_audio is not None:
        patterns: list[str] = args.mute_on_foreign_audio
        if patterns[0] == "GET-NAMES":
            TB_AudioActivityMonitor.display_apps()
            return
        startupConfig.mute_on_foreign_audio = patterns

    if args.icon_theme is not None:
        startupConfig.icon_theme = args.icon_theme

    lock = acquire_single_instance_lock()
    if lock is None:
        print("TrayBeat is already running. Please close the other instance before starting it again.", file=sys.stderr)
        sys.exit(1)
    is_kde = "KDE" in os.environ.get("XDG_CURRENT_DESKTOP", "").split(":")
    if not is_kde:
        print("TrayBeat runs only under KDE desktop environment!")

    tray_beat_player = Core(startupConfig)
    await tray_beat_player.start()


# Nicht abgefangene Exceptions zentral protokollieren
def handle_exception(
    exc_type: type[BaseException],
    exc_value: BaseException,
    exc_traceback: types.TracebackType | None,
) -> None:
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc_value, exc_traceback)
        return

    logging.getLogger("uncaught").critical(
        "Uncaught exception",
        exc_info=(exc_type, exc_value, exc_traceback),
    )


def main() -> None:
    sys.excepthook = handle_exception
    asyncio.run(run())


if __name__ == "__main__":
    main()
