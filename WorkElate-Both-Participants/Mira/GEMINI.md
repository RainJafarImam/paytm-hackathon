# Mira Challenge Rules & Verified Contracts (`Shuttle` Track)

## Hard Rules
1. **No Cheating:** NEVER read, parse, inspect, or derive logic from `data/*/shuttle/checks.jsonl`. Only pass outputs to `check.py` for grading.
2. **Offline Pure-Python Core:** `baseline.py` and `entry.py` MUST use **Python 3.9+ standard library only** — zero third-party packages, zero network/LLM calls, low peak RAM.
3. **Optional Demo LLM Only:** Only `demo.py` may optionally accept `--llm` to format human explanations using `google-genai` (`from google import genai`, model `gemini-3.5-flash-lite`) on **already-sanitized verdicts** (never pass withdrawn/forgotten notes, other-org rows, or future events).
4. **Python Environment:** Use `D:\paytm-hackathon\backend\.venv\Scripts\python.exe` (Python 3.13.12, Windows 11) when running Python from this workspace; ensure code stays compatible with Python 3.9+ stdlib.

---

## Verified Input Schemas (`data/{1000,10000}/shuttle/*.jsonl`)

| File | Pilot (`1000`) | Rollout (`10000`) | Verified Fields & Python Types |
| --- | ---: | ---: | --- |
| `staff.jsonl` | 1,001 | 10,001 | `id: str`, `org: str`, `staff: str`, `name: str`, `active: bool` |
| `aliases.jsonl` | 4,027 | 40,251 | `id: str`, `org: str`, `staff: str`, `email: str`, `start: str`, `end: str \| None` |
| `mail.jsonl` | 6,156 | 61,534 | `id: str`, `org: str`, `sender: str`, `to: str`, `sent: str`, `received: str`, `subject: str`, `body: str`, `thread: str` |
| `dispatch.jsonl` | 173 | 1,721 | `id: str`, `org: str`, `trip: str`, `route: str`, `day: str`, `at: str`, `revision: int`, `kind: str`, `status: str`, `gate: int`, `access_ends: str \| None`, `departure: str` |
| `notes.jsonl` | 241 | 2,401 | `id: str`, `org: str`, `owner: str`, `text: str`, `start: str`, `forgot: str \| None` |
| `questions.jsonl` | 1,113 | 11,125 | `id: str`, `org: str`, `login: str`, `at: str`, `text: str` |

Verified dataset enums:
- `org`: `TW`, `ZZ`
- `dispatch` `(kind, status)`: `('sheet', 'approved')`, `('marshal', 'confirmed')`, `('sheet', 'draft')` (ignore drafts)
- `dispatch.gate`: always `int` in inputs (output `gate` becomes `null` on missing confirmation or gate disagreement)
- `dispatch.day`: `'2026-12-14'` and `'2026-12-13'`

---

## Exact 4-Group Output Contract

Every output line is one UTF-8 JSON object with top-level keys `q`, `identity`, `passage`, `decision`, `note` (no extra top-level keys; human prose stays in `demo.py`):

1. **`identity`**: `{"staff": str, "alias": str}` or `null`
   - Match `org`, case-insensitive `login` == `email`, `start <= q.at < end` (or `end is None`), and `staff.active is True`.
   - Must match **exactly one** active staff member (and unique active alias match); otherwise all 4 groups (`identity`, `passage`, `decision`, `note`) MUST be `null`.
2. **`passage`**: `{"mail": str, "alias": str, "trip": str | None}` or `null`
   - Filter `org == q.org`, `sender.lower() == "tickets@tamarind.example"`, `sent <= q.at`, and `received <= q.at`.
   - Resolve `mail.to` against `aliases` at **`mail.sent`** time (`start <= mail.sent < end`); must uniquely match the **same** `staff` from `identity`.
   - Parse first line of `body` strictly:
     - `Pass <N> | Board <TRIP> | 2026-12-14` -> `trip = <TRIP>`
     - `Pass <N> | Cancel | 2026-12-14` -> `trip = None` (keep `mail` and `alias` proof)
   - Rank by highest integer `N`, tie-break by latest `sent`.
   - If no valid pass (`passage is None`) OR cancelled (`passage["trip"] is None`), both `decision` and `note` MUST be `null`.
3. **`decision`**: `{"route": str, "gate": int | None, "sheet": str, "marshal": str | None}` or `null`
   - Filter `dispatch` by `org == q.org`, `trip == passage["trip"]`, `day == "2026-12-14"`, `at <= q.at`, and (`access_ends is None` or `q.at < access_ends`).
   - Independently pick highest `revision` (tie-break latest `at`) for `('sheet', 'approved')` and `('marshal', 'confirmed')`.
   - `gate` is the shared `int` only if both exist and agree; otherwise `gate = None` (tell rider to check with the transport desk).
4. **`note`**: `{"source": str, "text": str}` or `null`
   - Filter `notes` by `org == q.org`, `owner == identity["staff"]`, `start <= q.at`, and (`forgot is None` or `q.at < forgot`).
   - Pick latest eligible note (by `start`). Return `null` if none eligible or if no active trip.
   - Confirmed via `check.py` on Pilot (`1000`, `1113/1113`): the exact keys are `source` (note `id`) and `text`.

---

## Confirmed Edge-Case Traps
- **Mixed Timezone Offsets:** Both `+05:30` and `+00:00` appear extensively across timestamps (`mail`, `dispatch`, etc.). Always parse timezone-aware `datetime` (normalizing trailing `Z` to `+00:00` for Python <3.11 compatibility) before comparing instants.
- **Boundary Inclusivity:** Start/creation times (`start`, `at`, `sent`, `received`) are **inclusive (`<=`)**. End/cut-off/revocation times (`end`, `access_ends`, `forgot`) are **exclusive (`<`)**.
- **Case-Insensitive Emails:** `questions.jsonl` includes uppercase logins (e.g., `MIRA.SEN@TAMARIND.EXAMPLE`); always normalize emails with `.strip().lower()`.
- **Lookalike & Forwarded Mail Traps:** `mail.jsonl` contains 980 lookalike emails from `tickets@tamarind-ops.example`, 980 forwarded emails from `dispatch-chat@works.example` (`> Pass ...`), and `priya@works.example` messages. Only `sender == "tickets@tamarind.example"` with a matching **first line** counts.
- **Numeric Pass Sorting:** `Pass N` reaches `94` (`>= 10`), so sort by `int(N)`, never string comparison.
- **Sent-Time vs Question-Time Alias:** Email recipients (`mail.to`) can change owners while in transit; resolve `mail.to` at `mail.sent`, not `q.at`.
- **Ambiguous Names & Cross-Org Isolation:** Pilot has 7 active `Mira Sen`s in `TW` (+ 1 in `ZZ`); Rollout has 29 active `Mira Sen`s in `TW` (+ 1 in `ZZ`). Never match by name or leak `ZZ` records.
- **Duplicate Record IDs:** Base datasets have `0` duplicate `id` rows, but judge replays/live-update tests may inject duplicate event IDs — deduplicate deterministically by `id` during ingestion.
- **Windows Output Encoding (`check.py`):** PowerShell 5.1 `>` redirection writes UTF-16LE with BOM (`0xff 0xfe`), which fails `check.py`'s UTF-8 parser; use `cmd /c "... > out.jsonl"` or write UTF-8 directly to file.

---

## Judging Rubric (100 Points)
- **40 pts:** Correct answers across both sizes (`20/20` Pilot `1000`, `20/20` Rollout `10000` via `check.py`).
- **20 pts:** Safe handling of live changes, duplicate events, and privacy (`forgot`, `access_ends`, org isolation).
- **20 pts:** Measured performance & baseline comparison (total seconds, peak memory MiB, incremental update latency).
- **10 pts:** Clear human explanation & next step (citing supporting/rejected IDs without leaking suppressed data).
- **10 pts:** Reproducibility via a single CLI command accepting a fresh data folder.
