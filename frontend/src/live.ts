// Live event feed: WebSocket for push, persisted /events?after=<id> cursor for catch-up.
// On every (re)connect — including a page refresh, where lastId starts at 0 — it re-reads what it missed,
// so no event is lost. Duplicates (an event seen on both paths) are dropped by id.
import { useEffect, useRef, useState } from 'react'
import type { FxEvent } from './api'

export type LiveStatus = 'connecting' | 'live' | 'reconnecting'

interface Opts {
  fetchAfter: (after: number) => Promise<FxEvent[]>   // persisted events for this project, ascending by id
  connect: () => WebSocket
  onChange: (events: FxEvent[], status: LiveStatus) => void
  onAnyEvent?: (e: FxEvent) => void                    // every pushed event, any project (e.g. config.reloaded)
  projectId: string
  pageSize?: number
  maxBackoffMs?: number
}

export class LiveFeed {
  events: FxEvent[] = []
  status: LiveStatus = 'connecting'
  private seen = new Set<number>()
  private ws: WebSocket | null = null
  private closed = false
  private retry = 0
  private timer: ReturnType<typeof setTimeout> | null = null
  private catchingUp: Promise<void> | null = null

  constructor(private o: Opts) {}

  get lastId() { return this.events.length ? this.events[this.events.length - 1].id : 0 }

  start() { this.open(); return this }

  stop() {
    this.closed = true
    if (this.timer) clearTimeout(this.timer)
    this.ws?.close()
  }

  private add(evs: FxEvent[]) {
    let changed = false
    for (const e of evs) {
      if (e.project_id !== this.o.projectId || this.seen.has(e.id)) continue
      this.seen.add(e.id)
      this.events.push(e)
      changed = true
    }
    if (changed) this.events.sort((a, b) => a.id - b.id)
    return changed
  }

  private emit() { this.o.onChange([...this.events], this.status) }

  async catchUp() {
    // one catch-up at a time; a second request waits for the first and then re-reads from the new cursor
    while (this.catchingUp) await this.catchingUp
    this.catchingUp = (async () => {
      const size = this.o.pageSize ?? 1000
      for (;;) {
        const page = await this.o.fetchAfter(this.lastId)
        this.add(page)
        if (page.length < size) break
      }
    })()
    try { await this.catchingUp } finally { this.catchingUp = null }
    this.emit()
  }

  private open() {
    if (this.closed) return
    const ws = this.o.connect()
    this.ws = ws
    ws.onopen = () => {
      this.retry = 0
      this.status = 'live'
      this.catchUp().catch(() => ws.close())   // can't read history => treat as a dropped connection
    }
    ws.onmessage = (m) => {
      const e = JSON.parse(m.data) as FxEvent
      this.o.onAnyEvent?.(e)
      if (this.add([e])) this.emit()
    }
    ws.onclose = () => {
      if (this.closed) return
      this.status = 'reconnecting'
      this.emit()
      const delay = Math.min(this.o.maxBackoffMs ?? 10000, 500 * 2 ** this.retry++)
      this.timer = setTimeout(() => this.open(), delay)
    }
  }
}

export const wsUrl = () => `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`

/** React binding. `onAnyEvent` lets the app refetch derived state (tasks, models, usage) when anything happens. */
export function useLiveEvents(projectId: string | null, fetchAfter: Opts['fetchAfter'], onAnyEvent: (e: FxEvent) => void) {
  const [state, setState] = useState<{ events: FxEvent[]; status: LiveStatus }>({ events: [], status: 'connecting' })
  const cb = useRef(onAnyEvent)
  cb.current = onAnyEvent
  useEffect(() => {
    setState({ events: [], status: 'connecting' })
    if (!projectId) return
    const feed = new LiveFeed({
      projectId, fetchAfter, connect: () => new WebSocket(wsUrl()),
      onChange: (events, status) => setState({ events, status }),
      onAnyEvent: (e) => cb.current(e),
    }).start()
    return () => feed.stop()
  }, [projectId, fetchAfter])
  return state
}
