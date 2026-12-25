"""Auction Forever downloader: fetches WoW: Forever auction house data on a schedule."""

# The build number goes up with every exe GitHub builds from main: the build
# writes it into _build.py (not in git), so a copy run from the source says "dev".
try:
    from ._build import BUILD, COMMIT
except ImportError:  # not a GitHub build
    BUILD, COMMIT = "dev", ""

# The series: 2.0 is the user interface redesign (the 1.0 series is frozen as
# the GitHub release v1.0.340). The build number keeps counting.
SERIES = "2.0"
__version__ = f"{SERIES}.{BUILD}"

# Safe test mode (--preview, preview.py): a process started by a preview
# process (background job, download worker, restart) inherits the variable
# and is in preview before any of its code can write a file.
import os as _os  # noqa: E402 - after the version, on purpose

if _os.environ.get("AUCTION_FOREVER_PREVIEW"):
    from . import preview as _preview

    _preview.activate_from_env()
