"""One signed, chained record file for everything the gate decides on.

Every line is a JSON record with a sequence number, the hash of the line before it and an HMAC. A small head file
holds the last sequence number and line hash, also signed. Reading verifies the whole chain, so:
  - a line typed by hand does not verify (no key);
  - a line removed from the middle or the end breaks the chain or disagrees with the head;
  - deleting the files does not reset anything: a key without its chain is refused, and without the key every
    earlier record is gone, including the slice records and the owner's yes a start would need.
The limit, stated plainly: the key sits in the same user account as the agent. A process running as that user that
reads the key can sign anything, and one that copies the whole folder back to an older state can replay it. The guard
hook denies tool calls that name this folder; it is a seatbelt, and this file is the control it protects."""
from __future__ import annotations

import fcntl
import hashlib
import hmac
import json
import os
import time

from . import paths

NOW = time.time                  # tests replace this
KINDS = ("slice", "preflight", "said", "start", "result")
MAX_LEDGER = 32 << 20


class LedgerError(Exception):
    """The chain can't be trusted or used; the message says why. Nothing is started after one."""


def _mac(key: bytes, body: dict) -> str:
    msg = json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
    return hmac.new(key, msg, hashlib.sha256).hexdigest()


def _key(create: bool) -> bytes:
    p = paths.key_file()
    try:
        k = paths.read_private(p, 4096)
        if k is None:
            if not create:
                raise LedgerError("there is no signing key yet: nothing has been recorded")
            if os.path.lexists(paths.ledger_file()) or os.path.lexists(paths.head_file()):
                raise LedgerError("the records exist but their signing key is gone: they can't be trusted")
            fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "wb") as fh:
                fh.write(os.urandom(32))
            k = paths.read_private(p, 4096)
    except paths.StateError as e:
        raise LedgerError(str(e)) from None
    if not k or len(k) < 32:
        raise LedgerError("the signing key is too short to trust")
    return k


def _verify(key: bytes) -> list:
    """Every record, after checking each signature, the sequence, the chain and the head."""
    try:
        raw = paths.read_private(paths.ledger_file(), MAX_LEDGER)
        head_raw = paths.read_private(paths.head_file(), 4096)
    except paths.StateError as e:
        raise LedgerError(str(e)) from None
    if raw is None or head_raw is None:
        raise LedgerError("the signing key exists but the record chain is missing: nothing can be trusted or started")
    recs, prev = [], "0" * 64
    for n, line in enumerate(raw.split(b"\n")):
        if not line:
            continue
        try:
            r = json.loads(line)
        except ValueError:
            raise LedgerError(f"record {n + 1} is not JSON") from None
        if not isinstance(r, dict) or not isinstance(r.get("mac"), str):
            raise LedgerError(f"record {n + 1} is unsigned")
        body = {k: v for k, v in r.items() if k != "mac"}
        if not hmac.compare_digest(r["mac"], _mac(key, body)):
            raise LedgerError(f"record {n + 1} has a signature that does not verify")
        if r.get("seq") != len(recs) + 1 or r.get("prev") != prev or r.get("kind") not in KINDS:
            raise LedgerError(f"record {n + 1} is out of order: a record was removed, added or moved")
        prev = hashlib.sha256(line).hexdigest()
        recs.append(r)
    try:
        head = json.loads(head_raw)
        ok = isinstance(head["seq"], int) and hmac.compare_digest(
            head["mac"], _mac(key, {"seq": head["seq"], "hash": head["hash"]}))
    except (ValueError, KeyError, TypeError):
        raise LedgerError("the chain's head can't be read") from None
    if not ok:
        raise LedgerError("the chain's head has a signature that does not verify")
    # An append writes the record, then the head. A crash between the two leaves the chain one valid record ahead,
    # which is accepted. Fewer records than the head says means the end was cut off.
    if len(recs) < head["seq"] or len(recs) > head["seq"] + 1 or \
            (len(recs) == head["seq"] and prev != head["hash"]):
        raise LedgerError("the record chain does not match its head: records were removed or replaced")
    return recs


def _empty() -> bool:
    return not any(os.path.lexists(f) for f in (paths.key_file(), paths.ledger_file(), paths.head_file()))


def read() -> list:
    """All verified records, oldest first. [] when nothing was ever recorded. LedgerError when the chain is broken or
    the state folder can't be trusted."""
    try:
        if not paths.exists() or _empty():
            return []
    except paths.StateError as e:
        raise LedgerError(str(e)) from None
    return _verify(_key(create=False))


def append(kind: str, **body) -> dict:
    """Sign and append one record; returns it. The whole chain is verified first, under a file lock."""
    assert kind in KINDS
    try:
        lock_fd = os.open(paths.state_dir() / "ledger.lock", os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    except (paths.StateError, OSError) as e:
        raise LedgerError(f"the state folder can't be used ({e})") from None
    with os.fdopen(lock_fd, "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        fresh = _empty()
        key = _key(create=True)
        recs = [] if fresh else _verify(key)
        last = (paths.read_private(paths.ledger_file(), MAX_LEDGER) or b"").rstrip(b"\n").split(b"\n")[-1]
        prev = hashlib.sha256(last).hexdigest() if recs else "0" * 64
        rec = {"seq": len(recs) + 1, "prev": prev, "kind": kind, "t": NOW(), **body}
        rec["mac"] = _mac(key, rec)
        line = json.dumps(rec, sort_keys=True, separators=(",", ":")).encode()
        head = {"seq": rec["seq"], "hash": hashlib.sha256(line).hexdigest()}
        head["mac"] = _mac(key, {"seq": head["seq"], "hash": head["hash"]})
        try:
            paths.write_private(paths.ledger_file(), line + b"\n", append=True)
            tmp = paths.head_file().with_suffix(".tmp")
            paths.write_private(tmp, json.dumps(head).encode())
            os.replace(tmp, paths.head_file())
        except paths.StateError as e:
            raise LedgerError(str(e)) from None
        return rec
