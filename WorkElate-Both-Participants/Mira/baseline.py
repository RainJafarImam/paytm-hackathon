"""Naive, unindexed Python 3.9+ stdlib baseline for WorkElate Mira (Shuttle)."""
from __future__ import annotations

import argparse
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


def parse_dt(value: str) -> datetime:
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    return datetime.fromisoformat(value)


def parse_ts(value: str) -> int:
    return int(parse_dt(value).timestamp())


def load_jsonl(path: Path) -> list[dict]:
    rows: list[dict] = []
    seen_ids: set[str] = set()
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            row_id = row.get("id")
            if isinstance(row_id, str):
                if row_id in seen_ids:
                    continue
                seen_ids.add(row_id)
            rows.append(row)
    return rows


def load_tables(folder: Path) -> dict[str, list[tuple]]:
    staff = [
        (r["org"], r["staff"], bool(r["active"]))
        for r in load_jsonl(folder / "staff.jsonl")
    ]
    aliases = [
        (
            r["id"],
            r["org"],
            r["staff"],
            r["email"].strip().lower(),
            parse_ts(r["start"]),
            parse_ts(r["end"]) if r["end"] is not None else None,
        )
        for r in load_jsonl(folder / "aliases.jsonl")
    ]
    mail = [
        (
            r["id"],
            r["org"],
            r["sender"].strip().lower() == TICKET_SENDER,
            r["to"].strip().lower(),
            parse_ts(r["sent"]),
            parse_ts(r["received"]),
            r["body"],
        )
        for r in load_jsonl(folder / "mail.jsonl")
    ]
    dispatch = [
        (
            r["id"],
            r["org"],
            r["trip"],
            r["day"],
            parse_ts(r["at"]),
            parse_ts(r["access_ends"]) if r["access_ends"] is not None else None,
            r["revision"],
            r["kind"],
            r["status"],
            r["route"],
            r["gate"],
        )
        for r in load_jsonl(folder / "dispatch.jsonl")
    ]
    notes = [
        (
            r["id"],
            r["org"],
            r["owner"],
            parse_ts(r["start"]),
            parse_ts(r["forgot"]) if r["forgot"] is not None else None,
            r["text"],
        )
        for r in load_jsonl(folder / "notes.jsonl")
    ]
    return {
        "staff": staff,
        "aliases": aliases,
        "mail": mail,
        "dispatch": dispatch,
        "notes": notes,
    }


def is_active_staff(staff_list: list[tuple], org: str, staff_id: str) -> bool:
    for s_org, s_id, active in staff_list:
        if s_id == staff_id and s_org == org:
            return active
    return False


def resolve_unique_active_alias(
    aliases: list[tuple],
    staff_list: list[tuple],
    org: str,
    email_lower: str,
    at_ts: int,
) -> tuple[str, str] | None:
    match_id: str | None = None
    match_staff: str | None = None
    count = 0
    for a_id, a_org, a_staff, a_email, start_ts, end_ts in aliases:
        if a_email != email_lower or a_org != org:
            continue
        if start_ts <= at_ts and (end_ts is None or at_ts < end_ts):
            if is_active_staff(staff_list, org, a_staff):
                match_id = a_id
                match_staff = a_staff
                count += 1
                if count > 1:
                    return None
    if count == 1 and match_id is not None and match_staff is not None:
        return match_id, match_staff
    return None


def answer_question(question: dict, tables: dict[str, list[tuple]]) -> dict:
    q_id = question["id"]
    org = question["org"]
    login_lower = question["login"].strip().lower()
    q_dt = parse_dt(question["at"])
    q_ts = int(q_dt.timestamp())
    q_day = q_dt.astimezone(IST).strftime("%Y-%m-%d")

    staff_list = tables["staff"]
    aliases = tables["aliases"]
    mail_list = tables["mail"]
    dispatch_list = tables["dispatch"]
    notes_list = tables["notes"]

    # 1. identity
    resolved = resolve_unique_active_alias(
        aliases, staff_list, org, login_lower, q_ts
    )
    if resolved is None:
        return {
            "q": q_id,
            "identity": None,
            "passage": None,
            "decision": None,
            "note": None,
        }

    identity_alias_id, staff_id = resolved
    identity = {"staff": staff_id, "alias": identity_alias_id}

    # 2. passage (linear scan of aliases for candidate emails of this rider, then mail)
    staff_emails: set[str] = set()
    for _, a_org, a_staff, a_email, _, _ in aliases:
        if a_staff == staff_id and a_org == org:
            staff_emails.add(a_email)

    candidates: list[tuple[int, int, str, str, str | None]] = []
    for m_id, m_org, sender_ok, to_lower, sent_ts, recv_ts, body in mail_list:
        if not sender_ok or to_lower not in staff_emails or m_org != org:
            continue
        if sent_ts > q_ts or recv_ts > q_ts:
            continue

        first_line = body.split("\n", 1)[0].rstrip("\r")
        match = PASS_RE.match(first_line)
        if not match or match.group(3) != q_day:
            continue
        candidates.append((int(match.group(1)), sent_ts, m_id, to_lower, match.group(2)))

    candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
    best_passage: dict | None = None
    for _, sent_ts, m_id, to_lower, trip_token in candidates:
        recip = resolve_unique_active_alias(
            aliases, staff_list, org, to_lower, sent_ts
        )
        if recip is not None and recip[1] == staff_id:
            best_passage = {
                "mail": m_id,
                "alias": recip[0],
                "trip": trip_token,
            }
            break

    if best_passage is None or best_passage["trip"] is None:
        return {
            "q": q_id,
            "identity": identity,
            "passage": best_passage,
            "decision": None,
            "note": None,
        }

    trip = best_passage["trip"]

    # 3. decision
    best_sheet_id: str | None = None
    best_sheet_route: str | None = None
    best_sheet_gate: int | None = None
    best_sheet_rank: tuple[int, int] | None = None
    best_marshal_id: str | None = None
    best_marshal_gate: int | None = None
    best_marshal_rank: tuple[int, int] | None = None

    for (
        d_id,
        d_org,
        d_trip,
        d_day,
        at_ts,
        access_ends_ts,
        revision,
        kind,
        status,
        route,
        gate,
    ) in dispatch_list:
        if d_trip != trip or d_org != org or d_day != q_day or at_ts > q_ts:
            continue
        if access_ends_ts is not None and q_ts >= access_ends_ts:
            continue

        rank = (revision, at_ts)
        if kind == "sheet" and status == "approved":
            if best_sheet_rank is None or rank > best_sheet_rank:
                best_sheet_rank = rank
                best_sheet_id = d_id
                best_sheet_route = route
                best_sheet_gate = gate
        elif kind == "marshal" and status == "confirmed":
            if best_marshal_rank is None or rank > best_marshal_rank:
                best_marshal_rank = rank
                best_marshal_id = d_id
                best_marshal_gate = gate

    agreed_gate = (
        best_sheet_gate
        if (
            best_sheet_id is not None
            and best_marshal_id is not None
            and best_sheet_gate == best_marshal_gate
        )
        else None
    )
    decision = {
        "route": best_sheet_route,
        "gate": agreed_gate,
        "sheet": best_sheet_id,
        "marshal": best_marshal_id,
    }

    # 4. note
    best_note_id: str | None = None
    best_note_text: str | None = None
    best_note_ts: int | None = None
    for n_id, n_org, owner, start_ts, forgot_ts, text in notes_list:
        if owner != staff_id or n_org != org or start_ts > q_ts:
            continue
        if forgot_ts is not None and q_ts >= forgot_ts:
            continue
        if best_note_ts is None or start_ts > best_note_ts:
            best_note_ts = start_ts
            best_note_id = n_id
            best_note_text = text

    note = (
        {"source": best_note_id, "text": best_note_text}
        if best_note_id is not None
        else None
    )

    return {
        "q": q_id,
        "identity": identity,
        "passage": best_passage,
        "decision": decision,
        "note": note,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="Directory containing questions.jsonl")
    args = parser.parse_args()

    tables = load_tables(args.folder)
    questions = load_jsonl(args.folder / "questions.jsonl")
    out = sys.stdout
    for question in questions:
        result = answer_question(question, tables)
        out.write(json.dumps(result, separators=(",", ":"), allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
