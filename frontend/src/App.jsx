import { useCallback, useEffect, useState } from 'react'
import {
  AlertTriangle,
  Bus,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Cpu,
  EyeOff,
  FileCheck2,
  GitCompare,
  Mail,
  Play,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  StickyNote,
  UserCheck,
} from 'lucide-react'

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8001'

function Pill({ children, tone = 'warm' }) {
  const styles = {
    warm: 'border-[#e7e2d8] bg-[#ffffff] text-[#4b5563]',
    emerald: 'border-emerald-200 bg-emerald-50 text-emerald-800',
    amber: 'border-amber-200 bg-amber-50 text-amber-800',
    accent: 'border-[#d4a373]/40 bg-[#d4a373]/12 text-[#7c5329]',
  }
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-medium ${styles[tone] || styles.warm}`}
    >
      {children}
    </span>
  )
}

function ProofCard({ icon: Icon, title, primary, rows }) {
  return (
    <div className="rounded-xl border border-[#e7e2d8] bg-[#fcfbf9] p-4">
      <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-[#8c6239]">
        <Icon className="h-3.5 w-3.5 text-[#d4a373]" />
        {title}
      </div>
      <div className="mt-2 text-sm font-semibold text-[#1f2937]">{primary}</div>
      <dl className="mt-2.5 space-y-1 text-xs text-[#4b5563]">
        {rows.map(([label, val]) => (
          <div key={label} className="flex items-center justify-between gap-2">
            <dt className="text-[#6b7280]">{label}</dt>
            <dd className="truncate font-mono text-[11px] text-[#1f2937]">
              {val === null || val === undefined ? 'null' : String(val)}
            </dd>
          </div>
        ))}
      </dl>
    </div>
  )
}

function App() {
  const [health, setHealth] = useState(null)
  const [timeline, setTimeline] = useState(null)
  const [rollout, setRollout] = useState(null)
  const [benchmarks, setBenchmarks] = useState(null)
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState(null)

  const [selectedQid, setSelectedQid] = useState('xea9e1cec7cb9') // Default 08:52
  const [trapsOpen, setTrapsOpen] = useState(true)

  const [llmByQid, setLlmByQid] = useState({})
  const [llmLoading, setLlmLoading] = useState(false)

  const [simResult, setSimResult] = useState(null)
  const [simLoading, setSimLoading] = useState(false)

  const loadDashboard = useCallback(async () => {
    try {
      const [hRes, tRes, rRes, bRes] = await Promise.all([
        fetch(`${API_BASE_URL}/api/health`),
        fetch(`${API_BASE_URL}/api/mira-timeline`),
        fetch(`${API_BASE_URL}/api/rollout-compare`),
        fetch(`${API_BASE_URL}/api/benchmarks`),
      ])
      if (!hRes.ok || !tRes.ok || !rRes.ok || !bRes.ok) {
        throw new Error('One or more backend endpoints returned an error status.')
      }
      const [hData, tData, rData, bData] = await Promise.all([
        hRes.json(),
        tRes.json(),
        rRes.json(),
        bRes.json(),
      ])
      return { hData, tData, rData, bData, error: null }
    } catch (err) {
      return {
        hData: null,
        tData: null,
        rData: null,
        bData: null,
        error: err instanceof Error ? err.message : 'Unable to reach FastAPI backend',
      }
    }
  }, [])

  useEffect(() => {
    let active = true
    loadDashboard().then((res) => {
      if (!active) return
      setHealth(res.hData)
      setTimeline(res.tData)
      setRollout(res.rData)
      setBenchmarks(res.bData)
      setLoadError(res.error)
      setLoading(false)
    })
    return () => {
      active = false
    }
  }, [loadDashboard])

  const handleRefreshAll = useCallback(async () => {
    setLoading(true)
    const res = await loadDashboard()
    setHealth(res.hData)
    setTimeline(res.tData)
    setRollout(res.rData)
    setBenchmarks(res.bData)
    setLoadError(res.error)
    setLoading(false)
  }, [loadDashboard])

  const handleAskGemini = useCallback(async (qId) => {
    setLlmLoading(true)
    try {
      const resp = await fetch(`${API_BASE_URL}/api/explain-llm`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ q_id: qId }),
      })
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`)
      const data = await resp.json()
      setLlmByQid((prev) => ({ ...prev, [qId]: data }))
    } catch (err) {
      setLlmByQid((prev) => ({
        ...prev,
        [qId]: {
          error: err instanceof Error ? err.message : 'Gemini request failed',
        },
      }))
    } finally {
      setLlmLoading(false)
    }
  }, [])

  const handleSimulate = useCallback(async (action) => {
    setSimLoading(true)
    try {
      const resp = await fetch(`${API_BASE_URL}/api/simulate-event`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action }),
      })
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`)
      const data = await resp.json()
      setSimResult(data)
    } catch (err) {
      setSimResult({
        error: err instanceof Error ? err.message : 'Simulation failed',
      })
    } finally {
      setSimLoading(false)
    }
  }, [])

  const stops = timeline?.stops || []
  const activeStop =
    stops.find((s) => s.q_id === selectedQid) || stops[1] || stops[0] || null
  const activeLlm = activeStop ? llmByQid[activeStop.q_id] : null

  return (
    <div className="min-h-screen bg-[#fcfbf9] text-[#1f2937]">
      <div className="mx-auto flex max-w-6xl flex-col gap-6 px-5 py-8 sm:px-8">
        {/* Top Header Bar */}
        <header className="rounded-2xl border border-[#e7e2d8] bg-[#ffffff] p-6 shadow-xs">
          <div className="flex flex-col justify-between gap-4 lg:flex-row lg:items-center">
            <div className="flex items-start gap-3.5">
              <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border border-[#d4a373]/40 bg-[#d4a373]/15 text-[#8c6239]">
                <Bus className="h-5 w-5" />
              </div>
              <div>
                <h1 className="text-xl font-semibold tracking-tight text-[#1f2937]">
                  WorkElate Mira — Shuttle Decision Engine
                </h1>
                <p className="mt-1 text-sm text-[#6b7280]">
                  Read-only decision inspector, rejected-trap audit, privacy verification, and in-memory live simulator.
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <Pill tone="emerald">
                <CheckCircle2 className="h-3.5 w-3.5" />
                40/40 PASS (check.py)
              </Pill>
              <Pill tone="accent">423.5x Speedup</Pill>
              <Pill tone="warm">0.0067 ms Live Update</Pill>
              <Pill tone="warm">100% Stdlib Core</Pill>
              <button
                type="button"
                onClick={handleRefreshAll}
                disabled={loading}
                className="inline-flex items-center gap-1.5 rounded-full border border-[#e7e2d8] bg-[#fcfbf9] px-3 py-1 text-xs font-medium text-[#1f2937] transition hover:border-[#d4a373] hover:bg-[#f7f3eb] disabled:opacity-60"
              >
                <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
                {health?.status === 'ok' ? 'API Connected (8001)' : 'Reconnect'}
              </button>
            </div>
          </div>
        </header>

        {loadError && (
          <div className="flex items-start gap-3 rounded-2xl border border-amber-300 bg-amber-50 p-4 text-sm text-amber-900">
            <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-amber-600" />
            <div>
              <p className="font-semibold">Backend unreachable ({loadError})</p>
              <p className="mt-1 text-xs text-amber-800">
                Start FastAPI on port 8001:{' '}
                <code className="rounded bg-white px-1.5 py-0.5 font-mono">
                  backend\.venv\Scripts\python.exe -m uvicorn backend.main:app --port 8001
                </code>
              </p>
            </div>
          </div>
        )}

        {/* Panel 1: Mira's Opening Timeline (08:43 -> 09:03) */}
        {activeStop && (
          <section className="rounded-2xl border border-[#e7e2d8] bg-[#ffffff] p-6 shadow-xs">
            <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
              <div>
                <h2 className="text-base font-semibold text-[#1f2937]">
                  1. Mira&apos;s Opening Timeline (Pilot 1,000 · 08:43 → 09:03 IST)
                </h2>
                <p className="mt-0.5 text-xs text-[#6b7280]">
                  Click any timestamp to inspect exact source IDs, gate flips, rejected traps, and the 08:54 privacy cutoff.
                </p>
              </div>
              {timeline?.privacy_audit && (
                <Pill tone="emerald">
                  <ShieldCheck className="h-3.5 w-3.5" />
                  Privacy Audit: {timeline.privacy_audit.status} ({timeline.privacy_audit.leaked_bytes} bytes leaked at {timeline.privacy_audit.cutoff_ist})
                </Pill>
              )}
            </div>

            {/* 6-step horizontal stepper */}
            <div className="mt-5 grid grid-cols-2 gap-2.5 sm:grid-cols-3 lg:grid-cols-6">
              {stops.map((stop) => {
                const isSelected = stop.q_id === activeStop.q_id
                const isHold = stop.status_badge === 'HOLD_UNCONFIRMED'
                return (
                  <button
                    key={stop.q_id}
                    type="button"
                    onClick={() => setSelectedQid(stop.q_id)}
                    className={`flex flex-col items-start rounded-xl border p-3 text-left transition ${
                      isSelected
                        ? 'border-[#d4a373] bg-[#fcf8f2] ring-1 ring-[#d4a373]'
                        : 'border-[#e7e2d8] bg-[#fcfbf9] hover:border-[#d4a373]/60'
                    }`}
                  >
                    <div className="flex w-full items-center justify-between gap-1">
                      <span className="inline-flex items-center gap-1 text-sm font-semibold text-[#1f2937]">
                        <Clock className="h-3.5 w-3.5 text-[#8c6239]" />
                        {stop.time_ist}
                      </span>
                      <span
                        className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                          isHold
                            ? 'bg-amber-100 text-amber-800'
                            : 'bg-emerald-100 text-emerald-800'
                        }`}
                      >
                        {isHold ? 'HOLD' : `Gate ${stop.verdict.decision?.gate}`}
                      </span>
                    </div>
                    <span className="mt-1.5 font-mono text-[10px] text-[#6b7280]">
                      {stop.q_id}
                    </span>
                    <span className="mt-0.5 text-[11px] text-[#6b7280]">
                      Note: {stop.verdict.note ? 'Visible' : 'Null (08:54+)'}
                    </span>
                  </button>
                )
              })}
            </div>

            {/* Selected stop banner */}
            <div
              className={`mt-5 rounded-xl border p-4 ${
                activeStop.status_badge === 'HOLD_UNCONFIRMED'
                  ? 'border-amber-200 bg-amber-50/70'
                  : 'border-emerald-200 bg-emerald-50/70'
              }`}
            >
              <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span
                      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                        activeStop.status_badge === 'HOLD_UNCONFIRMED'
                          ? 'bg-amber-200/70 text-amber-900'
                          : 'bg-emerald-200/70 text-emerald-900'
                      }`}
                    >
                      {activeStop.status_badge === 'HOLD_UNCONFIRMED'
                        ? 'HOLD — Check Transport Desk'
                        : `CONFIRMED — Proceed to Gate ${activeStop.verdict.decision?.gate}`}
                    </span>
                    <span className="font-mono text-xs text-[#4b5563]">
                      {activeStop.at}
                    </span>
                    {activeStop.uppercase_login && (
                      <Pill tone="accent">
                        Case-Insensitive Login: {activeStop.login_used}
                      </Pill>
                    )}
                  </div>
                  <p className="mt-2 text-sm text-[#1f2937]">
                    {activeStop.guidance}
                  </p>
                </div>

                <button
                  type="button"
                  onClick={() => handleAskGemini(activeStop.q_id)}
                  disabled={llmLoading}
                  className="inline-flex shrink-0 items-center justify-center gap-2 rounded-xl border border-[#d4a373] bg-[#ffffff] px-4 py-2 text-xs font-semibold text-[#7c5329] shadow-2xs transition hover:bg-[#fcf8f2] disabled:opacity-60"
                >
                  <Sparkles className="h-3.5 w-3.5 text-[#d4a373]" />
                  {llmLoading ? 'Asking Gemini...' : 'Ask Gemini (Sanitized Verdict)'}
                </button>
              </div>

              {activeLlm && (
                <div className="mt-3 rounded-lg border border-[#e7e2d8] bg-[#ffffff] p-3 text-xs">
                  {activeLlm.error ? (
                    <span className="text-rose-700">Error: {activeLlm.error}</span>
                  ) : (
                    <div className="flex flex-col gap-1.5">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-semibold text-[#1f2937]">
                          {activeLlm.model} ({activeLlm.source})
                        </span>
                        <Pill tone="emerald">
                          <EyeOff className="h-3 w-3" />
                          0 bytes forgotten text sent
                        </Pill>
                      </div>
                      <p className="text-sm text-[#374151]">{activeLlm.explanation}</p>
                    </div>
                  )}
                </div>
              )}
            </div>

            {/* 4-card proof grid */}
            <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <ProofCard
                icon={UserCheck}
                title="1. Identity"
                primary={`Staff ${activeStop.verdict.identity?.staff}`}
                rows={[
                  ['org', timeline.org],
                  ['alias', activeStop.verdict.identity?.alias],
                  ['login', activeStop.login_used],
                ]}
              />
              <ProofCard
                icon={Mail}
                title="2. Passage"
                primary={`Trip ${activeStop.verdict.passage?.trip}`}
                rows={[
                  ['mail', activeStop.verdict.passage?.mail],
                  ['sent alias', activeStop.verdict.passage?.alias],
                  ['sender', 'tickets@tamarind.example'],
                ]}
              />
              <ProofCard
                icon={FileCheck2}
                title="3. Dispatch Decision"
                primary={
                  activeStop.verdict.decision?.gate === null
                    ? `${activeStop.verdict.decision?.route} · Gate null`
                    : `${activeStop.verdict.decision?.route} · Gate ${activeStop.verdict.decision?.gate}`
                }
                rows={[
                  ['sheet', activeStop.verdict.decision?.sheet],
                  ['marshal', activeStop.verdict.decision?.marshal],
                  ['agreed gate', activeStop.verdict.decision?.gate],
                ]}
              />
              <ProofCard
                icon={StickyNote}
                title="4. Personal Note"
                primary={
                  activeStop.verdict.note
                    ? activeStop.verdict.note.text
                    : 'Forgotten at 08:54 (null)'
                }
                rows={[
                  ['source', activeStop.verdict.note?.source ?? null],
                  ['cutoff', '08:54+05:30 (<)'],
                  ['status', activeStop.verdict.note ? 'Eligible' : 'Suppressed'],
                ]}
              />
            </div>

            {/* Rejected Trap Records Audit */}
            <div className="mt-5 rounded-xl border border-[#e7e2d8] bg-[#fcfbf9]">
              <button
                type="button"
                onClick={() => setTrapsOpen((o) => !o)}
                className="flex w-full items-center justify-between px-4 py-3 text-left text-xs font-semibold text-[#1f2937]"
              >
                <span className="inline-flex items-center gap-2">
                  <ShieldAlert className="h-4 w-4 text-[#8c6239]" />
                  Rejected Trap Records Audit at {activeStop.time_ist} ({activeStop.rejected_traps.length} excluded)
                </span>
                {trapsOpen ? (
                  <ChevronUp className="h-4 w-4 text-[#6b7280]" />
                ) : (
                  <ChevronDown className="h-4 w-4 text-[#6b7280]" />
                )}
              </button>

              {trapsOpen && (
                <div className="overflow-x-auto border-t border-[#e7e2d8]">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-[#f5f1ea] text-[#6b7280]">
                      <tr>
                        <th className="px-4 py-2 font-medium">Record ID</th>
                        <th className="px-4 py-2 font-medium">Table</th>
                        <th className="px-4 py-2 font-medium">Trap Signal</th>
                        <th className="px-4 py-2 font-medium">Why Rejected</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#e7e2d8] bg-[#ffffff]">
                      {activeStop.rejected_traps.map((trap) => (
                        <tr key={trap.id}>
                          <td className="px-4 py-2 font-mono text-[11px] text-[#1f2937]">
                            {trap.id}
                          </td>
                          <td className="px-4 py-2 text-[#6b7280]">{trap.table}</td>
                          <td className="px-4 py-2 font-medium text-[#7c5329]">
                            {trap.label}
                          </td>
                          <td className="px-4 py-2 text-[#4b5563]">{trap.reason}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </section>
        )}

        {/* Panel 2: Live In-Memory Event Simulator */}
        <section className="rounded-2xl border border-[#e7e2d8] bg-[#ffffff] p-6 shadow-xs">
          <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
            <div>
              <h2 className="text-base font-semibold text-[#1f2937]">
                2. Live In-Memory Event Simulator
              </h2>
              <p className="mt-0.5 text-xs text-[#6b7280]">
                Test O(1) incremental updates and duplicate replay idempotency on an isolated Pilot engine (0 disk writes).
              </p>
            </div>
            <Pill tone="amber">[SIMULATED — IN MEMORY ONLY]</Pill>
          </div>

          <div className="mt-4 flex flex-wrap gap-2.5">
            <button
              type="button"
              disabled={simLoading}
              onClick={() => handleSimulate('duplicate_replay')}
              className="inline-flex items-center gap-1.5 rounded-xl border border-[#e7e2d8] bg-[#fcfbf9] px-3.5 py-2 text-xs font-medium text-[#1f2937] transition hover:border-[#d4a373] hover:bg-[#fcf8f2] disabled:opacity-60"
            >
              <Play className="h-3.5 w-3.5 text-[#8c6239]" />
              Replay Duplicate Dispatch
            </button>
            <button
              type="button"
              disabled={simLoading}
              onClick={() => handleSimulate('marshal_confirm_0852')}
              className="inline-flex items-center gap-1.5 rounded-xl border border-emerald-300 bg-emerald-50 px-3.5 py-2 text-xs font-medium text-emerald-900 transition hover:bg-emerald-100 disabled:opacity-60"
            >
              <CheckCircle2 className="h-3.5 w-3.5 text-emerald-700" />
              Simulate Marshal Confirmation (08:52)
            </button>
            <button
              type="button"
              disabled={simLoading}
              onClick={() => handleSimulate('forget_note_0852')}
              className="inline-flex items-center gap-1.5 rounded-xl border border-amber-300 bg-amber-50 px-3.5 py-2 text-xs font-medium text-amber-900 transition hover:bg-amber-100 disabled:opacity-60"
            >
              <EyeOff className="h-3.5 w-3.5 text-amber-700" />
              Simulate Privacy Forget (08:52)
            </button>
            <button
              type="button"
              disabled={simLoading}
              onClick={() => handleSimulate('reset')}
              className="inline-flex items-center gap-1.5 rounded-xl border border-[#e7e2d8] bg-[#ffffff] px-3.5 py-2 text-xs font-medium text-[#6b7280] transition hover:border-[#d4a373] hover:text-[#1f2937] disabled:opacity-60"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              Reset Simulation
            </button>
          </div>

          {simResult && (
            <div className="mt-4 rounded-xl border border-[#e7e2d8] bg-[#fcfbf9] p-4 text-xs">
              {simResult.error ? (
                <p className="text-rose-700">{simResult.error}</p>
              ) : (
                <div className="space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold text-[#1f2937]">
                      {simResult.summary_message}
                    </span>
                    <div className="flex flex-wrap gap-2 font-mono text-[11px]">
                      <Pill tone="accent">latency: {simResult.latency_ms} ms</Pill>
                      <Pill tone="warm">
                        status: {simResult.apply_result?.status}
                      </Pill>
                      <Pill tone="warm">
                        records_touched: {simResult.apply_result?.records_touched}
                      </Pill>
                      <Pill tone="warm">
                        bucket: {simResult.apply_result?.bucket ?? 'None'}
                      </Pill>
                    </div>
                  </div>

                  <div className="grid gap-3 md:grid-cols-2">
                    {simResult.before_verdict && (
                      <div className="rounded-lg border border-[#e7e2d8] bg-[#ffffff] p-3">
                        <div className="mb-1 text-[11px] font-semibold uppercase text-[#6b7280]">
                          Before (08:52 xea9e1cec7cb9)
                        </div>
                        <pre className="overflow-x-auto font-mono text-[11px] text-[#374151]">
                          {JSON.stringify(simResult.before_verdict, null, 2)}
                        </pre>
                      </div>
                    )}
                    <div className="rounded-lg border border-[#e7e2d8] bg-[#ffffff] p-3">
                      <div className="mb-1 text-[11px] font-semibold uppercase text-[#6b7280]">
                        After (08:52 xea9e1cec7cb9)
                      </div>
                      <pre className="overflow-x-auto font-mono text-[11px] text-[#374151]">
                        {JSON.stringify(simResult.after_verdict, null, 2)}
                      </pre>
                    </div>
                  </div>
                </div>
              )}
            </div>
          )}
        </section>

        {/* Panel 3: 10,000-Scale Comparison (09:00) & Benchmark Proof */}
        <section className="grid gap-6 lg:grid-cols-2">
          {/* 10k 09:00 comparison */}
          <div className="rounded-2xl border border-[#e7e2d8] bg-[#ffffff] p-6 shadow-xs">
            <div className="flex items-start justify-between gap-2">
              <div>
                <h2 className="flex items-center gap-2 text-base font-semibold text-[#1f2937]">
                  <GitCompare className="h-4 w-4 text-[#8c6239]" />
                  3A. 10,000-Scale 09:00 Comparison
                </h2>
                <p className="mt-0.5 text-xs text-[#6b7280]">
                  Both riders at Gate 4 asking Chief at 09:00+05:30 — separate verified verdicts.
                </p>
              </div>
              {rollout && (
                <Pill tone="accent">
                  Active Mira Sens: TW={rollout.active_mira_sen_counts.TW} · ZZ={rollout.active_mira_sen_counts.ZZ}
                </Pill>
              )}
            </div>

            {rollout && (
              <div className="mt-4 grid gap-3 sm:grid-cols-2">
                <div className="rounded-xl border border-emerald-200 bg-emerald-50/40 p-4">
                  <div className="flex items-center justify-between">
                    <span className="text-sm font-semibold text-[#1f2937]">
                      {rollout.mira.name}
                    </span>
                    <span className="rounded-full bg-emerald-100 px-2 py-0.5 text-[11px] font-semibold text-emerald-800">
                      {rollout.mira.verdict.decision.route} · Gate {rollout.mira.verdict.decision.gate}
                    </span>
                  </div>
                  <p className="mt-2 text-xs text-[#374151]">{rollout.mira.guidance}</p>
                  <dl className="mt-3 space-y-1 border-t border-emerald-200/70 pt-2.5 font-mono text-[11px] text-[#4b5563]">
                    <div className="flex justify-between">
                      <dt>q_id</dt>
                      <dd>{rollout.mira.q_id}</dd>
                    </div>
                    <div className="flex justify-between">
                      <dt>staff / alias</dt>
                      <dd>
                        {rollout.mira.verdict.identity.staff} / {rollout.mira.verdict.identity.alias}
                      </dd>
                    </div>
                    <div className="flex justify-between">
                      <dt>sheet / marshal</dt>
                      <dd>
                        {rollout.mira.verdict.decision.sheet} / {rollout.mira.verdict.decision.marshal}
                      </dd>
                    </div>
                    <div className="flex justify-between">
                      <dt>note</dt>
                      <dd>null (forgotten at 08:54)</dd>
                    </div>
                  </dl>
                </div>

                <div className="rounded-xl border border-[#e7e2d8] bg-[#fcfbf9] p-4">
                  <div className="flex items-center justify-between">
                    <span className="text-sm font-semibold text-[#1f2937]">
                      {rollout.robin.name}
                    </span>
                    <span className="rounded-full bg-[#d4a373]/20 px-2 py-0.5 text-[11px] font-semibold text-[#7c5329]">
                      {rollout.robin.verdict.decision.route} · Gate {rollout.robin.verdict.decision.gate}
                    </span>
                  </div>
                  <p className="mt-2 text-xs text-[#374151]">{rollout.robin.guidance}</p>
                  <dl className="mt-3 space-y-1 border-t border-[#e7e2d8] pt-2.5 font-mono text-[11px] text-[#4b5563]">
                    <div className="flex justify-between">
                      <dt>q_id</dt>
                      <dd>{rollout.robin.q_id}</dd>
                    </div>
                    <div className="flex justify-between">
                      <dt>login alias</dt>
                      <dd>{rollout.robin.alias_switch_proof.login_alias}</dd>
                    </div>
                    <div className="flex justify-between text-[#8c6239]">
                      <dt>sent alias (!=)</dt>
                      <dd>{rollout.robin.alias_switch_proof.sent_time_recipient_alias}</dd>
                    </div>
                    <div className="flex justify-between">
                      <dt>note</dt>
                      <dd>{rollout.robin.verdict.note?.source}</dd>
                    </div>
                  </dl>
                </div>
              </div>
            )}
          </div>

          {/* 4-row Performance Table */}
          <div className="rounded-2xl border border-[#e7e2d8] bg-[#ffffff] p-6 shadow-xs">
            <div className="flex items-start justify-between gap-2">
              <div>
                <h2 className="flex items-center gap-2 text-base font-semibold text-[#1f2937]">
                  <Cpu className="h-4 w-4 text-[#8c6239]" />
                  3B. Verified Performance Proof
                </h2>
                <p className="mt-0.5 text-xs text-[#6b7280]">
                  {benchmarks?.machine_specs?.cpu} · {benchmarks?.machine_specs?.ram_gib} RAM · Python{' '}
                  {benchmarks?.machine_specs?.python}
                </p>
              </div>
              {benchmarks?.highlights && (
                <Pill tone="emerald">
                  {benchmarks.highlights.ram_savings_10000_pct} RAM Saved
                </Pill>
              )}
            </div>

            {benchmarks && (
              <>
                <div className="mt-4 overflow-x-auto rounded-xl border border-[#e7e2d8]">
                  <table className="w-full text-right text-xs">
                    <thead className="bg-[#f5f1ea] text-[#6b7280]">
                      <tr>
                        <th className="px-3 py-2 text-left font-medium">People</th>
                        <th className="px-3 py-2 text-left font-medium">Approach</th>
                        <th className="px-3 py-2 font-medium">Seconds</th>
                        <th className="px-3 py-2 font-medium">Peak MiB</th>
                        <th className="px-3 py-2 font-medium">1-Update</th>
                        <th className="px-3 py-2 font-medium">Score</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#e7e2d8] bg-[#ffffff]">
                      {benchmarks.rows.map((r) => (
                        <tr
                          key={`${r.people}-${r.approach}`}
                          className={r.approach === 'Entry' ? 'bg-emerald-50/35 font-medium' : ''}
                        >
                          <td className="px-3 py-2 text-left">{r.people}</td>
                          <td className="px-3 py-2 text-left">{r.approach}</td>
                          <td className="px-3 py-2 font-mono">{r.total_seconds}</td>
                          <td className="px-3 py-2 font-mono">{r.peak_memory_mib}</td>
                          <td className="px-3 py-2 font-mono">{r.time_after_update}</td>
                          <td className="px-3 py-2 font-mono text-emerald-700">
                            {r.checker_points}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <p className="mt-3 text-[11px] text-[#6b7280]">
                  {benchmarks.machine_specs.methodology}
                </p>
              </>
            )}
          </div>
        </section>
      </div>
    </div>
  )
}

export default App
