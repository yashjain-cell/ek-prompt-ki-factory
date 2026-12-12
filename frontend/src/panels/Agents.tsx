import { useState } from 'react'
import {
  Box, Card, CardActionArea, CardContent, Chip, Dialog, DialogContent, DialogTitle, Stack, Table, TableBody, TableCell,
  TableHead, TableRow, Typography,
} from '@mui/material'
import type { FactoryData } from '../data'
import { fmtDur, fmtNum, fmtTime, taskTimings } from '../derive'
import { Section, StatusChip } from '../ui'

export function AgentsPanel({ d }: { d: FactoryData }) {
  const [open, setOpen] = useState<string | null>(null)
  const p = d.project.data
  const tasks = p?.tasks ?? []
  const calls = d.calls.data ?? []
  const roles = d.agents.data?.roles ?? []
  const timings = taskTimings(d.events)

  const card = (role: string) => {
    const mine = tasks.filter((t) => t.role === role)
    const ids = new Set(mine.map((t) => t.id))
    const active = d.agents.data?.active.find((a) => a.role === role && a.project_id === p?.id)
    const last = [...mine].reverse().find((t) => t.evidence)
    const evs = d.events.filter((e) => e.actor === `agent:${role}` || (e.task_id && ids.has(e.task_id)))
    const myCalls = calls.filter((c) => c.role === role)
    return {
      role, mine, active, evs,
      model: (active && mine.find((t) => t.id === active.task_id)?.model_id) || last?.evidence?.model || null,
      provider: last?.evidence?.provider ?? myCalls.at(-1)?.provider ?? null,
      tokens: myCalls.filter((c) => !c.tokens_estimated).reduce((a, c) => a + (c.prompt_tokens ?? 0) + (c.completion_tokens ?? 0), 0),
      estTokens: myCalls.filter((c) => c.tokens_estimated).reduce((a, c) => a + (c.prompt_tokens ?? 0) + (c.completion_tokens ?? 0), 0),
      files: [...new Set(mine.flatMap((t) => t.evidence?.files ?? []))],
      lastActivity: evs.at(-1)?.ts ?? null,
      lastResult: last?.result?.summary ?? last?.error?.message ?? null,
      mock: myCalls.some((c) => c.mock),
    }
  }
  const cards = roles.map((r) => card(r.name))
  const sel = cards.find((c) => c.role === open)

  return (
    <Section title="Agent control centre" loading={d.agents.loading} error={d.agents.error} empty={!roles.length}>
      <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(260px, 1fr))', gap: 1.5 }}>
        {cards.map((c) => (
          <Card key={c.role} variant="outlined">
            <CardActionArea onClick={() => setOpen(c.role)}>
              <CardContent>
                <Stack direction="row" sx={{ justifyContent: 'space-between', mb: 1 }}>
                  <Typography variant="subtitle1" sx={{ textTransform: 'capitalize' }}>{c.role}</Typography>
                  <StatusChip s={c.active ? 'running' : 'idle'} />
                </Stack>
                <Row k="Model" v={c.model ?? '—'} /><Row k="Provider" v={c.provider ?? '—'} />
                <Row k="Current task" v={c.active?.title ?? '—'} />
                <Row k="Started" v={fmtTime(c.active?.started_at)} />
                <Row k="Last activity" v={fmtTime(c.lastActivity)} />
                <Row k="Tokens" v={`${fmtNum(c.tokens)} actual${c.estTokens ? ` · ${fmtNum(c.estTokens)} est.` : ''}`} />
                <Row k="Files modified" v={c.files.length ? String(c.files.length) : '—'} />
                <Row k="Last result" v={c.lastResult ?? '—'} />
                {c.mock && <Chip size="small" color="warning" variant="outlined" label="mock" sx={{ mt: 1 }} />}
              </CardContent>
            </CardActionArea>
          </Card>
        ))}
      </Box>
      <Dialog open={!!sel} onClose={() => setOpen(null)} maxWidth="md" fullWidth>
        <DialogTitle sx={{ textTransform: 'capitalize' }}>{sel?.role}: task history and log</DialogTitle>
        <DialogContent>
          {sel && !sel.mine.length && <Typography color="text.secondary">No tasks for this agent in this project.</Typography>}
          {sel && sel.mine.length > 0 && <Table size="small">
            <TableHead><TableRow><TableCell>Task</TableCell><TableCell>Status</TableCell><TableCell>Attempts</TableCell>
              <TableCell>Model</TableCell><TableCell>Duration</TableCell><TableCell>Files</TableCell></TableRow></TableHead>
            <TableBody>{sel.mine.map((t) => (
              <TableRow key={t.id}><TableCell>{t.title}</TableCell><TableCell><StatusChip s={t.status} /></TableCell>
                <TableCell>{t.attempts}</TableCell><TableCell>{t.model_id ?? '—'}</TableCell>
                <TableCell>{fmtDur(timings.get(t.id)?.durationS)}</TableCell>
                <TableCell>{(t.evidence?.files ?? []).join(', ') || '—'}</TableCell></TableRow>))}
            </TableBody></Table>}
          {sel && sel.files.length > 0 && <Typography variant="body2" sx={{ mt: 2 }}>Files modified: {sel.files.join(', ')}</Typography>}
          <Typography variant="subtitle2" sx={{ mt: 2 }}>Log</Typography>
          <Box component="pre" sx={{ fontSize: 12, maxHeight: 300, overflow: 'auto', bgcolor: 'background.default', p: 1 }}>
            {sel?.evs.map((e) => `${fmtTime(e.ts)}  ${e.type}  ${e.data.from ?? ''}${e.data.to ? ` → ${e.data.to}` : ''}  ${e.data.reason ?? ''}${e.data.error ? `  ERROR ${e.data.error.message}` : ''}`).join('\n') || 'No events.'}
          </Box>
        </DialogContent>
      </Dialog>
    </Section>
  )
}

const Row = ({ k, v }: { k: string; v: string }) => (
  <Box sx={{ display: 'flex', gap: 1, fontSize: 13 }}>
    <Typography variant="body2" color="text.secondary" sx={{ minWidth: 100 }}>{k}</Typography>
    <Typography variant="body2" noWrap title={v}>{v}</Typography>
  </Box>
)
