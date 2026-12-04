"""Auction Forever downloader: fetches WoW: Forever auction house data on a schedule."""

# The build number goes up with every exe GitHub builds from main: the build
# writes it into _build.py (not in git), so a copy run from the source says "dev".
try:
    from ._build import BUILD, COMMIT
except ImportError:  # not a GitHub build
    BUILD, COMMIT = "dev", ""

__version__ = f"1.0.{BUILD}"
