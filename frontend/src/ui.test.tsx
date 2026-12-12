import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { ActionButton, ActorContext, Section } from './ui'
import { Controls } from './panels/Controls'

afterEach(cleanup)

const withActor = (ui: React.ReactNode, actor = 'yash') =>
  render(<ActorContext.Provider value={{ actor, setActor: () => {} }}>{ui}</ActorContext.Provider>)

describe('ActionButton', () => {
  it('destructive action needs a reason and an explicit confirmation', async () => {
    const run = vi.fn(async () => {})
    withActor(<ActionButton label="Cancel" destructive run={run} />)
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(screen.getByText(/can't be undone/)).toBeTruthy()
    const confirm = screen.getByRole('button', { name: 'Confirm cancel' }) as HTMLButtonElement
    expect(confirm.disabled).toBe(true)                   // no reason yet
    fireEvent.change(screen.getByLabelText(/Reason/), { target: { value: 'wrong repo' } })
    expect(run).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Confirm cancel' }))
    await waitFor(() => expect(run).toHaveBeenCalledWith('wrong repo'))
  })
  it('is blocked without an operator name', () => {
    withActor(<ActionButton label="Pause" run={vi.fn()} />, '')
    fireEvent.click(screen.getByRole('button', { name: 'Pause' }))
    fireEvent.change(screen.getByLabelText(/Reason/), { target: { value: 'x' } })
    expect((screen.getAllByRole('button', { name: 'Pause' }).at(-1) as HTMLButtonElement).disabled).toBe(true)
  })
})

describe('Section states', () => {
  it('error beats loading beats empty', () => {
    render(<Section title="X" loading error={new Error('boom')} empty />)
    expect(screen.getByText('boom')).toBeTruthy()
    cleanup()
    render(<Section title="X" empty emptyText="none here" />)
    expect(screen.getByText('none here')).toBeTruthy()
  })
})

describe('Controls', () => {
  it('cancel calls the real endpoint with actor and reason after confirmation', async () => {
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({ id: 'p1', status: 'CANCELLED' }), { status: 200 }))
    vi.stubGlobal('fetch', fetchMock)
    const d: any = { project: { data: { id: 'p1', status: 'EXECUTING', tasks: [] } }, refresh: vi.fn() }
    withActor(<Controls d={d} />)
    expect((screen.getByRole('button', { name: 'Start' }) as HTMLButtonElement).disabled).toBe(true)
    fireEvent.click(screen.getByRole('button', { name: 'Stop safely' }))
    fireEvent.change(screen.getByLabelText(/Reason/), { target: { value: 'done testing' } })
    fireEvent.click(screen.getByRole('button', { name: 'Confirm stop safely' }))
    await waitFor(() => expect(fetchMock).toHaveBeenCalled())
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toBe('/api/projects/p1/cancel')
    expect(JSON.parse(init.body as string)).toEqual({ actor: 'yash', reason: 'done testing' })
    await waitFor(() => expect(d.refresh).toHaveBeenCalled())
    vi.unstubAllGlobals()
  })
  it('a completed project links its report and merges only on approval', async () => {
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({ mode: 'fast-forward', target: 'release', from: 'a'.repeat(40), to: 'b'.repeat(40) }), { status: 200 }))
    vi.stubGlobal('fetch', fetchMock)
    const d: any = { project: { data: { id: 'p1', status: 'COMPLETED', workspace: { branch: 'factoryx/p1/integration' }, tasks: [] } }, refresh: vi.fn() }
    withActor(<Controls d={d} />)
    expect(screen.getByRole('link', { name: 'View final report' }).getAttribute('href')).toBe('/api/projects/p1/report?format=md')
    fireEvent.change(screen.getByLabelText(/Merge delivery into branch/), { target: { value: 'release' } })
    fireEvent.click(screen.getByRole('button', { name: 'Approve merge' }))
    expect(fetchMock).not.toHaveBeenCalled()                       // nothing happens before confirmation
    fireEvent.change(screen.getByLabelText(/Reason/), { target: { value: 'ship it' } })
    fireEvent.click(screen.getByRole('button', { name: 'Confirm approve merge' }))
    await waitFor(() => expect(fetchMock).toHaveBeenCalled())
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toBe('/api/projects/p1/merge')
    expect(JSON.parse(init.body as string)).toEqual({ target_branch: 'release', actor: 'yash', reason: 'ship it' })
    await waitFor(() => expect(screen.getByText(/Merged: fast-forward of release/)).toBeTruthy())
    vi.unstubAllGlobals()
  })
})

describe('Project picker', () => {
  const proj = (id: string, name: string, status: string, created_at: number) =>
    ({ id, name, status, created_at, repo_path: '', requirement: '', confidential: false, resume_phase: null, error: null, updated_at: created_at, workspace: null })
  const newest = proj('aaa111', 'Cart coupon', 'COMPLETED', 1797100000)
  const oldest = proj('bbb222', 'Inventory total', 'BLOCKED', 1797000000)

  it('searches by name, status or id and shows when each project was created', async () => {
    const { ProjectPicker } = await import('./App')
    const onChange = vi.fn()
    render(<ProjectPicker projects={[newest, oldest]} value={newest.id} onChange={onChange} />)
    const input = screen.getByLabelText('Project (2)')
    fireEvent.focus(input)
    fireEvent.change(input, { target: { value: 'bbb2' } })               // by id
    const opts = screen.getAllByRole('option')
    expect(opts).toHaveLength(1)
    expect(opts[0].textContent).toContain('Inventory total · BLOCKED')
    expect(opts[0].textContent).toContain('bbb222')
    fireEvent.click(opts[0])
    expect(onChange).toHaveBeenCalledWith('bbb222')
    fireEvent.change(input, { target: { value: 'completed' } })          // by status
    expect(screen.getAllByRole('option').map((o) => o.textContent)).toEqual([expect.stringContaining('Cart coupon')])
  })

  it('defaults to the newest project (the API lists newest first)', async () => {
    localStorage.removeItem('fx.project')
    vi.stubGlobal('fetch', vi.fn(async (url: string) => url === '/api/projects'
      ? new Response(JSON.stringify([newest, oldest]), { status: 200 }) : new Response('{}', { status: 503 })))
    vi.stubGlobal('WebSocket', class { close() {} addEventListener() {} })
    const { default: App } = await import('./App')
    render(<App />)
    await waitFor(() => expect((screen.getByLabelText('Project (2)') as HTMLInputElement).value).toBe('Cart coupon · COMPLETED'))
    expect(localStorage.getItem('fx.project')).toBe('aaa111')
    vi.unstubAllGlobals()
  })
})
