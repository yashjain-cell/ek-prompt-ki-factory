import { Suspense, lazy, useEffect, useState } from 'react'
import { AppBar, Autocomplete, Box, Chip, LinearProgress, Tab, Tabs, TextField, Toolbar, Typography } from '@mui/material'
import type { Project } from './api'
import { useFactoryData } from './data'
import { Activity } from './panels/Activity'
import { AgentsPanel } from './panels/Agents'
import { ChangeRequests, Controls, Interventions, NewProject, Quality } from './panels/Controls'
import { Kanban } from './panels/Kanban'
import { ModelsPanel, TokensPanel } from './panels/Models'
import { Overview, Pipeline } from './panels/Overview'
import { ActorContext } from './ui'

export const TABS = ['Overview', 'Agents', 'Tasks', 'Models', 'Tokens', 'Activity', 'Change requests', 'Quality', 'Human decisions', 'New project', 'How it works'] as const

// the guide is only downloaded when its tab is opened
const HowItWorks = lazy(() => import('./guide/HowItWorks').then((m) => ({ default: m.HowItWorks })))

const stored = (k: string) => localStorage.getItem(k) ?? ''

const created = (p: Project) => new Date(p.created_at * 1000).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' })

/** Searchable project selector: type to filter by name, status or id; each entry shows when it was created. */
export function ProjectPicker({ projects, value, onChange }: {
  projects: Project[]; value: string | null; onChange: (id: string | null) => void
}) {
  return (
    <Autocomplete size="small" sx={{ minWidth: 300 }} options={projects} value={projects.find((p) => p.id === value) ?? null}
      onChange={(_, p) => p && onChange(p.id)} disableClearable={!!value} noOptionsText="No matching projects"
      getOptionLabel={(p) => `${p.name} · ${p.status}`} isOptionEqualToValue={(a, b) => a.id === b.id}
      filterOptions={(opts, { inputValue }) => {
        const q = inputValue.trim().toLowerCase()
        return q ? opts.filter((p) => `${p.name} ${p.status} ${p.id}`.toLowerCase().includes(q)) : opts
      }}
      renderOption={({ key, ...props }, p) => (
        <li key={key} {...props}>
          <Box>
            <Typography variant="body2">{p.name} · {p.status}</Typography>
            <Typography variant="caption" color="text.secondary">{created(p)} · {p.id}</Typography>
          </Box>
        </li>)}
      renderInput={(params) => <TextField {...params} label={projects.length ? `Project (${projects.length})` : 'No projects yet'} />} />
  )
}

export default function App() {
  const [projectId, setProjectId] = useState<string | null>(stored('fx.project') || null)
  const [actor, setActor] = useState(stored('fx.actor'))
  const [tab, setTab] = useState<(typeof TABS)[number]>('Overview')
  const [now, setNow] = useState(Date.now() / 1000)
  const d = useFactoryData(projectId)

  useEffect(() => { localStorage.setItem('fx.actor', actor) }, [actor])
  useEffect(() => { projectId ? localStorage.setItem('fx.project', projectId) : localStorage.removeItem('fx.project') }, [projectId])
  useEffect(() => { const i = setInterval(() => setNow(Date.now() / 1000), 1000); return () => clearInterval(i) }, [])
  // stored project deleted (fresh FACTORYX_HOME) or none chosen yet: fall back to the newest one
  // (the API lists projects newest first)
  useEffect(() => {
    const ps = d.projects.data
    if (ps && (!projectId || !ps.some((p) => p.id === projectId))) setProjectId(ps[0]?.id ?? null)
  }, [d.projects.data, projectId])

  const projects = d.projects.data ?? []
  const HEALTH_LABEL: Record<string, string> = {
    ok: 'Factory ready', degraded: 'No AI model available', down: 'Factory not running',
  }
  const healthColor = d.health.error ? 'error' : d.health.data?.status === 'ok' ? 'success' : 'warning'
  const decisionsN = d.project.data && ['BLOCKED', 'FAILED'].includes(d.project.data.status) ? '!' : ''

  return (
    <ActorContext.Provider value={{ actor, setActor }}>
      <AppBar position="sticky" color="default" elevation={0} sx={{ borderBottom: 1, borderColor: 'divider' }}>
        <Toolbar sx={{ gap: 2, flexWrap: 'wrap' }}>
          <Typography variant="h6" sx={{ fontWeight: 700 }}>Software Factory</Typography>
          <Chip size="small" color={healthColor} label={d.health.error ? 'Server offline' : HEALTH_LABEL[d.health.data?.status ?? ''] ?? 'Connecting…'} />
          <Chip size="small" variant="outlined" color={d.live === 'live' ? 'success' : 'warning'} label={`events ${d.live}`} />
          <Box sx={{ flex: 1 }} />
          <ProjectPicker projects={projects} value={projectId} onChange={setProjectId} />
          <TextField size="small" label="Operator name" value={actor} onChange={(e) => setActor(e.target.value)} />
        </Toolbar>
        <Tabs value={tab} onChange={(_, v) => setTab(v)} variant="scrollable" sx={{ px: 2 }}>
          {TABS.map((t) => <Tab key={t} value={t} label={t === 'Human decisions' && decisionsN ? `${t} (!)` : t} />)}
        </Tabs>
      </AppBar>
      <Box sx={{ p: 2, maxWidth: 1600, mx: 'auto' }}>
        {tab === 'Overview' && <><Controls d={d} /><Pipeline d={d} /><Overview d={d} now={now} /></>}
        {tab === 'Agents' && <AgentsPanel d={d} />}
        {tab === 'Tasks' && <Kanban d={d} />}
        {tab === 'Models' && <ModelsPanel d={d} />}
        {tab === 'Tokens' && <TokensPanel d={d} />}
        {tab === 'Activity' && <Activity d={d} />}
        {tab === 'Change requests' && <ChangeRequests />}
        {tab === 'Quality' && <Quality d={d} />}
        {tab === 'Human decisions' && <Interventions d={d} />}
        {tab === 'New project' && <NewProject d={d} onCreated={(id) => { setProjectId(id); setTab('Overview') }} />}
        {tab === 'How it works' && <Suspense fallback={<LinearProgress />}><HowItWorks onOpenTab={(t) => { if ((TABS as readonly string[]).includes(t)) { setTab(t as (typeof TABS)[number]); window.scrollTo(0, 0) } }} /></Suspense>}
      </Box>
    </ActorContext.Provider>
  )
}
