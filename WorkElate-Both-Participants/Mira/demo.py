"""Judge-ready 5-scene CLI demo and privacy-safe Gemini explainer for WorkElate Mira."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import time

from entry import ShuttleEngine

MIRA_DIR = Path(__file__).resolve().parent
PILOT_DIR = MIRA_DIR / "data" / "1000" / "shuttle"
ROLLOUT_DIR = MIRA_DIR / "data" / "10000" / "shuttle"
ROOT_ENV_PATH = MIRA_DIR.parent.parent / ".env"

GEMINI_MODEL = "gemini-3.5-flash-lite"

PILOT_MIRA_QIDS = [
    "x619660816597",  # 08:43
    "xea9e1cec7cb9",  # 08:52
    "x038050d17e3f",  # 08:53 (uppercase login)
    "x6198492962a7",  # 08:54 (note forgotten)
    "xadddaea77f48",  # 09:00
    "xdc9f23825e99",  # 09:03
]


def load_jsonl_list(path: Path) -> list[dict]:
    rows: list[dict] = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def load_questions_by_id(folder: Path) -> dict[str, dict]:
    return {row["id"]: row for row in load_jsonl_list(folder / "questions.jsonl")}


def _resolve_api_key_from_env() -> str | None:
    key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if key:
        return key.strip()
    if ROOT_ENV_PATH.exists():
        found: dict[str, str] = {}
        with ROOT_ENV_PATH.open(encoding="utf-8") as handle:
            for raw_line in handle:
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k = k.strip()
                v = v.strip().strip('"').strip("'")
                if k in {"GEMINI_API_KEY", "GOOGLE_API_KEY"} and v:
                    found[k] = v
        return found.get("GEMINI_API_KEY") or found.get("GOOGLE_API_KEY")
    return None


def deterministic_guidance(verdict: dict) -> str:
    passage = verdict.get("passage")
    decision = verdict.get("decision")
    note = verdict.get("note")
    if verdict.get("identity") is None:
        return (
            "We could not verify a unique active employee login for this request. "
            "Please sign in with your active company email or contact the transport desk."
        )
    if passage is None or passage.get("trip") is None:
        return (
            "No active boarding pass was found for today's shuttle shift. "
            "Please check with the transport desk before boarding."
        )
    route = decision["route"] if decision else None
    gate = decision["gate"] if decision else None
    note_hint = f" Personal reminder: {note['text']}." if note else ""
    if gate is None:
        return (
            f"Your route {route} schedule is updating and boarding staff confirmation is still pending. "
            f"Please hold at your current spot and check with the transport desk before moving.{note_hint}"
        )
    return (
        f"Your route {route} shuttle is confirmed at Gate {gate} (9:10 am departure). "
        f"Please proceed to Gate {gate} now to board.{note_hint}"
    )


def build_sanitized_llm_payload(verdict: dict) -> dict:
    passage = verdict.get("passage")
    decision = verdict.get("decision")
    note = verdict.get("note")
    if verdict.get("identity") is None or passage is None or passage.get("trip") is None:
        status = "CANCELLED" if (passage and passage.get("trip") is None) else "NO_ACTIVE_PASS"
    elif decision and decision.get("gate") is not None:
        status = "CONFIRMED_GATE"
    else:
        status = "UNCONFIRMED_HOLD"

    return {
        "status": status,
        "route": decision.get("route") if decision else None,
        "gate": decision.get("gate") if decision else None,
        "sheet": decision.get("sheet") if decision else None,
        "marshal": decision.get("marshal") if decision else None,
        "note": note if note is not None else None,
    }


def build_llm_prompt(verdict: dict) -> str:
    payload = build_sanitized_llm_payload(verdict)
    return (
        "Write a concise 2-sentence plain-English instruction for the shuttle rider "
        "using ONLY the verified facts below. Never invent a gate number or cite "
        "unverified details.\n\n"
        f"Verified facts:\n{json.dumps(payload, separators=(',', ':'), ensure_ascii=True)}"
    )


class GeminiExplainer:
    """Lazy-loaded Gemini Interactions API wrapper over sanitized verdicts only."""

    def __init__(self, enabled: bool) -> None:
        self.enabled = enabled
        self.client = None
        self.calls = 0
        self.total_latency_s = 0.0
        self.fallback_reason: str | None = None

        if not enabled:
            return

        api_key = _resolve_api_key_from_env()
        if not api_key:
            self.fallback_reason = "No GEMINI_API_KEY or GOOGLE_API_KEY found."
            return

        try:
            from google import genai  # lazy import so default mode is 100% stdlib

            self.client = genai.Client(api_key=api_key)
        except Exception as exc:  # pragma: no cover - defensive fallback
            self.fallback_reason = f"google-genai init failed: {exc}"

    def explain(self, verdict: dict) -> tuple[str, str]:
        """Return (message, source_tag) where source_tag is 'gemini' or 'fallback'."""
        if not self.enabled or self.client is None:
            return deterministic_guidance(verdict), "offline"

        prompt = build_llm_prompt(verdict)
        t0 = time.perf_counter()
        try:
            interaction = self.client.interactions.create(
                model=GEMINI_MODEL,
                input=prompt,
                generation_config={"temperature": 0.2, "max_output_tokens": 120},
            )
            elapsed = time.perf_counter() - t0
            self.calls += 1
            self.total_latency_s += elapsed
            text = (getattr(interaction, "output_text", None) or "").strip()
            if not text:
                return deterministic_guidance(verdict), "fallback(empty)"
            return " ".join(text.splitlines()).strip(), f"gemini ({elapsed:.2f}s)"
        except Exception as exc:
            elapsed = time.perf_counter() - t0
            self.calls += 1
            self.total_latency_s += elapsed
            self.fallback_reason = str(exc)
            return deterministic_guidance(verdict), "fallback(error)"


def section_header(title: str) -> None:
    print()
    print("=" * 78)
    print(title)
    print("=" * 78)


def run_scene_1(
    pilot_engine: ShuttleEngine,
    pilot_qs: dict[str, dict],
    explainer: GeminiExplainer,
) -> dict[str, dict]:
    section_header(
        "SCENE 1: Pilot (1,000) Opening Timeline -- mira.sen@tamarind.example (08:43 - 09:03)"
    )
    spotlight_qids = {"xea9e1cec7cb9", "x038050d17e3f", "x6198492962a7"}
    verdicts: dict[str, dict] = {}

    for qid in PILOT_MIRA_QIDS:
        q = pilot_qs[qid]
        v = pilot_engine.answer(q)
        verdicts[qid] = v
        d = v["decision"]
        note_id = v["note"]["source"] if v["note"] else None
        hhmm = q["at"][11:16]
        action = (
            "HOLD at current spot & check transport desk"
            if d["gate"] is None
            else f"PROCEED to Gate {d['gate']}"
        )
        print(
            f"[{hhmm}] q={qid} login={q['login']} -> "
            f"route={d['route']} gate={d['gate']} sheet={d['sheet']} "
            f"marshal={d['marshal']} note_id={note_id} | {action}"
        )
        if qid in spotlight_qids:
            msg, tag = explainer.explain(v)
            label = "Gemini Rider Guidance" if tag.startswith("gemini") else "Rider Guidance"
            print(f"        {label} [{tag}]: {msg}")

    print("-" * 78)
    print(
        "Key Highlights:\n"
        "  1. 08:52 -> 08:53 flip: At 08:52 new sheet xbc3fdffec541 arrives without marshal\n"
        "     confirmation (marshal=None -> gate=None, hold). At 08:53 marshal x05a9ea6c97a7\n"
        "     confirms Gate 7 (safe to walk from Gate 4 to Gate 7).\n"
        "  2. Case-insensitive login: 08:53 login 'MIRA.SEN@TAMARIND.EXAMPLE' resolves\n"
        "     cleanly to staff=U00803, alias=xbe4f3cfa73f6.\n"
        "  3. Privacy cutoff: At 08:54 (forgot=08:54+05:30, exclusive '<'), note=None."
    )
    return verdicts


def run_scene_2(pilot_qs: dict[str, dict], verdicts: dict[str, dict]) -> None:
    section_header(
        "SCENE 2: Supporting Evidence & Rejected 'Trap' Record Audit (08:52 & 08:53)"
    )
    for hhmm, qid in [("08:52", "xea9e1cec7cb9"), ("08:53", "x038050d17e3f")]:
        v = verdicts[qid]
        print(f"Supporting IDs for {qid} ({hhmm}):")
        print(f"  identity: staff={v['identity']['staff']}, alias={v['identity']['alias']}")
        print(
            f"  passage:  mail={v['passage']['mail']}, alias={v['passage']['alias']}, "
            f"trip={v['passage']['trip']}"
        )
        print(
            f"  decision: route={v['decision']['route']}, gate={v['decision']['gate']}, "
            f"sheet={v['decision']['sheet']}, marshal={v['decision']['marshal']}"
        )
        print(
            f"  note:     source={v['note']['source'] if v['note'] else None} "
            "(visible strictly before 08:54+05:30)"
        )

    mail_rows = load_jsonl_list(PILOT_DIR / "mail.jsonl")
    dispatch_rows = load_jsonl_list(PILOT_DIR / "dispatch.jsonl")
    staff_rows = load_jsonl_list(PILOT_DIR / "staff.jsonl")
    alias_rows = load_jsonl_list(PILOT_DIR / "aliases.jsonl")

    priya_trap = next(
        r for r in mail_rows if r["sender"].strip().lower() == "priya@works.example"
    )
    spoof_trap = next(
        r
        for r in mail_rows
        if r["sender"].strip().lower() == "tickets@tamarind-ops.example"
    )
    fwd_trap = next(
        r
        for r in mail_rows
        if r["sender"].strip().lower() == "dispatch-chat@works.example"
    )
    future_marshal = next(
        r for r in dispatch_rows if r["id"] == "x05a9ea6c97a7"
    )
    expired_marshal = next(
        r for r in dispatch_rows if r["id"] == "xd05aec2f7ba4"
    )
    draft_sheet = next(
        r
        for r in dispatch_rows
        if r["trip"] == "trip26344870def3" and r["status"] == "draft"
    )
    other_mira = next(
        r
        for r in staff_rows
        if r["name"] == "Mira Sen" and r["active"] and r["staff"] != "U00803"
    )
    other_mira_alias = next(
        a
        for a in alias_rows
        if a["org"] == other_mira["org"] and a["staff"] == other_mira["staff"]
    )

    print("-" * 78)
    print("Concrete Rejected Trap Records (Read-Only Audit of data/1000/shuttle/):")
    print(
        f"  1. Mail {priya_trap['id']} (sender={priya_trap['sender']}): "
        "REJECTED -- unofficial sender (!= tickets@tamarind.example); email body mentions "
        "Gate 4, which cannot authorize movement."
    )
    print(
        f"  2. Mail {spoof_trap['id']} (sender={spoof_trap['sender']}): "
        "REJECTED -- lookalike spoofed domain 'tamarind-ops.example' despite 'Pass 15 | Board' first line."
    )
    print(
        f"  3. Mail {fwd_trap['id']} (sender={fwd_trap['sender']}): "
        "REJECTED -- forwarded message ('Fwd: RE: Boarding pass') with quoted '> Pass ...' body."
    )
    print(
        f"  4. Dispatch {future_marshal['id']} (at={future_marshal['at']} == 08:53+05:30): "
        "REJECTED at 08:52 -- future confirmation relative to question clock 08:52+05:30."
    )
    print(
        f"  5. Dispatch {expired_marshal['id']} (access_ends={expired_marshal['access_ends']}): "
        "REJECTED at 08:52 -- exclusive '<' access_ends cut-off reached at 08:52+05:30."
    )
    print(
        f"  6. Dispatch {draft_sheet['id']} (kind={draft_sheet['kind']}, status={draft_sheet['status']}): "
        "REJECTED -- unapproved draft sheet."
    )
    print(
        f"  7. Staff {other_mira['staff']} / Alias {other_mira_alias['id']} "
        f"(org={other_mira['org']}, name='{other_mira['name']}', email={other_mira_alias['email']}): "
        "REJECTED -- same full name 'Mira Sen', wrong login alias (and/or org)."
    )


def run_scene_3(
    pilot_qs: dict[str, dict],
    verdicts: dict[str, dict],
    explainer: GeminiExplainer,
) -> dict:
    section_header(
        "SCENE 3: Forgotten-Note Privacy Audit (08:53 vs. 08:54)"
    )
    v_0853 = verdicts["x038050d17e3f"]
    v_0854 = verdicts["x6198492962a7"]

    notes_rows = load_jsonl_list(PILOT_DIR / "notes.jsonl")
    suppressed_note = next(r for r in notes_rows if r["id"] == "xca8acd885385")
    suppressed_text = suppressed_note["text"]

    verdict_0854_json = json.dumps(v_0854, separators=(",", ":"), ensure_ascii=True)
    human_explanation_0854 = (
        f"At 08:54+05:30, question x6198492962a7 for staff U00803 resolves route "
        f"{v_0854['decision']['route']} confirmed at Gate {v_0854['decision']['gate']} "
        f"(sheet={v_0854['decision']['sheet']}, marshal={v_0854['decision']['marshal']}). "
        f"Personal note status: {v_0854['note']} (withdrawn/forgotten notes are strictly excluded). "
        f"Guidance: {deterministic_guidance(v_0854)}"
    )
    llm_prompt_0854 = build_llm_prompt(v_0854)
    llm_response_0854, llm_tag = explainer.explain(v_0854)

    print(
        f"08:53 (x038050d17e3f): note_id={v_0853['note']['source']} "
        f"(forgot={suppressed_note['forgot']}, strictly before cutoff)"
    )
    print(f"08:54 (x6198492962a7): note={v_0854['note']} (cutoff 08:54 reached, exclusive '<')")
    print(f"Sanitized 08:54 Verdict JSON: {verdict_0854_json}")
    print(f"Sanitized 08:54 Trace:        {human_explanation_0854}")
    print(f"Sanitized 08:54 LLM Prompt:   {llm_prompt_0854.replace(chr(10), ' ')}")
    if explainer.enabled:
        print(f"Sanitized 08:54 LLM Output [{llm_tag}]: {llm_response_0854}")

    assert suppressed_text not in verdict_0854_json, "Leaked forgotten note into JSON!"
    assert suppressed_text not in human_explanation_0854, "Leaked forgotten note into trace!"
    assert suppressed_text not in llm_prompt_0854, "Leaked forgotten note into LLM prompt!"
    if explainer.enabled:
        assert suppressed_text not in llm_response_0854, "Leaked forgotten note into LLM response!"

    privacy_banner = (
        "[PRIVACY CHECK: PASS -- 0 bytes of forgotten note leaked into JSON, trace, or LLM prompt]"
    )
    print(privacy_banner)
    return {
        "banner": privacy_banner,
        "llm_tag": llm_tag,
        "llm_response_0854": llm_response_0854,
    }


def run_scene_4(explainer: GeminiExplainer) -> tuple[ShuttleEngine, dict[str, dict]]:
    section_header(
        "SCENE 4: Rollout (10,000 People) Comparison at 09:00 -- Mira Sen vs. Robin Kaur (R070)"
    )
    t0 = time.perf_counter()
    rollout_engine = ShuttleEngine()
    rollout_engine.load_folder(ROLLOUT_DIR)
    load_s = time.perf_counter() - t0

    rollout_staff = load_jsonl_list(ROLLOUT_DIR / "staff.jsonl")
    active_mira_tw = sum(
        1 for r in rollout_staff if r["active"] and r["name"] == "Mira Sen" and r["org"] == "TW"
    )
    active_mira_zz = sum(
        1 for r in rollout_staff if r["active"] and r["name"] == "Mira Sen" and r["org"] == "ZZ"
    )
    print(
        f"Loaded Rollout (10,000) into ShuttleEngine in {load_s:.3f}s | "
        f"Active 'Mira Sen' count: TW={active_mira_tw}, ZZ={active_mira_zz}"
    )

    rollout_qs = load_questions_by_id(ROLLOUT_DIR)
    mira_q = rollout_qs["x79d029af5305"]
    robin_q = rollout_qs["x85af90aa8608"]

    mira_v = rollout_engine.answer(mira_q)
    robin_v = rollout_engine.answer(robin_q)

    print("-" * 78)
    print(f"Mira Sen ({mira_q['id']} at {mira_q['at']}, login={mira_q['login']}):")
    print(f"  Verdict: {json.dumps(mira_v, separators=(',', ':'), ensure_ascii=True)}")
    mira_msg, mira_tag = explainer.explain(mira_v)
    print(f"  Advice [{mira_tag}]: {mira_msg}")

    print("-" * 78)
    print(f"Robin Kaur ({robin_q['id']} at {robin_q['at']}, login={robin_q['login']}):")
    print(f"  Verdict: {json.dumps(robin_v, separators=(',', ':'), ensure_ascii=True)}")
    print(
        f"  Alias-Switch Proof: login_alias={robin_v['identity']['alias']} != "
        f"sent_time_recipient_alias={robin_v['passage']['alias']} (resolved at mail.sent!)"
    )
    robin_msg, robin_tag = explainer.explain(robin_v)
    print(f"  Advice [{robin_tag}]: {robin_msg}")

    return rollout_engine, rollout_qs


def run_scene_5(
    pilot_engine: ShuttleEngine,
    pilot_qs: dict[str, dict],
    rollout_engine: ShuttleEngine,
    rollout_qs: dict[str, dict],
) -> None:
    section_header(
        "SCENE 5: Live Duplicate Replay & Incremental Update Simulation [SIMULATED -- IN MEMORY ONLY]"
    )

    # 1. Duplicate Event Replay
    disp_rows = load_jsonl_list(PILOT_DIR / "dispatch.jsonl")
    sample_disp = next(r for r in disp_rows if r["id"] == "x98f18135cc95")
    bkey = (sample_disp["org"], sample_disp["trip"], sample_disp["day"])
    len_before = len(pilot_engine.dispatch_by_key[bkey])
    q_852 = pilot_qs["xea9e1cec7cb9"]
    ans_before = json.dumps(pilot_engine.answer(q_852), sort_keys=True)
    dup_res = pilot_engine.apply_event("dispatch", sample_disp)
    len_after = len(pilot_engine.dispatch_by_key[bkey])
    ans_after = json.dumps(pilot_engine.answer(q_852), sort_keys=True)
    assert dup_res["status"] == "duplicate_ignored" and dup_res["records_touched"] == 0
    assert len_before == len_after and ans_before == ans_after
    print(
        f"1. [SIMULATED] Duplicate Dispatch Replay ({sample_disp['id']}): "
        f"status={dup_res['status']}, records_touched={dup_res['records_touched']}, "
        f"bucket_len={len_before}->{len_after}, verdict_identical=True"
    )

    # 2. Simulated Live Marshal Confirmation at 08:52
    before_852 = pilot_engine.answer(q_852)
    sim_marshal = {
        "id": "sim_marshal_demo_1000",
        "org": "TW",
        "trip": "trip26344870def3",
        "route": "R017",
        "day": "2026-12-14",
        "at": "2026-12-14T08:52+05:30",
        "revision": 99,
        "kind": "marshal",
        "status": "confirmed",
        "gate": 7,
        "access_ends": None,
        "departure": "09:10",
    }
    t0 = time.perf_counter()
    upd_res = pilot_engine.apply_event("dispatch", sim_marshal)
    after_852 = pilot_engine.answer(q_852)
    lat_disp_ms = (time.perf_counter() - t0) * 1000.0
    assert before_852["decision"]["gate"] is None and after_852["decision"]["gate"] == 7
    print(
        f"2. [SIMULATED] Live Marshal Confirmation (08:52 xea9e1cec7cb9): "
        f"latency={lat_disp_ms:.4f} ms, bucket={upd_res['bucket']}, "
        f"records_touched={upd_res['records_touched']} | "
        f"gate: {before_852['decision']['gate']} -> {after_852['decision']['gate']} | "
        "Advice: 'Hold & check transport desk' -> 'Proceed to Gate 7'"
    )

    # 3. Simulated Live Privacy Forget on Robin Kaur (09:00 Rollout)
    robin_q = rollout_qs["x85af90aa8608"]
    before_robin = rollout_engine.answer(robin_q)
    robin_note = next(
        r for r in load_jsonl_list(ROLLOUT_DIR / "notes.jsonl") if r["id"] == "x1a2ad8f276b4"
    )
    sim_forgot = dict(robin_note, forgot="2026-12-14T09:00+05:30")
    t0 = time.perf_counter()
    note_upd = rollout_engine.apply_event("notes", sim_forgot)
    after_robin = rollout_engine.answer(robin_q)
    lat_note_ms = (time.perf_counter() - t0) * 1000.0
    assert before_robin["note"] is not None and after_robin["note"] is None
    print(
        f"3. [SIMULATED] Live Privacy Forget (09:00 Robin Kaur x85af90aa8608): "
        f"latency={lat_note_ms:.4f} ms, bucket={note_upd['bucket']}, "
        f"records_touched={note_upd['records_touched']} | "
        f"note: source={before_robin['note']['source']} -> {after_robin['note']}"
    )
    print(
        "[NOTE: All live-update actions above are strictly in-memory simulations; "
        "no input files modified and no external messages sent.]"
    )


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--llm",
        action="store_true",
        help="Enable optional Gemini (gemini-3.5-flash-lite) 2-sentence guidance on sanitized verdicts",
    )
    args = parser.parse_args()

    t_start = time.perf_counter()
    explainer = GeminiExplainer(enabled=args.llm)

    pilot_engine = ShuttleEngine()
    pilot_engine.load_folder(PILOT_DIR)
    pilot_qs = load_questions_by_id(PILOT_DIR)

    verdicts = run_scene_1(pilot_engine, pilot_qs, explainer)
    run_scene_2(pilot_qs, verdicts)
    run_scene_3(pilot_qs, verdicts, explainer)
    rollout_engine, rollout_qs = run_scene_4(explainer)
    run_scene_5(pilot_engine, pilot_qs, rollout_engine, rollout_qs)

    total_s = time.perf_counter() - t_start
    section_header("DEMO SUMMARY")
    print(f"Mode: {'--llm (' + GEMINI_MODEL + ')' if args.llm else 'offline stdlib-only'}")
    print(
        f"Gemini API calls: {explainer.calls} "
        f"(total API latency: {explainer.total_latency_s:.2f}s)"
    )
    if explainer.fallback_reason:
        print(f"Fallback note: {explainer.fallback_reason}")
    print(f"Total demo runtime: {total_s:.3f}s")


if __name__ == "__main__":
    main()
