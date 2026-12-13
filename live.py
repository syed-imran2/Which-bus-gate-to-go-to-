"""Live engine: indexed answers + dependency-tracked cache + idempotent event intake.

Event = {"table": "aliases|mail|dispatch|notes|staff", "record": {...}}.
 * Same table+id with identical content  -> duplicate, ignored (0 recomputed).
 * Same table+id with new content        -> update: old row replaced.
 * New id                                -> insert.
Each cached answer remembers the dependency keys it read:
   ('e', org, email)  login / address ownership
   ('s', org, staff)  that employee's identity, mail, notes, active flag
   ('t', org, trip)   dispatch rows of the trip
An event invalidates only answers holding an affected key. Time-based rules
(start, forgot, access_ends, sent/received) are re-evaluated at the question's
own clock on every recompute, so a stale cache can never leak a forgotten note.
"""
import json
from collections import defaultdict
from solve import ts, PASS_RE, DAY, read, best

TICKETS = "tickets@tamarind.example"


class Engine:
    def __init__(self):
        self.rows = {}                              # (table, id) -> record (dedupe)
        self.alias_by_email = defaultdict(dict)     # (org,email) -> {id: row}
        self.emails_of = defaultdict(set)           # (org,staff) -> {emails}
        self.staff = {}                             # (org,staff) -> row
        self.tickets = defaultdict(dict)            # (org,to_email) -> {mail_id: parsed}
        self.dispatch = defaultdict(dict)           # (org,trip,day) -> {id: row}
        self.notes = defaultdict(dict)              # (org,owner) -> {id: row}
        self.questions = {}                         # qid -> question
        self.cache = {}                             # qid -> (answer, deps)
        self.by_dep = defaultdict(set)              # dep key -> {qid}
        self.recomputed = 0

    # ---------- intake ----------
    def load(self, folder):
        for t in ("staff", "aliases", "mail", "dispatch", "notes"):
            for r in read(folder, t):
                self._store(t, r)
        for q in read(folder, "questions"):
            self.questions[q["id"]] = q

    def apply(self, table, rec):
        """Apply one event. Returns (status, number of cached answers invalidated)."""
        old = self.rows.get((table, rec["id"]))
        if old == rec:
            return "duplicate", 0
        keys = self._keys(table, old) if old else set()
        self._store(table, rec)
        keys |= self._keys(table, rec)
        return ("update" if old else "insert"), self._invalidate(keys)

    def _store(self, table, r):
        old = self.rows.get((table, r["id"]))
        if old:
            self._remove(table, old)
        self.rows[(table, r["id"])] = r
        if table == "staff":
            self.staff[(r["org"], r["staff"])] = r
        elif table == "aliases":
            e = (r["org"], r["email"].strip().lower())
            self.alias_by_email[e][r["id"]] = r
            self.emails_of[(r["org"], r["staff"])].add(e[1])
        elif table == "mail":
            if r["sender"].strip().lower() == TICKETS:
                p = PASS_RE.match(r["body"].split("\n", 1)[0])
                if p and p.group(4) == DAY:
                    trip = p.group(3) if p.group(2).lower().startswith("board") else None
                    self.tickets[(r["org"], r["to"].strip().lower())][r["id"]] = (
                        int(p.group(1)), ts(r["sent"]), ts(r["received"]), r["id"], trip)
        elif table == "dispatch":
            self.dispatch[(r["org"], r["trip"], r["day"])][r["id"]] = r
        elif table == "notes":
            self.notes[(r["org"], r["owner"])][r["id"]] = r

    def _remove(self, table, r):
        if table == "aliases":
            e = (r["org"], r["email"].strip().lower())
            self.alias_by_email[e].pop(r["id"], None)
            self.emails_of[(r["org"], r["staff"])] = {
                x for x in self.emails_of[(r["org"], r["staff"])]
                if any(a["staff"] == r["staff"] for a in self.alias_by_email[(r["org"], x)].values())}
        elif table == "mail":
            self.tickets[(r["org"], r["to"].strip().lower())].pop(r["id"], None)
        elif table == "dispatch":
            self.dispatch[(r["org"], r["trip"], r["day"])].pop(r["id"], None)
        elif table == "notes":
            self.notes[(r["org"], r["owner"])].pop(r["id"], None)

    def _keys(self, table, r):
        org = r["org"]
        if table == "staff":
            return {("s", org, r["staff"])}
        if table == "notes":
            return {("s", org, r["owner"])}
        if table == "dispatch":
            return {("t", org, r["trip"])}
        e = r["email"] if table == "aliases" else r["to"]
        e = e.strip().lower()
        k = {("e", org, e)}
        # everybody who ever held this address may gain/lose a ticket or identity
        k |= {("s", org, a["staff"]) for a in self.alias_by_email[(org, e)].values()}
        if table == "aliases":
            k.add(("s", org, r["staff"]))
        return k

    def _invalidate(self, keys):
        hit = set()
        for k in keys:
            hit |= self.by_dep.get(k, set())
        for qid in hit:
            _, deps = self.cache.pop(qid)
            for d in deps:
                self.by_dep[d].discard(qid)
        return len(hit)

    # ---------- answering ----------
    def answer(self, qid):
        got = self.cache.get(qid)
        if got:
            return got[0]
        out, deps = self._compute(self.questions[qid])
        self.cache[qid] = (out, deps)
        for d in deps:
            self.by_dep[d].add(qid)
        self.recomputed += 1
        return out

    def _resolve(self, org, email, when):
        return [a for a in self.alias_by_email.get((org, email), {}).values()
                if ts(a["start"]) <= when and (a["end"] is None or when < ts(a["end"]))]

    def _compute(self, q):
        org, at, login = q["org"], ts(q["at"]), q["login"].strip().lower()
        out = {"q": q["id"], "identity": None, "passage": None, "decision": None, "note": None}
        deps = {("e", org, login)}
        hits = self._resolve(org, login, at)
        if len(hits) != 1:
            return out, deps
        alias = hits[0]
        staff = alias["staff"]
        deps.add(("s", org, staff))
        st = self.staff.get((org, staff))
        if not st or not st["active"]:
            return out, deps
        out["identity"] = {"staff": staff, "alias": alias["id"]}

        cands = []
        for em in self.emails_of.get((org, staff), ()):
            deps.add(("e", org, em))
            for n, sent, rcv, mid, trip in self.tickets.get((org, em), {}).values():
                if sent <= at and rcv <= at:
                    r = self._resolve(org, em, sent)
                    if len(r) == 1 and r[0]["staff"] == staff:
                        cands.append((n, sent, mid, r[0]["id"], trip))
        if not cands:
            return out, deps
        n, sent, mid, aid, trip = max(cands, key=lambda c: (c[0], c[1], c[2]))
        out["passage"] = {"mail": mid, "alias": aid, "trip": trip}
        if trip is None:
            return out, deps

        deps.add(("t", org, trip))
        rows = [r for r in self.dispatch.get((org, trip, DAY), {}).values()
                if ts(r["at"]) <= at and (r["access_ends"] is None or at < ts(r["access_ends"]))]
        sheet = best([r for r in rows if r["kind"] == "sheet" and r["status"] == "approved"])
        marsh = best([r for r in rows if r["kind"] == "marshal" and r["status"] == "confirmed"])
        gate = sheet["gate"] if sheet and marsh and sheet["gate"] == marsh["gate"] else None
        out["decision"] = {"route": (sheet or marsh or {}).get("route"), "gate": gate,
                           "sheet": sheet["id"] if sheet else None,
                           "marshal": marsh["id"] if marsh else None}
        ok = [x for x in self.notes.get((org, staff), {}).values()
              if ts(x["start"]) <= at and (x["forgot"] is None or at < ts(x["forgot"]))]
        if ok:
            x = max(ok, key=lambda x: ts(x["start"]))
            out["note"] = {"source": x["id"], "text": x["text"]}
        return out, deps

    def run_all(self):
        return [self.answer(qid) for qid in self.questions]


if __name__ == "__main__":
    import sys
    from pathlib import Path
    e = Engine()
    e.load(Path(sys.argv[1]))
    for a in e.run_all():
        print(json.dumps(a, ensure_ascii=False))
