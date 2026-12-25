"""Safe test mode: ``--preview <folder>`` (UX plan N-05, docs/audit/desktop-ux-n05).

The product owner tries a new version on a COPY of his installation. In
preview nothing may be written outside that copy folder (the "preview
root"): not to the game (AddOns, WTF/SavedVariables), not to the real app
folder, not to a folder chosen in a dialog.

Layers (any one of them is enough to stop a write; they are all active):

1. Start: the root must be a real folder (not a link or junction, not a
   drive root or the home folder, no World of Warcraft inside or above it,
   no other installation of the app inside it, not the folder or data
   folder of the installation that is started), it must hold the marker
   file AF-PREVIEW-COPY.txt that the product owner creates by hand in the
   copy (so the real app folder is never taken for a copy by mistake), and
   every folder setting of config.json and prefs.json must resolve
   inside it, or the app refuses to start and names the setting
   (``settings_problems``).
2. The features that write to the game or move/delete folders are switched
   off where they start ("Disabled in preview"); the game folders are
   emptied in the loaded settings (``sanitize_config``).
3. ``check_write`` at the places that write files the operating system
   would not report (SQLite ATTACH / VACUUM INTO go through an authorizer).
4. An audit hook (``sys.addaudithook``) in every process of the app refuses
   any file write, delete, rename, folder creation, SQLite open or child
   process outside the root, and any SQLite open outside it (read-only
   included). It cannot be removed and no app code can turn preview off;
   it is installed only in preview. The same hook refuses every network
   connection to an internet address (this computer's included, a proxy may
   run there) and every name lookup that asks a name server
   (``socket.connect``, ``socket.getaddrinfo`` ...): preview uses no
   network at all (delta review 24-12, P2-4).

The root is passed to child processes and restarts in the environment
variable ``AUCTION_FOREVER_PREVIEW`` (and in ``--preview`` on a restart);
a process that finds it activates preview when the package is imported,
before it can write anything, and re-checks the folder. A value that
cannot be used stops that process (fail safe).

Nothing here runs without --preview (or the variable): normal use is
unchanged.
"""

from __future__ import annotations

import errno
import ipaddress
import os
import re
import stat
import sys
import threading
from pathlib import Path

ENV = "AUCTION_FOREVER_PREVIEW"
BAND_TEXT = "PREVIEW · nothing is written to the game"
DISABLED = "Disabled in preview"
# Saved settings against what preview really does (PO 24-12): a text that
# shows a saved behaviour that preview switches off says both.
OFF = "off in preview"
NOTHING_SENT = "Preview \u00b7 nothing is sent to the addon"
DOWNLOADS_OFF = ("Downloads are off in preview: the pages show the market data already in"
                 " the copy.")
GAME_FILES_OFF = "Import in-game is off in preview: the game's files are not read."
NO_NETWORK = "Not fetched in preview"
TMP_NAME = "preview-tmp"
# The file the product owner creates by hand in the root of the copy: preview
# starts only on a folder that holds it (never create it in the real folder).
MARKER = "AF-PREVIEW-COPY.txt"
MARKER_HOWTO = (
    f"Preview starts only on a COPY of the app folder that holds a file named {MARKER}."
    " To make it: copy the app folder (copy, never move), open the COPY in Explorer,"
    " right-click > New > Text document, and name it " + MARKER + " (it can stay empty)."
    " Never create this file in your real app folder.")
# Files that show an installation of the app (in a folder below the root).
_INSTALL_MARKERS = ("config.json", "AuctionForever.exe", os.path.join("data", "history.db"))

# config.json settings that are folders or files (config.py), all checked at
# the start. The four game ones are also emptied in the loaded settings.
CONFIG_PATH_KEYS = ("data_dir", "backup_dir", "archive_dir", "wow_addons_path",
                    "wow_savedvariables_path", "broker_data_path", "addon_export_path",
                    "tsm_path")
GAME_PATH_KEYS = ("wow_addons_path", "wow_savedvariables_path", "broker_data_path",
                  "addon_export_path")
PREFS_PATH_KEYS = ("old_data_dir",)
# Any other setting whose name ends like this is treated as a path too (a
# folder setting added later is checked without changing this module).
_PATHLIKE_KEY = re.compile(r"(dir|path|folder|file)$", re.IGNORECASE)
# Folders that show a World of Warcraft installation.
_WOW_MARKERS = ("wow.exe", "wowclassic.exe", "wow-64.exe", "_forever_", "_retail_",
                "_classic_", "_classic_era_", "world of warcraft")
_REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
_WRITE_FLAGS = (os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_TRUNC
                | getattr(os, "O_TEMPORARY", 0))


class PreviewError(RuntimeError):
    """Preview cannot start safely (the message says why and what to change)."""


class PreviewWriteBlocked(PermissionError):
    """A write outside the preview folder was refused."""

    def __init__(self, message: str):
        super().__init__(errno.EACCES, message)

    def __str__(self) -> str:
        return str(self.args[1])


class PreviewNetworkBlocked(PreviewWriteBlocked):
    """A network connection in preview was refused (preview uses no network)."""


_root: str | None = None          # normcase(realpath) of the root, None = off
_root_shown: str | None = None    # the same, as the operating system spells it
_hook_installed = False
_busy = threading.local()
_TMP_VARS = ("TMP", "TEMP", "TMPDIR", "SQLITE_TMPDIR")
_saved_env: dict = {}             # tests: the variables before activate()
_saved_cwd: list = []


def active() -> bool:
    return _root is not None


def root() -> Path | None:
    return Path(_root_shown) if _root_shown is not None else None


def disabled_text(what: str) -> str:
    """'Move data: Disabled in preview (nothing is written ...).'"""
    return f"{what}: {DISABLED} (nothing is written outside {_root_shown or 'the copy'})."


def effective(saved: str) -> str:
    """A saved behaviour and what it does now: in preview "every 15 min (saved)
    \u00b7 off in preview", otherwise the saved value as it is."""
    return f"{saved} (saved) \u00b7 {OFF}" if active() else saved


def neutral_status(text: str) -> str:
    """A status line of the list synchronisation in preview: "not sent to the
    addon" is what preview does on purpose, not a failure (PO 24-12). Any
    other line (a list that could not be saved) is kept as it is."""
    if active() and "NOT sent to the addon" in text:
        # no "saved in the app" here: the line also comes at the start, when the
        # user has changed nothing (delta review 24-12, P3-2)
        return NOTHING_SENT + " (game sync is disabled)."
    return text


# -- paths --------------------------------------------------------------------
def _fspath(path) -> str:
    p = os.fspath(path)
    if isinstance(p, bytes):
        p = os.fsdecode(p)
    if not isinstance(p, str) or not p or "\0" in p:
        raise ValueError(f"not a usable path: {path!r}")
    return p


def _norm(path: str) -> str:
    return os.path.normcase(os.path.normpath(path))


def _under(real: str, top: str) -> bool:
    return real == top or real.startswith(top.rstrip(os.sep) + os.sep)


def _absolute(path: str) -> str:
    """Absolute as the operating system reads it: Windows drops "x\\.." before
    following links (abspath does the same), POSIX follows a link first and
    then "..", so there the path is only joined to the current folder."""
    if os.name == "nt":
        return os.path.abspath(path)
    return path if os.path.isabs(path) else os.path.join(os.getcwd(), path)


def resolved(path) -> str:
    """The real place a path names: absolute (from the current folder),
    every symbolic link and junction followed (os.path.realpath; a part
    that does not exist yet is kept as written)."""
    return os.path.realpath(_absolute(_fspath(path)))


def _is_reparse(st: os.stat_result) -> bool:
    attrs = getattr(st, "st_file_attributes", 0)
    return bool(attrs & _REPARSE) or stat.S_ISLNK(st.st_mode)


def _links_ok(absolute: str, top: str) -> bool:
    """Every existing part of `absolute` that is a link, junction or other
    reparse point must lead inside `top`; a reparse point realpath cannot
    follow (its target equals itself) counts as outside (fail safe)."""
    current = absolute
    while True:
        try:
            st = os.lstat(current)
        except OSError:
            st = None
        if st is not None and _is_reparse(st):
            target = os.path.realpath(current)
            if _norm(target) == _norm(current) or not _under(_norm(target), top):
                return False
        parent = os.path.dirname(current)
        if parent == current:
            return True
        current = parent


def _dotdot_after_link(path: str) -> bool:
    """True when a ".." in `path` comes after a part that is a link, junction
    or other reparse point. POSIX follows the link before "..", Windows drops
    "link\\.." first, so such a path names different places on the two
    systems: it is refused on both (fail safe; Windows run of review N-05).
    A ".." that crosses no link names the same place everywhere."""
    if not os.path.isabs(path):
        path = os.path.join(os.getcwd(), path)
    drive, rest = os.path.splitdrive(path)
    separators = "\\/" if os.name == "nt" else "/"
    parts = [part for part in re.split(f"[{re.escape(separators)}]", rest) if part]
    if ".." not in parts:
        return False
    current = drive + os.sep
    crossed = False
    for part in parts:
        if part == ".":
            continue
        if part == "..":
            if crossed:
                return True
            current = os.path.dirname(current)   # no link so far: lexical == real
            continue
        current = os.path.join(current, part)
        if not crossed:
            try:
                crossed = _is_reparse(os.lstat(current))
            except OSError:
                pass
    return False


def is_inside(path, top: str | None = None) -> bool:
    """True when `path` really is the preview folder or inside it (always
    True when preview is off). Anything that cannot be resolved is outside,
    and so is a path with ".." after a link (``_dotdot_after_link``)."""
    top = top if top is not None else _root
    if top is None:
        return True
    try:
        if _dotdot_after_link(_fspath(path)):
            return False
        absolute = _absolute(_fspath(path))
        real = _norm(os.path.realpath(absolute))
    except (OSError, ValueError, TypeError):
        return False
    if not _under(real, top):
        return False
    # POSIX: realpath followed every link. Windows: a reparse point realpath
    # cannot follow (not a symlink or junction) is refused.
    return os.name != "nt" or _links_ok(absolute, top)


def _hard_linked(path) -> bool:
    """An existing file with another name (a hard link) may be a file outside:
    writing into it would change that file too."""
    try:
        st = os.stat(resolved(path))
    except (OSError, ValueError, TypeError):
        return False
    return stat.S_ISREG(st.st_mode) and st.st_nlink > 1


def _is_devnull(path) -> bool:
    """os.devnull (/dev/null, NUL on Windows): writing there writes nothing."""
    try:
        name = _fspath(path)
    except (ValueError, TypeError):
        return False
    if os.name == "nt":
        return os.path.normcase(name).rstrip(":") in ("nul", "\\\\.\\nul", "\\\\?\\nul")
    return name == os.devnull


def check_write(path, what: str = "", content: bool = False) -> None:
    """Raises PreviewWriteBlocked when preview is on and `path` is outside
    the preview folder (content=True: the file's content is written, so a
    hard-linked file is refused too). Does nothing when preview is off.
    os.devnull is allowed (nothing is written there)."""
    if _root is None or _is_devnull(path):
        return
    if is_inside(path):
        if content and _hard_linked(path):
            raise PreviewWriteBlocked(
                f"{DISABLED}: {what + ' ' if what else ''}{path} is a hard link (the same file"
                " may be outside the preview folder); nothing was written.")
        return
    try:
        where = resolved(path)
    except (OSError, ValueError, TypeError):
        where = repr(path)
    raise PreviewWriteBlocked(
        f"{DISABLED}: {what + ' ' if what else ''}{path} is outside the preview folder"
        f" {_root_shown} (it resolves to {where}); nothing was written.")


# -- the audit hook ---------------------------------------------------------------
def _open_writes(mode, flags) -> bool:
    if isinstance(mode, str):
        return any(c in mode for c in "wax+")
    return bool(isinstance(flags, int) and flags & _WRITE_FLAGS)


def _sqlite_target(database) -> str | None:
    """The file a SQLite open or ATTACH names, None when it names no file
    (memory). A read-only open counts too: SQLite may create the -wal/-shm
    files of a WAL database next to it (review N-05 P2-3), so in preview
    every database outside the root is refused, read-only included."""
    try:
        name = os.fsdecode(os.fspath(database)) if not isinstance(database, str) else database
    except TypeError:
        return "<unknown>"
    if name in ("", ":memory:"):
        return None
    if name.startswith("file:"):
        from urllib.parse import unquote
        # SQLite ends the path at the first "?" OR "#" and ignores the fragment, so
        # the fragment is cut first: "file:/out/x.db#?mode=memory" names /out/x.db
        # (review 2 of N-05, P2-1). Then %HH escapes are decoded in the path and in
        # the query (names and values), as SQLite does, after the split.
        body = name[5:].split("#", 1)[0]
        rest, _sep, query = body.partition("?")
        modes = [unquote(v) for k, v in (p.partition("=")[::2] for p in query.split("&") if p)
                 if unquote(k) == "mode"]
        rest = unquote(rest)
        # memory only when every mode= says so (a repeated mode: either may win)
        if (modes and all(m == "memory" for m in modes)) or rest == ":memory:":
            return None
        if rest.startswith("///"):
            rest = rest[2:]
        elif rest.startswith("//"):
            rest = rest[2:].partition("/")[2]
            rest = "/" + rest
        if os.name == "nt" and re.match(r"^/[A-Za-z]:", rest):
            rest = rest[1:]
        return rest or None
    return name


_checked_sql = threading.local()   # on: the statement's file names were checked


def _authorizer(action, arg1, _arg2, _db, _trigger):
    """ATTACH (and VACUUM INTO, which attaches its target) of a file outside
    the root is denied. SQLite gives no name for a bound parameter (ATTACH ?):
    that is allowed only when _check_sql has checked the statement's
    parameters (a guarded connection or cursor), else denied (review N-05
    P3-7: a raw sqlite3.Cursor(conn) skips the statement check)."""
    import sqlite3
    if action == sqlite3.SQLITE_ATTACH and _root is not None:
        if arg1 is None:
            return sqlite3.SQLITE_OK if getattr(_checked_sql, "on", False) \
                else sqlite3.SQLITE_DENY
        target = _sqlite_target(arg1)
        if target is not None and not is_inside(target):
            return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK


_OUTSIDE = "\0dir_fd"   # a place that cannot be checked: never inside


def _at(path, dir_fd):
    """`path` of a call made relative to an open folder (dir_fd): the
    folder's path (Linux /proc), else a place that counts as outside."""
    if isinstance(path, int):
        return None
    if not isinstance(dir_fd, int) or dir_fd < 0:
        return path
    try:
        if os.path.isabs(_fspath(path)):
            return path
        return os.path.join(os.readlink(f"/proc/self/fd/{dir_fd}"), _fspath(path))
    except (OSError, ValueError, TypeError):
        return _OUTSIDE


_DIR_FD_AT = {"os.remove": 1, "os.rmdir": 1, "os.mkdir": 2, "os.chmod": 2, "os.chown": 3,
              "os.utime": 3, "shutil.rmtree": 1}


def _paths(event: str, args: tuple) -> list:
    """The paths an audited operation writes (or deletes), [] for none."""
    args = tuple(args)
    if event == "open":
        path, mode, flags = (args + (None, None, None))[:3]
        if isinstance(path, int) or not _open_writes(mode, flags):
            return []
        return [path]
    if event in ("os.remove", "os.rmdir", "os.mkdir", "shutil.rmtree", "os.chmod",
                 "os.chown", "os.chflags", "os.lchflags", "os.lchmod", "os.utime",
                 "os.setxattr", "os.removexattr", "shutil.chown", "tempfile.mkstemp",
                 "tempfile.mkdtemp", "os.truncate"):
        at = _DIR_FD_AT.get(event)
        path = _at(args[0], args[at] if at is not None and len(args) > at else None)
        return [] if path is None else [path]
    if event in ("os.rename", "os.link"):   # moving away from outside deletes there
        src = _at(args[0], args[2] if len(args) > 2 else None)
        dst = _at(args[1], args[3] if len(args) > 3 else None)
        return [p for p in ((src, dst) if event == "os.rename" else (dst,)) if p is not None]
    if event == "shutil.move":
        return [args[0], args[1]]
    if event == "os.symlink":
        path = _at(args[1], args[2] if len(args) > 2 else None)
        return [] if path is None else [path]
    if event in ("shutil.copyfile", "shutil.copymode", "shutil.copystat", "shutil.copytree"):
        return [args[1]]
    if event == "shutil.make_archive":
        return [args[0]]
    if event == "shutil.unpack_archive":
        return [args[1]] if args[1] is not None else ["."]
    if event == "os.startfile":
        return [args[0]]
    return []


def _env_ok(env) -> bool:
    if env is None:
        return True       # inherits this process's environment, with the root
    try:
        value = env.get(ENV) if hasattr(env, "get") else None
        if value is None and hasattr(env, "get"):
            value = env.get(ENV.encode())
    except Exception:   # noqa: BLE001 - an odd mapping: refuse
        return False
    if isinstance(value, bytes):
        value = os.fsdecode(value)
    return value is not None and _norm(value) == _root


_NET_EVENTS = ("socket.connect", "socket.getaddrinfo", "socket.gethostbyname",
               "socket.gethostbyname_ex", "socket.gethostbyaddr", "socket.sendto",
               "socket.sendmsg")
_LOOPBACK_NAMES = ("localhost", "localhost.", "ip6-localhost", "ip6-loopback")


def _is_loopback(host) -> bool:
    if isinstance(host, bytes):
        host = host.decode("ascii", "replace")
    if not isinstance(host, str):
        return False
    host = host.strip("[]").lower()
    if host in _LOOPBACK_NAMES:
        return True
    try:
        return ipaddress.ip_address(host.split("%", 1)[0]).is_loopback
    except ValueError:
        return False


def _check_network(event: str, args: tuple) -> None:
    """Preview makes no network request (delta review 24-12, P2-4): every
    connection or datagram to an internet address is refused, this
    computer's (loopback) included, because a proxy on this computer would
    pass it on; so is every name lookup that would ask a name server (a
    loopback name or address is answered locally). Local sockets (AF_UNIX,
    a path: the processes of multiprocessing) are allowed. Nothing the app
    does in preview needs more."""
    if event in ("socket.connect", "socket.sendto", "socket.sendmsg"):
        address = args[1] if len(args) > 1 else None
        if address is None or isinstance(address, (str, bytes)):
            return            # a local socket (AF_UNIX path) or no address (connected)
        host = address[0] if isinstance(address, tuple) and address else address
        raise PreviewNetworkBlocked(f"{NO_NETWORK}: preview uses no network"
                                    f" ({event} to {host!r} refused).")
    host = args[0] if args else None
    if host is None and event == "socket.getaddrinfo":
        return                # getaddrinfo(None, port): this computer
    if not _is_loopback(host):
        raise PreviewNetworkBlocked(f"{NO_NETWORK}: preview uses no network"
                                    f" ({event} of {host!r} refused).")


def _hook(event: str, args: tuple) -> None:
    top = _root
    if top is None or getattr(_busy, "on", False):
        return
    _busy.on = True
    try:
        if event == "sqlite3.connect":
            target = _sqlite_target(args[0])
            if target is not None:
                check_write(target, "the database", content=True)
            return
        if event in ("_winapi.CopyFile2", "_winapi.CreateJunction"):
            # Windows: shutil.copy/copy2/copyfile call CopyFile2 directly (no
            # "open" event, review N-05 P2-2); a junction is made at its
            # second argument.
            check_write(args[1], f"({event})", content=True)
            return
        if event in ("os.putenv", "os.unsetenv"):
            key = args[0].decode() if isinstance(args[0], bytes) else args[0]
            if str(key).upper() == ENV:
                value = args[1] if event == "os.putenv" else None
                if isinstance(value, bytes):
                    value = os.fsdecode(value)
                if value is None or _norm(value) != top:
                    raise PreviewWriteBlocked(f"{DISABLED}: {ENV} cannot be changed.")
            return
        if event in _NET_EVENTS:
            _check_network(event, args)
            return
        if event == "os.system":
            raise PreviewWriteBlocked(f"{DISABLED}: os.system is not used in preview.")
        if event == "subprocess.Popen":
            if not _env_ok(args[3] if len(args) > 3 else None):
                raise PreviewWriteBlocked(f"{DISABLED}: a program started without {ENV}.")
            return
        if event in ("os.exec", "os.posix_spawn"):
            if not _env_ok(args[2] if len(args) > 2 else None):
                raise PreviewWriteBlocked(f"{DISABLED}: a program started without {ENV}.")
            return
        if event == "os.spawn":
            if not _env_ok(args[3] if len(args) > 3 else None):
                raise PreviewWriteBlocked(f"{DISABLED}: a program started without {ENV}.")
            return
        content = event == "open"
        for path in _paths(event, args):
            check_write(path, f"({event})", content=content)
    finally:
        _busy.on = False


_SQL_WRITES_FILE = re.compile(r"\bATTACH\b|\bVACUUM\b[^;]*\bINTO\b", re.IGNORECASE)
_SQL_STRING = re.compile(r"'((?:[^']|'')*)'")


def _check_sql(sql, parameters=None) -> None:
    """ATTACH and VACUUM INTO name a file SQLite writes itself (unseen by the
    audit hook), often as a bound parameter the authorizer cannot see: every
    string of such a statement (literal or parameter) must be inside."""
    if _root is None or not isinstance(sql, str) or not _SQL_WRITES_FILE.search(sql):
        return
    values = [m.replace("''", "'") for m in _SQL_STRING.findall(sql)]
    if isinstance(parameters, dict):
        values += list(parameters.values())
    elif isinstance(parameters, (list, tuple)):
        values += list(parameters)
    for value in values:
        if isinstance(value, (str, bytes, os.PathLike)):
            target = _sqlite_target(value)
            if target is not None:
                check_write(target, "the database", content=True)   # ATTACH, VACUUM INTO


class _Checked:
    """`with _Checked(sql, parameters):` checks the statement's file names
    (_check_sql) and tells the authorizer so while the statement runs."""

    def __init__(self, sql, parameters=None):
        _check_sql(sql, parameters)

    def __enter__(self):
        self.before = getattr(_checked_sql, "on", False)
        _checked_sql.on = True

    def __exit__(self, *exc):
        _checked_sql.on = self.before


def _checked_many(sql, rows):
    for parameters in rows:
        _check_sql(sql, parameters)
    return _Checked(None)


_guarded_classes: dict = {}


def _guarded_cursor(base):
    if base not in _guarded_classes:
        class GuardedCursor(base):    # type: ignore[valid-type, misc]
            def execute(self, sql, parameters=(), /):
                with _Checked(sql, parameters):
                    return super().execute(sql, parameters)

            def executemany(self, sql, seq_of_parameters, /):
                rows = list(seq_of_parameters)
                with _checked_many(sql, rows):
                    return super().executemany(sql, rows)

            def executescript(self, sql_script, /):
                with _Checked(sql_script):
                    return super().executescript(sql_script)
        _guarded_classes[base] = GuardedCursor
    return _guarded_classes[base]


def _guarded_connection(base):
    if base not in _guarded_classes:
        import sqlite3

        class GuardedConnection(base):    # type: ignore[valid-type, misc]
            def cursor(self, factory=sqlite3.Cursor):
                return super().cursor(_guarded_cursor(factory))

            def execute(self, sql, parameters=(), /):
                with _Checked(sql, parameters):
                    return super().execute(sql, parameters)

            def executemany(self, sql, seq_of_parameters, /):
                rows = list(seq_of_parameters)
                with _checked_many(sql, rows):
                    return super().executemany(sql, rows)

            def executescript(self, sql_script, /):
                with _Checked(sql_script):
                    return super().executescript(sql_script)
        _guarded_classes[base] = GuardedConnection
    return _guarded_classes[base]


def _guarded_connect(*args, **kwargs):
    """sqlite3.connect in preview: a connection whose ATTACH / VACUUM INTO
    statements are checked (_check_sql), plus an authorizer that refuses an
    ATTACH of a named file outside the root (VACUUM INTO attaches its
    target that way too). SQLite writes those files itself, unseen by the
    audit hook."""
    import sqlite3
    args = list(args)
    if len(args) > 5:                  # connect(database, timeout, ..., factory, ...)
        kwargs["factory"] = args.pop(5)
    kwargs["factory"] = _guarded_connection(kwargs.get("factory") or sqlite3.Connection)
    conn = _sqlite_connect[0](*args, **kwargs)
    conn.set_authorizer(_authorizer)
    return conn


_sqlite_connect: list = []


def _install_hook() -> None:
    global _hook_installed
    if not _hook_installed:
        sys.addaudithook(_hook)
        _hook_installed = True
    import sqlite3
    if not _sqlite_connect:
        _sqlite_connect.append(sqlite3.connect)
        sqlite3.connect = _guarded_connect   # type: ignore[assignment]


# -- starting -------------------------------------------------------------------
def root_problem(folder) -> str:
    """Why `folder` cannot be the preview root ("" = it can)."""
    try:
        absolute = os.path.abspath(_fspath(folder))
    except (ValueError, TypeError):
        return f"The preview folder {folder!r} is not a usable path."
    if not os.path.isdir(absolute):
        return f"The preview folder {absolute} does not exist (or is not a folder)."
    try:
        real = os.path.realpath(absolute, strict=True)
    except OSError as exc:
        return f"The preview folder {absolute} cannot be read: {exc}"
    if _norm(real) != _norm(absolute):
        return (f"The preview folder {absolute} is a link or junction to {real}. Use a real"
                " folder holding a copy of the app folder.")
    if _any_reparse_above(absolute):
        return (f"The preview folder {absolute} is reached through a link, junction or"
                " other reparse point. Use a plain folder, e.g. D:\\AF-prueba-ux.")
    if os.path.dirname(real) == real:
        return f"The preview folder cannot be a whole drive ({real})."
    odd = sorted({c for c in real if c in "#?%"})
    if odd:
        # SQLite URIs built by hand (f"file:{path}?mode=ro") end the path at "#" or
        # "?" and decode "%": a root holding them would open another file
        return (f"The preview folder {real} has {' '.join(odd)} in its path. Use a folder"
                " whose path has no #, ? or % (e.g. D:\\AF-prueba-ux).")
    if any(_under(home, _norm(real)) for home in _home_folders()):
        return (f"The preview folder cannot be your home folder or a folder that contains it"
                f" ({real}). Use a folder made for the copy, e.g. D:\\AF-prueba-ux.")
    wow = _wow_near(real)
    if wow:
        return (f"The preview folder {real} is inside or next to a World of Warcraft"
                f" installation ({wow}). Put the copy in a folder of its own.")
    other = _installation_below(real)
    if other:
        return (f"The preview folder {real} contains another installation of Auction Forever"
                f" ({other}). Use a folder that holds only the copy.")
    marker = os.path.join(real, MARKER)
    try:
        marker_ok = stat.S_ISREG(os.lstat(marker).st_mode)
    except OSError:
        marker_ok = False
    if not marker_ok:
        return (f"The preview folder {real} has no {MARKER} file, so it is not known to be a"
                f" copy. {MARKER_HOWTO}")
    return ""


def _home_folders() -> list[str]:
    """Every folder that may be the user's home folder: os.path.expanduser
    reads HOME on POSIX but USERPROFILE (then HOMEDRIVE + HOMEPATH) on
    Windows, and Path.home() may differ from both; all of them are checked
    on every system (fail safe)."""
    candidates = [os.environ.get("HOME", ""), os.environ.get("USERPROFILE", "")]
    if os.environ.get("HOMEDRIVE") and os.environ.get("HOMEPATH"):
        candidates.append(os.environ["HOMEDRIVE"] + os.environ["HOMEPATH"])
    for get in (lambda: os.path.expanduser("~"), lambda: str(Path.home())):
        try:
            candidates.append(get())
        except (OSError, RuntimeError, KeyError):
            pass
    homes = []
    for home in candidates:
        if home and home != "~" and os.path.isabs(home):
            homes.append(_norm(home))
            try:
                homes.append(_norm(os.path.realpath(home)))
            except (OSError, ValueError):
                pass
    return sorted(set(homes))


def _installation_below(real: str, depth: int = 3) -> str:
    """An installation of the app (config.json, AuctionForever.exe or
    data/history.db) in a folder below the root, down to `depth` levels
    ("" = none). The root's own files are the copy; preview-tmp is skipped."""
    level = [real]
    for _ in range(depth):
        below = []
        for folder in level:
            try:
                entries = list(os.scandir(folder))
            except OSError:
                continue
            for entry in entries:
                if folder == real and entry.name == TMP_NAME:
                    continue
                if entry.is_dir(follow_symlinks=False):
                    below.append(entry.path)
        for folder in below:
            for name in _INSTALL_MARKERS:
                if os.path.isfile(os.path.join(folder, name)):
                    return os.path.join(folder, name)
        level = below
    return ""


def installation_problem(folder, started_from) -> str:
    """Why `folder` cannot be the preview root given the installation the
    app is started from (`started_from`: the folder of the .exe, read
    BEFORE preview is on): the root may not be that installation's folder
    or its data folder, contain them, or be inside them, unless the .exe
    itself runs from the copy ("" = fine). Its config.json is only read."""
    try:
        real = _norm(os.path.realpath(os.path.abspath(_fspath(folder))))
        base = os.path.realpath(os.path.abspath(_fspath(started_from)))
    except (OSError, ValueError, TypeError):
        return ""
    if _norm(base) == real:
        return ""                      # the .exe of the copy itself
    places = [("the app folder this program is started from", base)]
    cfg_file = os.path.join(base, "config.json")
    try:
        from .config import parse_config_text
        with open(cfg_file, encoding="utf-8-sig") as fh:
            raw = parse_config_text(fh.read())
        data_dir = str(raw.get("data_dir") or "data") if isinstance(raw, dict) else "data"
    except Exception:   # noqa: BLE001 - no readable config: the default data folder
        data_dir = "data"
    data_dir = os.path.expandvars(os.path.expanduser(data_dir))
    places.append(("its data folder", os.path.realpath(os.path.join(base, data_dir))))
    for label, place in places:
        where = _norm(place)
        if _under(real, where) or _under(where, real):
            return (f"The preview folder {folder} is, contains or is inside {label} ({place})."
                    " Preview needs a separate COPY of the app folder: copy the folder, then"
                    " start the test version with --preview pointing at the copy.")
    return ""


def _any_reparse_above(absolute: str) -> bool:
    current = absolute
    while True:
        try:
            if _is_reparse(os.lstat(current)):
                return True
        except OSError:
            pass
        parent = os.path.dirname(current)
        if parent == current:
            return False
        current = parent


def _wow_near(real: str) -> str:
    """A World of Warcraft folder in the root's path, or in the root or one
    level below it ("" = none)."""
    parts = [p.lower() for p in Path(real).parts]
    for marker in _WOW_MARKERS:
        if marker in parts:
            return marker
    try:
        level1 = list(os.scandir(real))
    except OSError:
        return ""
    for entry in level1:
        if entry.name.lower() in _WOW_MARKERS:
            return entry.path
        if entry.is_dir(follow_symlinks=False):
            try:
                for sub in os.scandir(entry.path):
                    if sub.name.lower() in _WOW_MARKERS:
                        return sub.path
            except OSError:
                continue
    return ""


def requested(arg: str | None) -> str | None:
    """The folder asked for: --preview, else the variable a parent process
    set (a child process or a restart). Both, and different: PreviewError."""
    env = os.environ.get(ENV) or None
    if arg and env and _norm(os.path.realpath(os.path.abspath(arg))) != _norm(env):
        raise PreviewError(f"--preview {arg} and {ENV}={env} name different folders.")
    return arg or env


def activate(folder, clean_tmp: bool = False) -> Path:
    """Turns preview on for this process (and the processes it starts):
    checks the folder, installs the audit hook, sets the variable, works
    from the root and keeps temporary files in it (clean_tmp: the start of
    the app, not a child process, empties <root>/preview-tmp first).
    Refuses (PreviewError) a folder that is not safe, or a second,
    different root."""
    global _root, _root_shown
    problem = root_problem(folder)
    if problem:
        raise PreviewError(problem)
    real = os.path.realpath(os.path.abspath(_fspath(folder)), strict=True)
    if _root is not None:
        if _norm(real) != _root:
            raise PreviewError(f"Preview is already on for {_root_shown}.")
        return Path(real)
    tmp = os.path.join(real, TMP_NAME)
    try:
        tmp_st: os.stat_result | None = os.lstat(tmp)
    except OSError:
        tmp_st = None
    if tmp_st is not None and (_is_reparse(tmp_st) or not stat.S_ISDIR(tmp_st.st_mode)
                               or not is_inside(tmp, _norm(real))):
        # SQLite's own temporary files go to SQLITE_TMPDIR without an audit event
        # (review 2 of N-05, P3-3)
        raise PreviewError(f"{tmp} is a link, junction or other reparse point (or not a"
                           " folder). Delete it in the copy; the app creates it again.")
    _saved_env.clear()
    _saved_env.update({k: os.environ.get(k) for k in (ENV,) + _TMP_VARS})
    _saved_cwd[:] = [os.getcwd()]
    os.environ[ENV] = real        # before the hook: children and restarts inherit it
    for name in _TMP_VARS:
        os.environ[name] = tmp
    _root, _root_shown = _norm(real), real
    _install_hook()
    if clean_tmp and os.path.isdir(tmp) and not os.path.islink(tmp):
        import shutil   # left over from an earlier preview run (inside the copy)
        shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp, exist_ok=True)
    import tempfile
    tempfile.tempdir = tmp
    os.chdir(real)               # a relative path means inside the copy
    return Path(real)


def activate_from_env() -> None:
    """At import of the package: a process started by a preview process
    (JobProcess, the download worker, a restart) is in preview before it
    can write. A variable that cannot be used stops the process."""
    value = os.environ.get(ENV)
    if value and _root is None:
        try:
            frozen_outside_problem(value)
            activate(value)
        except (PreviewError, OSError) as exc:
            raise SystemExit(f"Auction Forever preview: refusing to run: {exc}") from exc


def frozen_outside_problem(value: str) -> None:
    """A frozen exe (AuctionForever.exe) that is not in the preview copy must not
    take the variable over: it is the real installation started by a program
    that inherited the variable (e.g. Explorer opened from preview), and would
    silently work on the copy (economic review of N-05, P3-1). PreviewError."""
    if not getattr(sys, "frozen", False):
        return
    exe_dir = os.path.dirname(os.path.abspath(sys.executable))
    try:
        top = _norm(os.path.realpath(os.path.abspath(_fspath(value))))
    except (OSError, ValueError, TypeError):
        raise PreviewError(f"{ENV}={value!r} is not a usable path.") from None
    if not is_inside(exe_dir, top):
        raise PreviewError(
            f"{ENV} names the copy {value}, but this program ({sys.executable}) is not in"
            " that copy. It was probably started by a program opened from preview; start"
            " it again normally (or start the copy's own AuctionForever.exe).")


def _deactivate_for_tests() -> None:
    """Tests only (refused outside pytest): the hook stays installed (it
    cannot be removed) but does nothing again."""
    global _root, _root_shown
    if "pytest" not in sys.modules or "PYTEST_CURRENT_TEST" not in os.environ:
        raise PreviewWriteBlocked(f"{DISABLED}: preview cannot be turned off.")
    _root = _root_shown = None
    if _sqlite_connect:
        import sqlite3
        sqlite3.connect = _sqlite_connect.pop()   # type: ignore[assignment]
    for key, value in _saved_env.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value
    _saved_env.clear()
    if _saved_cwd:
        try:
            os.chdir(_saved_cwd.pop())
        except OSError:
            pass
    import tempfile
    tempfile.tempdir = None


# -- the settings -----------------------------------------------------------------
def _setting_paths(values: dict, keys: tuple, prefix: str = "") -> list[tuple[str, str]]:
    """(name, value) of every path setting in a settings dict: the known
    keys and any key named like a path, at any level."""
    found = []
    for key, value in values.items():
        name = f"{prefix}{key}"
        if isinstance(value, dict):
            found.extend(_setting_paths(value, (), name + "."))
        elif isinstance(value, str) and value.strip() and (
                key in keys or _PATHLIKE_KEY.search(str(key))):
            found.append((name, value))
    return found


def path_problems(values: dict, keys: tuple, file_label: str, base) -> list[str]:
    """One line per path setting that leads outside the preview root. A
    relative path is checked from the app folder and from the current
    folder (some settings use one, some the other)."""
    problems = []
    for name, value in _setting_paths(values, keys):
        raw = os.path.expandvars(os.path.expanduser(value.strip()))
        places = [raw] if os.path.isabs(raw) else [os.path.join(str(base), raw), raw]
        bad = [p for p in places if not is_inside(p)]
        if bad:
            try:
                where = resolved(bad[0])
            except (OSError, ValueError):
                where = bad[0]
            problems.append(f"{file_label} › {name} = {value!r} leads to {where}, outside"
                            f" the preview folder {_root_shown}.")
    return problems


def config_problems(cfg, base) -> list[str]:
    """Folder settings of a Config that lead outside the root (a Settings save,
    Reload config.json, Import settings)."""
    from dataclasses import asdict
    return path_problems(asdict(cfg), CONFIG_PATH_KEYS, "config.json", base)


def settings_problems(base, cfg_file, prefs_file) -> list[str]:
    """Everything that makes preview refuse to start: the settings files
    outside the root, a config.json or prefs.json that cannot be read, a
    folder setting of either that leads outside."""
    import json
    problems = []
    for label, file in (("config.json", cfg_file), ("prefs.json", prefs_file)):
        if not is_inside(file):
            problems.append(f"The settings file {file} ({label}) is outside the preview"
                            f" folder {_root_shown}.")
    if problems:
        return problems
    from .config import ConfigError, parse_config_text
    if Path(cfg_file).exists():
        try:
            raw = parse_config_text(Path(cfg_file).read_text(encoding="utf-8-sig"))
        except (ConfigError, OSError, UnicodeError) as exc:
            return [f"config.json cannot be read ({exc}); preview does not start on doubt."]
        problems += path_problems(raw, CONFIG_PATH_KEYS, "config.json", base)
    if Path(prefs_file).exists():
        try:
            prefs = json.loads(Path(prefs_file).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            return problems + [f"prefs.json cannot be read ({exc}); preview does not start"
                               " on doubt."]
        if not isinstance(prefs, dict):
            return problems + ["prefs.json is not a settings file; preview does not start."]
        problems += path_problems(prefs, PREFS_PATH_KEYS, "prefs.json", base)
    return problems


def refusal_text(problems: list[str]) -> str:
    return ("Auction Forever did not start in preview: something could write outside the"
            f" preview folder {_root_shown}.\n\n" + "\n".join(f"• {p}" for p in problems)
            + "\n\nChange these settings in the COPY (empty a game folder setting, or point"
              " it inside the copy), then start again.")


def sanitize_config(cfg):
    """The settings the app works with in preview: the game folders are
    empty (no import, export, scanner note or addon install can find them)."""
    import dataclasses
    return dataclasses.replace(cfg, **{k: "" for k in GAME_PATH_KEYS})


def restart_args(argv: list[str]) -> list[str]:
    """The arguments of a restart: the same, with --preview <root> kept."""
    args = list(argv)
    if _root is None:
        return args
    out, skip = [], False
    for a in args:
        if skip:
            skip = False
            continue
        if a == "--preview":
            skip = True
            continue
        if a.startswith("--preview="):
            continue
        out.append(a)
    return out + ["--preview", str(_root_shown)]
