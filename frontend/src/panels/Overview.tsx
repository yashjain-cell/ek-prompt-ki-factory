import { Box, Chip, Stack, Tooltip, Typography } from '@mui/material'
import type { FactoryData } from '../data'
import { STAGES, UNIMPLEMENTED_STAGES, estimateRemainingS, fmtDur, fmtNum, lastActivePhase, latestRound, pipelineState, taskTimings, totals } from '../derive'
import { MockChip, Section, Stat, StatusChip } from '../ui'

export function Overview({ d, now }: { d: FactoryData; now: number }) {
  const p = d.project.data
  const tasks = p?.tasks ?? []
  const count = (s: string) => tasks.filter((t) => t.status === s).length
  const timings = taskTimings(d.events)
  const remaining = p ? estimateRemainingS(tasks, timings, d.config.data?.max_concurrency ?? 1) : null
  const tok = totals(d.calls.data ?? [])
  const activeAgents = (d.agents.data?.active ?? []).filter((a) => a.project_id === p?.id)
  const activeModels = new Set(activeAgents.map((a) => tasks.find((t) => t.id === a.task_id)?.model_id).filter(Boolean))
  const usedModels = new Set((d.calls.data ?? []).map((c) => `${c.provider}:${c.model_id}`))
  const commits = tasks.filter((t) => t.evidence?.commit).length
  const terminal = ['COMPLETED', 'FAILED', 'CANCELLED'].includes(p?.status ?? '')
  const elapsed = p ? (terminal ? p.updated_at : now) - p.created_at : null
  const tr = latestRound(d.testRuns.data ?? [])

  return (
    <Section title="Overview" loading={d.project.loading} error={d.project.error} empty={!p} emptyText="Select or create a project.">
      {p && <>
        <Stack direction="row" spacing={1} sx={{ mb: 2, alignItems: 'center', flexWrap: 'wrap' }}>
          <Typography variant="subtitle1">{p.name}</Typography><StatusChip s={p.status} />
          {p.resume_phase && <Chip size="small" variant="outlined" label={`resumes at ${p.resume_phase}`} />}
          {tok.mockCalls > 0 && <MockChip />}
          {p.error && <Typography variant="body2" color="warning.main">{p.error.message}</Typography>}
        </Stack>
        <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1.5 }}>
          <Stat label="Factory" value={d.health.data?.status ?? '—'} hint={d.health.data?.competition_mode ? 'competition mode' : 'dev mode'} />
          <Stat label="Total tasks" value={tasks.length} />
          <Stat label="Completed" value={count('done')} />
          <Stat label="Pending" value={count('pending')} />
          <Stat label="Running" value={count('running')} />
          <Stat label="Failed" value={count('failed')} />
          <Stat label="Blocked" value={count('blocked')} />
          <Stat label="Active agents" value={activeAgents.length} />
          <Stat label="Elapsed" value={fmtDur(elapsed)} />
          <Stat label="Remaining" estimate value={terminal ? '—' : fmtDur(remaining)}
            hint={remaining == null && !terminal ? 'no finished tasks to base it on' : 'avg task time × open tasks'} />
          <Stat label="Tokens (actual)" value={fmtNum(tok.actual)} hint="provider-reported" />
          <Stat label="Tokens (estimated)" value={fmtNum(tok.estimated)} hint="provider gave no usage" />
          <Stat label="Active models" value={activeModels.size} hint={`${usedModels.size} used so far`} />
          <Stat label="Git commits" value={commits} hint="task commits merged" />
          <Stat label="Tests passed / failed" value={tr.passed == null ? '—' : `${tr.passed} / ${tr.failed}`}
            hint={!tr.round ? 'no test runs yet' : tr.passed == null ? `round ${tr.round}: runner printed no counts` : `round ${tr.round}`} />
        </Box>
      </>}
    </Section>
  )
}

export function Pipeline({ d }: { d: FactoryData }) {
  const p = d.project.data
  if (!p) return null
  const st = pipelineState(p)
  const stopped = st.terminal ? lastActivePhase(d.events) : null
  const current = st.stage ?? (stopped ? pipelineState({ status: stopped, resume_phase: null }).stage : null)
  const idx = current ? STAGES.indexOf(current) : st.done ? STAGES.length : -1
  return (
    <Section title="Pipeline">
      <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.5, alignItems: 'center' }} aria-label="pipeline">
        {STAGES.map((s, i) => {
          const na = UNIMPLEMENTED_STAGES.includes(s)
          const isCur = i === idx
          const color = isCur ? (st.hold || st.terminal ? 'warning' : 'primary') : i < idx && !na ? 'success' : 'default'
          return (
            <Box key={s} sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
              <Tooltip title={na ? 'No backend phase for this stage yet' : isCur ? (st.hold ?? st.terminal ?? 'current stage') : ''}>
                <Chip data-current={isCur || undefined} label={na ? `${s} (n/a)` : s} color={color as any}
                  variant={isCur ? 'filled' : 'outlined'} sx={{ opacity: na ? 0.5 : 1 }} />
              </Tooltip>
              {i < STAGES.length - 1 && <Typography color="text.secondary">→</Typography>}
            </Box>
          )
        })}
      </Box>
      {(st.hold || st.terminal) && <Typography variant="body2" color="warning.main" sx={{ mt: 1 }}>
        {st.hold ? `${st.hold} at ${current ?? '?'}` : `${st.terminal}${current ? ` during ${current}` : ''}`}
      </Typography>}
    </Section>
  )
}
