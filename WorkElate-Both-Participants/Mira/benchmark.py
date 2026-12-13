"""Apples-to-apples performance, Windows Peak Working Set RAM, and live-update benchmark."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import platform
import re
import subprocess
import sys
import time
import tracemalloc
import winreg

import baseline
from entry import PASS_RE, ShuttleEngine, TICKET_SENDER

MIRA_DIR = Path(__file__).resolve().parent
DATA_ROOT = MIRA_DIR / "data"
CHECK_SCRIPT = MIRA_DIR / "check.py"
BASELINE_SCRIPT = MIRA_DIR / "baseline.py"
ENTRY_SCRIPT = MIRA_DIR / "entry.py"
REPORT_PATH = MIRA_DIR / "benchmark_report.txt"


class MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", wintypes.DWORD),
        ("dwMemoryLoad", wintypes.DWORD),
        ("ullTotalPhys", ctypes.c_uint64),
        ("ullAvailPhys", ctypes.c_uint64),
        ("ullTotalPageFile", ctypes.c_uint64),
        ("ullAvailPageFile", ctypes.c_uint64),
        ("ullTotalVirtual", ctypes.c_uint64),
        ("ullAvailVirtual", ctypes.c_uint64),
        ("sullAvailExtendedVirtual", ctypes.c_uint64),
    ]


class PROCESS_MEMORY_COUNTERS_EX(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("PageFaultCount", wintypes.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
        ("PrivateUsage", ctypes.c_size_t),
    ]


_GetProcessMemoryInfo = ctypes.windll.psapi.GetProcessMemoryInfo
_GetProcessMemoryInfo.argtypes = [
    wintypes.HANDLE,
    ctypes.POINTER(PROCESS_MEMORY_COUNTERS_EX),
    wintypes.DWORD,
]
_GetProcessMemoryInfo.restype = wintypes.BOOL


def get_machine_specs() -> dict[str, str]:
    cpu_name = platform.processor() or "Unknown CPU"
    try:
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",
        ) as key:
            val, _ = winreg.QueryValueEx(key, "ProcessorNameString")
            if isinstance(val, str) and val.strip():
                cpu_name = val.strip()
    except OSError:
        pass

    ms = MEMORYSTATUSEX()
    ms.dwLength = ctypes.sizeof(ms)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms))
    total_ram_gib = ms.ullTotalPhys / (1024 ** 3)

    return {
        "cpu": cpu_name,
        "ram_gib": f"{total_ram_gib:.2f}",
        "os": platform.platform(),
        "python": sys.version.split()[0],
    }


def _resolve_real_python() -> str:
    base_exe = getattr(sys, "_base_executable", None)
    if isinstance(base_exe, str) and base_exe and Path(base_exe).exists():
        return base_exe
    return sys.executable


PYTHON_EXE = _resolve_real_python()


def measure_subprocess(
    script_path: Path, data_dir: Path, out_path: Path, timeout_s: int = 1200
) -> tuple[float, float]:
    with out_path.open("wb") as out_file:
        t0 = time.perf_counter()
        proc = subprocess.Popen(
            [PYTHON_EXE, str(script_path), str(data_dir)],
            stdout=out_file,
            cwd=str(MIRA_DIR),
        )
        rc = proc.wait(timeout=timeout_s)
        elapsed = time.perf_counter() - t0
        if rc != 0:
            raise RuntimeError(f"{script_path.name} failed with exit code {rc}")

        counters = PROCESS_MEMORY_COUNTERS_EX()
        counters.cb = ctypes.sizeof(counters)
        ok = _GetProcessMemoryInfo(
            wintypes.HANDLE(int(proc._handle)),
            ctypes.byref(counters),
            ctypes.sizeof(counters),
        )
        if not ok:
            raise ctypes.WinError()
        peak_mib = counters.PeakWorkingSetSize / (1024 * 1024)
        assert peak_mib > 0, f"Invalid PeakWorkingSetSize: {peak_mib}"
    return elapsed, peak_mib


def grade_output(size: str, out_path: Path) -> tuple[str, str]:
    proc = subprocess.run(
        [PYTHON_EXE, str(CHECK_SCRIPT), "shuttle", size, str(out_path)],
        cwd=str(MIRA_DIR),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    stdout = proc.stdout.strip()
    if proc.returncode != 0 or "PASS" not in stdout:
        raise RuntimeError(
            f"check.py failed for size={size} file={out_path.name}:\n{stdout}\n{proc.stderr}"
        )
    m = re.search(r"(\d+\.\d+/20)", stdout)
    score = m.group(1) if m else "UNKNOWN"
    return score, stdout


def measure_entry_tracemalloc(size: str) -> float:
    folder = DATA_ROOT / size / "shuttle"
    tracemalloc.start()
    try:
        eng = ShuttleEngine()
        eng.load_folder(folder)
        with (folder / "questions.jsonl").open(encoding="utf-8") as handle:
            for line in handle:
                if line.strip():
                    eng.answer(json.loads(line))
        _, peak_bytes = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return peak_bytes / (1024 * 1024)


def load_questions_map(folder: Path) -> dict[str, dict]:
    out: dict[str, dict] = {}
    with (folder / "questions.jsonl").open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                row = json.loads(line)
                out[row["id"]] = row
    return out


def find_record(path: Path, record_id: str) -> dict:
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                row = json.loads(line)
                if row.get("id") == record_id:
                    return row
    raise KeyError(f"Record {record_id} not found in {path}")


def benchmark_baseline_single_update(size: str, target_q_id: str) -> float:
    folder = DATA_ROOT / size / "shuttle"
    target_q = load_questions_map(folder)[target_q_id]
    t0 = time.perf_counter()
    tables = baseline.load_tables(folder)
    verdict = baseline.answer_question(target_q, tables)
    elapsed = time.perf_counter() - t0
    assert verdict["q"] == target_q_id
    return elapsed


def benchmark_entry_updates_and_duplicates(size: str) -> dict:
    folder = DATA_ROOT / size / "shuttle"
    questions = load_questions_map(folder)

    eng = ShuttleEngine()
    eng.load_folder(folder)

    if size == "1000":
        disp_q = questions["xea9e1cec7cb9"]
        trip_id = "trip26344870def3"
        note_q = questions["xea9e1cec7cb9"]
        note_id = "xca8acd885385"
        forgot_ts = "2026-12-14T08:52+05:30"
    else:
        disp_q = questions["xad6997011853"]
        trip_id = "tripc14414d4127f"
        note_q = questions["x85af90aa8608"]
        note_id = "x1a2ad8f276b4"
        forgot_ts = "2026-12-14T09:00+05:30"

    # --- Scenario A: Dispatch Marshal Confirmation Update ---
    before_disp = eng.answer(disp_q)
    assert before_disp["decision"]["gate"] is None

    sim_marshal = {
        "id": f"sim_marshal_{size}",
        "org": "TW",
        "trip": trip_id,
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
    disp_meta = eng.apply_event("dispatch", sim_marshal)
    after_disp = eng.answer(disp_q)
    disp_single_ms = (time.perf_counter() - t0) * 1000.0
    assert after_disp["decision"]["gate"] == 7, f"Expected gate 7, got {after_disp}"

    t_loop0 = time.perf_counter()
    for i in range(100):
        ev = dict(sim_marshal, revision=100 + i)
        res = eng.apply_event("dispatch", ev)
        assert res["status"] == "updated"
        ans = eng.answer(disp_q)
        assert ans["decision"]["gate"] == 7
    disp_avg_ms = ((time.perf_counter() - t_loop0) * 1000.0) / 100.0

    # --- Scenario B: Privacy Note forgot Update ---
    orig_note = find_record(folder / "notes.jsonl", note_id)
    before_note = eng.answer(note_q)
    assert before_note["note"] is not None

    upd_note = dict(orig_note, forgot=forgot_ts)
    t0 = time.perf_counter()
    note_meta = eng.apply_event("notes", upd_note)
    after_note = eng.answer(note_q)
    note_single_ms = (time.perf_counter() - t0) * 1000.0
    assert after_note["note"] is None, f"Expected note None, got {after_note}"

    t_loop0 = time.perf_counter()
    for i in range(100):
        ev = dict(orig_note, forgot=None if i % 2 == 0 else forgot_ts)
        res = eng.apply_event("notes", ev)
        assert res["status"] == "updated"
        _ = eng.answer(note_q)
    note_avg_ms = ((time.perf_counter() - t_loop0) * 1000.0) / 100.0

    # --- Duplicate Event Safety Proof (fresh loaded engine) ---
    dup_eng = ShuttleEngine()
    dup_eng.load_folder(folder)

    sample_disp = None
    with (folder / "dispatch.jsonl").open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                row = json.loads(line)
                if (row["kind"] == "sheet" and row["status"] == "approved") or (
                    row["kind"] == "marshal" and row["status"] == "confirmed"
                ):
                    sample_disp = row
                    break
    assert sample_disp is not None

    sample_mail = None
    with (folder / "mail.jsonl").open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            if row["sender"].strip().lower() != TICKET_SENDER:
                continue
            first_line = row["body"].split("\n", 1)[0].rstrip("\r")
            if PASS_RE.match(first_line) and row["id"] in dup_eng.seen_records["mail"]:
                sample_mail = row
                break
    assert sample_mail is not None

    disp_bucket_key = (sample_disp["org"], sample_disp["trip"], sample_disp["day"])
    disp_len_before = len(dup_eng.dispatch_by_key[disp_bucket_key])

    mail_sig = dup_eng.seen_records["mail"][sample_mail["id"]]
    mail_bucket_key = (mail_sig[0], mail_sig[1])
    mail_len_before = len(dup_eng.passes_by_staff[mail_bucket_key])

    q_check = questions["xea9e1cec7cb9" if size == "1000" else "x79d029af5305"]
    ans_before = json.dumps(dup_eng.answer(q_check), sort_keys=True)

    for _ in range(2):
        r1 = dup_eng.apply_event("dispatch", sample_disp)
        r2 = dup_eng.apply_event("mail", sample_mail)
        assert r1["status"] == "duplicate_ignored" and r1["records_touched"] == 0
        assert r2["status"] == "duplicate_ignored" and r2["records_touched"] == 0

    disp_len_after = len(dup_eng.dispatch_by_key[disp_bucket_key])
    mail_len_after = len(dup_eng.passes_by_staff[mail_bucket_key])
    ans_after = json.dumps(dup_eng.answer(q_check), sort_keys=True)

    assert disp_len_before == disp_len_after
    assert mail_len_before == mail_len_after
    assert ans_before == ans_after

    return {
        "disp_meta": disp_meta,
        "disp_single_ms": disp_single_ms,
        "disp_avg_ms": disp_avg_ms,
        "note_meta": note_meta,
        "note_single_ms": note_single_ms,
        "note_avg_ms": note_avg_ms,
        "dup_disp_id": sample_disp["id"],
        "dup_disp_len": disp_len_after,
        "dup_mail_id": sample_mail["id"],
        "dup_mail_len": mail_len_after,
    }


def main() -> None:
    specs = get_machine_specs()
    print("Starting Mira 4-run benchmark...", flush=True)

    runs = [
        ("1,000", "Baseline", BASELINE_SCRIPT, DATA_ROOT / "1000" / "shuttle", MIRA_DIR / "pilot_base.jsonl", "1000"),
        ("1,000", "Entry", ENTRY_SCRIPT, DATA_ROOT / "1000" / "shuttle", MIRA_DIR / "pilot.jsonl", "1000"),
        ("10,000", "Baseline", BASELINE_SCRIPT, DATA_ROOT / "10000" / "shuttle", MIRA_DIR / "rollout_base.jsonl", "10000"),
        ("10,000", "Entry", ENTRY_SCRIPT, DATA_ROOT / "10000" / "shuttle", MIRA_DIR / "rollout.jsonl", "10000"),
    ]

    results: list[dict] = []
    for people, approach, script, data_dir, out_path, size in runs:
        if people == "10,000" and approach == "Baseline":
            print("Starting Baseline 10,000 (~8-9 min expected)...", flush=True)
        else:
            print(f"Running {people} {approach} ({script.name})...", flush=True)
        elapsed, peak_mib = measure_subprocess(script, data_dir, out_path, timeout_s=1200)
        score, check_stdout = grade_output(size, out_path)
        print(
            f"  Done: {elapsed:.3f}s | Peak RSS: {peak_mib:.2f} MiB | Score: {score} PASS",
            flush=True,
        )
        results.append(
            {
                "people": people,
                "size": size,
                "approach": approach,
                "seconds": elapsed,
                "peak_mib": peak_mib,
                "score": score,
                "check_stdout": check_stdout,
            }
        )

    print("Measuring Entry tracemalloc Python heap peaks...", flush=True)
    tm_1000 = measure_entry_tracemalloc("1000")
    tm_10000 = measure_entry_tracemalloc("10000")

    print("Measuring Baseline single-update reload latencies...", flush=True)
    base_upd_1000 = benchmark_baseline_single_update("1000", "xea9e1cec7cb9")
    base_upd_10000 = benchmark_baseline_single_update("10000", "x79d029af5305")

    print("Measuring Entry incremental updates & duplicate safety...", flush=True)
    entry_live_1000 = benchmark_entry_updates_and_duplicates("1000")
    entry_live_10000 = benchmark_entry_updates_and_duplicates("10000")

    by_key = {(r["size"], r["approach"]): r for r in results}
    by_key[("1000", "Baseline")]["update_str"] = f"{base_upd_1000:.3f} s"
    by_key[("10000", "Baseline")]["update_str"] = f"{base_upd_10000:.3f} s"
    by_key[("1000", "Entry")]["update_str"] = (
        f"{entry_live_1000['disp_avg_ms']:.4f} ms"
    )
    by_key[("10000", "Entry")]["update_str"] = (
        f"{entry_live_10000['disp_avg_ms']:.4f} ms"
    )

    speedup_1000 = by_key[("1000", "Baseline")]["seconds"] / by_key[("1000", "Entry")]["seconds"]
    speedup_10000 = by_key[("10000", "Baseline")]["seconds"] / by_key[("10000", "Entry")]["seconds"]
    ram_save_1000 = by_key[("1000", "Baseline")]["peak_mib"] - by_key[("1000", "Entry")]["peak_mib"]
    ram_save_10000 = by_key[("10000", "Baseline")]["peak_mib"] - by_key[("10000", "Entry")]["peak_mib"]

    lines: list[str] = [
        "=== MIRA (SHUTTLE) BENCHMARK REPORT ===",
        f"CPU: {specs['cpu']}",
        f"Physical RAM: {specs['ram_gib']} GiB",
        f"OS: {specs['os']}",
        f"Python: {specs['python']} (stdlib only)",
        "",
        "Peak Memory Methodology:",
        "Measured via Win32 psapi.GetProcessMemoryInfo (PROCESS_MEMORY_COUNTERS_EX.PeakWorkingSetSize) on isolated fresh subprocesses without tracemalloc overhead.",
        "",
        "| People | Approach | Total seconds | Peak memory in MiB | Time after one update | Checker points |",
        "| ---: | --- | ---: | ---: | ---: | ---: |",
    ]
    for r in results:
        lines.append(
            f"| {r['people']} | {r['approach']} | {r['seconds']:.3f} | {r['peak_mib']:.2f} | {r['update_str']} | {r['score']} |"
        )

    lines.extend(
        [
            "",
            "=== SPEEDUP & RAM SAVINGS ===",
            f"1,000 Speedup (Baseline / Entry): {speedup_1000:.1f}x | Peak RAM diff (Baseline - Entry): {ram_save_1000:+.2f} MiB",
            f"10,000 Speedup (Baseline / Entry): {speedup_10000:.1f}x | Peak RAM diff (Baseline - Entry): {ram_save_10000:+.2f} MiB",
            f"Secondary Python Heap Peak (tracemalloc on Entry): 1,000 = {tm_1000:.2f} MiB | 10,000 = {tm_10000:.2f} MiB",
            "",
            "=== TIME AFTER ONE UPDATE (DETAILS) ===",
            f"Baseline 1,000 (reload + scan 1 question): {base_upd_1000:.3f} s (full-batch re-run: {by_key[('1000', 'Baseline')]['seconds']:.3f} s)",
            f"Baseline 10,000 (reload + scan 1 question): {base_upd_10000:.3f} s (full-batch re-run: {by_key[('10000', 'Baseline')]['seconds']:.3f} s)",
            f"Entry 1,000 Scenario A (Dispatch marshal): single={entry_live_1000['disp_single_ms']:.4f} ms | 100-iter avg={entry_live_1000['disp_avg_ms']:.4f} ms | meta={entry_live_1000['disp_meta']}",
            f"Entry 1,000 Scenario B (Privacy forgot):   single={entry_live_1000['note_single_ms']:.4f} ms | 100-iter avg={entry_live_1000['note_avg_ms']:.4f} ms | meta={entry_live_1000['note_meta']}",
            f"Entry 10,000 Scenario A (Dispatch marshal): single={entry_live_10000['disp_single_ms']:.4f} ms | 100-iter avg={entry_live_10000['disp_avg_ms']:.4f} ms | meta={entry_live_10000['disp_meta']}",
            f"Entry 10,000 Scenario B (Privacy forgot):   single={entry_live_10000['note_single_ms']:.4f} ms | 100-iter avg={entry_live_10000['note_avg_ms']:.4f} ms | meta={entry_live_10000['note_meta']}",
            "",
            "=== DUPLICATE EVENT SAFETY PROOF ===",
            f"1,000: dispatch={entry_live_1000['dup_disp_id']} (bucket_len={entry_live_1000['dup_disp_len']}), mail={entry_live_1000['dup_mail_id']} (bucket_len={entry_live_1000['dup_mail_len']}) -> [DUPLICATE SAFETY TEST: PASS]",
            f"10,000: dispatch={entry_live_10000['dup_disp_id']} (bucket_len={entry_live_10000['dup_disp_len']}), mail={entry_live_10000['dup_mail_id']} (bucket_len={entry_live_10000['dup_mail_len']}) -> [DUPLICATE SAFETY TEST: PASS]",
            "",
            "=== CHECK.PY OUTPUTS ===",
        ]
    )
    for r in results:
        lines.append(f"--- {r['people']} {r['approach']} ---")
        lines.append(r["check_stdout"])

    report_text = "\n".join(lines) + "\n"
    REPORT_PATH.write_text(report_text, encoding="utf-8")
    print("\n" + report_text, flush=True)


if __name__ == "__main__":
    main()
