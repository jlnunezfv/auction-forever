"""Starts the app. Used by PyInstaller as the entry script."""

import multiprocessing
import sys

from auction_forever.app import main

if __name__ == "__main__":
    # The downloads run in a child process (worker.py); in the .exe that
    # child starts this same file, and this hands it over to multiprocessing.
    multiprocessing.freeze_support()
    sys.exit(main())
