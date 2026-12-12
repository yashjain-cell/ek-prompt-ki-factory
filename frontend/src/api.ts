// Typed client for the FactoryX backend. Every error carries the backend's {code, message, details} envelope.

export interface ApiErrorBody { code: string; message: string; details?: Record<string, unknown> }
export class ApiError extends Error {
  constructor(public status: number, public body: ApiErrorBody) { super(body.message) }
}

export interface FxEvent {
  id: number; ts: number; project_id: string | null; task_id: string | null
  type: string; actor: string; data: Record<string, any>
}
export interface Evidence {
  kind?: string; model?: string; provider?: string; mock?: boolean; tokens?: 'ACTUAL' | 'ESTIMATED'
  prompt_tokens?: number; completion_tokens?: number; commit?: string; merge_commit?: string; files?: string[]
  [k: string]: unknown
}
export interface Task {
  id: string; project_id: string; phase: string; role: string; title: string; status: string
  attempts: number; model_id: string | null; created_at: number; updated_at: number
  contract: { objective: string; acceptance_criteria: string[]; depends_on: string[]; context?: Record<string, any> }
  result: Record<string, any> | null; evidence: Evidence | null; error: ApiErrorBody | null
}
export interface Project {
  id: string; name: string; repo_path: string; requirement: string; confidential: boolean; status: string
  resume_phase: string | null; error: ApiErrorBody | null; created_at: number; updated_at: number
  workspace: { base_commit?: string; branch?: string; path?: string } | null
}
export interface ProjectDetail extends Project { tasks: Task[] }
export interface ModelStat {
  key: string; provider: string; id: string; kind: string; capabilities: string[]; tier: number
  context_tokens: number; free_eligible: boolean; eligibility: string; configured: boolean
  available: boolean | null; circuit: string; rate_limited_for_s: number; quota_exhausted_for_s: number
  latency_ms: number | null; last_error: string | null; requests: number; ok_requests: number
  input_tokens: { actual: number; estimated: number }; output_tokens: { actual: number; estimated: number }
  limits: Record<string, number | null>; provider_reported_remaining: Record<string, unknown> | null
}
export interface ModelCall {
  id: number; ts: number; task_id: string | null; project_id: string | null; role: string | null
  model_id: string; provider: string; complexity: string | null; prompt_tokens: number | null
  completion_tokens: number | null; cached_tokens: number | null; tokens_estimated: number; mock: number
  duration_ms: number | null; ok: number; error_kind: string | null
}
export interface Health {
  status: string; version: string; competition_mode: boolean; config_version: string; git: boolean
  orchestrator: { started: boolean; running_tasks: number; max_concurrency: number }
  models: { total: number; usable: number; free_only: boolean; last_refresh: number | null }
  providers: { name: string; configured: boolean; local: boolean }[]
}
export interface Agents {
  roles: { name: string; capability: string; [k: string]: unknown }[]
  active: { task_id: string; project_id: string; role: string; title: string; started_at: number }[]
}
export interface TestRun {
  id: number; project_id: string; round: number; commit_sha: string | null; kind: string; argv: string[]; cwd: string
  source: string | null; status: 'PASSED' | 'FAILED' | 'BLOCKED' | 'NOT_RUN'; reason: string | null; exit_code: number | null
  passed: number | null; failed: number | null; skipped: number | null; duration_s: number | null; timed_out: boolean
  output: string | null; created_at: number
}
export type GateStatus = 'VERIFIED' | 'UNVERIFIED' | 'BLOCKED'
export interface TaskGate {
  task_id: string; title: string; role: string; status: GateStatus
  conditions: Record<string, { state: 'pass' | 'missing' | 'fail'; detail: string }>
  criteria: { text: string; met: boolean | null; evidence: string | null }[]
}
export interface QualityReport { commit: string | null; status: GateStatus; counts: Partial<Record<GateStatus, number>>; tasks: TaskGate[] }
export interface Config { max_retries: number; max_concurrency: number; competition_mode: boolean; registry_path: string }

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(path, { headers: { 'Content-Type': 'application/json' }, ...init })
  const body = await r.json().catch(() => null)
  if (!r.ok) throw new ApiError(r.status, body?.error ?? { code: 'http_error', message: `HTTP ${r.status}` })
  return body as T
}
const post = <T,>(path: string, body: unknown) => call<T>(path, { method: 'POST', body: JSON.stringify(body) })

export interface Human { actor: string; reason: string }

export const api = {
  health: () => call<Health>('/api/health'),
  config: () => call<Config>('/api/config'),
  projects: () => call<Project[]>('/api/projects'),
  project: (id: string) => call<ProjectDetail>(`/api/projects/${id}`),
  events: (id: string, after = 0) => call<FxEvent[]>(`/api/projects/${id}/events?after=${after}&limit=1000`),
  models: () => call<ModelStat[]>('/api/models'),
  modelCalls: (projectId?: string) => call<ModelCall[]>(`/api/model-calls${projectId ? `?project_id=${projectId}` : ''}`),
  agents: () => call<Agents>('/api/agents'),
  audit: () => call<FxEvent[]>('/api/audit'),
  testRuns: (id: string) => call<TestRun[]>(`/api/projects/${id}/test-runs`),
  quality: (id: string) => call<QualityReport>(`/api/projects/${id}/quality`),
  createProject: (b: { name: string; repo_path: string; requirement: string; confidential: boolean; actor: string }) =>
    post<Project>('/api/projects', b),
  action: (id: string, action: 'start' | 'pause' | 'resume' | 'cancel', h: Human) =>
    post<Project>(`/api/projects/${id}/${action}`, h),
  merge: (id: string, target_branch: string, h: Human) =>
    post<{ mode: string; target: string; from: string; to: string }>(`/api/projects/${id}/merge`, { target_branch, ...h }),
  reportUrl: (id: string) => `/api/projects/${id}/report?format=md`,
  taskTransition: (tid: string, status: string, h: Human) => post<Task>(`/api/tasks/${tid}/transition`, { status, ...h }),
  reloadConfig: (h: Human) => post<unknown>('/api/config/reload', h),
  refreshModels: (h: Human) => post<unknown>('/api/models/refresh', h),
}
