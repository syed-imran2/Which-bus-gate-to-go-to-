"""Short terminal demo: Will Mira catch her bus?
Usage: python demo.py [SMALL_FOLDER] [LARGE_FOLDER] [--details]
Works on any data folder with the same schema (Mira Sen / Robin Kaur are used if present,
otherwise riders are chosen from the data). Nothing is sent anywhere: all local simulation.
--details adds the full list of records considered (and why each was used or rejected)."""
import copy, sys, time
from collections import defaultdict
from pathlib import Path
from live import Engine
from solve import ts, fmt, DAY

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
DETAILS = "--details" in sys.argv
SMALL = Path(ARGS[0]) if ARGS else Path("data/1000/shuttle")
LARGE = Path(ARGS[1]) if len(ARGS) > 1 else Path("data/10000/shuttle")
MIRA = "mira.sen@tamarind.example"
ROBIN = "robin.kaur.f8a80e2@tamarind.example"


# ---------- helpers ----------
def scene(n, title):
    print("\n" + "-" * 74 + "\nSCENE %d - %s\n" % (n, title) + "-" * 74)


def hhmm(q):
    return fmt(ts(q["at"]))[11:16]


def by_login(eng):
    g = defaultdict(list)
    for q in eng.questions.values():
        g[q["login"].strip().lower()].append(q)
    for v in g.values():
        v.sort(key=lambda q: ts(q["at"]))
    return g


def trip_rows(eng, trip):
    return [r for (t, _), r in eng.rows.items() if t == "dispatch" and r["trip"] == trip]


def gate_of(eng, row_id):
    r = eng.rows.get(("dispatch", row_id)) if row_id else None
    return r["gate"] if r else None


def says(a):
    """What Chief tells the rider, in plain words."""
    if not a["identity"]:
        return "Cannot tell who is asking - no answer"
    if not a["passage"]:
        return "No valid pass - no answer"
    if not a["passage"]["trip"]:
        return "Pass was cancelled - no bus"
    d = a["decision"]
    if d["gate"] is None:
        return "We're still checking your gate. Ask the transport desk."
    dep = eng_dep(a)
    return "Go to Gate %s. Bus leaves at %s." % (d["gate"], dep)


_E = {}


def eng_dep(a):
    r = _E["eng"].rows.get(("dispatch", a["decision"]["sheet"]))
    return r["departure"] if r else "the scheduled time"


def why_rejected(eng, q, a):
    """One real record that was NOT used for this question, with the reason in plain words."""
    org, at = q["org"], ts(q["at"])
    trip = a["passage"]["trip"]
    used = {a["decision"]["sheet"], a["decision"]["marshal"]}
    best = None
    for r in trip_rows(eng, trip):
        if r["id"] in used:
            continue
        if r["org"] == org and r["day"] == DAY and ts(r["at"]) <= at and r["access_ends"] is not None \
                and not at < ts(r["access_ends"]):
            return r, "its access window closed at %s (an end time is exclusive)" % fmt(ts(r["access_ends"]))[11:16]
        if best is None and r["org"] == org and r["day"] == DAY and ts(r["at"]) > at:
            best = (r, "it was only posted at %s, after this question" % fmt(ts(r["at"]))[11:16])
    return best if best else (None, None)


def judge(row, at, org, selected):
    if row["org"] != org: return "rejected: another organisation"
    if row["day"] != DAY: return "rejected: wrong day"
    if ts(row["at"]) > at: return "rejected: posted later (%s)" % fmt(ts(row["at"]))[11:16]
    if row["access_ends"] is not None and not at < ts(row["access_ends"]):
        return "rejected: access ended %s" % fmt(ts(row["access_ends"]))[11:16]
    need = "approved" if row["kind"] == "sheet" else "confirmed"
    if row["status"] != need: return "rejected: status '%s'" % row["status"]
    return "USED" if row["id"] in selected else "rejected: a higher revision exists"


def details(eng, q, a):
    if not (DETAILS and a["passage"] and a["passage"]["trip"]):
        return
    sel = {a["decision"]["sheet"], a["decision"]["marshal"]} - {None}
    for r in sorted(trip_rows(eng, a["passage"]["trip"]), key=lambda r: (r["kind"], -r["revision"])):
        print("      %-7s rev%-2d gate %-2s %s  %s" % (r["kind"], r["revision"], r["gate"], r["id"],
                                                       judge(r, ts(q["at"]), q["org"], sel)))


def pick_story(eng, groups):
    if MIRA in groups and len(groups[MIRA]) > 1:
        return MIRA
    best, score = None, 0
    for login, qs in groups.items():
        if len(qs) < 2:
            continue
        g = [(eng.answer(q["id"])["decision"] or {}).get("gate", "-") for q in qs]
        s = sum(1 for x, y in zip(g, g[1:]) if x != y)
        if s > score:
            best, score = login, s
    return best


def same_minute_pair(eng, groups, story):
    """Two riders asking at the same minute, on different buses with different gates."""
    def pick(login, at):
        for q in groups.get(login, ()):
            if q["at"] == at:
                return q
    if story and ROBIN in groups:
        for q in groups[story]:
            q2 = pick(ROBIN, q["at"])
            a1, a2 = eng.answer(q["id"]), (eng.answer(q2["id"]) if q2 else None)
            if a2 and a1["decision"] and a2["decision"] and a1["decision"]["route"] != a2["decision"]["route"]:
                return q, q2
    seen = defaultdict(list)
    for q in eng.questions.values():
        a = eng.answer(q["id"])
        if a["decision"] and a["decision"]["gate"] is not None:
            seen[q["at"]].append((q, a))
    for at in sorted(seen, reverse=True):
        lst = seen[at]
        for i in range(len(lst)):
            for j in range(i + 1, len(lst)):
                d1, d2 = lst[i][1]["decision"], lst[j][1]["decision"]
                if d1["route"] != d2["route"] and d1["gate"] != d2["gate"]:
                    return lst[i][0], lst[j][0]
    return None, None


# ---------- the story ----------
def main():
    t0 = time.perf_counter()
    e = Engine(); e.load(SMALL); _E["eng"] = e
    load_s = time.perf_counter() - t0
    groups = by_login(e)
    story = pick_story(e, groups)

    print("WILL MIRA CATCH HER BUS?  (local simulation - nothing is sent to anyone)")
    print("Chief answers each rider from records visible at the minute they ask.")
    print("Rule: give a gate ONLY if the approved schedule SHEET and the confirmed MARSHAL")
    print("(staff at the gate) record show the same gate. Otherwise: ask the transport desk.")

    # ---- Scene 1
    scene(1, "One rider, one morning (small company)")
    if not story:
        print("No rider in this data asks more than once, so there is no timeline to show.")
    else:
        qs = groups[story]
        print("Rider: %s\n" % story)
        print("  time   route  sheet says   marshal says   Chief tells the rider")
        shown = {}
        for q in qs:
            a = e.answer(q["id"])
            d = a["decision"]
            if d:
                sg, mg = gate_of(e, d["sheet"]), gate_of(e, d["marshal"])
                print("  %s  %-5s  %-11s  %-13s  %s" % (hhmm(q), d["route"] or "-",
                      ("Gate %s" % sg) if sg is not None else "none valid",
                      ("Gate %s" % mg) if mg is not None else "none valid", says(a)))
            else:
                print("  %s  %-5s  %-11s  %-13s  %s" % (hhmm(q), "-", "-", "-", says(a)))
            shown[q["id"]] = a
            details(e, q, a)
        # explain the first time the answer flips to "ask the desk" and back
        flip = None
        for i in range(1, len(qs)):
            a0, a1 = shown[qs[i - 1]["id"]], shown[qs[i]["id"]]
            d0, d1 = a0["decision"], a1["decision"]
            if d0 and d1 and d1["gate"] is None and d0["gate"] is not None:
                flip = i; break
        if flip is not None:
            qa, qb = qs[flip], next((q for q in qs[flip + 1:] if (shown[q["id"]]["decision"] or {}).get("gate") is not None), None)
            print("\nWhat happened at %s: the schedule sheet changed, but no matching gate confirmation" % hhmm(qa))
            print("was valid yet, so Chief says 'ask the desk' instead of guessing.")
            if qb:
                print("At %s the confirmation arrived and agrees with the sheet -> Gate %s." % (hhmm(qb), shown[qb["id"]]["decision"]["gate"]))
            rec, reason = why_rejected(e, qa, shown[qa["id"]])
            if rec:
                print("\nOne record Chief did NOT use at %s: %s %s (Gate %s)." % (hhmm(qa), rec["kind"], rec["id"], rec["gate"]))
                print("Why: %s." % reason)
            print("Another tempting mistake: an old email that still says the old gate. It may have been")
            print("right when it was sent, but an email can never authorise a move.")
        else:
            print("\n(This rider's answer never flips to 'ask the desk' in this data.)")

    # ---- Scene 2
    scene(2, "Same minute, two riders, two different buses (large company)")
    L = Engine(); L.load(LARGE); lg = by_login(L)
    ls = story if story in lg else pick_story(L, lg)
    q1, q2 = same_minute_pair(L, lg, ls)
    if not q1:
        print("No pair of riders with different confirmed buses found in this data.")
    else:
        _E["eng"] = L
        for q in (q1, q2):
            a = L.answer(q["id"]); d = a["decision"]
            print("  %s at %s  bus %-5s -> %s" % (q["login"], hhmm(q), d["route"], says(a)))
            print("      proof: sheet %s + marshal %s agree on Gate %s" % (d["sheet"], d["marshal"], d["gate"]))
            details(L, q, a)
        print("\nEach rider is answered from their OWN bus's records. Someone shouting 'the bus has moved'")
        print("does not move both riders: only the rider whose bus really changed is told to walk.")
        _E["eng"] = e

    # ---- Scene 3
    scene(3, "Asking Chief to forget something")
    gone = None
    for login, qs in groups.items():
        ns = [bool(e.answer(q["id"])["note"]) if e.answer(q["id"])["identity"] else None for q in qs]
        for i in range(len(qs) - 1):
            if ns[i] and ns[i + 1] is False:
                gone = (login, qs[i], qs[i + 1]); break
        if gone:
            break
    if gone:
        login, qa, qb = gone
        n = e.answer(qa["id"])["note"]
        print("  %s at %s: personal note shown -> \"%s\"" % (login, hhmm(qa), n["text"]))
        print("  %s at %s: note forgotten    -> %s" % (login, hhmm(qb), "(nothing - the text is not in the answer)"))
        print("The forget time is checked again on every request, so a cached answer can never bring it back.")
    else:
        print("No rider in this data has a note that disappears between two questions.")

    # ---- Scene 4
    scene(4, "Live changes: one bus changes, the other rider is untouched (small company)")
    e.run_all()
    a_q = next((q for q in reversed(groups[story] if story else []) if (e.answer(q["id"])["decision"] or {}).get("gate") is not None), None)
    if a_q is None:
        a_q = next((q for q in e.questions.values() if (e.answer(q["id"])["decision"] or {}).get("gate") is not None), None)
    b_q = None
    if a_q:
        ta = e.answer(a_q["id"])["passage"]["trip"]
        b_q = next((q for q in e.questions.values()
                    if q["at"] == a_q["at"] and (e.answer(q["id"])["decision"] or {}).get("gate") is not None
                    and e.answer(q["id"])["passage"]["trip"] != ta), None)
    if not a_q or not b_q:
        print("Not enough riders on different buses to show this.")
    else:
        da, db = e.answer(a_q["id"])["decision"], e.answer(b_q["id"])["decision"]
        print("  Rider A %s (bus %s): Gate %s" % (a_q["login"], da["route"], da["gate"]))
        print("  Rider B %s (bus %s): Gate %s" % (b_q["login"], db["route"], db["gate"]))
        row = copy.deepcopy(e.rows[("dispatch", da["marshal"])])
        st, inv = e.apply("dispatch", copy.deepcopy(row))
        print("\n  1) The same record arrives twice: %s. Answers recomputed: %d." % (st, inv))
        new = copy.deepcopy(row)
        new.update(id="demo-new-marshal", gate=row["gate"] + 1, access_ends=None)
        new["revision"] = max(r["revision"] for r in trip_rows(e, row["trip"])) + 1
        t1 = time.perf_counter()
        st, inv = e.apply("dispatch", new)
        aa, bb = e.answer(a_q["id"]), e.answer(b_q["id"])
        ms = (time.perf_counter() - t1) * 1000
        print("  2) Gate staff for bus %s now confirm a different gate: %s." % (da["route"], st))
        print("     Rider A: Gate %s -> %s" % (da["gate"], says(aa)))
        print("     Rider B: Gate %s -> %s   (unchanged, never recomputed)" % (db["gate"], "Gate %s" % bb["decision"]["gate"]))
        print("     Only %d of %d cached answers were recomputed (those that read this bus); took %.2f ms." % (inv, len(e.questions), ms))

    # ---- Scene 5
    scene(5, "Speed and next step")
    t1 = time.perf_counter(); big = Engine(); big.load(LARGE); big.run_all(); big_s = time.perf_counter() - t1
    print("  Small company: %d questions, loaded in %.2f s." % (len(e.questions), load_s))
    print("  Large company: all %d questions loaded and answered in %.2f s." % (len(big.questions), big_s))
    print("  Naive full-scan baseline for comparison: 8.2 s (small) and 854 s (large) - see SUBMISSION.md.")
    print("  Check any answer file with: python check.py shuttle 1000 pilot.jsonl")
    print("\nNext step: send each proposed message through WorkElate (simulated here), route 'ask the desk'")
    print("riders to the transport desk automatically, and re-run whenever the dispatch feed posts a record.")
    if not DETAILS:
        print("(Run with --details to see every record considered and why it was used or rejected.)")


if __name__ == "__main__":
    main()
