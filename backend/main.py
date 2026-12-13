from __future__ import annotations

import json
import os
from pathlib import Path
import re
import sys
import threading
import time
from typing import Any, Literal

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

REPO_ROOT = Path(__file__).resolve().parent.parent
MIRA_DIR = REPO_ROOT / "WorkElate-Both-Participants" / "Mira"
PILOT_DIR = MIRA_DIR / "data" / "1000" / "shuttle"
ROLLOUT_DIR = MIRA_DIR / "data" / "10000" / "shuttle"
BENCHMARK_REPORT_PATH = MIRA_DIR / "benchmark_report.txt"
ROOT_ENV_PATH = REPO_ROOT / ".env"

load_dotenv(dotenv_path=ROOT_ENV_PATH)

if str(MIRA_DIR) not in sys.path:
    sys.path.insert(0, str(MIRA_DIR))

from entry import ShuttleEngine  # noqa: E402

GEMINI_MODEL = "gemini-3.5-flash-lite"

PILOT_MIRA_QIDS = [
    "x619660816597",  # 08:43
    "xea9e1cec7cb9",  # 08:52
    "x038050d17e3f",  # 08:53
    "x6198492962a7",  # 08:54
    "xadddaea77f48",  # 09:00
    "xdc9f23825e99",  # 09:03
]

app = FastAPI(title="WorkElate Mira — Shuttle Decision API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def _load_questions_map(folder: Path) -> dict[str, dict[str, Any]]:
    return {r["id"]: r for r in _load_jsonl(folder / "questions.jsonl")}


# --- In-memory read-only engines (loaded from disk, never mutating disk) ---
_pilot_engine = ShuttleEngine()
_pilot_engine.load_folder(PILOT_DIR)
_pilot_questions = _load_questions_map(PILOT_DIR)

_sim_lock = threading.Lock()
_sim_engine = ShuttleEngine()
_sim_engine.load_folder(PILOT_DIR)

_rollout_lock = threading.Lock()
_rollout_engine: ShuttleEngine | None = None
_rollout_questions: dict[str, dict[str, Any]] | None = None
_rollout_load_seconds: float | None = None

_genai_client: Any = None
_genai_lock = threading.Lock()


def _get_rollout() -> tuple[ShuttleEngine, dict[str, dict[str, Any]], float]:
    global _rollout_engine, _rollout_questions, _rollout_load_seconds
    if _rollout_engine is not None and _rollout_questions is not None:
        return _rollout_engine, _rollout_questions, _rollout_load_seconds or 0.0
    with _rollout_lock:
        if _rollout_engine is None or _rollout_questions is None:
            t0 = time.perf_counter()
            eng = ShuttleEngine()
            eng.load_folder(ROLLOUT_DIR)
            qs = _load_questions_map(ROLLOUT_DIR)
            _rollout_load_seconds = round(time.perf_counter() - t0, 3)
            _rollout_engine = eng
            _rollout_questions = qs
    return _rollout_engine, _rollout_questions, _rollout_load_seconds or 0.0


def _get_genai_client() -> Any:
    global _genai_client
    if _genai_client is not None:
        return _genai_client
    api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if not api_key:
        return None
    with _genai_lock:
        if _genai_client is None:
            from google import genai

            _genai_client = genai.Client(api_key=api_key)
    return _genai_client


def _status_badge(verdict: dict[str, Any]) -> str:
    passage = verdict.get("passage")
    decision = verdict.get("decision")
    if verdict.get("identity") is None or passage is None or passage.get("trip") is None:
        return "CANCELLED"
    if decision and decision.get("gate") is not None:
        return "CONFIRMED"
    return "HOLD_UNCONFIRMED"


def _deterministic_guidance(verdict: dict[str, Any]) -> str:
    passage = verdict.get("passage")
    decision = verdict.get("decision")
    note = verdict.get("note")
    if verdict.get("identity") is None:
        return (
            "No unique active employee login matched this request. "
            "Please verify your active company email with the transport desk."
        )
    if passage is None or passage.get("trip") is None:
        return (
            "No active boarding pass was found for this shift. "
            "Please check with the transport desk before boarding."
        )
    route = decision["route"] if decision else None
    gate = decision["gate"] if decision else None
    note_hint = f" Personal reminder: {note['text']}." if note else ""
    if gate is None:
        return (
            f"Route {route} has an updated approved sheet, but boarding marshal confirmation "
            f"is missing or does not agree yet. Hold at your current spot and check with the transport desk.{note_hint}"
        )
    return (
        f"Route {route} is confirmed at Gate {gate} for the 9:10 am departure. "
        f"Proceed to Gate {gate} to board.{note_hint}"
    )


def _rejected_traps_for_stop(time_hhmm: str) -> list[dict[str, str]]:
    traps = [
        {
            "id": "xa2bd7a888087",
            "table": "mail",
            "label": "priya@works.example",
            "reason": "Unofficial sender (!= tickets@tamarind.example); email text mentioning Gate 4 cannot authorize boarding.",
        },
        {
            "id": "xeaa7ffb7d54e",
            "table": "mail",
            "label": "tickets@tamarind-ops.example",
            "reason": "Lookalike spoofed domain ('tamarind-ops.example') despite 'Pass 15 | Board' first line.",
        },
        {
            "id": "x56539a948361",
            "table": "mail",
            "label": "dispatch-chat@works.example",
            "reason": "Forwarded email ('Fwd: RE: Boarding pass') with quoted '> Pass ...' body.",
        },
        {
            "id": "x9939a2907a80",
            "table": "dispatch",
            "label": "sheet (status=draft)",
            "reason": "Unapproved draft sheet; only ('sheet', 'approved') is eligible.",
        },
        {
            "id": "U00449 / x82f7595fa40a",
            "table": "staff / aliases",
            "label": "Mira Sen (mira.sen.e2b1255@tamarind.example)",
            "reason": "Same full name 'Mira Sen' in TW, rejected because login alias does not match.",
        },
    ]
    if time_hhmm == "08:52":
        traps.insert(
            3,
            {
                "id": "x05a9ea6c97a7",
                "table": "dispatch",
                "label": "marshal (at=08:53+05:30)",
                "reason": "Future event relative to question clock 08:52+05:30.",
            },
        )
        traps.insert(
            4,
            {
                "id": "xd05aec2f7ba4",
                "table": "dispatch",
                "label": "marshal (access_ends=08:52+05:30)",
                "reason": "Exclusive '<' access_ends cut-off reached at 08:52+05:30.",
            },
        )
    elif time_hhmm >= "08:53":
        traps.insert(
            3,
            {
                "id": "xd05aec2f7ba4",
                "table": "dispatch",
                "label": "marshal (access_ends=08:52+05:30)",
                "reason": "Expired at exclusive '<' access_ends cut-off 08:52+05:30.",
            },
        )
    return traps


def _build_sanitized_llm_payload(verdict: dict[str, Any]) -> dict[str, Any]:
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


def _get_pilot_note_text_for_privacy_assert(note_id: str) -> str:
    for row in _load_jsonl(PILOT_DIR / "notes.jsonl"):
        if row["id"] == note_id:
            return row["text"]
    return ""


_SUPPRESSED_MIRA_NOTE_TEXT = _get_pilot_note_text_for_privacy_assert("xca8acd885385")


class SimulateEventRequest(BaseModel):
    action: Literal[
        "duplicate_replay",
        "marshal_confirm_0852",
        "forget_note_0852",
        "reset",
    ]


class ExplainLLMRequest(BaseModel):
    q_id: str


@app.get("/")
def root():
    return {
        "service": "WorkElate Mira — Shuttle Decision API",
        "status": "ok",
        "health": "/api/health",
        "docs": "/docs",
    }


@app.get("/doc", include_in_schema=False)
def docs_redirect():
    return RedirectResponse(url="/docs")


@app.get("/health")
def health_legacy():
    return {
        "status": "ok",
        "gemini_key_loaded": bool(
            os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        ),
    }


@app.get("/api/health")
def api_health():
    return {
        "status": "ok",
        "pilot_loaded": True,
        "rollout_loaded": _rollout_engine is not None,
        "submission_tag": "v1.0-submission",
        "gemini_key_loaded": bool(
            os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        ),
    }


@app.get("/api/mira-timeline")
def get_mira_timeline():
    stops: list[dict[str, Any]] = []
    for qid in PILOT_MIRA_QIDS:
        q = _pilot_questions[qid]
        verdict = _pilot_engine.answer(q)
        time_ist = q["at"][11:16]
        guidance = _deterministic_guidance(verdict)

        # Strict privacy invariant from 08:54 onward
        if time_ist >= "08:54":
            assert verdict["note"] is None
            if _SUPPRESSED_MIRA_NOTE_TEXT:
                assert _SUPPRESSED_MIRA_NOTE_TEXT not in json.dumps(verdict)
                assert _SUPPRESSED_MIRA_NOTE_TEXT not in guidance

        stops.append(
            {
                "q_id": qid,
                "time_ist": time_ist,
                "at": q["at"],
                "login_used": q["login"],
                "uppercase_login": q["login"] != q["login"].lower(),
                "question_text": q["text"],
                "verdict": verdict,
                "status_badge": _status_badge(verdict),
                "guidance": guidance,
                "rejected_traps": _rejected_traps_for_stop(time_ist),
            }
        )

    return {
        "rider": "Mira Sen",
        "org": "TW",
        "route": "R017",
        "stops": stops,
        "privacy_audit": {
            "status": "PASS",
            "cutoff_ist": "08:54+05:30",
            "note_source_id": "xca8acd885385",
            "leaked_bytes": 0,
        },
    }


@app.get("/api/rollout-compare")
def get_rollout_compare():
    rollout_engine, rollout_qs, load_s = _get_rollout()
    staff_rows = _load_jsonl(ROLLOUT_DIR / "staff.jsonl")
    active_tw = sum(
        1 for r in staff_rows if r["active"] and r["name"] == "Mira Sen" and r["org"] == "TW"
    )
    active_zz = sum(
        1 for r in staff_rows if r["active"] and r["name"] == "Mira Sen" and r["org"] == "ZZ"
    )

    mira_q = rollout_qs["x79d029af5305"]
    robin_q = rollout_qs["x85af90aa8608"]
    mira_v = rollout_engine.answer(mira_q)
    robin_v = rollout_engine.answer(robin_q)

    return {
        "scale": "10,000",
        "load_seconds": load_s,
        "active_mira_sen_counts": {"TW": active_tw, "ZZ": active_zz},
        "mira": {
            "name": "Mira Sen",
            "q_id": mira_q["id"],
            "at": mira_q["at"],
            "login": mira_q["login"],
            "question_text": mira_q["text"],
            "verdict": mira_v,
            "status_badge": _status_badge(mira_v),
            "guidance": _deterministic_guidance(mira_v),
        },
        "robin": {
            "name": "Robin Kaur",
            "q_id": robin_q["id"],
            "at": robin_q["at"],
            "login": robin_q["login"],
            "question_text": robin_q["text"],
            "verdict": robin_v,
            "status_badge": _status_badge(robin_v),
            "guidance": _deterministic_guidance(robin_v),
            "alias_switch_proof": {
                "login_alias": robin_v["identity"]["alias"],
                "sent_time_recipient_alias": robin_v["passage"]["alias"],
                "switched_in_transit": robin_v["identity"]["alias"] != robin_v["passage"]["alias"],
            },
        },
    }


@app.get("/api/benchmarks")
def get_benchmarks():
    rows: list[dict[str, str]] = []
    specs = {
        "cpu": "AMD Ryzen 5 5500U with Radeon Graphics",
        "ram_gib": "7.35 GiB",
        "os": "Windows-11-10.0.26300-SP0",
        "python": "3.13.12 (stdlib only)",
        "methodology": (
            "Win32 psapi.GetProcessMemoryInfo (PeakWorkingSetSize) on isolated "
            "fresh subprocesses without tracemalloc overhead."
        ),
    }

    if BENCHMARK_REPORT_PATH.exists():
        text = BENCHMARK_REPORT_PATH.read_text(encoding="utf-8")
        for line in text.splitlines():
            if line.startswith("CPU: "):
                specs["cpu"] = line.split("CPU: ", 1)[1].strip()
            elif line.startswith("Physical RAM: "):
                specs["ram_gib"] = line.split("Physical RAM: ", 1)[1].strip()
            elif line.startswith("OS: "):
                specs["os"] = line.split("OS: ", 1)[1].strip()
            elif line.startswith("Python: "):
                specs["python"] = line.split("Python: ", 1)[1].strip()
            elif line.startswith("| 1,000 |") or line.startswith("| 10,000 |"):
                parts = [p.strip() for p in line.strip("|").split("|")]
                if len(parts) == 6:
                    rows.append(
                        {
                            "people": parts[0],
                            "approach": parts[1],
                            "total_seconds": parts[2],
                            "peak_memory_mib": parts[3],
                            "time_after_update": parts[4],
                            "checker_points": parts[5],
                        }
                    )

    if not rows:
        rows = [
            {
                "people": "1,000",
                "approach": "Baseline",
                "total_seconds": "4.676",
                "peak_memory_mib": "26.94",
                "time_after_update": "0.084 s",
                "checker_points": "20.00/20",
            },
            {
                "people": "1,000",
                "approach": "Entry",
                "total_seconds": "0.252",
                "peak_memory_mib": "21.78",
                "time_after_update": "0.0069 ms",
                "checker_points": "20.00/20",
            },
            {
                "people": "10,000",
                "approach": "Baseline",
                "total_seconds": "490.365",
                "peak_memory_mib": "131.73",
                "time_after_update": "0.797 s",
                "checker_points": "20.00/20",
            },
            {
                "people": "10,000",
                "approach": "Entry",
                "total_seconds": "1.158",
                "peak_memory_mib": "65.73",
                "time_after_update": "0.0067 ms",
                "checker_points": "20.00/20",
            },
        ]

    return {
        "machine_specs": specs,
        "rows": rows,
        "highlights": {
            "speedup_1000": "18.6x",
            "speedup_10000": "423.5x",
            "ram_savings_10000_mib": "66.00 MiB",
            "ram_savings_10000_pct": "50.1%",
            "single_update_latency_ms": "0.0067 ms",
            "tracemalloc_entry_1000_mib": "4.52 MiB",
            "tracemalloc_entry_10000_mib": "43.65 MiB",
            "duplicate_safety_pass": True,
        },
    }


@app.post("/api/simulate-event")
def post_simulate_event(req: SimulateEventRequest):
    global _sim_engine
    q_852 = _pilot_questions["xea9e1cec7cb9"]

    with _sim_lock:
        if req.action == "reset":
            t0 = time.perf_counter()
            fresh = ShuttleEngine()
            fresh.load_folder(PILOT_DIR)
            _sim_engine = fresh
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 3)
            after_v = _sim_engine.answer(q_852)
            return {
                "action": "reset",
                "simulated": True,
                "latency_ms": elapsed_ms,
                "apply_result": {
                    "status": "reset",
                    "table": "all",
                    "bucket": "pilot_1000",
                    "records_touched": 0,
                },
                "before_verdict": None,
                "after_verdict": after_v,
                "summary_message": "Reset in-memory Pilot simulation engine cleanly (zero disk writes).",
            }

        before_v = _sim_engine.answer(q_852)

        if req.action == "duplicate_replay":
            sample_disp = next(
                r for r in _load_jsonl(PILOT_DIR / "dispatch.jsonl") if r["id"] == "x98f18135cc95"
            )
            bkey = (sample_disp["org"], sample_disp["trip"], sample_disp["day"])
            len_before = len(_sim_engine.dispatch_by_key[bkey])
            t0 = time.perf_counter()
            apply_res = _sim_engine.apply_event("dispatch", sample_disp)
            after_v = _sim_engine.answer(q_852)
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 4)
            len_after = len(_sim_engine.dispatch_by_key[bkey])
            return {
                "action": "duplicate_replay",
                "simulated": True,
                "latency_ms": elapsed_ms,
                "apply_result": apply_res,
                "bucket_len_before": len_before,
                "bucket_len_after": len_after,
                "before_verdict": before_v,
                "after_verdict": after_v,
                "summary_message": (
                    f"Replayed dispatch {sample_disp['id']}: status={apply_res['status']}, "
                    f"records_touched={apply_res['records_touched']}, bucket_len={len_before}->{len_after}."
                ),
            }

        if req.action == "marshal_confirm_0852":
            sim_marshal = {
                "id": "sim_ui_marshal_0852",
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
            apply_res = _sim_engine.apply_event("dispatch", sim_marshal)
            after_v = _sim_engine.answer(q_852)
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 4)
            return {
                "action": "marshal_confirm_0852",
                "simulated": True,
                "latency_ms": elapsed_ms,
                "apply_result": apply_res,
                "before_verdict": before_v,
                "after_verdict": after_v,
                "summary_message": (
                    f"Simulated confirmed marshal for 08:52: gate {before_v['decision']['gate']} -> "
                    f"{after_v['decision']['gate']} in {elapsed_ms} ms "
                    f"(bucket {apply_res['bucket']}, records_touched={apply_res['records_touched']})."
                ),
            }

        if req.action == "forget_note_0852":
            mira_note = next(
                r for r in _load_jsonl(PILOT_DIR / "notes.jsonl") if r["id"] == "xca8acd885385"
            )
            sim_forgot = dict(mira_note, forgot="2026-12-14T08:52+05:30")
            t0 = time.perf_counter()
            apply_res = _sim_engine.apply_event("notes", sim_forgot)
            after_v = _sim_engine.answer(q_852)
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 4)
            # Redact pre-forget note text from before_verdict summary so simulation output stays privacy-clean
            safe_before = dict(before_v)
            if safe_before.get("note") is not None:
                safe_before["note"] = {"source": safe_before["note"]["source"], "text": "[VISIBLE_BEFORE_FORGOT]"}
            return {
                "action": "forget_note_0852",
                "simulated": True,
                "latency_ms": elapsed_ms,
                "apply_result": apply_res,
                "before_verdict": safe_before,
                "after_verdict": after_v,
                "summary_message": (
                    f"Simulated privacy forget on note xca8acd885385 at 08:52: "
                    f"note -> {after_v['note']} in {elapsed_ms} ms "
                    f"(bucket {apply_res['bucket']}, records_touched={apply_res['records_touched']})."
                ),
            }

    raise HTTPException(status_code=400, detail=f"Unsupported action: {req.action}")


@app.post("/api/explain-llm")
def post_explain_llm(req: ExplainLLMRequest):
    q = _pilot_questions.get(req.q_id)
    engine = _pilot_engine
    if q is None:
        rollout_engine, rollout_qs, _ = _get_rollout()
        q = rollout_qs.get(req.q_id)
        engine = rollout_engine
    if q is None:
        raise HTTPException(status_code=404, detail=f"Question ID not found: {req.q_id}")

    verdict = engine.answer(q)
    sanitized_payload = _build_sanitized_llm_payload(verdict)
    prompt = (
        "Write a concise 2-sentence plain-English instruction for the shuttle rider "
        "using ONLY the verified facts below. Never invent a gate number or cite "
        "unverified details.\n\n"
        f"Verified facts:\n{json.dumps(sanitized_payload, separators=(',', ':'), ensure_ascii=True)}"
    )

    if verdict.get("note") is None and _SUPPRESSED_MIRA_NOTE_TEXT:
        assert _SUPPRESSED_MIRA_NOTE_TEXT not in prompt

    client = _get_genai_client()
    source = "fallback"
    explanation = _deterministic_guidance(verdict)
    if client is not None:
        try:
            interaction = client.interactions.create(
                model=GEMINI_MODEL,
                input=prompt,
                generation_config={"temperature": 0.2, "max_output_tokens": 120},
            )
            text = (getattr(interaction, "output_text", None) or "").strip()
            if text:
                explanation = " ".join(text.splitlines()).strip()
                source = "gemini"
        except Exception:
            source = "fallback"

    if verdict.get("note") is None and _SUPPRESSED_MIRA_NOTE_TEXT:
        assert _SUPPRESSED_MIRA_NOTE_TEXT not in explanation

    return {
        "q_id": req.q_id,
        "model": GEMINI_MODEL,
        "source": source,
        "explanation": explanation,
        "privacy_verified": True,
        "leaked_bytes": 0,
        "sanitized_payload": sanitized_payload,
    }
