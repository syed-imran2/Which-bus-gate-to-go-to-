"""Live-change tests: duplicate handling + incremental cache == full rebuild.
Usage: python test_live.py DATA_FOLDER [--events N] [--seed S]"""
import argparse, copy, random, time
from pathlib import Path
from live import Engine


def fresh(eng):
    """Rebuild an engine from scratch from the current rows (ground truth)."""
    f = Engine()
    for (t, _), r in eng.rows.items():
        f._store(t, r)
    f.questions = eng.questions
    return f


def mutate(rng, eng):
    """Pick a random existing row and change something that can matter."""
    t = rng.choice(["dispatch", "dispatch", "notes", "aliases", "staff", "mail"])
    keys = [k for k in eng.rows if k[0] == t]
    r = copy.deepcopy(eng.rows[rng.choice(keys)])
    if t == "dispatch":
        c = rng.choice(["gate", "status", "access_ends", "revision", "new"])
        if c == "gate": r["gate"] = rng.choice([1, 4, 7, 9])
        elif c == "status": r["status"] = rng.choice(["approved", "confirmed", "draft", "pending"])
        elif c == "access_ends": r["access_ends"] = "2026-12-14T08:55+05:30"
        elif c == "revision": r["revision"] += rng.randint(1, 5)
        else:
            r["id"] = "new%06d" % rng.randint(0, 10**6); r["revision"] += 10; r["at"] = "2026-12-14T08:50+05:30"
    elif t == "notes":
        if rng.random() < .5: r["forgot"] = "2026-12-14T08:50+05:30"
        else: r["id"] = "new%06d" % rng.randint(0, 10**6); r["start"] = "2026-12-14T08:49+05:30"
    elif t == "aliases":
        c = rng.choice(["end", "move", "new"])
        if c == "end": r["end"] = "2026-12-14T08:50+05:30"
        elif c == "move":
            r["staff"] = rng.choice([k[1] for k in eng.staff if k[0] == r["org"]])
        else:
            r["id"] = "new%06d" % rng.randint(0, 10**6)
            r["staff"] = rng.choice([k[1] for k in eng.staff if k[0] == r["org"]])
    elif t == "staff":
        r["active"] = not r["active"]
    else:
        if rng.random() < .5: r["sent"] = "2026-12-14T08:51+05:30"
        else:
            r["to"] = rng.choice([k[1] for k in eng.alias_by_email if k[0] == r["org"]])
    return t, r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("--events", type=int, default=300)
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    rng = random.Random(a.seed)

    e = Engine(); e.load(a.folder)
    t0 = time.perf_counter(); e.run_all(); full = time.perf_counter() - t0
    n = len(e.questions)
    print(f"questions {n} | cold full run {full:.3f}s")

    # 1. duplicate replay
    t, r = next((k[0], v) for k, v in e.rows.items() if k[0] == "dispatch")
    status, inv = e.apply("dispatch", copy.deepcopy(r))
    assert (status, inv) == ("duplicate", 0), (status, inv)
    print("duplicate replay -> ignored, 0 answers invalidated: OK")

    # 2. random updates, incremental vs rebuild
    bad = 0; inval = []; lat = []
    for i in range(1, a.events + 1):
        t, r = mutate(rng, e)
        t0 = time.perf_counter()
        status, inv = e.apply(t, r)
        e.run_all()                       # re-answers only invalidated ones
        lat.append(time.perf_counter() - t0); inval.append(inv)
        if i % 25 == 0:
            ref = fresh(e).run_all()
            if ref != [e.answer(q) for q in e.questions]:
                bad += 1; print("MISMATCH at event", i)
    lat.sort()
    print(f"{a.events} random events | mismatches vs full rebuild: {bad}")
    print(f"answers invalidated per event: mean {sum(inval)/len(inval):.1f}, max {max(inval)} of {n}")
    print(f"update+re-answer latency: median {lat[len(lat)//2]*1000:.2f} ms, p95 {lat[int(len(lat)*.95)-1]*1000:.2f} ms "
          f"(cold full run {full*1000:.0f} ms)")
    raise SystemExit(1 if bad else 0)


if __name__ == "__main__":
    main()
