import { Box, Chip, Stack, Switch, Table, TableBody, TableCell, TableContainer, TableHead, TableRow, Tooltip, Typography } from '@mui/material'
import { api } from '../api'
import type { FactoryData } from '../data'
import { fmtNum, fmtTime, groupTokens, overTime, totals } from '../derive'
import { ActionButton, BarList, MockChip, Section, Stat, useActor } from '../ui'

export function ModelsPanel({ d }: { d: FactoryData }) {
  const { actor } = useActor()
  const models = d.models.data ?? []
  const active = d.agents.data?.active ?? []
  const tasks = d.project.data?.tasks ?? []
  const assigned = (key: string) => active.filter((a) => {
    const t = tasks.find((x) => x.id === a.task_id)
    return t && key.endsWith(`:${t.model_id}`)
  }).map((a) => a.role)

  return (
    <>
      <Section title="Providers">
        <Stack direction="row" spacing={1} sx={{ flexWrap: 'wrap' }}>
          {(d.health.data?.providers ?? []).map((p) => (
            <Chip key={p.name} label={`${p.name}: ${p.configured ? 'configured' : 'not configured'}${p.local ? ' · local' : ''}`}
              color={p.configured ? 'success' : 'default'} variant="outlined" />))}
        </Stack>
        <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 1 }}>
          Keys and URLs live in .env, models in {d.config.data?.registry_path ?? 'models.json'}. Edit them, then reload. Config version {d.health.data?.config_version ?? '—'}.
        </Typography>
      </Section>
      <Section title="Model intelligence centre" loading={d.models.loading} error={d.models.error} empty={!models.length}
        emptyText="No models configured. Copy models.example.json to models.json and reload."
        actions={<>
          <ActionButton label="Reload config" run={(reason) => api.reloadConfig({ actor, reason }).then(d.refresh)} />
          <ActionButton label="Refresh catalogue" run={(reason) => api.refreshModels({ actor, reason }).then(d.refresh)} />
        </>}>
        <TableContainer>
          <Table size="small">
            <TableHead><TableRow>
              {['Enabled', 'Provider', 'Model', 'Free eligible', 'Available', 'Assigned to', 'Requests', 'Tokens (actual / est.)',
                'Rate limit', 'Latency', 'Last error', 'Remaining quota'].map((h) => <TableCell key={h}>{h}</TableCell>)}
            </TableRow></TableHead>
            <TableBody>{models.map((m) => {
              const limited = m.rate_limited_for_s > 0 || m.quota_exhausted_for_s > 0
              const act = m.input_tokens.actual + m.output_tokens.actual
              const est = m.input_tokens.estimated + m.output_tokens.estimated
              return (
                <TableRow key={m.key}>
                  <TableCell><Tooltip title="Per-model enable/disable needs backend support (M02-T24). Remove the model from models.json and reload for now.">
                    <span><Switch size="small" checked disabled /></span></Tooltip></TableCell>
                  <TableCell>{m.provider}{m.kind === 'mock' && <> <MockChip /></>}</TableCell>
                  <TableCell>{m.id}</TableCell>
                  <TableCell><Tooltip title={m.eligibility}><Chip size="small" label={m.free_eligible ? 'yes' : 'no'}
                    color={m.free_eligible ? 'success' : 'error'} variant="outlined" /></Tooltip></TableCell>
                  <TableCell>{m.available == null ? 'unknown' : m.available ? 'yes' : 'no'}{m.circuit !== 'closed' && ` · circuit ${m.circuit}`}</TableCell>
                  <TableCell>{assigned(m.key).join(', ') || '—'}</TableCell>
                  <TableCell>{m.requests} ({m.ok_requests} ok)</TableCell>
                  <TableCell>{fmtNum(act)} / {fmtNum(est)}</TableCell>
                  <TableCell>{limited ? <Chip size="small" color="warning" label={m.quota_exhausted_for_s > 0
                    ? `quota exhausted ${m.quota_exhausted_for_s}s` : `limited ${m.rate_limited_for_s}s`} /> : 'ok'}</TableCell>
                  <TableCell>{m.latency_ms != null ? `${m.latency_ms} ms` : '—'}</TableCell>
                  <TableCell sx={{ maxWidth: 200 }}><Typography variant="caption" noWrap title={m.last_error ?? ''} sx={{ display: 'block' }}>{m.last_error ?? '—'}</Typography></TableCell>
                  <TableCell>{m.provider_reported_remaining ? JSON.stringify(m.provider_reported_remaining) : 'not reported'}</TableCell>
                </TableRow>)
            })}</TableBody>
          </Table>
        </TableContainer>
      </Section>
    </>
  )
}

export function TokensPanel({ d }: { d: FactoryData }) {
  const calls = d.calls.data ?? []
  const t = totals(calls)
  const tasks = new Map((d.project.data?.tasks ?? []).map((x) => [x.id, x.title]))
  const series = overTime(calls)
  const bucket = series.length > 1 ? series[1].start - series[0].start : null
  const rows = (g: ReturnType<typeof groupTokens>) => g.map((r) => ({ key: r.key, value: r.tokens, tip: `${r.key}: ${fmtNum(r.tokens)} tokens in ${r.calls} call(s)` }))
  return (
    <Section title="Token analytics" loading={d.calls.loading} error={d.calls.error} empty={!calls.length}
      emptyText="No model calls recorded for this project yet.">
      {t.mockCalls > 0 && <Box sx={{ mb: 1 }}><MockChip /> <Typography variant="caption">{t.mockCalls} of {t.calls} calls went to the mock provider.</Typography></Box>}
      <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1.5, mb: 2 }}>
        <Stat label="Input tokens" value={fmtNum(t.input)} />
        <Stat label="Output tokens" value={fmtNum(t.output)} />
        <Stat label="Actual" value={fmtNum(t.actual)} hint="provider-reported usage" />
        <Stat label="Estimated" value={fmtNum(t.estimated)} hint="provider returned no usage" />
        <Stat label="Model calls" value={t.calls} />
      </Box>
      <Box sx={{ display: 'grid', gridTemplateColumns: { md: '1fr 1fr', xs: '1fr' }, gap: 3 }}>
        <Box><Typography variant="subtitle2">Tokens per model</Typography><BarList rows={rows(groupTokens(calls, (c) => `${c.provider}:${c.model_id}`))} /></Box>
        <Box><Typography variant="subtitle2">Tokens per provider</Typography><BarList rows={rows(groupTokens(calls, (c) => c.provider))} /></Box>
        <Box><Typography variant="subtitle2">Tokens per agent</Typography><BarList rows={rows(groupTokens(calls, (c) => c.role))} /></Box>
        <Box><Typography variant="subtitle2">Tokens per task</Typography><BarList rows={rows(groupTokens(calls, (c) => c.task_id && (tasks.get(c.task_id) ?? c.task_id)))} /></Box>
      </Box>
      <Typography variant="subtitle2" sx={{ mt: 3 }}>Tokens over time{bucket ? ` (per ${bucket >= 60 ? `${bucket / 60} min` : `${bucket}s`})` : ''}</Typography>
      <BarList rows={series.map((s) => ({ key: fmtTime(s.start), value: s.tokens }))} />
    </Section>
  )
}
