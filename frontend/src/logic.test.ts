import { describe, expect, it, vi } from 'vitest'
import type { FxEvent, ModelCall, Task } from './api'
import { decisions, estimateRemainingS, kanbanColumn, overTime, pipelineState, taskTimings, totals } from './derive'
import { LiveFeed } from './live'
import { filterTasks } from './panels/Kanban'
import { category } from './panels/Activity'

const task = (o: Partial<Task>): Task => ({
  id: 't', project_id: 'p', phase: 'EXECUTING', role: 'coder', title: 'T', status: 'pending', attempts: 0, model_id: null,
  created_at: 0, updated_at: 0, contract: { objective: 'o', acceptance_criteria: [], depends_on: [] }, result: null, evidence: null,
  error: null, ...o,
})
const ev = (id: number, o: Partial<FxEvent> = {}): FxEvent =>
  ({ id, ts: id, project_id: 'p', task_id: null, type: 'x', actor: 'orchestrator', data: {}, ...o })

describe('kanban column mapping', () => {
  const dep = task({ id: 'd', status: 'running' })
  const byId = new Map([['d', dep]])
  it.each([
    [task({ status: 'done' }), 'COMPLETED'],
    [task({ status: 'review' }), 'REVIEW'],
    [task({ status: 'blocked' }), 'BLOCKED'],
    [task({ status: 'running' }), 'IN PROGRESS'],
    [task({ status: 'running', role: 'tester' }), 'TESTING'],
    [task({ status: 'failed', attempts: 1 }), 'READY'],
    [task({ status: 'failed', attempts: 3 }), 'BLOCKED'],
    [task({ status: 'pending' }), 'READY'],
    [task({ status: 'pending', contract: { objective: '', acceptance_criteria: [], depends_on: ['d'] } }), 'BACKLOG'],
    [task({ status: 'cancelled' }), null],
  ])('%#', (t, col) => expect(kanbanColumn(t, byId, 3)).toBe(col))
  it('pending task becomes READY once its dependency is done', () => {
    const t = task({ contract: { objective: '', acceptance_criteria: [], depends_on: ['d'] } })
    expect(kanbanColumn(t, new Map([['d', { ...dep, status: 'done' }]]), 3)).toBe('READY')
  })
})

describe('filtering and search', () => {
  const ts = [task({ id: 'a', title: 'Add login', role: 'coder' }),
    task({ id: 'b', title: 'Test it', role: 'tester', contract: { objective: '', acceptance_criteria: ['login works'], depends_on: [] } })]
  it('searches title and acceptance criteria', () => expect(filterTasks(ts, 'LOGIN', 'all').map((t) => t.id)).toEqual(['a', 'b']))
  it('filters by agent', () => expect(filterTasks(ts, 'login', 'tester').map((t) => t.id)).toEqual(['b']))
})

describe('pipeline stage', () => {
  it('maps phases', () => {
    expect(pipelineState({ status: 'EXECUTING', resume_phase: null }).stage).toBe('DEVELOPMENT')
    expect(pipelineState({ status: 'IDLE', resume_phase: null }).stage).toBe('REQUIREMENT')
    expect(pipelineState({ status: 'COMPLETED', resume_phase: null }).done).toBe(true)
  })
  it('holds show the stage they will resume at', () =>
    expect(pipelineState({ status: 'BLOCKED', resume_phase: 'TESTING' })).toEqual({ stage: 'TESTING', done: false, hold: 'BLOCKED', terminal: null }))
})

describe('derived numbers are never invented', () => {
  it('no remaining-time estimate without finished tasks', () =>
    expect(estimateRemainingS([task({ status: 'pending' })], new Map(), 2)).toBeNull())
  it('estimate = mean duration x open / concurrency', () => {
    const tasks = [task({ id: 'a', status: 'done' }), task({ id: 'b' }), task({ id: 'c' })]
    const tm = taskTimings([ev(1, { ts: 10, type: 'task.transition', task_id: 'a', data: { to: 'running' } }),
      ev(2, { ts: 40, type: 'task.transition', task_id: 'a', data: { to: 'done' } })])
    expect(tm.get('a')!.durationS).toBe(30)
    expect(estimateRemainingS(tasks, tm, 2)).toBe(30)
  })
  it('splits actual and estimated tokens and counts mock calls', () => {
    const c = (o: Partial<ModelCall>) => ({ prompt_tokens: 10, completion_tokens: 5, tokens_estimated: 0, mock: 0, ts: 0, ...o }) as ModelCall
    expect(totals([c({}), c({ tokens_estimated: 1, mock: 1 })])).toEqual({ input: 20, output: 10, actual: 15, estimated: 15, calls: 2, mockCalls: 1 })
    expect(overTime([c({ ts: 0 }), c({ ts: 5 }), c({ ts: 15 })])).toEqual([{ start: 0, tokens: 30 }, { start: 10, tokens: 15 }])
  })
  it('decision queue: blocked project and tasks out of retries only', () => {
    const p = { id: 'p', name: 'P', status: 'BLOCKED', error: { code: 'x', message: 'no tests' } } as any
    const q = decisions(p, [task({ id: 'a', status: 'failed', attempts: 1 }), task({ id: 'b', status: 'failed', attempts: 3 })], 3)
    expect(q.map((d) => d.id)).toEqual(['p', 'b'])
    expect(decisions({ ...p, status: 'EXECUTING' }, [], 3)).toEqual([])
  })
})

describe('activity categories', () => {
  it('maps real event types', () => {
    expect(category(ev(1, { actor: 'human:yash', type: 'project.transition' }))).toBe('Human intervention')
    expect(category(ev(1, { type: 'task.transition', data: { to: 'running' } }))).toBe('Agent started')
    expect(category(ev(1, { type: 'model.fallback' }))).toBe('Model switched')
    expect(category(ev(1, { type: 'task.transition', data: { to: 'failed' } }))).toBe('Error detected')
  })
})

// ---------------------------------------------------------------- live feed
class FakeWS {
  static all: FakeWS[] = []
  onopen: (() => void) | null = null
  onmessage: ((m: { data: string }) => void) | null = null
  onclose: (() => void) | null = null
  constructor() { FakeWS.all.push(this) }
  close() { this.onclose?.() }
  push(e: FxEvent) { this.onmessage?.({ data: JSON.stringify(e) }) }
}

describe('LiveFeed reconnect and catch-up', () => {
  it('loses no events across a disconnect and drops duplicates', async () => {
    vi.useFakeTimers()
    FakeWS.all = []
    const server: FxEvent[] = [ev(1), ev(2)]
    const fetchAfter = vi.fn(async (after: number) => server.filter((e) => e.id > after))
    let seen: FxEvent[] = []
    const feed = new LiveFeed({ projectId: 'p', fetchAfter, connect: () => new FakeWS() as any,
      onChange: (e) => { seen = e } }).start()

    FakeWS.all[0].onopen!()                       // connect -> catch up history (refresh case: from 0)
    await vi.runAllTimersAsync()
    expect(seen.map((e) => e.id)).toEqual([1, 2])

    server.push(ev(3)); FakeWS.all[0].push(ev(3))  // live push
    FakeWS.all[0].push(ev(3))                       // duplicate delivery
    FakeWS.all[0].push(ev(99, { project_id: 'other' }))   // other project: ignored
    expect(seen.map((e) => e.id)).toEqual([1, 2, 3])

    FakeWS.all[0].close()                           // connection lost
    expect(feed.status).toBe('reconnecting')
    server.push(ev(4), ev(5))                       // happened while disconnected
    await vi.advanceTimersByTimeAsync(600)          // backoff -> new socket
    expect(FakeWS.all).toHaveLength(2)
    FakeWS.all[1].onopen!()
    await vi.runAllTimersAsync()
    expect(seen.map((e) => e.id)).toEqual([1, 2, 3, 4, 5])
    expect(fetchAfter).toHaveBeenLastCalledWith(3)  // resumed from the cursor, not from 0
    feed.stop()
    vi.useRealTimers()
  })
})

describe('test rounds', () => {
  it('uses only the latest round and never invents counts', async () => {
    const { latestRound } = await import('./derive')
    const r = (round: number, kind: string, passed: number | null, failed: number | null) => ({ round, kind, passed, failed })
    expect(latestRound([])).toEqual({ round: 0, runs: [], passed: null, failed: null })
    const lr = latestRound([r(1, 'test', 0, 3), r(2, 'test', 4, 0), r(2, 'test', 1, 1), r(2, 'lint', null, null)])
    expect([lr.round, lr.passed, lr.failed, lr.runs.length]).toEqual([2, 5, 1, 3])
    expect(latestRound([r(1, 'test', null, null)]).passed).toBeNull()      // runner printed no summary
  })
})

describe('code review', () => {
  it('takes the latest review and counts by severity', async () => {
    const { latestReview } = await import('./derive')
    const t = (phase: string, role: string, findings?: { severity: string }[]) =>
      ({ phase, role, result: findings ? { summary: 's', findings } : null })
    expect(latestReview([t('EXECUTING', 'coder')])).toBeNull()
    const r = latestReview([t('REVIEWING', 'reviewer', [{ severity: 'major' }]),
      t('EXECUTING', 'debugger'), t('REVIEWING', 'reviewer', [{ severity: 'minor' }, { severity: 'minor' }])])!
    expect([r.round, r.counts.major, r.counts.minor]).toEqual([2, 0, 2])
    expect(latestReview([t('REVIEWING', 'reviewer')])!.findings).toEqual([])     // still running
  })
})
