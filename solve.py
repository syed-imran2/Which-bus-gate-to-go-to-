"""Will Mira catch her bus? -- offline solver. Usage: python solve.py DATA_FOLDER > out.jsonl
Python 3.9+, standard library only."""
import argparse, json, re, sys
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path

IST = timezone(timedelta(hours=5, minutes=30))
DAY = "2026-12-14"
PASS_RE = re.compile(r"^\s*Pass\s+(\d+)\s*\|\s*(Board\s+(\S+)|Cancel)\s*\|\s*(\d{4}-\d{2}-\d{2})\s*$", re.I)
_ts = {}


def ts(s):
    """ISO timestamp with offset -> aware datetime (cached). None stays None."""
    if s is None:
        return None
    v = _ts.get(s)
    if v is None:
        v = _ts[s] = datetime.fromisoformat(s)
    return v


def fmt(dt):
    return dt.astimezone(IST).strftime("%Y-%m-%dT%H:%M+05:30")


def read(folder, name):
    """Yield each record once. A record repeated with the same id is a duplicate event:
    it is stored once (if the content differs, the later copy replaces the earlier one,
    like an update), so a replayed row can never count as a second match."""
    rows = {}
    with (folder / (name + ".jsonl")).open(encoding="utf-8") as f:
        for n, line in enumerate(f):
            if line.strip():
                r = json.loads(line)
                rows[r["id"] if "id" in r else ("#", n)] = r
    yield from rows.values()


class Index:
    def __init__(self, folder):
        self.staff = {(r["org"], r["staff"]): r for r in read(folder, "staff")}
        self.alias = defaultdict(list)            # (org, email) -> rows
        for r in read(folder, "aliases"):
            self.alias[(r["org"], r["email"].strip().lower())].append(r)
        self.mail = defaultdict(list)             # (org, staff) -> candidate ticket mails
        for m in read(folder, "mail"):
            if m["sender"].strip().lower() != "tickets@tamarind.example":
                continue
            first = m["body"].split("\n", 1)[0]
            p = PASS_RE.match(first)
            if not p or p.group(4) != DAY:
                continue
            sent = ts(m["sent"])
            rows = self.resolve(m["org"], m["to"], sent)
            if len(rows) != 1:
                continue
            a = rows[0]
            trip = p.group(3) if p.group(2).lower().startswith("board") else None
            self.mail[(m["org"], a["staff"])].append(
                (int(p.group(1)), sent, ts(m["received"]), m["id"], a["id"], trip))
        self.dispatch = defaultdict(list)         # (org, trip, day) -> rows
        for r in read(folder, "dispatch"):
            self.dispatch[(r["org"], r["trip"], r["day"])].append(r)
        self.notes = defaultdict(list)            # (org, owner) -> rows
        for r in read(folder, "notes"):
            self.notes[(r["org"], r["owner"])].append(r)

    def resolve(self, org, email, when):
        """Alias rows for org+email whose [start,end) covers `when`."""
        return [a for a in self.alias.get((org, email.strip().lower()), ())
                if ts(a["start"]) <= when and (a["end"] is None or when < ts(a["end"]))]


def best(rows):
    return max(rows, key=lambda r: (r["revision"], ts(r["at"]))) if rows else None


def answer(q, ix):
    org, at = q["org"], ts(q["at"])
    out = {"q": q["id"], "identity": None, "passage": None, "decision": None, "note": None}
    hits = ix.resolve(org, q["login"], at)
    if len(hits) != 1:
        return out
    alias = hits[0]
    st = ix.staff.get((org, alias["staff"]))
    if not st or not st["active"]:
        return out
    staff = alias["staff"]
    out["identity"] = {"staff": staff, "alias": alias["id"]}

    # passage: both sent and received visible, highest pass, latest sent
    cands = [c for c in ix.mail.get((org, staff), ()) if c[1] <= at and c[2] <= at]
    if not cands:
        return out
    n, sent, rcv, mid, aid, trip = max(cands, key=lambda c: (c[0], c[1], c[3]))
    out["passage"] = {"mail": mid, "alias": aid, "trip": trip}
    if trip is None:
        return out

    # decision
    rows = [r for r in ix.dispatch.get((org, trip, DAY), ())
            if ts(r["at"]) <= at and (r["access_ends"] is None or at < ts(r["access_ends"]))]
    sheet = best([r for r in rows if r["kind"] == "sheet" and r["status"] == "approved"])
    marsh = best([r for r in rows if r["kind"] == "marshal" and r["status"] == "confirmed"])
    gate = sheet["gate"] if sheet and marsh and sheet["gate"] == marsh["gate"] else None
    route = (sheet or marsh or {}).get("route")
    out["decision"] = {"route": route, "gate": gate,
                       "sheet": sheet["id"] if sheet else None,
                       "marshal": marsh["id"] if marsh else None}

    # note: latest eligible personal note
    ok = [x for x in ix.notes.get((org, staff), ())
          if ts(x["start"]) <= at and (x["forgot"] is None or at < ts(x["forgot"]))]
    if ok:
        x = max(ok, key=lambda x: ts(x["start"]))
        out["note"] = {"source": x["id"], "text": x["text"]}
    return out


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("-o", "--out", type=Path, help="write clean UTF-8 JSONL here (else stdout)")
    args = cli.parse_args()
    ix = Index(args.folder)
    lines = [json.dumps(answer(q, ix), allow_nan=False, ensure_ascii=False)
             for q in read(args.folder, "questions")]
    if args.out:
        with args.out.open("w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(lines) + "\n")
        print("Wrote %d answers to %s" % (len(lines), args.out))
    else:
        sys.stdout.reconfigure(encoding="utf-8", newline="\n")
        print("\n".join(lines))


if __name__ == "__main__":
    main()
