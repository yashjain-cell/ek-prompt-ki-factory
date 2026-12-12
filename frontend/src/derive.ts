// Pure derivations from real backend data. Nothing here invents a number: when the data isn't there, the
// result is null/empty and the UI says so.
import type { FxEvent, ModelCall, Project, Task } from './api'

// ---------------------------------------------------------------- Kanban
export const COLUMNS = ['BACKLOG', 'READY', 'IN PROGRESS', 'REVIEW', 'TESTING', 'BLOCKED', 'COMPLETED'] as const
export type Column = (typeof COLUMNS)[number]

/** null = not shown on the board (cancelled). */
export function kanbanColumn(t: Task, byId: Map<string, Task>, maxRetries: number): Column | null {
  switch (t.status) {
    case 'done': return 'COMPLETED'
    case 'cancelled': return null
    case 'review': return 'REVIEW'
    case 'blocked': return 'BLOCKED'
    case 'running': return t.role === 'tester' ? 'TESTING' : 'IN PROGRESS'
    case 'failed': return t.attempts >= maxRetries ? 'BLOCKED' : 'READY'   // retries left => it will run again
    case 'pending': {
      const deps = t.contract?.depends_on ?? []
      return deps.every((d) => byId.get(d)?.status === 'done') ? 'READY' : 'BACKLOG'
    }
    default: return 'BACKLOG'
  }
}

// ---------------------------------------------------------------- Pipeline
export const STAGES = ['REQUIREMENT', 'ANALYSIS', 'SPECIFICATION', 'PLANNING', 'DEVELOPMENT', 'INTEGRATION',
  'TESTING', 'REVIEW', 'SECURITY', 'DELIVERY'] as const
export type Stage = (typeof STAGES)[number]

const PHASE_STAGE: Record<string, Stage> = {
  IDLE: 'REQUIREMENT', ANALYZING: 'ANALYSIS', PLANNING: 'PLANNING', EXECUTING: 'DEVELOPMENT',
  INTEGRATING: 'INTEGRATION', TESTING: 'TESTING', REVIEWING: 'REVIEW', DELIVERING: 'DELIVERY',
}
/** Stages the backend has no phase for yet: shown as "not implemented", never as passed. */
export const UNIMPLEMENTED_STAGES: Stage[] = ['SPECIFICATION', 'SECURITY']

export interface PipelineState { stage: Stage | null; done: boolean; hold: string | null; terminal: string | null }

export function pipelineState(p: Pick<Project, 'status' | 'resume_phase'>): PipelineState {
  if (p.status === 'COMPLETED') return { stage: null, done: true, hold: null, terminal: null }
  if (p.status === 'PAUSED' || p.status === 'BLOCKED')
    return { stage: PHASE_STAGE[p.resume_phase ?? ''] ?? null, done: false, hold: p.status, terminal: null }
  if (p.status === 'FAILED' || p.status === 'CANCELLED') return { stage: null, done: false, hold: null, terminal: p.status }
  return { stage: PHASE_STAGE[p.status] ?? null, done: false, hold: null, terminal: null }
}

/** Where the project stopped, for FAILED/CANCELLED: the last phase it transitioned out of. */
export function lastActivePhase(events: FxEvent[]): string | null {
  for (let i = events.length - 1; i >= 0; i--) {
    const e = events[i]
    if (e.type === 'project.transition' && PHASE_STAGE[e.data.from]) return e.data.from
  }
  return null
}

// ---------------------------------------------------------------- task timing
export interface Timing { started: number | null; ended: number | null; durationS: number | null }

/** From task.transition events: first entry into running -> last terminal transition. */
export function taskTimings(events: FxEvent[]): Map<string, Timing> {
  const out = new Map<string, Timing>()
  for (const e of events) {
    if (e.type !== 'task.transition' || !e.task_id) continue
    const t = out.get(e.task_id) ?? { started: null, ended: null, durationS: null }
    if (e.data.to === 'running' && t.started === null) t.started = e.ts
    if (['done', 'failed', 'cancelled', 'blocked'].includes(e.data.to)) t.ended = e.ts
    if (e.data.to === 'running') t.ended = null
    t.durationS = t.started !== null && t.ended !== null ? t.ended - t.started : null
    out.set(e.task_id, t)
  }
  return out
}

/** Labelled estimate: mean duration of finished tasks x open tasks / concurrency. null without history. */
export function estimateRemainingS(tasks: Task[], timings: Map<string, Timing>, concurrency: number): number | null {
  const done = tasks.filter((t) => t.status === 'done').map((t) => timings.get(t.id)?.durationS).filter((d): d is number => d != null)
  const open = tasks.filter((t) => ['pending', 'running', 'review', 'failed'].includes(t.status)).length
  if (!done.length) return null
  if (!open) return 0
  return (done.reduce((a, b) => a + b, 0) / done.length) * Math.ceil(open / Math.max(1, concurrency))
}

// ---------------------------------------------------------------- human decisions
export interface Decision { kind: 'project' | 'task'; id: string; title: string; reason: string; status: string }

export function decisions(p: Project | null, tasks: Task[], maxRetries: number): Decision[] {
  const out: Decision[] = []
  if (p && (p.status === 'BLOCKED' || p.status === 'FAILED'))
    out.push({ kind: 'project', id: p.id, title: p.name, status: p.status, reason: p.error?.message ?? 'no reason recorded' })
  for (const t of tasks) {
    if ((t.status === 'failed' && t.attempts >= maxRetries) || t.status === 'blocked')
      out.push({ kind: 'task', id: t.id, title: t.title, status: t.status,
        reason: t.error?.message ?? (t.status === 'failed' ? `retries exhausted (${t.attempts}/${maxRetries})` : 'blocked') })
  }
  return out
}

// ---------------------------------------------------------------- tokens
export interface TokenTotals { input: number; output: number; actual: number; estimated: number; calls: number; mockCalls: number }

export function totals(calls: ModelCall[]): TokenTotals {
  const t: TokenTotals = { input: 0, output: 0, actual: 0, estimated: 0, calls: calls.length, mockCalls: 0 }
  for (const c of calls) {
    const n = (c.prompt_tokens ?? 0) + (c.completion_tokens ?? 0)
    t.input += c.prompt_tokens ?? 0
    t.output += c.completion_tokens ?? 0
    if (c.tokens_estimated) t.estimated += n; else t.actual += n
    if (c.mock) t.mockCalls++
  }
  return t
}

export function groupTokens(calls: ModelCall[], key: (c: ModelCall) => string | null): { key: string; tokens: number; calls: number }[] {
  const m = new Map<string, { tokens: number; calls: number }>()
  for (const c of calls) {
    const k = key(c) ?? '(none)'
    const g = m.get(k) ?? { tokens: 0, calls: 0 }
    g.tokens += (c.prompt_tokens ?? 0) + (c.completion_tokens ?? 0)
    g.calls++
    m.set(k, g)
  }
  return [...m].map(([key, v]) => ({ key, ...v })).sort((a, b) => b.tokens - a.tokens)
}

/** Tokens per time bucket; bucket size picked so the run fits in <= maxBuckets bars. */
export function overTime(calls: ModelCall[], maxBuckets = 24): { start: number; tokens: number }[] {
  if (!calls.length) return []
  const first = calls[0].ts, last = calls[calls.length - 1].ts
  const steps = [10, 30, 60, 300, 900, 3600, 4 * 3600, 86400]
  const size = steps.find((s) => (last - first) / s < maxBuckets) ?? 86400
  const out = new Map<number, number>()
  for (const c of calls) {
    const b = Math.floor(c.ts / size) * size
    out.set(b, (out.get(b) ?? 0) + (c.prompt_tokens ?? 0) + (c.completion_tokens ?? 0))
  }
  return [...out].sort((a, b) => a[0] - b[0]).map(([start, tokens]) => ({ start, tokens }))
}

// ---------------------------------------------------------------- test runs
/** Runs of the latest TESTING round, and its pass/fail test counts (null when no runner printed a summary). */
export function latestRound<T extends { round: number; kind: string; passed: number | null; failed: number | null }>(runs: T[]) {
  const round = runs.reduce((m, r) => Math.max(m, r.round), 0)
  const cur = runs.filter((r) => r.round === round)
  const tests = cur.filter((r) => r.kind === 'test' && r.passed != null)
  return {
    round, runs: cur,
    passed: tests.length ? tests.reduce((a, r) => a + (r.passed ?? 0), 0) : null,
    failed: tests.length ? tests.reduce((a, r) => a + (r.failed ?? 0), 0) : null,
  }
}

// ---------------------------------------------------------------- formatting
export const fmtNum = (n: number) => n.toLocaleString()
export const fmtTime = (ts: number | null | undefined) => (ts ? new Date(ts * 1000).toLocaleTimeString() : '—')
export function fmtDur(s: number | null | undefined) {
  if (s == null) return '—'
  if (s < 60) return `${Math.round(s)}s`
  if (s < 3600) return `${Math.floor(s / 60)}m ${Math.round(s % 60)}s`
  return `${Math.floor(s / 3600)}h ${Math.floor((s % 3600) / 60)}m`
}

export interface ReviewFinding { severity: 'critical' | 'major' | 'minor'; file?: string | null; line?: number | null; requirement?: string | null; message: string }

/** Latest code review (REVIEWING phase): its task, findings and per-severity counts. Null before any review. */
export function latestReview<T extends { phase: string; role: string; result: Record<string, any> | null }>(tasks: T[]) {
  const reviews = tasks.filter((t) => t.phase === 'REVIEWING' && t.role === 'reviewer')
  const task = reviews.at(-1)
  if (!task) return null
  const findings: ReviewFinding[] = task.result?.findings ?? []
  const count = (s: string) => findings.filter((f) => f.severity === s).length
  return { task, round: reviews.length, findings, counts: { critical: count('critical'), major: count('major'), minor: count('minor') } }
}
