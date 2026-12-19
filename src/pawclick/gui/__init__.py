"""Desktop entry point. Spawned workers must not initialize Tk."""

import multiprocessing as mp
import sys


def main():
    mp.freeze_support()

    import logging
    from logging.handlers import RotatingFileHandler

    from pawclick.scripts import application_dir

    logger = logging.getLogger("pawclick")
    try:
        file = RotatingFileHandler(
            application_dir() / "pawclick.log", maxBytes=512_000, backupCount=1, encoding="utf-8"
        )
    except OSError:
        logger.warning("Cannot write to the application log")
    else:
        file.setLevel(logging.WARNING)
        file.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
        logger.addHandler(file)

    if sys.argv[1:] == ["--self-test"]:
        from .self_test import run

        try:
            run()
        except Exception:
            logger.exception("Portable self-test failed")
            raise SystemExit(1) from None
        return

    from .app import main as run_app

    run_app()
