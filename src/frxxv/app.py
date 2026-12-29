"""Application entry point."""
import sys
import setproctitle
from functools import partial
from importlib import resources
from pathlib import Path
from shutil import copyfile

from frxxv.args import handle_config_action, parse_args
from frxxv.ingest.registry import select_backend


def main(argv=None):
    args = parse_args(argv)
    if handle_config_action(args):
        return

    from frxx.viz import quadmesh
    from frxxv import config as app_config

    if args.config is not None:
        temporary_config = args.config.expanduser().resolve()
        app_config.USER_CONFIG.apply_config(temporary_config)
        app_config.DEFAULT_LAYOUT = app_config.USER_CONFIG.user_config[
            "DEFAULT_LAYOUT"
        ]

    quadmesh.install()
    starting_directory = args.directory.expanduser().resolve()
    try:
        backend = select_backend(starting_directory, args.backend)
    except ImportError as error:
        if error.name != "dreader":
            raise
        raise SystemExit(str(error)) from None

    icon = resources.files("frxxv").joinpath("assets", "frxx_icon.png")
    with resources.as_file(icon) as icon_path:
        try:
            _run_app(args, starting_directory, backend, str(icon_path))
        except ModuleNotFoundError as error:
            if error.name != "pyart":
                raise
            raise SystemExit(f"ModuleNotFoundError: {error}") from None


def create_application(icon_path):
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication

    from frxx.utils.pathUtils import getPlatform

    sys.argv[0] = "Frxx View"
    app = QApplication([sys.argv[0]])

    setproctitle.setproctitle("Frxx View")

    platform = getPlatform()
    if platform == "macos":
        try:
            from AppKit import NSApplication, NSImage  # type: ignore
            ns_app = NSApplication.sharedApplication()
            ns_app.setApplicationIconImage_(NSImage.alloc().initWithContentsOfFile_(icon_path))
        except ImportError:
            pass
    elif platform == "linux":
        icons_dir = Path.home() / ".local/share/icons"
        icons_dir.mkdir(parents=True, exist_ok=True)
        desktop_icon = icons_dir / "frxx-view.png"
        if not desktop_icon.is_file():
            copyfile(icon_path, desktop_icon)

        apps_dir = Path.home() / ".local/share/applications"
        apps_dir.mkdir(parents=True, exist_ok=True)
        desktop_file = apps_dir/"frxx-view.desktop"
        desktop_file.write_text(
            f"[Desktop Entry]\n"
            f"Name=Frxx View\n"
            f"Exec=true\n"
            f"Icon={desktop_icon}\n"
            f"Type=Application\n"
            f"NoDisplay=true\n"
            f"Terminal=false\n"
        )
        app.setDesktopFileName('frxx-view')

        
    app.setApplicationName("Frxx View")
    app.setApplicationDisplayName("Frxx View")
    app.setWindowIcon(QIcon(icon_path))
    return app


def _run_app(args, starting_directory, backend, icon_path):
    from frxxv.controllers.window_manager import WindowManager
    from frxxv.ingest.registry import create_case
    from frxxv.state import AppState

    app = create_application(icon_path)
    windows = WindowManager(app)
    if backend == "frxx":
        case = create_case(
            backend, starting_directory, momentdir=args.momentdir, spectradir=args.spectradir,
            window_manager=windows,
        )
        kinds = [kind for kind in ("moments", "spectra") if case.files_for(kind) is not None]
        if not kinds:
            raise ValueError("No frxx moments or spectra files found")
        first = windows.open_window(kinds[0], initial_index=args.filenum)
        if len(kinds) == 2:
            second = windows.open_window(kinds[1], source=first)
            if first.scan_data is None and second.scan_data is not None:
                second.file_manager.sync_position()
    else:
        windows.register_type("moments", partial(AppState, starting_directory, backend=backend, parent=windows))
        windows.open_window("moments", initial_index=args.filenum)
    sys.exit(app.exec())
