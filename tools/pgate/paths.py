"""Where printgate keeps its state. One private folder, never inside a project an agent works in.

Everything here is opened without following symbolic links, and must belong to the user and be closed to others."""
from __future__ import annotations

import os
import pwd
import stat
from pathlib import Path

ENV = "PRINT_AGENTS_HOME"


class StateError(Exception):
    """The state folder or a file in it can't be trusted; the message says why."""


def real_home() -> Path:
    """The home folder from the system user record, so changing $HOME cannot move the key."""
    return Path(pwd.getpwuid(os.getuid()).pw_dir)


def where() -> Path:
    """$PRINT_AGENTS_HOME, else ~/.print-agents. Does not create it."""
    raw = os.environ.get(ENV, "").strip()
    d = Path(raw) if raw else real_home() / ".print-agents"
    if not d.is_absolute():
        raise StateError(f"{ENV} must be an absolute path")
    return d


def _check_dir(d: Path) -> None:
    st = os.lstat(d)
    if not stat.S_ISDIR(st.st_mode):
        raise StateError(f"{d} is not a plain folder (a link or a file)")
    if st.st_uid != os.getuid() or st.st_mode & 0o077:
        raise StateError(f"{d} must belong to you and be closed to others (chmod 700)")


def exists() -> bool:
    """True when the state folder is there (and passes its checks); False when it was never made."""
    d = where()
    if not os.path.lexists(d):
        return False
    _check_dir(d)
    return True


def state_dir() -> Path:
    """The state folder, made private (0700) if missing; refused if it is a link, not yours or open to others."""
    d = where()
    if not os.path.lexists(d):
        os.makedirs(d, mode=0o700)
    _check_dir(d)
    return d


def read_private(path: Path, cap: int) -> bytes | None:
    """A file in the state folder: None if absent, its bytes if it is a plain file of yours closed to others and
    under `cap`, else StateError. Opened without following a link; checked on the open file."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return None
    except OSError:
        raise StateError(f"{path.name} can't be opened (a link, or not readable)") from None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077:
            raise StateError(f"{path.name} must be a plain file of yours, closed to others (chmod 600)")
        if st.st_size > cap:
            raise StateError(f"{path.name} is too large")
        return os.read(fd, cap + 1)
    finally:
        os.close(fd)


def write_private(path: Path, data: bytes, append: bool = False) -> None:
    """Write a 0600 file in the state folder without following a link."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | (os.O_APPEND if append else os.O_TRUNC)
    try:
        fd = os.open(path, flags, 0o600)
    except OSError:
        raise StateError(f"{path.name} can't be written (a link, or not writable)") from None
    with os.fdopen(fd, "ab" if append else "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())


def key_file() -> Path:
    return state_dir() / "signing.key"


def ledger_file() -> Path:
    return state_dir() / "ledger.jsonl"


def head_file() -> Path:
    return state_dir() / "ledger.head"


def config_file() -> Path:
    """Looking for the config never creates the state folder."""
    return where() / "printer.json"


def sim_file() -> Path:
    return state_dir() / "sim-printer.json"


def lock_file() -> Path:
    return state_dir() / "start.lock"
