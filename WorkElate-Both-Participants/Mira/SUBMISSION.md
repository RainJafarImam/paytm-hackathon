# Team submission · Will Mira catch her bus?

**Team** Rain Jafar Imam (Solo Entry)   **Members** Rain Jafar Imam

- **Track:** WorkElate — *"Will Mira catch her bus?"* (`Shuttle`)
- **Repository:** `https://github.com/RainJafarImam/paytm-hackathon` (`WorkElate-Both-Participants/Mira/`)

---

## How to reproduce the result

- **Language, version, dependencies, and setup:**
  - Tested on **Python `3.13.12`** (compatible with Python `3.9+`).
  - Core solver (`entry.py`), naive unindexed reference (`baseline.py`), benchmark suite (`benchmark.py`), and offline 5-scene walkthrough (`demo.py`) use the **Python standard library ONLY** (`0` third-party packages, `100%` offline, zero setup required).
  - Optional Gemini explainer (`demo.py --llm`) additionally uses `google-genai` (`gemini-3.5-flash-lite`) when `--llm` is explicitly passed.

- **One-command CLI for any fresh data folder (`questions.jsonl` + input tables):**
  - On Windows (`cmd`):
    ```cmd
    python entry.py <folder_path> > output.jsonl
    ```
  - Official Pilot (`1,000`) and Rollout (`10,000`) reproduction & grading commands (from `WorkElate-Both-Participants/Mira/`):
    ```cmd
    python entry.py data/1000/shuttle > pilot.jsonl
    python check.py shuttle 1000 pilot.jsonl

    python entry.py data/10000/shuttle > rollout.jsonl
    python check.py shuttle 10000 rollout.jsonl
    ```
  - *(Windows PowerShell 5.1 note: run via `cmd /c "python entry.py <folder_path> > output.jsonl"` because PowerShell 5.1 `>` writes a UTF-16LE BOM instead of UTF-8.)*

- **Interactive judge demo & optional LLM cost:**
  - Offline 5-scene walkthrough (`0` API calls, `0.949s`): `python demo.py`
  - Optional Gemini explainer: `python demo.py --llm` (`gemini-3.5-flash-lite` via `google-genai` Interactions API, reading `GEMINI_API_KEY` from `.env` or environment strictly on already-verified, privacy-filtered verdict JSON; `6` concise calls in demo).
  - **$0 / 0 external model calls** during scoring of all `12,238` Pilot + Rollout questions (`entry.py` and `baseline.py` run 100% offline).

- **Included outputs & verified checker results:**
  - Pilot (`1,000`, `pilot.jsonl`): `1113/1113 complete | 0 missing | Correct groups 4452/4452 | 20.00/20` (`PASS`, exit code `0`)
  - Rollout (`10,000`, `rollout.jsonl`): `11125/11125 complete | 0 missing | Correct groups 44500/44500 | 20.00/20` (`PASS`, exit code `0`)

---

## One decision in plain English

### Mira Sen (`mira.sen@tamarind.example`) — `08:52` → `08:53` Decision Flip & `08:54` Privacy Cutoff (`Pilot 1,000`)

1. **At `08:52+05:30` (`xea9e1cec7cb9`, `mira.sen@tamarind.example` asking *"I’m at Gate 4. Where should I go?"*):**
   - **Identity:** Resolves uniquely in `org="TW"` to active employee `U00803` via login alias `xbe4f3cfa73f6`.
   - **Passage:** Authoritative ticket email `x8856150b7694` (from `tickets@tamarind.example`, resolved to recipient alias `xbe4f3cfa73f6` at `mail.sent`) assigns `trip26344870def3`.
   - **Decision (`gate: null` — Hold):** Approved transport sheet `xbc3fdffec541` (`at=2026-12-14T08:52+05:30`, `revision=5`, `gate=7`) updates route `R017`. However, the earlier marshal confirmation `xd05aec2f7ba4` expired at `access_ends=2026-12-14T08:52+05:30` (exclusive `<`), and no new marshal confirmation is visible yet (`marshal: null`). Because sheet and marshal do not both confirm a gate, `entry.py` outputs `gate: null` and advises Mira: *Hold at your current spot and check with the transport desk before moving.*

2. **At `08:53+05:30` (`x038050d17e3f`, uppercase login `MIRA.SEN@TAMARIND.EXAMPLE`):**
   - Case-insensitive email matching resolves to the same `U00803` / `xbe4f3cfa73f6`.
   - Ground marshal confirmation `x05a9ea6c97a7` (`at=2026-12-14T03:23+00:00` = `08:53+05:30` IST, `revision=5`, `gate=7`) is now visible and agrees with approved sheet `xbc3fdffec541` on **`route: "R017"`, `gate: 7`**.
   - **Next step:** *Confirmed by both transport sheet and boarding marshal — walk from Gate 4 to Gate 7.*

3. **Concrete Rejected Trap Records (Why Tempting Records Were Excluded):**
   - **Mail `xa2bd7a888087` (`sender=priya@works.example`):** Rejected because the sender is not `tickets@tamarind.example`; informal body references to `Gate 4` never authorize boarding.
   - **Mail `xeaa7ffb7d54e` (`sender=tickets@tamarind-ops.example`) & `x56539a948361` (`sender=dispatch-chat@works.example`):** Rejected because one uses a spoofed lookalike domain (`tamarind-ops.example`) with a `Pass 15 | Board` first line, and the other is a forwarded email (`Fwd: RE: Boarding pass`) with a quoted `> Pass ...` line.
   - **Dispatch `x05a9ea6c97a7` at `08:52`:** Rejected at `08:52` as a future event (`at=08:53+05:30 > 08:52+05:30`).
   - **Dispatch `xd05aec2f7ba4` at `08:52`:** Rejected at `08:52` because `access_ends=2026-12-14T08:52+05:30` is exclusive (`08:52 < 08:52` is False).
   - **Dispatch `x9939a2907a80` (`kind="sheet"`, `status="draft"`):** Rejected because draft sheets cannot authorize movement.
   - **Staff `U00449` / Alias `x82f7595fa40a` (`org="TW"`, `name="Mira Sen"`):** Rejected despite sharing the full name `Mira Sen` because her login email (`mira.sen.e2b1255@tamarind.example`) does not match the trusted login (and `ZZ` org rows are isolated).

4. **Privacy, Duplicate Replay & Live Update Safety:**
   - **Forgotten Note Cutoff (`08:54+05:30`, `x6198492962a7`):** Personal note `xca8acd885385` has exclusive `forgot=2026-12-14T08:54+05:30`. From `08:54` onward, `note` evaluates to `null` (and is never cached across timestamps). `demo.py` verifies **`0` bytes** of the suppressed note appear in JSON output, human trace, LLM prompt, or LLM response (`[PRIVACY CHECK: PASS]`).
   - **Duplicate Event Replay:** Replaying existing records (e.g., dispatch `x98f18135cc95`, mail `x16ba2c7289cd`) into `ShuttleEngine.apply_event()` is an O(1) idempotent no-op (`status="duplicate_ignored"`, `records_touched=0`, bucket length unchanged, identical verdict).
   - **Live Single-Record Update:** Applying a simulated marshal confirmation at `08:52` or a `forgot` update in memory mutates only the single target index bucket (`gate: None -> 7` or `note -> None`), with zero disk edits and zero external messages sent.

---

## Performance

- **Machine:** `AMD Ryzen 5 5500U with Radeon Graphics`, `7.35 GiB` RAM, `Windows 11` (`10.0.26300-SP0`), Python `3.13.12` (stdlib only).
- **Baseline Description:** `baseline.py` loads each JSONL table into plain deduplicated Python lists of tuples and answers every question via unindexed linear scans (no hash-bucket dicts by email, staff, or trip), reloading from disk on single-file updates.
- **Entry Description:** `entry.py` (`ShuttleEngine`) caches parsed ISO timestamps, streams `mail.jsonl` line-by-line (discarding raw dicts, non-ticket emails, and email bodies immediately), and stores compact normalized tuples in O(1) dictionary buckets with idempotent `apply_event()` support.
- **Peak Memory Measurement:** Measured in isolated fresh subprocesses spawned via `sys._base_executable` (measuring the actual Python worker process rather than the Windows `venvlauncher.exe` stub) using Win32 `psapi.GetProcessMemoryInfo` (`PROCESS_MEMORY_COUNTERS_EX.PeakWorkingSetSize`) without `tracemalloc` overhead. *(Secondary `tracemalloc` Python-heap peak on `entry.py`: `4.52 MiB` at `1,000` and `43.65 MiB` at `10,000`.)*

| People | Approach | Total seconds | Peak memory in MiB | Time after one update | Checker points |
| ---: | --- | ---: | ---: | ---: | ---: |
| 1,000 | Baseline | 4.676 | 26.94 | 0.084 s | 20.00/20 |
| 1,000 | Entry | 0.252 | 21.78 | 0.0069 ms | 20.00/20 |
| 10,000 | Baseline | 490.365 | 131.73 | 0.797 s | 20.00/20 |
| 10,000 | Entry | 1.158 | 65.73 | 0.0067 ms | 20.00/20 |

- **Measured Speedup & Memory Gains:** At `10,000` scale, `entry.py` is **`423.5x` faster** (`490.365s` → `1.158s`) and uses **`50.1%` less peak RAM** (`131.73 MiB` → `65.73 MiB`). At `1,000` scale, `entry.py` is **`18.6x` faster** (`4.676s` → `0.252s`) with `5.16 MiB` lower peak RAM.
- **Records Re-Read After a Single Change:**
  - **Dispatch update** (e.g., marshal confirmation for `('TW', 'tripc14414d4127f', '2026-12-14')`): `ShuttleEngine` updates and re-reads **only that single trip bucket (`7` dispatch tuples)** in **`0.0067 ms`** (`~119,000x` faster than Baseline's `0.797s` full-table reload), touching `0` of the `61,534` mail rows.
  - **Personal note `forgot` update** (e.g., `('TW', 'U03492')`): `ShuttleEngine` updates and re-reads **only that rider's note bucket (`1` tuple)** in **`0.0062 ms`**.

- **What Still Fails or Needs Human Judgement:**
  1. **Sheet vs. Marshal Disagreement or Missing Confirmation (`gate: null`):** When an approved transport sheet publishes a new gate before a ground marshal confirms (such as Mira at `08:52`), automation intentionally refuses to guess; a human transport coordinator must physically verify the bay and log marshal confirmation.
  2. **Ambiguous Dual-Active Alias Overlap or Informal Ticket Changes (`identity: null` / `passage: null`):** If an HR/IT overlap leaves an email active on two staff accounts simultaneously, or a trip change was only shared verbally/in chat rather than via `tickets@tamarind.example`, a human coordinator must verify employee identity and issue an official pass before boarding.
