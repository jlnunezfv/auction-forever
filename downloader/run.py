"""Starts the app. Used by PyInstaller as the entry script."""

import sys

from auction_forever.app import main

if __name__ == "__main__":
    sys.exit(main())
