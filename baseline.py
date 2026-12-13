"""Naive baseline: no indexes. Every question rescans every table. Same rules as solve.py.
Usage: python baseline.py DATA_FOLDER > out.jsonl"""
import json, sys
from pathlib import Path
from solve import ts, PASS_RE, DAY, read, best


def run(folder):
    staff = list(read(folder, "staff")); aliases = list(read(folder, "aliases"))
    mail = list(read(folder, "mail")); dispatch = list(read(folder, "dispatch"))
    notes = list(read(folder, "notes"))
    for q in read(folder, "questions"):
        org, at = q["org"], ts(q["at"])
        res = lambda email, when: [a for a in aliases if a["org"] == org
                                   and a["email"].strip().lower() == email.strip().lower()
                                   and ts(a["start"]) <= when and (a["end"] is None or when < ts(a["end"]))]
        out = {"q": q["id"], "identity": None, "passage": None, "decision": None, "note": None}
        hits = res(q["login"], at)
        st = [s for s in staff if hits and s["org"] == org and s["staff"] == hits[0]["staff"]]
        if len(hits) == 1 and st and st[0]["active"]:
            who = hits[0]["staff"]
            out["identity"] = {"staff": who, "alias": hits[0]["id"]}
            cands = []
            mine = {a["email"].strip().lower() for a in aliases if a["org"] == org and a["staff"] == who}
            for m in mail:
                if m["org"] != org or m["sender"].strip().lower() != "tickets@tamarind.example":
                    continue
                if m["to"].strip().lower() not in mine:
                    continue
                if ts(m["sent"]) > at or ts(m["received"]) > at:
                    continue
                p = PASS_RE.match(m["body"].split("\n", 1)[0])
                if not p or p.group(4) != DAY:
                    continue
                r = res(m["to"], ts(m["sent"]))
                if len(r) == 1 and r[0]["staff"] == who:
                    trip = p.group(3) if p.group(2).lower().startswith("board") else None
                    cands.append((int(p.group(1)), ts(m["sent"]), m["id"], r[0]["id"], trip))
            if cands:
                n, sent, mid, aid, trip = max(cands, key=lambda c: (c[0], c[1], c[2]))
                out["passage"] = {"mail": mid, "alias": aid, "trip": trip}
                if trip:
                    rows = [r for r in dispatch if r["org"] == org and r["trip"] == trip and r["day"] == DAY
                            and ts(r["at"]) <= at and (r["access_ends"] is None or at < ts(r["access_ends"]))]
                    sh = best([r for r in rows if r["kind"] == "sheet" and r["status"] == "approved"])
                    ma = best([r for r in rows if r["kind"] == "marshal" and r["status"] == "confirmed"])
                    g = sh["gate"] if sh and ma and sh["gate"] == ma["gate"] else None
                    out["decision"] = {"route": (sh or ma or {}).get("route"), "gate": g,
                                       "sheet": sh["id"] if sh else None, "marshal": ma["id"] if ma else None}
                    ok = [x for x in notes if x["org"] == org and x["owner"] == who and ts(x["start"]) <= at
                          and (x["forgot"] is None or at < ts(x["forgot"]))]
                    if ok:
                        x = max(ok, key=lambda x: ts(x["start"]))
                        out["note"] = {"source": x["id"], "text": x["text"]}
        yield out


if __name__ == "__main__":
    for o in run(Path(sys.argv[1])):
        print(json.dumps(o, ensure_ascii=False))
