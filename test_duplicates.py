"""Duplicate-data test: repeating records in the input files must not change any answer.
Usage: python test_duplicates.py DATA_FOLDER [--fraction 0.2] [--seed 3]
Copies the folder, repeats a random share of the rows in every table (including questions),
then checks solve.py and live.py give exactly the same answers as on the original data."""
import argparse, json, random, shutil, tempfile
from pathlib import Path
import solve
from live import Engine

TABLES = ["staff", "aliases", "mail", "dispatch", "notes", "questions"]


def solve_all(folder):
    ix = solve.Index(folder)
    return [solve.answer(q, ix) for q in solve.read(folder, "questions")]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("--fraction", type=float, default=0.2)
    ap.add_argument("--seed", type=int, default=3)
    a = ap.parse_args()
    rng = random.Random(a.seed)
    tmp = Path(tempfile.mkdtemp()) / "dup"
    shutil.copytree(a.folder, tmp)
    added = 0
    for t in TABLES:
        p = tmp / (t + ".jsonl")
        rows = [l for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
        extra = [l for l in rows if rng.random() < a.fraction]
        rng.shuffle(extra)
        added += len(extra)
        p.write_text("\n".join(rows + extra) + "\n", encoding="utf-8")
    base, dup = solve_all(a.folder), solve_all(tmp)
    e = Engine(); e.load(tmp)
    live = e.run_all()
    ok1, ok2 = base == dup, base == live
    print("repeated %d rows across %d tables" % (added, len(TABLES)))
    print("solve.py  with duplicates == original: %s (%d answers)" % (ok1, len(base)))
    print("live.py   with duplicates == original: %s" % ok2)
    shutil.rmtree(tmp.parent, ignore_errors=True)
    raise SystemExit(0 if ok1 and ok2 else 1)


if __name__ == "__main__":
    main()
