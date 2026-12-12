import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import App, { TABS } from '../App'
import { HowItWorks, ICONS, guide } from './HowItWorks'

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

describe('guide content (guide.json)', () => {
  it('explains exactly the tabs the app has, and links only to real tabs', () => {
    const appTabs = TABS.filter((t) => t !== 'How it works')
    expect(guide.tabs.map((t) => t.name).sort()).toEqual([...appTabs].sort())
    for (const s of guide.workflow.steps) expect(TABS).toContain(s.tab)
  })
  it('uses only known icons and has no empty explanations', () => {
    const icons = [...guide.intro.why, ...guide.capabilities, ...guide.workflow.steps, ...guide.tabs, ...guide.tips].map((x) => x.icon)
    for (const i of icons) expect(Object.keys(ICONS)).toContain(i)
    for (const t of guide.tabs) for (const k of ['purpose', 'how', 'when', 'next'] as const) expect(t[k].trim()).not.toBe('')
    for (const s of guide.workflow.steps) for (const k of ['what', 'input', 'output', 'responsible'] as const) expect(s[k].trim()).not.toBe('')
  })
})

describe('HowItWorks', () => {
  it('renders every part of the guide from the JSON', () => {
    render(<HowItWorks />)
    expect(screen.getByRole('heading', { level: 1, name: guide.intro.headline })).toBeTruthy()
    for (const s of guide.workflow.steps) expect(screen.getByRole('heading', { name: s.title })).toBeTruthy()
    const tabsSection = within(document.getElementById('guide-tabs')!)
    for (const t of guide.tabs) expect(tabsSection.getByRole('heading', { name: t.name })).toBeTruthy()
    for (const f of guide.faq) expect(screen.getByText(f.q)).toBeTruthy()
    for (const c of guide.capabilities) expect(screen.getByText(c.title)).toBeTruthy()
    expect(screen.getAllByRole('listitem').length).toBeGreaterThanOrEqual(guide.workflow.steps.length)
  })

  it('expands a tab explanation and only navigates, never acts', () => {
    const fetchSpy = vi.fn()
    vi.stubGlobal('fetch', fetchSpy)
    const onOpenTab = vi.fn()
    render(<HowItWorks onOpenTab={onOpenTab} />)
    const tabsSection = within(document.getElementById('guide-tabs')!)
    const quality = tabsSection.getByRole('heading', { name: 'Quality' }).closest('.MuiCard-root') as HTMLElement
    fireEvent.click(within(quality).getByText('Details'))
    expect(within(quality).getByText('What you can do')).toBeTruthy()
    fireEvent.click(within(quality).getByRole('button', { name: 'Open Quality' }))
    expect(onOpenTab).toHaveBeenCalledWith('Quality')
    // a feature that doesn't exist yet offers no way to "open" it
    const cr = tabsSection.getByRole('heading', { name: 'Change requests' }).closest('.MuiCard-root') as HTMLElement
    expect(within(cr).getByText('Coming later')).toBeTruthy()
    expect(within(cr).queryByRole('button', { name: /^Open/ })).toBeNull()
    // section navigation and FAQ are local UI only
    fireEvent.click(screen.getByRole('button', { name: 'FAQ' }))
    fireEvent.click(screen.getByText(guide.faq[0].q))
    expect(screen.getByText(guide.faq[0].a)).toBeTruthy()
    expect(fetchSpy).not.toHaveBeenCalled()
  })
})

describe('App navigation', () => {
  it('adds the guide tab without changing the others, and jumps from the guide to a tab', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('{}', { status: 503 })))
    vi.stubGlobal('WebSocket', class { close() {} addEventListener() {} set onopen(_: unknown) {} set onmessage(_: unknown) {} set onclose(_: unknown) {} set onerror(_: unknown) {} })
    vi.stubGlobal('scrollTo', vi.fn())
    render(<App />)
    const tabs = screen.getAllByRole('tab').map((t) => t.textContent)
    expect(tabs).toEqual([...TABS])
    expect(screen.getByRole('tab', { name: 'Overview' }).getAttribute('aria-selected')).toBe('true')   // default unchanged
    fireEvent.click(screen.getByRole('tab', { name: 'How it works' }))
    expect(await screen.findByRole('heading', { level: 1, name: guide.intro.headline })).toBeTruthy()   // loaded on demand
    const tasksCard = screen.getByRole('heading', { name: 'Tasks', level: 3 }).closest('.MuiCard-root') as HTMLElement
    fireEvent.click(within(tasksCard).getByRole('button', { name: 'Open Tasks' }))
    expect(screen.getByRole('tab', { name: 'Tasks' }).getAttribute('aria-selected')).toBe('true')
    expect(screen.queryByRole('heading', { level: 1, name: guide.intro.headline })).toBeNull()
  })
})
