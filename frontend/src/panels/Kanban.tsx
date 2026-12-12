import { useState } from 'react'
import { Box, Card, CardContent, Chip, MenuItem, Stack, TextField, Tooltip, Typography } from '@mui/material'
import type { Task } from '../api'
import type { FactoryData } from '../data'
import { COLUMNS, fmtDur, fmtNum, kanbanColumn, taskTimings, type Column } from '../derive'
import { Section } from '../ui'

export function filterTasks(tasks: Task[], q: string, role: string) {
  const s = q.trim().toLowerCase()
  return tasks.filter((t) => (role === 'all' || t.role === role) &&
    (!s || [t.title, t.contract?.objective, t.model_id, ...(t.contract?.acceptance_criteria ?? [])]
      .some((x) => x?.toLowerCase().includes(s))))
}

export function Kanban({ d }: { d: FactoryData }) {
  const [q, setQ] = useState('')
  const [role, setRole] = useState('all')
  const tasks = d.project.data?.tasks ?? []
  const byId = new Map(tasks.map((t) => [t.id, t]))
  const maxRetries = d.config.data?.max_retries ?? 3
  const timings = taskTimings(d.events)
  const tokens = new Map<string, { n: number; est: boolean; complexity: string | null }>()
  for (const c of d.calls.data ?? []) {
    if (!c.task_id) continue
    const t = tokens.get(c.task_id) ?? { n: 0, est: false, complexity: null }
    t.n += (c.prompt_tokens ?? 0) + (c.completion_tokens ?? 0)
    t.est ||= !!c.tokens_estimated
    t.complexity = c.complexity ?? t.complexity
    tokens.set(c.task_id, t)
  }
  const shown = filterTasks(tasks, q, role)
  const cols = new Map<Column, Task[]>(COLUMNS.map((c) => [c, []]))
  let cancelled = 0
  for (const t of shown) {
    const c = kanbanColumn(t, byId, maxRetries)
    if (c) cols.get(c)!.push(t); else cancelled++
  }

  return (
    <Section title="Tasks" loading={d.project.loading} error={d.project.error} empty={!tasks.length}
      emptyText="No tasks yet. They appear once the project is analysed and planned."
      actions={<Stack direction="row" spacing={1}>
        <TextField size="small" label="Search" value={q} onChange={(e) => setQ(e.target.value)} />
        <TextField size="small" select label="Agent" value={role} onChange={(e) => setRole(e.target.value)} sx={{ minWidth: 120 }}>
          <MenuItem value="all">All</MenuItem>
          {[...new Set(tasks.map((t) => t.role))].map((r) => <MenuItem key={r} value={r}>{r}</MenuItem>)}
        </TextField>
      </Stack>}>
      {cancelled > 0 && <Typography variant="caption" color="text.secondary">{cancelled} cancelled task(s) hidden.</Typography>}
      <Box sx={{ display: 'grid', gridTemplateColumns: `repeat(${COLUMNS.length}, minmax(180px, 1fr))`, gap: 1, overflowX: 'auto' }}>
        {COLUMNS.map((c) => (
          <Box key={c} data-testid={`col-${c}`} sx={{ bgcolor: 'background.default', borderRadius: 1, p: 1, minHeight: 120 }}>
            <Typography variant="overline">{c} · {cols.get(c)!.length}</Typography>
            {cols.get(c)!.map((t) => {
              const tk = tokens.get(t.id)
              const ctx = t.contract?.context ?? {}
              const deps = (t.contract?.depends_on ?? []).map((id) => byId.get(id)?.title ?? id)
              return (
                <Card key={t.id} variant="outlined" sx={{ mb: 1 }}>
                  <CardContent sx={{ p: 1.25, '&:last-child': { pb: 1.25 } }}>
                    <Typography variant="body2" sx={{ fontWeight: 600 }}>{t.title}</Typography>
                    <Stack direction="row" spacing={0.5} sx={{ my: 0.5, flexWrap: 'wrap' }}>
                      <Chip size="small" label={t.role} />
                      {ctx.priority && <Chip size="small" variant="outlined" label={`P: ${ctx.priority}`} />}
                      {(tk?.complexity ?? ctx.complexity) && <Chip size="small" variant="outlined" label={tk?.complexity ?? ctx.complexity} />}
                      {t.status === 'failed' && <Chip size="small" color="error" label={`failed ${t.attempts}/${maxRetries}`} />}
                    </Stack>
                    <Meta k="Model" v={t.model_id ?? '—'} />
                    <Meta k="Tokens" v={tk ? `${fmtNum(tk.n)}${tk.est ? ' (est.)' : ''}` : '—'} />
                    <Meta k="Budget" v={ctx.token_budget ? fmtNum(ctx.token_budget) : '—'} />
                    <Meta k="Duration" v={fmtDur(timings.get(t.id)?.durationS)} />
                    {deps.length > 0 && <Meta k="Depends on" v={deps.join(', ')} />}
                    {(t.contract?.acceptance_criteria?.length ?? 0) > 0 && (
                      <Tooltip title={<ul style={{ margin: 0, paddingLeft: 16 }}>{t.contract.acceptance_criteria.map((a, i) => <li key={i}>{a}</li>)}</ul>}>
                        <Typography variant="caption" color="primary">{t.contract.acceptance_criteria.length} acceptance criteria</Typography>
                      </Tooltip>)}
                    {t.error && <Typography variant="caption" color="error" sx={{ display: 'block' }}>{t.error.message}</Typography>}
                  </CardContent>
                </Card>
              )
            })}
          </Box>
        ))}
      </Box>
    </Section>
  )
}

const Meta = ({ k, v }: { k: string; v: string }) => (
  <Typography variant="caption" sx={{ display: 'block' }} noWrap title={v}><span style={{ opacity: 0.6 }}>{k}: </span>{v}</Typography>
)
