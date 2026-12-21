"""The start gate: a start needs three things in the signed records.

  1. a file that passed the scan                    printgate record FILE   -> a `slice` record
  2. a ready line for that exact file               printgate ready FILE    -> a `preflight` record with a short code
  3. a message the owner typed that contains
     that line's code                               hooks/capture.py        -> a `said` record naming the line

  printgate start FILE --answers PF-N   checks all three again and sends one start.

A yes names one ready line (by its code) and one file hash, lasts five minutes, and is spent by the first start that
names it. A message without the code starts nothing, however much it sounds like a yes. A file has one open ready
line at a time: a new one replaces the old.

The answer proves the owner typed the code. It does not prove they saw the ready line or understood what it starts.

What this does not do: it does not stop a process running as the same user, including an agent with a shell, from
forging these records or running the capture hook itself. It is a seatbelt and an audit trail, not a sandbox."""
from __future__ import annotations

import fcntl
import hashlib
import os
import re
import secrets
from pathlib import Path

from . import ledger, limits, paths, scan, sim

READY_TTL_S = 600                # a ready line can be answered and used for 10 minutes
YES_TTL_S = 300                  # a recorded yes can be used for 5 minutes
SKEW_S = 2                       # a record may be this far ahead of the clock; further ahead reads as expired
CONSONANTS = "BCDFGHJKMNPQRTVWXZ"                # no vowels and no Y: a code cannot spell a word
DIGITS = "2346789"
COOLDOWN_S = 20                  # between two ready lines for one file, so codes cannot be ground out
EXIT = {"ok": 0, "refused": 2, "printer": 3}
_YES_WORDS = {"yes", "yep", "yeah", "ok", "okay", "go", "ahead", "print", "start", "it", "please", "do", "thanks",
              "code", "confirm", "confirmed"}
_NO = re.compile(r"\b(?:no|not|don'?t|wait|stop|cancel|hold|later|nope)\b")


class Refused(Exception):
    """A refusal: a short code and one plain sentence."""

    def __init__(self, why: str, msg: str, exit_kind: str = "refused"):
        super().__init__(msg)
        self.why, self.exit_kind = why, exit_kind


def new_code() -> str:
    """A code such as K4-7T: consonant, digit, dash, digit, consonant. It holds two digits and a dash, so it is no
    word and does not turn up in an ordinary sentence."""
    c, d = secrets.choice, DIGITS
    return f"{c(CONSONANTS)}{c(d)}-{c(d)}{c(CONSONANTS)}"


def verdict(text, code: str) -> str:
    """What the owner's message says about the ready line with this code: 'yes', 'no' or 'other'.
    yes   the code is in the message as a word of its own, and every other word is a plain yes-word ("yes K4-7T")
    no    the code is there with a word like wait, stop or don't
    other anything without the code: a bare "yes", "ok thanks" or "go" answers no ready line"""
    t = " ".join(str(text or "").lower().split())
    if len(t) > 80 or not t.isascii():
        return "other"
    words = re.findall(r"[a-z0-9'-]+", t)                # the code, dash included, is one token
    if code.lower() not in words:
        return "other"
    if _NO.search(t):
        return "no"
    return "yes" if all(w in _YES_WORDS for w in words if w != code.lower()) else "other"


def _file(path) -> tuple:
    p = Path(path)
    if not p.is_file():
        raise Refused("file", f"no file at {p}")
    if not p.name.lower().endswith(".gcode.3mf"):
        raise Refused("file", f"{p.name} is not a sliced .gcode.3mf")
    if p.stat().st_size > scan.package.MAX_FILE:
        raise Refused("file", f"{p.name} is too large")
    data = p.read_bytes()
    return p, data, hashlib.sha256(data).hexdigest()


def _records() -> list:
    try:
        return ledger.read()
    except ledger.LedgerError as e:
        raise Refused("records", f"the signed records can't be trusted: {e}") from None


def _append(kind: str, **body) -> dict:
    try:
        return ledger.append(kind, **body)
    except ledger.LedgerError as e:
        raise Refused("records", f"the signed records can't be trusted: {e}") from None


def _limits() -> dict:
    try:
        return limits.load()
    except limits.ConfigError as e:
        raise Refused("config", str(e)) from None


def _checked(data: bytes, lim: dict) -> dict:
    res = scan.check(data, lim)
    if not res["ok"]:
        raise Refused("limits", "; ".join(res["problems"][:3]))
    return res


def _recorded(recs: list, sha: str, lim: dict) -> None:
    fp = limits.fingerprint(lim)
    if not any(r["kind"] == "slice" and r.get("sha256") == sha and r.get("limits") == fp for r in recs):
        raise Refused("no-record", "this file has no slice record under the current limits (it was never recorded, "
                                   "or it changed, or the limits did): check and record it first")


def _printer_ready(job_material: str) -> None:
    st = sim.status()
    if st["state"] != "idle":
        raise Refused("printer-" + st["state"], f"the printer is {st['state']}"
                      + (f" ({st['job']})" if st.get("job") else ""), "printer")
    if str(st["material"]).upper() != job_material:
        raise Refused("material", f"the printer holds {st['material']}, the job wants {job_material}", "printer")


def _fresh(rec: dict, now: float, ttl: float) -> bool:
    t = rec.get("t")
    return isinstance(t, (int, float)) and not isinstance(t, bool) and -SKEW_S <= now - t <= ttl


def _used(recs: list) -> tuple:
    starts = [r for r in recs if r["kind"] == "start"]
    return {r.get("preflight") for r in starts}, {r.get("yes") for r in starts}


def record(path) -> dict:
    p, data, sha = _file(path)
    lim = _limits()
    res = _checked(data, lim)
    _records()                                           # a broken chain is refused before anything is added
    return _append("slice", sha256=sha, name=p.name, limits=limits.fingerprint(lim), facts=res["facts"])


def ready(path) -> dict:
    p, data, sha = _file(path)
    lim = _limits()
    res = _checked(data, lim)
    recs = _records()
    _recorded(recs, sha, lim)
    _printer_ready(res["material"])
    earlier = [r for r in recs if r["kind"] == "preflight" and r["sha256"] == sha]
    if earlier and -SKEW_S <= ledger.NOW() - earlier[-1]["t"] < COOLDOWN_S:
        raise Refused("cooldown", f"a ready line for this file was made less than {COOLDOWN_S} seconds ago: use that "
                                  "one, or wait")
    live = {r["code"] for r in recs if r["kind"] == "preflight"}
    code = new_code()
    while code in live:
        code = new_code()
    rec = _append("preflight", sha256=sha, name=p.name, code=code, facts=res["facts"])
    rec["id"] = f"PF-{rec['seq']}"
    return rec


def ready_text(rec: dict) -> str:
    f = rec["facts"]
    return (f"Ready to print {rec['name']} (nozzle up to {f['nozzle_max']:g} C, bed up to {f['bed_max']:g} C, highest "
            f"move {f['z_max']:g} mm). Is the bed clear? To start it, reply: yes {rec['code']}\n"
            f"[printgate] ready={rec['id']} sha={rec['sha256'][:12]}")


def said(text) -> list:
    """Called by the UserPromptSubmit hook with what the owner typed. For each ready line still waiting whose code is
    in the message, one signed record: which line, which file hash, yes or no. A message with no waiting line's code
    writes nothing and none of its words are kept."""
    recs = ledger.read()
    now = ledger.NOW()
    spent, _ = _used(recs)
    newest = {r["sha256"]: r["seq"] for r in recs if r["kind"] == "preflight"}      # one open line per file
    out = []
    for pf in recs:
        if pf["kind"] != "preflight" or pf["seq"] in spent or not _fresh(pf, now, READY_TTL_S) or \
                newest[pf["sha256"]] != pf["seq"]:
            continue
        v = verdict(text, pf["code"])
        if v != "other":
            out.append(ledger.append("said", verdict=v, preflight=pf["seq"], sha256=pf["sha256"]))
    return out


def start(path, answers: str) -> dict:
    """Start the print whose ready line `answers` names, if the owner's yes to that line is in the records."""
    p, data, sha = _file(path)
    lim = _limits()
    m = re.fullmatch(r"PF-(\d{1,9})", str(answers or ""))
    if not m:
        raise Refused("no-ready-line", "start needs --answers PF-N: the id on the ready line the owner answered")
    try:
        lock_fd = os.open(paths.lock_file(), os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    except (paths.StateError, OSError):
        raise Refused("records", "the state folder can't be used") from None
    with os.fdopen(lock_fd, "w") as lock:                # one start at a time; released when the file closes
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Refused("start-running", "another start is running") from None
        recs = _records()
        now = ledger.NOW()
        used_lines, used_yeses = _used(recs)
        pf = next((r for r in recs if r["kind"] == "preflight" and r["seq"] == int(m.group(1))), None)
        if pf is None:
            raise Refused("no-ready-line", f"there is no ready line {answers}")
        if pf["sha256"] != sha:
            raise Refused("file-changed", "the file is not the one that ready line was for: run ready again and ask "
                                          "again")
        newest = [r for r in recs if r["kind"] == "preflight" and r["sha256"] == sha][-1]
        if newest["seq"] != pf["seq"]:
            raise Refused("line-replaced", f"a newer ready line replaced {answers} (PF-{newest['seq']}): the answer "
                                           "must carry that one's code")
        if pf["seq"] in used_lines:
            raise Refused("used", f"the ready line {answers} was already used by a start: a new print needs a new "
                                  "ready line and a new answer")
        if not _fresh(pf, now, READY_TTL_S):
            raise Refused("expired", "the ready line is older than 10 minutes: run ready again and ask again")
        answers_ = [r for r in recs if r["kind"] == "said" and r.get("preflight") == pf["seq"]]
        if not answers_:
            raise Refused("no-yes", f"the owner has not answered that ready line: no message of theirs with its code "
                                    f"({pf['code']}) is on record. Post the line and wait")
        last = answers_[-1]
        if last["verdict"] != "yes" or last.get("sha256") != sha:
            raise Refused("no-yes", "the owner's last message with that line's code was not a yes")
        if last["seq"] in used_yeses:
            raise Refused("used", "that yes was already used by a start")
        if not _fresh(last, now, YES_TTL_S):
            raise Refused("expired", "the owner's yes is older than 5 minutes: run ready again and ask again")
        res = _checked(data, lim)                        # the scan again, on the bytes about to be uploaded
        _recorded(recs, sha, lim)
        _printer_ready(res["material"])
        # Spent before anything is sent: a start that fails half way still uses up the line and the yes.
        st = _append("start", preflight=pf["seq"], yes=last["seq"], sha256=sha, name=p.name)
        up = sim.upload(p.name, data)
        if not up.get("ok") or up.get("sha256") != sha:
            _append("result", start=st["seq"], status="upload-failed")
            raise Refused("upload", "the printer did not take the file as sent; nothing was started", "printer")
        if sim.status()["state"] != "idle":              # read again right before the one start
            _append("result", start=st["seq"], status="busy-before-start")
            raise Refused("printer-printing", "the printer became busy after the upload; nothing was started",
                          "printer")
        out = sim.start(p.name)                          # exactly one call; never repeated
        _append("result", start=st["seq"], status="started" if out.get("ok") else "refused")
        if not out.get("ok"):
            raise Refused("start-refused", f"the printer refused the start ({out.get('why')}); it is not sent again",
                          "printer")
        return {"name": p.name, "preflight": answers, "yes": last["seq"], "start": st["seq"]}
