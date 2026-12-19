"""Optional Windows system tray integration and icon loading helpers."""

from __future__ import annotations

import importlib.util
import logging
import os
import sys
from importlib import resources
from collections.abc import Callable

from PIL import Image, ImageDraw

logger = logging.getLogger(__name__)


def get_icon_path() -> str:
    """Resolve the packaged icon.ico path across source and frozen builds."""
    try:
        icon_path = resources.files("pawclick").joinpath("assets", "icon.ico")
        if icon_path.is_file():
            return str(icon_path)
    except Exception:
        pass

    candidates = [
        os.path.join(os.path.dirname(sys.executable), "assets", "icon.ico"),
        os.path.join(getattr(sys, "_MEIPASS", os.path.abspath(".")), "assets", "icon.ico"),
    ]
    for path in candidates:
        if os.path.exists(path):
            return path
    return ""


def load_icon_image(icon_path: str = "", size: tuple[int, int] = (64, 64)) -> Image.Image:
    """Load the application icon as an RGBA PIL Image, with a clean fallback."""
    path = icon_path or get_icon_path()
    if path and os.path.exists(path):
        try:
            with Image.open(path) as img:
                resample = getattr(Image, "Resampling", Image).LANCZOS
                return img.convert("RGBA").resize(size, resample)
        except Exception:
            logger.debug("Failed to load icon image from %s", path, exc_info=True)

    fallback = Image.new("RGBA", size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(fallback)
    pad = max(2, size[0] // 10)
    draw.ellipse((pad, pad, size[0] - pad, size[1] - pad), fill=(22, 163, 74, 255))
    return fallback


def is_tray_available() -> bool:
    """Return True when running on Windows with pystray installed."""
    if sys.platform != "win32":
        return False
    return importlib.util.find_spec("pystray") is not None


class TrayController:
    """Manage a Windows system tray icon without touching Tk from its thread."""

    def __init__(
        self,
        title: str,
        icon_path: str,
        on_restore: Callable[[], None],
        on_quit: Callable[[], None],
    ):
        self._title = title
        self._icon_path = icon_path
        self._on_restore = on_restore
        self._on_quit = on_quit
        self._icon = None

    @property
    def active(self) -> bool:
        return self._icon is not None

    def start(self) -> bool:
        """Start the tray icon in a detached thread. Returns False on failure."""
        if not is_tray_available():
            return False
        if self._icon is not None:
            return True

        try:
            import pystray

            image = load_icon_image(self._icon_path, size=(64, 64))
            menu = pystray.Menu(
                pystray.MenuItem("顯示視窗", self._handle_restore, default=True),
                pystray.MenuItem("結束 PawClick", self._handle_quit),
            )
            icon = pystray.Icon("PawClick", image, self._title, menu)
            icon.run_detached()
            self._icon = icon
            return True
        except Exception:
            logger.warning("Failed to start system tray icon", exc_info=True)
            self._icon = None
            return False

    def stop(self) -> None:
        """Stop and remove the tray icon if active."""
        icon = self._icon
        self._icon = None
        if icon is not None:
            try:
                icon.stop()
            except Exception:
                logger.debug("Failed to stop system tray icon", exc_info=True)

    def _handle_restore(self, icon=None, item=None) -> None:
        self._on_restore()

    def _handle_quit(self, icon=None, item=None) -> None:
        self._on_quit()
