"""printgate: check a sliced file, record it, and start it on the owner's yes. Simulated printer only.

  printgate check FILE [--json]   the limit scan (reads only; anyone may run it)
  printgate limits                the limits in force and where each one comes from
  printgate record FILE           scan, then add the file to the signed records
  printgate ready FILE            scan, record and printer checks; prints the ready line the owner answers
  printgate start FILE --answers PF-N    start it, if the owner's yes to that ready line is on record
  printgate status                the simulated printer's state
  printgate sim KEY=VALUE ...     change the simulated printer (state=idle|printing|offline, material=NAME)
  printgate doctor                Python version, state folder, record chain

Exit codes: 0 ok, 2 refused, 3 the printer said no."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import gate, ledger, limits, paths, scan, sim


def _refused(e: gate.Refused) -> int:
    print(f"Refused: {e}")
    print(f"[printgate] refused={e.why}")
    return gate.EXIT[e.exit_kind]


def cmd_check(a) -> int:
    p = Path(a.file)
    if not p.is_file() or p.stat().st_size > scan.package.MAX_FILE:
        print(f"Refused: no readable file at {p}")
        return 2
    res = scan.check(p.read_bytes(), limits.load())
    if a.json:
        print(json.dumps(res, indent=1))
    elif res["ok"]:
        f = res["facts"]
        print(f"PASS  {p.name}")
        print(f"  nozzle up to {f['nozzle_max']:g} C, bed up to {f['bed_max']:g} C, flow up to {f['flow_max']:g} mm3/s")
        print(f"  feed up to {f['feed_max']:g} mm/min, highest move {f['z_max']:g} mm, {f['moves']} moves")
    else:
        print(f"REFUSED  {p.name}: {len(res['problems'])} problem(s)")
        for x in res["problems"][:a.max]:
            print(f"  - {x}")
    return 0 if res["ok"] else 2


def cmd_limits(a) -> int:
    lim = limits.load()
    print("Limits in force (maker = published by the printer's maker; example = a placeholder, set your own):")
    for k, (default, source, meaning) in limits.DEFAULTS.items():
        v = lim[k]
        shown = ", ".join(v) if isinstance(v, list) else f"{v:g}"
        mark = source if v == default else "yours"
        print(f"  {k:<16} {shown:<8} {mark:<8} {meaning}")
    return 0


def cmd_record(a) -> int:
    rec = gate.record(a.file)
    print(f"Recorded {rec['name']}: sha256 {rec['sha256'][:12]}, record {rec['seq']}")
    return 0


def cmd_ready(a) -> int:
    print(gate.ready_text(gate.ready(a.file)))
    return 0


def cmd_start(a) -> int:
    res = gate.start(a.file, a.answers)
    print(f"Started {res['name']}.")
    print(f"[printgate] started={res['start']} ready={res['preflight']} yes={res['yes']}")
    return 0


def cmd_status(a) -> int:
    st = sim.status()
    print(f"Simulated printer: {st['state']}" + (f" ({st['job']})" if st["job"] else "")
          + f", holds {st['material']}, starts received: {st['starts']}")
    return 0


def cmd_sim(a) -> int:
    try:
        sim.set_state(**dict(kv.split("=", 1) for kv in a.set if "=" in kv))
    except ValueError as e:
        print(f"Refused: {e}")
        return 2
    return cmd_status(a)


def cmd_doctor(a) -> int:
    print(f"python   {sys.version.split()[0]} ({'ok' if sys.version_info >= (3, 9) else 'needs 3.9 or newer'})")
    print(f"state    {paths.where()} (set {paths.ENV} to move it)")
    print(f"config   printer.json {'found' if paths.config_file().exists() else 'not there: example limits'}")
    if not paths.exists():
        print("records  none yet (the state folder is made on the first record)")
        print("printer  simulated (this repo has no other)")
        return 0
    try:
        print(f"records  {len(ledger.read())} signed, chain verifies")
    except ledger.LedgerError as e:
        print(f"records  NOT TRUSTED: {e}")
        return 2
    print("printer  simulated (this repo has no other)")
    return 0


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="printgate", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("file")
    c.add_argument("--json", action="store_true")
    c.add_argument("--max", type=int, default=8)
    c.set_defaults(fn=cmd_check)
    sub.add_parser("limits").set_defaults(fn=cmd_limits)
    for name, fn in (("record", cmd_record), ("ready", cmd_ready)):
        c = sub.add_parser(name)
        c.add_argument("file")
        c.set_defaults(fn=fn)
    c = sub.add_parser("start")
    c.add_argument("file")
    c.add_argument("--answers", required=True)
    c.set_defaults(fn=cmd_start)
    sub.add_parser("status").set_defaults(fn=cmd_status)
    c = sub.add_parser("sim")
    c.add_argument("set", nargs="+", metavar="KEY=VALUE")
    c.set_defaults(fn=cmd_sim)
    sub.add_parser("doctor").set_defaults(fn=cmd_doctor)
    return ap


def main(argv=None) -> int:
    a = parser().parse_args(argv)
    try:
        return a.fn(a)
    except gate.Refused as e:
        return _refused(e)
    except (limits.ConfigError, paths.StateError) as e:
        print(f"Refused: {e}")
        return 2
    except SystemExit:
        raise
    except Exception as e:  # noqa: BLE001  (fail closed: after an unexpected error nothing more is sent)
        print(f"Refused: printgate stopped on an error it did not expect ({type(e).__name__}); nothing more was sent")
        return 2
