import { useState } from 'react'
import { Box, Chip, MenuItem, Stack, TextField, Typography } from '@mui/material'
import type { FxEvent } from '../api'
import type { FactoryData } from '../data'
import { fmtTime } from '../derive'
import { Section } from '../ui'

/** Prompt 7 §7 categories, derived from real event types. */
export function category(e: FxEvent): string {
  if (e.actor.startsWith('human:')) return 'Human intervention'
  if (e.data?.error || e.data?.to === 'failed') return 'Error detected'
  if (e.type === 'task.transition' && e.data.to === 'running') return 'Agent started'
  if (e.type === 'task.transition' && e.data.to === 'done') return 'Task completed'
  if (e.type === 'model.fallback') return 'Model switched'
  if (e.type === 'model.backoff' || e.type === 'model.circuit_open') return 'Provider rate limited'
  if (e.type === 'workspace.integrated' || e.type === 'workspace.prepared') return 'Commit created'
  if (e.type.startsWith('test.')) return 'Test executed'
  if (e.type.startsWith('review.')) return 'Review completed'
  if (e.type.startsWith('change_request.')) return 'Change request received'
  if (e.type === 'project.transition') return 'Phase changed'
  return 'Other'
}

const COLOR: Record<string, 'error' | 'warning' | 'success' | 'info' | 'primary' | 'default'> = {
  'Error detected': 'error', 'Provider rate limited': 'warning', 'Task completed': 'success', 'Human intervention': 'info',
  'Agent started': 'primary', 'Model switched': 'warning',
}

export function describe(e: FxEvent) {
  const d = e.data ?? {}
  const parts = [d.from && d.to ? `${d.from} → ${d.to}` : '', d.reason ?? '', d.error?.message ? `error: ${d.error.message}` : '']
  if (e.type.startsWith('model.')) parts.push(JSON.stringify(d))
  return parts.filter(Boolean).join(' · ')
}

export function Activity({ d }: { d: FactoryData }) {
  const [cat, setCat] = useState('all')
  const [actor, setActor] = useState('all')
  const evs = d.events
  const shown = evs.filter((e) => (cat === 'all' || category(e) === cat) && (actor === 'all' || e.actor === actor)).slice(-500).reverse()
  return (
    <Section title={`Activity · live: ${d.live}`} empty={!evs.length} emptyText="No events for this project yet."
      actions={<Stack direction="row" spacing={1}>
        <TextField size="small" select label="Type" value={cat} onChange={(e) => setCat(e.target.value)} sx={{ minWidth: 170 }}>
          <MenuItem value="all">All</MenuItem>
          {[...new Set(evs.map(category))].sort().map((c) => <MenuItem key={c} value={c}>{c}</MenuItem>)}
        </TextField>
        <TextField size="small" select label="Agent / actor" value={actor} onChange={(e) => setActor(e.target.value)} sx={{ minWidth: 150 }}>
          <MenuItem value="all">All</MenuItem>
          {[...new Set(evs.map((e) => e.actor))].sort().map((a) => <MenuItem key={a} value={a}>{a}</MenuItem>)}
        </TextField>
      </Stack>}>
      <Box sx={{ maxHeight: 520, overflow: 'auto' }}>
        {shown.map((e) => (
          <Stack key={e.id} direction="row" spacing={1} sx={{ py: 0.5, borderBottom: 1, borderColor: 'divider', alignItems: 'center' }}>
            <Typography variant="caption" sx={{ minWidth: 80, fontVariantNumeric: 'tabular-nums' }}>{fmtTime(e.ts)}</Typography>
            <Chip size="small" label={category(e)} color={COLOR[category(e)] ?? 'default'} variant="outlined" sx={{ minWidth: 150 }} />
            <Typography variant="caption" sx={{ minWidth: 120 }}>{e.actor}</Typography>
            <Typography variant="body2" noWrap title={describe(e)}>{e.type}{describe(e) && ` — ${describe(e)}`}</Typography>
          </Stack>
        ))}
      </Box>
    </Section>
  )
}
