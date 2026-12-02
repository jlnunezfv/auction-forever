"""Read the scans saved by the Auction Forever Scanner addon.

The reader itself is downloader/auction_forever/scan_reader.py (no
dependencies; the desktop app uses it too). This file loads that one, so
there is a single copy to keep up to date:

    import scan_reader            # with addon/reader on sys.path
    scans = scan_reader.load_scans(path)

    python addon/reader/scan_reader.py <file>   # a summary of a file
"""

import importlib.util
import sys
from pathlib import Path

_SOURCE = Path(__file__).resolve().parents[2] / "downloader" / "auction_forever" / "scan_reader.py"


def _load():
    spec = importlib.util.spec_from_file_location("scan_reader", _SOURCE)
    module = importlib.util.module_from_spec(spec)
    sys.modules["scan_reader"] = module  # dataclasses look their module up while loading
    spec.loader.exec_module(module)
    return module


if __name__ == "__main__":
    _load().main(sys.argv[1:])
else:
    _load()  # `import scan_reader` now gives the real module
