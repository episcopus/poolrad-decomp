#!/usr/bin/env python3
"""c_golden.py: play every session on the C translation and compare it with the original (SPEC 8.5, Phase 7).

  .venv/bin/python tools/c/c_golden.py [--session NAME ...] [--export] [--keep-going] [--data DIR]
  make c-golden [SESSION=name]

For each `tests/sessions/NAME.keys` this exports the oracle's run of the original (build/c/replay/NAME.rpl;
`tools/c/export_replay.py`, about a minute for a long session; kept until the script or the golden changes), then
runs `build/cmake/poolrad_replay` on it: every read of the outside world must be the one the original made, the
screen must equal the original's at every checkpoint, and the files written and the number of Random calls must
match. Exit status 1 when any session differs.

The translation is of src/ with the fixes of the original (fixes/series), so a fix that corrects what the player sees
changes a recorded screen: fixes/expected.toml lists those checkpoints, passed to the replay as `--expect` (the screen
must differ there, the rest of the state must not). A fix that changes the game itself is a `[[state]]` entry there,
passed as `--differ-from` (with `--differ-screens` and `--differ-file`): from that checkpoint on the state may differ, the
reads and the Random calls may not.

--data names the game's files (default poolrad/): the recordings were made with the pinned inputs only, so a saved game
left in poolrad/SAVE by a later run (`make inputs` reports it) shows in the load menu and fails every session that loads one.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tools/c"))

REPLAY = ROOT / "build/cmake/poolrad_replay"
OUT = ROOT / "build/c/replay"
SESSIONS = ROOT / "tests/sessions"
EXPECTED = ROOT / "fixes/expected.toml"


def expected() -> dict[str, list[str]]:
    """session name -> the replay's arguments for the differences fixes in fixes/series make on purpose
    (fixes/expected.toml): `--expect LABEL` per [[screen]] entry, `--differ-from LABEL` and the rest per [[state]] entry."""
    import tomllib
    sys.path.insert(0, str(ROOT / "fixes"))
    import apply as fixes
    active = {f.name for f in fixes.series()}
    table = tomllib.loads(EXPECTED.read_text())
    out: dict[str, list[str]] = {}
    for e in table.get("screen", []):
        if e["fix"] in active:
            out.setdefault(e["session"], []).extend(["--expect", e["checkpoint"]])
    for e in table.get("state", []):
        if e["fix"] not in active:
            continue
        args = out.setdefault(e["session"], [])
        if "--differ-from" in args:
            raise SystemExit("fixes/expected.toml: two [[state]] entries for %s; give it one, from the earlier checkpoint"
                             % e["session"])
        args += ["--differ-from", e["from"]] + (["--differ-screens"] if e.get("screen") else [])
        for f in e.get("files", []):
            args += ["--differ-file", f]
    return out


def stale(rpl: Path, name: str) -> bool:
    if not rpl.exists():
        return True
    newest = max((SESSIONS / (name + ".keys")).stat().st_mtime,
                 (ROOT / "poolrad/start-unpack.exe").stat().st_mtime,
                 (ROOT / "tools/c/export_replay.py").stat().st_mtime)
    return rpl.stat().st_mtime < newest


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--session", action="append")
    ap.add_argument("--export", action="store_true", help="export again even if the replay file is current")
    ap.add_argument("--keep-going", action="store_true")
    ap.add_argument("--data", type=Path, default=ROOT / "poolrad", help="the game's files (default poolrad/)")
    a = ap.parse_args(argv)
    if not REPLAY.exists():
        print("build the replay tool first: make c-build", file=sys.stderr)
        return 2
    names = a.session or sorted(p.stem for p in SESSIONS.glob("*.keys"))
    expect = expected()
    unknown = sorted(set(expect) - {p.stem for p in SESSIONS.glob("*.keys")})
    if unknown:
        print("fixes/expected.toml names sessions that do not exist: %s" % ", ".join(unknown), file=sys.stderr)
        return 2
    rc = 0
    for n in names:
        rpl = OUT / (n + ".rpl")
        if a.export or stale(rpl, n):
            import export_replay
            t = time.time()
            if export_replay.export(n, rpl, check_golden=(SESSIONS / "golden" / n).exists()) != 0:
                rc = 1
                if not a.keep_going:
                    return rc
                continue
            print("[%s] exported in %.0fs" % (n, time.time() - t))
        t = time.time()
        cmd = [str(REPLAY), "--data", str(a.data), "--save", str(ROOT / "build/c/save")] + expect.get(n, [])
        p = subprocess.run(cmd + [str(rpl)], capture_output=True, text=True)
        lines = [l for l in p.stdout.splitlines() if l.strip()]
        extra = sum(1 for x in ("--expect", "--differ-from") if x in expect.get(n, []))
        print("\n".join(lines[-(3 + extra):]) + "  (%.1fs)" % (time.time() - t))
        if p.returncode != 0:
            rc = 1
            if not a.keep_going:
                break
    return rc


if __name__ == "__main__":
    sys.exit(main())
