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
