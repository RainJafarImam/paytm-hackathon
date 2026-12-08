import { useCallback, useEffect, useState } from 'react'
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  IndianRupee,
  RefreshCw,
  Server,
  ShieldCheck,
  Sparkles,
  XCircle,
} from 'lucide-react'

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000'

const API_PORT = (() => {
  try {
    return new URL(API_BASE_URL).port || '8000'
  } catch {
    return '8000'
  }
})()

function StatusBadge({ ok, loading, okLabel, failLabel }) {
  if (loading) {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-700 bg-slate-800/80 px-3 py-1 text-xs font-medium text-slate-300">
        <RefreshCw className="h-3.5 w-3.5 animate-spin" />
        Checking
      </span>
    )
  }

  if (ok) {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/30 bg-emerald-500/15 px-3 py-1 text-xs font-medium text-emerald-300">
        <CheckCircle2 className="h-3.5 w-3.5" />
        {okLabel}
      </span>
    )
  }

  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-rose-500/30 bg-rose-500/15 px-3 py-1 text-xs font-medium text-rose-300">
      <XCircle className="h-3.5 w-3.5" />
      {failLabel}
    </span>
  )
}

function App() {
  const [health, setHealth] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [lastChecked, setLastChecked] = useState(null)

  const fetchHealth = useCallback(async () => {
    try {
      const response = await fetch(`${API_BASE_URL}/health`)
      if (!response.ok) {
        throw new Error(`HTTP ${response.status} ${response.statusText}`)
      }
      const data = await response.json()
      return { data, error: null }
    } catch (err) {
      return {
        data: null,
        error: err instanceof Error ? err.message : 'Unable to reach backend',
      }
    }
  }, [])

  const handleRefresh = useCallback(async () => {
    setLoading(true)
    const result = await fetchHealth()
    setHealth(result.data)
    setError(result.error)
    setLastChecked(new Date().toLocaleTimeString('en-IN'))
    setLoading(false)
  }, [fetchHealth])

  useEffect(() => {
    let active = true
    fetchHealth().then((result) => {
      if (!active) return
      setHealth(result.data)
      setError(result.error)
      setLastChecked(new Date().toLocaleTimeString('en-IN'))
      setLoading(false)
    })
    return () => {
      active = false
    }
  }, [fetchHealth])

  const backendConnected = health?.status === 'ok'
  const geminiKeyLoaded = Boolean(health?.gemini_key_loaded)

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <div className="mx-auto flex max-w-4xl flex-col gap-6 px-6 py-12">
        <header className="flex flex-col justify-between gap-4 rounded-2xl border border-slate-800 bg-slate-900/70 p-6 sm:flex-row sm:items-center">
          <div className="flex items-center gap-4">
            <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-sky-500/15 text-sky-400 ring-1 ring-sky-500/30">
              <IndianRupee className="h-6 w-6" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-xl font-semibold tracking-tight text-white">
                  Paytm FinTech Hackathon
                </h1>
                <span className="rounded-md bg-sky-500/15 px-2 py-0.5 text-xs font-medium text-sky-300 ring-1 ring-sky-500/25">
                  Starter
                </span>
              </div>
              <p className="mt-1 text-sm text-slate-400">
                System readiness dashboard for FastAPI, Gemini AI, and Firebase.
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={handleRefresh}
            disabled={loading}
            className="inline-flex items-center justify-center gap-2 rounded-xl bg-sky-500 px-4 py-2.5 text-sm font-medium text-slate-950 transition hover:bg-sky-400 disabled:cursor-not-allowed disabled:opacity-60"
          >
            <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} />
            Refresh Status
          </button>
        </header>

        <section className="grid gap-4 sm:grid-cols-2">
          <div className="rounded-2xl border border-slate-800 bg-slate-900/60 p-6">
            <div className="flex items-start justify-between gap-3">
              <div className="flex items-center gap-3">
                <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-slate-800 text-sky-400">
                  <Server className="h-5 w-5" />
                </div>
                <div>
                  <h2 className="text-base font-medium text-white">
                    FastAPI Backend
                  </h2>
                  <p className="text-xs text-slate-400">
                    {API_BASE_URL}/health
                  </p>
                </div>
              </div>
              <StatusBadge
                ok={backendConnected}
                loading={loading}
                okLabel="Connected"
                failLabel="Offline"
              />
            </div>

            <div className="mt-5 flex items-center justify-between border-t border-slate-800/80 pt-4 text-xs text-slate-400">
              <span className="inline-flex items-center gap-1.5">
                <Activity className="h-3.5 w-3.5 text-slate-500" />
                Service health check
              </span>
              <span className="font-mono text-slate-300">
                {backendConnected ? 'status: ok' : 'status: unreachable'}
              </span>
            </div>
          </div>

          <div className="rounded-2xl border border-slate-800 bg-slate-900/60 p-6">
            <div className="flex items-start justify-between gap-3">
              <div className="flex items-center gap-3">
                <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-slate-800 text-amber-400">
                  <Sparkles className="h-5 w-5" />
                </div>
                <div>
                  <h2 className="text-base font-medium text-white">
                    Gemini API Key
                  </h2>
                  <p className="text-xs text-slate-400">
                    Root .env credential check
                  </p>
                </div>
              </div>
              <StatusBadge
                ok={geminiKeyLoaded}
                loading={loading}
                okLabel="Loaded"
                failLabel="Missing"
              />
            </div>

            <div className="mt-5 flex items-center justify-between border-t border-slate-800/80 pt-4 text-xs text-slate-400">
              <span className="inline-flex items-center gap-1.5">
                <ShieldCheck className="h-3.5 w-3.5 text-slate-500" />
                google-genai SDK
              </span>
              <span className="font-mono text-slate-300">
                {geminiKeyLoaded ? 'GEMINI_API_KEY set' : 'Not detected'}
              </span>
            </div>
          </div>
        </section>

        {error && (
          <div className="flex items-start gap-3 rounded-2xl border border-amber-500/30 bg-amber-500/10 p-4 text-sm text-amber-200">
            <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-amber-400" />
            <div>
              <p className="font-medium">Backend connection failed ({error})</p>
              <p className="mt-1 text-xs text-amber-200/80">
                Start the FastAPI server with{' '}
                <code className="rounded bg-slate-900/80 px-1.5 py-0.5 font-mono text-amber-100">
                  backend\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload --port {API_PORT}
                </code>{' '}
                from the repository root and click Refresh Status.
              </p>
            </div>
          </div>
        )}

        <footer className="flex flex-wrap items-center justify-between gap-2 px-1 text-xs text-slate-500">
          <span>
            API Base URL: <code className="text-slate-400">{API_BASE_URL}</code>
          </span>
          <span>
            Last checked: {lastChecked ? lastChecked : 'Pending...'}
          </span>
        </footer>
      </div>
    </div>
  )
}

export default App
