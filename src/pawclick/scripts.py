"""Portable script discovery and per-script preferences."""

import json
import logging
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile

logger = logging.getLogger(__name__)

DEFAULTS = {"start": "F1", "pause": "F2", "stop": "Esc", "loop": False}


def application_dir():
    # Nuitka's __file__ can be inside the onefile extraction directory.
    if "__compiled__" in globals():
        return Path(sys.argv[0]).resolve().parent
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path.cwd()


class ScriptLibrary:
    def __init__(self, root):
        self.directory = root / "scripts"
        self.config = root / "pawclick.json"
        self._data = {}
        self._writable = True
        try:
            self.directory.mkdir(exist_ok=True)
        except OSError:
            logger.warning("Cannot create %s", self.directory, exc_info=True)
        try:
            data = json.loads(self.config.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or not isinstance(data.get("scripts", {}), dict):
                raise ValueError("Invalid settings format")
            self._data = data
        except FileNotFoundError:
            pass
        except (OSError, ValueError):
            # Don't overwrite a broken or unreadable user configuration.
            self._writable = False
            logger.warning("Ignoring unreadable %s", self.config, exc_info=True)

    def names(self):
        try:
            return sorted(
                (path.stem for path in self.directory.iterdir()
                 if path.suffix == ".py" and path.name != "__init__.py" and path.is_file()),
                key=str.casefold,
            )
        except OSError:
            logger.warning("Cannot list %s", self.directory, exc_info=True)
            return []

    def preferred(self, names):
        previous = self._data.get("last_script")
        if previous in names:
            return previous
        return names[0] if names else None

    def settings(self, name):
        saved = self._data.get("scripts", {}).get(name, {})
        result = DEFAULTS.copy()
        if isinstance(saved, dict):
            for key, default in DEFAULTS.items():
                value = saved.get(key)
                if isinstance(value, type(default)) and (key == "loop" or value.strip()):
                    result[key] = value
        return result

    def remember(self, name, settings):
        self._data["last_script"] = name
        self._data.setdefault("scripts", {})[name] = settings.copy()
        if not self._writable:
            return

        tmp = None
        try:
            with NamedTemporaryFile("w", dir=self.config.parent, delete=False,
                                    encoding="utf-8") as stream:
                tmp = Path(stream.name)
                json.dump(self._data, stream, ensure_ascii=False, indent=2)
            tmp.replace(self.config)
        except OSError:
            logger.warning("Cannot save %s", self.config, exc_info=True)
            if tmp is not None:
                try:
                    tmp.unlink()
                except OSError:
                    logger.warning("Cannot remove %s", tmp)
