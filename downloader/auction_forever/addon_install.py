"""Installs the newest Auction Forever Scanner (or Price Broker Forever)
addon into the WoW: Forever AddOns folder.

Where the newest version comes from: GitHub Actions packs the addon folder
(addon/AuctionForeverScanner, addon/PriceBrokerForever) into the build
artifact of the same name at every push that changes it (.github/workflows/build-addon.yml). The
repository is private, so a GitHub token is needed: the same read-only token
as the exe updater (fine-grained, this repository only, Actions: Read-only).
It is kept encrypted for your Windows user (DPAPI) in updater-token.dat next
to the app, the same file the updater uses, so it is typed only once.

Installing replaces the folder AddOns/AuctionForeverScanner. The previous
version is moved to data/addon-backup first. The addon's saved scans are not
in that folder (WoW keeps them in WTF/.../SavedVariables), so they are kept.
"""

from __future__ import annotations

import io
import json
import os
import re
import shutil
import string
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

REPO = "jlnunezfv/auction-forever"
ARTIFACT = "AuctionForeverScanner"
ADDON = "AuctionForeverScanner"
# Every addon this app can install: folder name -> name shown in the window.
ADDONS = {"AuctionForeverScanner": "Auction Forever Scanner",
          "PriceBrokerForever": "Price Broker Forever"}
# The TSM bridge (addon/OribosExchange) is packed in the PriceBrokerForever
# build and installed with it: TradeSkillMaster reads the app's prices through
# it (price sources OERealm and OERegion).
TSM_BRIDGE = "OribosExchange"
APP_ARTIFACT = "AuctionForever-windows"
# Only builds of this branch are offered: other branches are work in progress.
BRANCH = "main"
TOKEN_FILE = "updater-token.dat"
USER_AGENT = "AuctionForever/1.0 (addon installer)"
TIMEOUT = 60


class InstallError(Exception):
    """A problem the window shows as it is."""


@dataclass
class Build:
    id: int
    created_at: str          # ISO time of the build
    branch: str
    commit: str
    download_url: str
    run_id: int = 0


# -- token (encrypted with Windows DPAPI, like PowerShell ConvertFrom-SecureString) --
def _dpapi(data: bytes, protect: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    buf = ctypes.create_string_buffer(data, len(data))
    blob_in = Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    blob_out = Blob()
    crypt = ctypes.windll.crypt32
    fn = crypt.CryptProtectData if protect else crypt.CryptUnprotectData
    if not fn(ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)):
        raise OSError("Windows could not encrypt or decrypt the token")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(blob_out.pbData)


def load_token(base: Path) -> str:
    """The stored GitHub token, or "" (also when it cannot be read)."""
    path = Path(base) / TOKEN_FILE
    try:
        text = path.read_text(encoding="utf-8-sig").strip()
    except OSError:
        return ""
    if not text:
        return ""
    try:
        if sys.platform.startswith("win"):
            # PowerShell's format: hex of the DPAPI-protected UTF-16 text.
            return _dpapi(bytes.fromhex(text), protect=False).decode("utf-16-le").strip()
        return bytes.fromhex(text).decode("utf-16-le").strip()  # tests / other systems
    except (OSError, ValueError):
        return ""


def save_token(base: Path, token: str) -> None:
    raw = token.strip().encode("utf-16-le")
    if sys.platform.startswith("win"):
        raw = _dpapi(raw, protect=True)
    path = Path(base) / TOKEN_FILE
    path.write_text(raw.hex(), encoding="utf-8")


# -- GitHub ------------------------------------------------------------------
def _request(url: str, token: str | None, accept: str = "application/vnd.github+json"):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept,
                                               "X-GitHub-Api-Version": "2022-11-28"})
    if token:
        # Not sent on to the redirect (the signed download URL must not get it).
        req.add_unredirected_header("Authorization", f"Bearer {token}")
    return urllib.request.urlopen(req, timeout=TIMEOUT)


def _http_error(exc: urllib.error.HTTPError) -> InstallError:
    if exc.code in (401, 403, 404):
        return InstallError("GitHub refused the token (HTTP %d). It must be a fine-grained"
                            " token for the auction-forever repository with Actions:"
                            " Read-only, and not expired." % exc.code)
    return InstallError(f"GitHub answered HTTP {exc.code}.")


def latest_build(token: str, branch: str = "", opener=_request,
                 artifact: str = ARTIFACT) -> Build | None:
    """The newest build of the addon `artifact` that has not expired, or None."""
    if not token:
        raise InstallError("Type your GitHub token first (see the help of the field).")
    url = (f"https://api.github.com/repos/{REPO}/actions/artifacts"
           f"?name={artifact}&per_page=100")
    try:
        with opener(url, token) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise _http_error(exc) from exc
    except OSError as exc:
        raise InstallError(f"Could not reach GitHub: {exc}") from exc
    builds = [a for a in payload.get("artifacts", []) if not a.get("expired")]
    if branch:
        builds = [a for a in builds if (a.get("workflow_run") or {}).get("head_branch") == branch]
    if not builds:
        return None
    a = max(builds, key=lambda x: x.get("created_at") or "")
    run = a.get("workflow_run") or {}
    return Build(a["id"], a.get("created_at") or "", run.get("head_branch") or "",
                 (run.get("head_sha") or "")[:7], a["archive_download_url"], run.get("id") or 0)


def download(build: Build, token: str, opener=_request) -> bytes:
    try:
        with opener(build.download_url, token) as resp:
            return resp.read()
    except urllib.error.HTTPError as exc:
        raise _http_error(exc) from exc
    except OSError as exc:
        raise InstallError(f"The download failed: {exc}") from exc


def zip_version(zip_bytes: bytes, addon: str = ADDON) -> str:
    """The `## Version:` of the addon inside a downloaded build ("" if none)."""
    try:
        with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
            toc = _addon_root(zf, addon) + f"{addon}.toc"
            text = zf.read(toc).decode("utf-8-sig", errors="replace")
    except (zipfile.BadZipFile, KeyError) as exc:
        raise InstallError("The download is not a valid addon zip file.") from exc
    m = re.search(r"^##\s*Version:\s*(.+?)\s*$", text, re.M)
    return m.group(1) if m else ""


def latest_version(token: str, addon: str = ADDON, opener=_request) -> str | None:
    """Version number of the newest build on GitHub (the one Install would
    take), or None when GitHub has no build. The build is a few KB, so it is
    downloaded and its .toc read; the token only needs Actions: Read-only."""
    build = latest_build(token, BRANCH, opener=opener, artifact=addon)
    if build is None:
        return None
    return zip_version(download(build, token, opener), addon)


def latest_app_version(token: str, opener=_request) -> str | None:
    """Version of the newest AuctionForever.exe built from main (<series>.<build
    number>, the number GitHub gives the build run), or None."""
    build = latest_build(token, BRANCH, opener=opener, artifact=APP_ARTIFACT)
    if build is None or not build.run_id:
        return None
    url = f"https://api.github.com/repos/{REPO}/actions/runs/{build.run_id}"
    try:
        with opener(url, token) as resp:
            run = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise _http_error(exc) from exc
    except OSError as exc:
        raise InstallError(f"Could not reach GitHub: {exc}") from exc
    from . import SERIES
    return f"{SERIES}.{run.get('run_number')}" if run.get("run_number") else None


def _version_key(version: str) -> tuple:
    return tuple(int(n) for n in re.findall(r"\d+", version))


def version_check_text(addon: str, installed: str | None, latest: str | None) -> str:
    """One short line: installed version, newest version and whether to update."""
    name = "Auction Forever app" if addon == APP_ARTIFACT else ADDONS.get(addon, addon)
    have = "not installed" if installed is None else (installed or "?")
    where = "this exe" if addon == APP_ARTIFACT else "in game"
    newest = "no build" if latest is None else (latest or "?")
    if latest is None:
        verdict = "cannot tell"
    elif installed is None:
        verdict = "install it"
    elif installed and latest and _version_key(latest) > _version_key(installed):
        verdict = ("UPDATE NEEDED (run Update-AuctionForever.bat)" if addon == APP_ARTIFACT
                   else "UPDATE NEEDED")
    elif installed and latest:
        verdict = "up to date"
    else:
        verdict = "cannot tell"
    return f"{name}: {where} {have} | newest {newest} | {verdict}"


# -- the AddOns folder ---------------------------------------------------------
def toc_version(folder: Path, addon: str = ADDON) -> str | None:
    """The `## Version:` of the addon in `folder`, "" if it has none, None if
    the addon is not there."""
    toc = Path(folder) / f"{addon}.toc"
    try:
        text = toc.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return None
    m = re.search(r"^##\s*Version:\s*(.+?)\s*$", text, re.M)
    return m.group(1) if m else ""


def check_addons_dir(path: str) -> str:
    """"" when `path` looks like the AddOns folder, else what is wrong."""
    if not path:
        return "Choose the AddOns folder of WoW: Forever first."
    p = Path(path)
    if not p.is_dir():
        return f"The folder {path} does not exist."
    if p.name.lower() != "addons" or p.parent.name.lower() != "interface":
        return ("That does not look like an AddOns folder. It is usually"
                r" ...\World of Warcraft\_forever_\Interface\AddOns.")
    return ""


def find_addons_dirs() -> list[str]:
    """AddOns folders of WoW: Forever found in the usual places."""
    roots = []
    if sys.platform.startswith("win"):
        for drive in string.ascii_uppercase:
            if os.path.exists(f"{drive}:\\"):
                for sub in (r"Program Files (x86)\World of Warcraft",
                            r"Program Files\World of Warcraft", r"World of Warcraft",
                            r"Games\World of Warcraft", r"Juegos\World of Warcraft",
                            r"Battle.net\World of Warcraft"):
                    roots.append(Path(f"{drive}:\\") / sub)
    else:
        roots.append(Path.home() / "Games" / "World of Warcraft")
    found = []
    for root in roots:
        addons = root / "_forever_" / "Interface" / "AddOns"
        if addons.is_dir():
            found.append(str(addons))
    return found


def _addon_root(zf: zipfile.ZipFile, addon: str = ADDON) -> str:
    """Folder inside the zip that holds the addon's .toc ("" = the top)."""
    for name in zf.namelist():
        if name.replace("\\", "/").split("/")[-1] == f"{addon}.toc":
            return name[: -len(f"{addon}.toc")]
    raise InstallError("The download does not contain the addon (no .toc file).")


def has_addon(zip_bytes: bytes, addon: str) -> bool:
    """True when the downloaded build contains the addon (its .toc)."""
    try:
        with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
            _addon_root(zf, addon)
    except (zipfile.BadZipFile, InstallError):
        return False
    return True


def install(zip_bytes: bytes, addons_dir: Path, backup_dir: Path, addon: str = ADDON) -> str:
    """Puts the addon of the zip into AddOns/<addon>. Returns the installed
    version. Other folders (such as PriceBrokerForever_Data) are not touched."""
    from . import preview
    if preview.active():   # N-05: nothing is installed in preview
        raise InstallError(f"{preview.DISABLED}: addons are not installed.")
    problem = check_addons_dir(str(addons_dir))
    if problem:
        raise InstallError(problem)
    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes))
    except zipfile.BadZipFile as exc:
        raise InstallError("The download is not a valid zip file.") from exc
    target = Path(addons_dir) / addon
    with zf, tempfile.TemporaryDirectory(dir=addons_dir) as tmp:
        root = _addon_root(zf, addon)
        new = Path(tmp) / addon
        new.mkdir()
        for info in zf.infolist():
            name = info.filename.replace("\\", "/")
            if info.is_dir() or not name.startswith(root):
                continue
            rel = Path(name[len(root):])
            if rel.is_absolute() or ".." in rel.parts:
                raise InstallError("The download has an unsafe file name.")
            dest = new / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(zf.read(info))
        if target.exists():
            backup_dir.mkdir(parents=True, exist_ok=True)
            stamp = time.strftime("%Y%m%d-%H%M%S")
            shutil.move(str(target), str(backup_dir / f"{addon}-{stamp}"))
        shutil.move(str(new), str(target))
    return toc_version(target, addon) or "?"
