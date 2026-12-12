// Loads every resource the dashboard needs and refetches (debounced) whenever a live event arrives.
import { useCallback, useEffect, useRef, useState } from 'react'
import { api, type Agents, type Config, type FxEvent, type Health, type ModelCall, type ModelStat, type Project, type ProjectDetail, type QualityReport, type TestRun } from './api'
import { useLiveEvents, type LiveStatus } from './live'

export interface Res<T> { data: T | null; error: unknown; loading: boolean }
const init = <T,>(): Res<T> => ({ data: null, error: null, loading: true })

function useRes<T>(load: (() => Promise<T>) | null, tick: number): Res<T> {
  const [r, setR] = useState<Res<T>>(init)
  useEffect(() => {
    if (!load) { setR({ data: null, error: null, loading: false }); return }
    let live = true
    load().then((data) => live && setR({ data, error: null, loading: false }),
      (error) => live && setR((p) => ({ data: p.data, error, loading: false })))
    return () => { live = false }
  }, [load, tick])
  return r
}

export interface FactoryData {
  health: Res<Health>; config: Res<Config>; projects: Res<Project[]>; project: Res<ProjectDetail>
  models: Res<ModelStat[]>; calls: Res<ModelCall[]>; agents: Res<Agents>; audit: Res<FxEvent[]>; testRuns: Res<TestRun[]>
  quality: Res<QualityReport>
  events: FxEvent[]; live: LiveStatus; refresh: () => void
}

export function useFactoryData(projectId: string | null): FactoryData {
  const [tick, setTick] = useState(0)
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const refresh = useCallback(() => {
    if (timer.current) return
    timer.current = setTimeout(() => { timer.current = null; setTick((t) => t + 1) }, 400)
  }, [])

  const fetchAfter = useCallback((after: number) => api.events(projectId!, after), [projectId])
  const { events, status } = useLiveEvents(projectId, fetchAfter, refresh)

  // backend keeps no push for router-only state changes (rate-limit countdowns), so poll that slowly too
  useEffect(() => { const i = setInterval(refresh, 15000); return () => clearInterval(i) }, [refresh])

  const projectLoad = useCallback(() => api.project(projectId!), [projectId])
  const callsLoad = useCallback(() => api.modelCalls(projectId!), [projectId])
  const runsLoad = useCallback(() => api.testRuns(projectId!), [projectId])
  const qualityLoad = useCallback(() => api.quality(projectId!), [projectId])
  return {
    health: useRes(api.health, tick), config: useRes(api.config, tick), projects: useRes(api.projects, tick),
    project: useRes(projectId ? projectLoad : null, tick), models: useRes(api.models, tick),
    calls: useRes(projectId ? callsLoad : null, tick), agents: useRes(api.agents, tick), audit: useRes(api.audit, tick),
    testRuns: useRes(projectId ? runsLoad : null, tick), quality: useRes(projectId ? qualityLoad : null, tick),
    events, live: status, refresh,
  }
}
