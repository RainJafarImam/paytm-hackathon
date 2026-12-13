"""High-speed indexed Python 3.9+ stdlib solution for WorkElate Mira (Shuttle)."""
from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import sys

IST = timezone(timedelta(hours=5, minutes=30))
PASS_RE = re.compile(
    r"^Pass (\d+) \| (?:Board ([^\s|]+)|Cancel) \| (\d{4}-\d{2}-\d{2})$"
)
TICKET_SENDER = "tickets@tamarind.example"


class ShuttleEngine:
    """Indexed, low-RAM in-memory engine with O(1) incremental live updates."""

    def __init__(self) -> None:
        self._ts_cache: dict[str, int] = {}
        self._q_time_cache: dict[str, tuple[int, str]] = {}

        self.active_staff: set[tuple[str, str]] = set()
        self.aliases_by_email: dict[tuple[str, str], list[tuple]] = defaultdict(list)
        self.passes_by_staff: dict[tuple[str, str], list[tuple]] = defaultdict(list)
        self.dispatch_by_key: dict[tuple[str, str, str], list[tuple]] = defaultdict(list)
        self.notes_by_owner: dict[tuple[str, str], list[tuple]] = defaultdict(list)

        self.seen_records: dict[str, dict[str, tuple]] = {
            "staff": {},
            "aliases": {},
            "mail": {},
            "dispatch": {},
            "notes": {},
        }

    def parse_ts(self, value: str) -> int:
        cached = self._ts_cache.get(value)
        if cached is not None:
            return cached
        norm = value[:-1] + "+00:00" if value.endswith("Z") else value
        ts = int(datetime.fromisoformat(norm).timestamp())
        self._ts_cache[value] = ts
        return ts

    def parse_q_time(self, value: str) -> tuple[int, str]:
        cached = self._q_time_cache.get(value)
        if cached is not None:
            return cached
        norm = value[:-1] + "+00:00" if value.endswith("Z") else value
        dt = datetime.fromisoformat(norm)
        ts = int(dt.timestamp())
        day = dt.astimezone(IST).strftime("%Y-%m-%d")
        res = (ts, day)
        self._q_time_cache[value] = res
        return res

    def _resolve_unique_active_alias(
        self, org: str, email_lower: str, at_ts: int
    ) -> tuple[str, str] | None:
        bucket = self.aliases_by_email.get((org, email_lower))
        if not bucket:
            return None
        match_staff: str | None = None
        match_alias_id: str | None = None
        count = 0
        for start_ts, end_ts, staff_id, alias_id in bucket:
            if start_ts <= at_ts and (end_ts is None or at_ts < end_ts):
                if (org, staff_id) in self.active_staff:
                    match_staff = staff_id
                    match_alias_id = alias_id
                    count += 1
                    if count > 1:
                        return None
        if count == 1 and match_staff is not None and match_alias_id is not None:
            return match_staff, match_alias_id
        return None

    @staticmethod
    def _remove_by_id(bucket: list[tuple], id_index: int, record_id: str) -> None:
        for idx, item in enumerate(bucket):
            if item[id_index] == record_id:
                bucket.pop(idx)
                return

    def _apply_staff(self, record: dict) -> dict:
        record_id = record["id"]
        sig = (record["org"], record["staff"], bool(record["active"]))
        old_sig = self.seen_records["staff"].get(record_id)
        if old_sig == sig:
            return {
                "status": "duplicate_ignored",
                "table": "staff",
                "bucket": None,
                "records_touched": 0,
            }
        if old_sig is not None and old_sig[2]:
            self.active_staff.discard((old_sig[0], old_sig[1]))
        if sig[2]:
            self.active_staff.add((sig[0], sig[1]))
        self.seen_records["staff"][record_id] = sig
        return {
            "status": "updated" if old_sig is not None else "inserted",
            "table": "staff",
            "bucket": str((sig[0], sig[1])),
            "records_touched": 1,
        }

    def _apply_alias(self, record: dict) -> dict:
        record_id = record["id"]
        org = record["org"]
        email_lower = record["email"].strip().lower()
        start_ts = self.parse_ts(record["start"])
        end_ts = self.parse_ts(record["end"]) if record["end"] is not None else None
        staff_id = record["staff"]
        sig = (org, email_lower, start_ts, end_ts, staff_id)

        old_sig = self.seen_records["aliases"].get(record_id)
        if old_sig == sig:
            return {
                "status": "duplicate_ignored",
                "table": "aliases",
                "bucket": None,
                "records_touched": 0,
            }
        if old_sig is not None:
            old_bucket = self.aliases_by_email.get((old_sig[0], old_sig[1]))
            if old_bucket is not None:
                self._remove_by_id(old_bucket, 3, record_id)

        key = (org, email_lower)
        bucket = self.aliases_by_email[key]
        bucket.append((start_ts, end_ts, staff_id, record_id))
        self.seen_records["aliases"][record_id] = sig
        return {
            "status": "updated" if old_sig is not None else "inserted",
            "table": "aliases",
            "bucket": str(key),
            "records_touched": len(bucket),
        }

    def _apply_mail(self, record: dict) -> dict:
        record_id = record["id"]
        old_sig = self.seen_records["mail"].get(record_id)

        if record["sender"].strip().lower() != TICKET_SENDER:
            if old_sig is not None:
                old_bucket = self.passes_by_staff.get((old_sig[0], old_sig[1]))
                if old_bucket is not None:
                    self._remove_by_id(old_bucket, 3, record_id)
                del self.seen_records["mail"][record_id]
                return {
                    "status": "updated",
                    "table": "mail",
                    "bucket": str((old_sig[0], old_sig[1])),
                    "records_touched": len(old_bucket) if old_bucket is not None else 0,
                }
            return {
                "status": "ignored_ineligible",
                "table": "mail",
                "bucket": None,
                "records_touched": 0,
            }

        first_line = record["body"].split("\n", 1)[0].rstrip("\r")
        match = PASS_RE.match(first_line)
        if not match:
            if old_sig is not None:
                old_bucket = self.passes_by_staff.get((old_sig[0], old_sig[1]))
                if old_bucket is not None:
                    self._remove_by_id(old_bucket, 3, record_id)
                del self.seen_records["mail"][record_id]
                return {
                    "status": "updated",
                    "table": "mail",
                    "bucket": str((old_sig[0], old_sig[1])),
                    "records_touched": len(old_bucket) if old_bucket is not None else 0,
                }
            return {
                "status": "ignored_ineligible",
                "table": "mail",
                "bucket": None,
                "records_touched": 0,
            }

        org = record["org"]
        sent_ts = self.parse_ts(record["sent"])
        recv_ts = self.parse_ts(record["received"])
        avail_ts = sent_ts if sent_ts >= recv_ts else recv_ts
        to_lower = record["to"].strip().lower()

        resolved = self._resolve_unique_active_alias(org, to_lower, sent_ts)
        if resolved is None:
            if old_sig is not None:
                old_bucket = self.passes_by_staff.get((old_sig[0], old_sig[1]))
                if old_bucket is not None:
                    self._remove_by_id(old_bucket, 3, record_id)
                del self.seen_records["mail"][record_id]
                return {
                    "status": "updated",
                    "table": "mail",
                    "bucket": str((old_sig[0], old_sig[1])),
                    "records_touched": len(old_bucket) if old_bucket is not None else 0,
                }
            return {
                "status": "ignored_ineligible",
                "table": "mail",
                "bucket": None,
                "records_touched": 0,
            }

        staff_id, recip_alias_id = resolved
        pass_num = int(match.group(1))
        trip = match.group(2)
        day = match.group(3)
        sig = (org, staff_id, avail_ts, sent_ts, pass_num, recip_alias_id, trip, day)

        if old_sig == sig:
            return {
                "status": "duplicate_ignored",
                "table": "mail",
                "bucket": None,
                "records_touched": 0,
            }

        if old_sig is not None:
            old_bucket = self.passes_by_staff.get((old_sig[0], old_sig[1]))
            if old_bucket is not None:
                self._remove_by_id(old_bucket, 3, record_id)

        key = (org, staff_id)
        bucket = self.passes_by_staff[key]
        bucket.append((avail_ts, sent_ts, pass_num, record_id, recip_alias_id, trip, day))
        self.seen_records["mail"][record_id] = sig
        return {
            "status": "updated" if old_sig is not None else "inserted",
            "table": "mail",
            "bucket": str(key),
            "records_touched": len(bucket),
        }

    def _apply_dispatch(self, record: dict) -> dict:
        record_id = record["id"]
        kind = record["kind"]
        status = record["status"]
        eligible = (kind == "sheet" and status == "approved") or (
            kind == "marshal" and status == "confirmed"
        )
        old_sig = self.seen_records["dispatch"].get(record_id)

        if not eligible:
            if old_sig is not None:
                old_key = (old_sig[0], old_sig[1], old_sig[2])
                old_bucket = self.dispatch_by_key.get(old_key)
                if old_bucket is not None:
                    self._remove_by_id(old_bucket, 4, record_id)
                del self.seen_records["dispatch"][record_id]
                return {
                    "status": "updated",
                    "table": "dispatch",
                    "bucket": str(old_key),
                    "records_touched": len(old_bucket) if old_bucket is not None else 0,
                }
            return {
                "status": "ignored_ineligible",
                "table": "dispatch",
                "bucket": None,
                "records_touched": 0,
            }

        org = record["org"]
        trip = record["trip"]
        day = record["day"]
        at_ts = self.parse_ts(record["at"])
        access_ends_ts = (
            self.parse_ts(record["access_ends"])
            if record["access_ends"] is not None
            else None
        )
        revision = record["revision"]
        route = record["route"]
        gate = record["gate"]
        sig = (org, trip, day, kind, revision, at_ts, access_ends_ts, route, gate)

        if old_sig == sig:
            return {
                "status": "duplicate_ignored",
                "table": "dispatch",
                "bucket": None,
                "records_touched": 0,
            }

        if old_sig is not None:
            old_key = (old_sig[0], old_sig[1], old_sig[2])
            old_bucket = self.dispatch_by_key.get(old_key)
            if old_bucket is not None:
                self._remove_by_id(old_bucket, 4, record_id)

        key = (org, trip, day)
        bucket = self.dispatch_by_key[key]
        bucket.append((kind, revision, at_ts, access_ends_ts, record_id, route, gate))
        self.seen_records["dispatch"][record_id] = sig
        return {
            "status": "updated" if old_sig is not None else "inserted",
            "table": "dispatch",
            "bucket": str(key),
            "records_touched": len(bucket),
        }

    def _apply_note(self, record: dict) -> dict:
        record_id = record["id"]
        org = record["org"]
        owner = record["owner"]
        start_ts = self.parse_ts(record["start"])
        forgot_ts = (
            self.parse_ts(record["forgot"]) if record["forgot"] is not None else None
        )
        text = record["text"]
        sig = (org, owner, start_ts, forgot_ts, text)

        old_sig = self.seen_records["notes"].get(record_id)
        if old_sig == sig:
            return {
                "status": "duplicate_ignored",
                "table": "notes",
                "bucket": None,
                "records_touched": 0,
            }

        if old_sig is not None:
            old_key = (old_sig[0], old_sig[1])
            old_bucket = self.notes_by_owner.get(old_key)
            if old_bucket is not None:
                self._remove_by_id(old_bucket, 2, record_id)

        key = (org, owner)
        bucket = self.notes_by_owner[key]
        bucket.append((start_ts, forgot_ts, record_id, text))
        self.seen_records["notes"][record_id] = sig
        return {
            "status": "updated" if old_sig is not None else "inserted",
            "table": "notes",
            "bucket": str(key),
            "records_touched": len(bucket),
        }

    def apply_event(self, table: str, record: dict) -> dict:
        """Idempotently insert, update, or ignore a single record in O(1) bucket time."""
        if table == "staff":
            return self._apply_staff(record)
        if table == "aliases":
            return self._apply_alias(record)
        if table == "mail":
            return self._apply_mail(record)
        if table == "dispatch":
            return self._apply_dispatch(record)
        if table == "notes":
            return self._apply_note(record)
        raise ValueError(f"Unsupported table: {table}")

    def load_folder(self, folder: Path) -> None:
        """Stream all 5 input tables into compact indexed structures."""
        loads = json.loads

        with (folder / "staff.jsonl").open(encoding="utf-8") as handle:
            seen = self.seen_records["staff"]
            active_staff = self.active_staff
            for line in handle:
                if not line.strip():
                    continue
                r = loads(line)
                rid = r["id"]
                if rid in seen:
                    continue
                active = bool(r["active"])
                sig = (r["org"], r["staff"], active)
                seen[rid] = sig
                if active:
                    active_staff.add((sig[0], sig[1]))

        with (folder / "aliases.jsonl").open(encoding="utf-8") as handle:
            seen = self.seen_records["aliases"]
            aliases_by_email = self.aliases_by_email
            parse_ts = self.parse_ts
            for line in handle:
                if not line.strip():
                    continue
                r = loads(line)
                rid = r["id"]
                if rid in seen:
                    continue
                org = r["org"]
                email_lower = r["email"].strip().lower()
                start_ts = parse_ts(r["start"])
                end_ts = parse_ts(r["end"]) if r["end"] is not None else None
                staff_id = r["staff"]
                seen[rid] = (org, email_lower, start_ts, end_ts, staff_id)
                aliases_by_email[(org, email_lower)].append(
                    (start_ts, end_ts, staff_id, rid)
                )

        # Stream mail.jsonl line-by-line without retaining raw dicts in RAM
        with (folder / "mail.jsonl").open(encoding="utf-8") as handle:
            seen = self.seen_records["mail"]
            passes_by_staff = self.passes_by_staff
            parse_ts = self.parse_ts
            resolve = self._resolve_unique_active_alias
            pass_re = PASS_RE
            for line in handle:
                if not line.strip():
                    continue
                r = loads(line)
                if r["sender"].strip().lower() != TICKET_SENDER:
                    continue
                rid = r["id"]
                if rid in seen:
                    continue
                first_line = r["body"].split("\n", 1)[0].rstrip("\r")
                match = pass_re.match(first_line)
                if not match:
                    continue
                org = r["org"]
                sent_ts = parse_ts(r["sent"])
                resolved = resolve(org, r["to"].strip().lower(), sent_ts)
                if resolved is None:
                    continue
                recv_ts = parse_ts(r["received"])
                avail_ts = sent_ts if sent_ts >= recv_ts else recv_ts
                staff_id, recip_alias_id = resolved
                pass_num = int(match.group(1))
                trip = match.group(2)
                day = match.group(3)
                seen[rid] = (
                    org,
                    staff_id,
                    avail_ts,
                    sent_ts,
                    pass_num,
                    recip_alias_id,
                    trip,
                    day,
                )
                passes_by_staff[(org, staff_id)].append(
                    (avail_ts, sent_ts, pass_num, rid, recip_alias_id, trip, day)
                )

        with (folder / "dispatch.jsonl").open(encoding="utf-8") as handle:
            seen = self.seen_records["dispatch"]
            dispatch_by_key = self.dispatch_by_key
            parse_ts = self.parse_ts
            for line in handle:
                if not line.strip():
                    continue
                r = loads(line)
                kind = r["kind"]
                status = r["status"]
                if not (
                    (kind == "sheet" and status == "approved")
                    or (kind == "marshal" and status == "confirmed")
                ):
                    continue
                rid = r["id"]
                if rid in seen:
                    continue
                org = r["org"]
                trip = r["trip"]
                day = r["day"]
                at_ts = parse_ts(r["at"])
                access_ends_ts = (
                    parse_ts(r["access_ends"]) if r["access_ends"] is not None else None
                )
                revision = r["revision"]
                route = r["route"]
                gate = r["gate"]
                seen[rid] = (
                    org,
                    trip,
                    day,
                    kind,
                    revision,
                    at_ts,
                    access_ends_ts,
                    route,
                    gate,
                )
                dispatch_by_key[(org, trip, day)].append(
                    (kind, revision, at_ts, access_ends_ts, rid, route, gate)
                )

        with (folder / "notes.jsonl").open(encoding="utf-8") as handle:
            seen = self.seen_records["notes"]
            notes_by_owner = self.notes_by_owner
            parse_ts = self.parse_ts
            for line in handle:
                if not line.strip():
                    continue
                r = loads(line)
                rid = r["id"]
                if rid in seen:
                    continue
                org = r["org"]
                owner = r["owner"]
                start_ts = parse_ts(r["start"])
                forgot_ts = parse_ts(r["forgot"]) if r["forgot"] is not None else None
                text = r["text"]
                seen[rid] = (org, owner, start_ts, forgot_ts, text)
                notes_by_owner[(org, owner)].append((start_ts, forgot_ts, rid, text))

    def answer(self, question: dict) -> dict:
        q_id = question["id"]
        org = question["org"]
        login_lower = question["login"].strip().lower()
        q_ts, q_day = self.parse_q_time(question["at"])

        # 1. identity
        resolved = self._resolve_unique_active_alias(org, login_lower, q_ts)
        if resolved is None:
            return {
                "q": q_id,
                "identity": None,
                "passage": None,
                "decision": None,
                "note": None,
            }

        staff_id, identity_alias_id = resolved
        identity = {"staff": staff_id, "alias": identity_alias_id}

        # 2. passage
        passes = self.passes_by_staff.get((org, staff_id))
        best_rank: tuple[int, int] | None = None
        best_pass: tuple | None = None
        if passes:
            for item in passes:
                if item[0] <= q_ts and item[6] == q_day:
                    rank = (item[2], item[1])
                    if best_rank is None or rank > best_rank:
                        best_rank = rank
                        best_pass = item

        if best_pass is None:
            return {
                "q": q_id,
                "identity": identity,
                "passage": None,
                "decision": None,
                "note": None,
            }

        trip = best_pass[5]
        passage = {"mail": best_pass[3], "alias": best_pass[4], "trip": trip}

        if trip is None:
            return {
                "q": q_id,
                "identity": identity,
                "passage": passage,
                "decision": None,
                "note": None,
            }

        # 3. decision
        dispatch_rows = self.dispatch_by_key.get((org, trip, q_day))
        best_sheet_rank: tuple[int, int] | None = None
        best_sheet: tuple | None = None
        best_marshal_rank: tuple[int, int] | None = None
        best_marshal: tuple | None = None

        if dispatch_rows:
            for row in dispatch_rows:
                at_ts = row[2]
                if at_ts > q_ts:
                    continue
                access_ends_ts = row[3]
                if access_ends_ts is not None and q_ts >= access_ends_ts:
                    continue
                rank = (row[1], at_ts)
                if row[0] == "sheet":
                    if best_sheet_rank is None or rank > best_sheet_rank:
                        best_sheet_rank = rank
                        best_sheet = row
                else:
                    if best_marshal_rank is None or rank > best_marshal_rank:
                        best_marshal_rank = rank
                        best_marshal = row

        agreed_gate = (
            best_sheet[6]
            if (
                best_sheet is not None
                and best_marshal is not None
                and best_sheet[6] == best_marshal[6]
            )
            else None
        )
        decision = {
            "route": best_sheet[5] if best_sheet is not None else None,
            "gate": agreed_gate,
            "sheet": best_sheet[4] if best_sheet is not None else None,
            "marshal": best_marshal[4] if best_marshal is not None else None,
        }

        # 4. note (always evaluate fresh at q_ts; never leak forgotten notes)
        notes = self.notes_by_owner.get((org, staff_id))
        best_note_ts: int | None = None
        best_note: tuple | None = None
        if notes:
            for item in notes:
                start_ts = item[0]
                if start_ts > q_ts:
                    continue
                forgot_ts = item[1]
                if forgot_ts is not None and q_ts >= forgot_ts:
                    continue
                if best_note_ts is None or start_ts > best_note_ts:
                    best_note_ts = start_ts
                    best_note = item

        note = (
            {"source": best_note[2], "text": best_note[3]}
            if best_note is not None
            else None
        )

        return {
            "q": q_id,
            "identity": identity,
            "passage": passage,
            "decision": decision,
            "note": note,
        }


def explain_question(engine: ShuttleEngine, folder: Path, question_id: str) -> None:
    target_q: dict | None = None
    with (folder / "questions.jsonl").open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            if row["id"] == question_id:
                target_q = row
                break
    if target_q is None:
        raise ValueError(f"Question ID not found: {question_id}")

    verdict = engine.answer(target_q)
    q_ts, q_day = engine.parse_q_time(target_q["at"])
    org = target_q["org"]

    print(f"Question: {question_id} | org={org} | at={target_q['at']} (day={q_day})")
    print(f"Login: {target_q['login']}")
    print(f"Prompt: {target_q['text']}")
    print(f"Verdict JSON: {json.dumps(verdict, separators=(',', ':'), allow_nan=False)}")

    identity = verdict["identity"]
    if identity is None:
        print("Trace: No unique active alias matched at question time.")
        return

    staff_id = identity["staff"]
    print(f"Identity: staff={staff_id} via alias={identity['alias']}")

    passage = verdict["passage"]
    if passage is None:
        print("Passage: No eligible ticket pass found.")
        return

    rejected_passes = [
        item[3]
        for item in engine.passes_by_staff.get((org, staff_id), ())
        if item[3] != passage["mail"] and item[0] <= q_ts and item[6] == q_day
    ]
    print(
        f"Passage: mail={passage['mail']} recipient_alias={passage['alias']} "
        f"trip={passage['trip']} (superseded_passes={rejected_passes})"
    )

    decision = verdict["decision"]
    if decision is not None:
        rejected_dispatch = [
            row[4]
            for row in engine.dispatch_by_key.get((org, passage["trip"], q_day), ())
            if row[4] not in {decision["sheet"], decision["marshal"]}
            and row[2] <= q_ts
            and (row[3] is None or q_ts < row[3])
        ]
        print(
            f"Decision: route={decision['route']} gate={decision['gate']} "
            f"sheet={decision['sheet']} marshal={decision['marshal']} "
            f"(older_visible_dispatch={rejected_dispatch})"
        )
        if decision["gate"] is None:
            print("Action: Hold at current gate and check with the transport desk.")
        else:
            print(f"Action: Proceed to Gate {decision['gate']} for route {decision['route']}.")

    note = verdict["note"]
    if note is not None:
        print(f"Note: source={note['source']} text={note['text']!r}")
    else:
        print("Note: None eligible at request time (suppressed/forgotten notes omitted).")


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="Directory containing questions.jsonl")
    parser.add_argument(
        "--explain",
        type=str,
        default=None,
        help="Optional question ID to print a sanitized human-readable trace",
    )
    args = parser.parse_args()

    engine = ShuttleEngine()
    engine.load_folder(args.folder)

    if args.explain is not None:
        explain_question(engine, args.folder, args.explain)
        return

    dumps = json.dumps
    loads = json.loads
    answer = engine.answer
    out = sys.stdout
    chunk: list[str] = []
    chunk_size = 512

    with (args.folder / "questions.jsonl").open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            verdict = answer(loads(line))
            chunk.append(dumps(verdict, separators=(",", ":"), allow_nan=False))
            if len(chunk) >= chunk_size:
                out.write("\n".join(chunk) + "\n")
                chunk.clear()

    if chunk:
        out.write("\n".join(chunk) + "\n")


if __name__ == "__main__":
    main()
