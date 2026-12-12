import { Fragment, useState } from 'react'
import {
  Alert, Box, Button, Checkbox, Chip, FormControlLabel, Stack, Table, TableBody, TableCell, TableHead, TableRow, TextField, Tooltip, Typography,
} from '@mui/material'
import { api, type Project } from '../api'
import type { FactoryData } from '../data'
import { decisions, fmtDur, latestReview, latestRound } from '../derive'
import { ActionButton, NotBuilt, Section, StatusChip, errText, useActor } from '../ui'

const can = (p: Project | null) => ({
  start: p?.status === 'IDLE',
  pause: !!p && ['ANALYZING', 'PLANNING', 'EXECUTING', 'INTEGRATING', 'TESTING', 'REVIEWING', 'DELIVERING'].includes(p.status),
  resume: !!p && ['PAUSED', 'BLOCKED'].includes(p.status),
  cancel: !!p && !['COMPLETED', 'FAILED', 'CANCELLED'].includes(p.status),
})

export function Controls({ d }: { d: FactoryData }) {
  const { actor } = useActor()
  const p = d.project.data
  const c = can(p)
  const act = (a: 'start' | 'pause' | 'resume' | 'cancel') => (reason: string) => api.action(p!.id, a, { actor, reason }).then(d.refresh)
  const [target, setTarget] = useState('main')
  const [merged, setMerged] = useState<string | null>(null)
  const merge = (reason: string) => api.merge(p!.id, target.trim(), { actor, reason })
    .then((r) => { setMerged(`${r.mode} of ${r.target}: ${r.from.slice(0, 10)} → ${r.to.slice(0, 10)}`); d.refresh() })
  return (
    <Section title="Factory controls" empty={!p} emptyText="Select or create a project to control it.">
      {p && <Stack direction="row" spacing={1} sx={{ flexWrap: 'wrap' }}>
        <ActionButton variant="contained" label="Start" disabled={!c.start} run={act('start')} />
        <ActionButton label="Pause" disabled={!c.pause} run={act('pause')} color="warning" />
        <ActionButton label="Resume" disabled={!c.resume} run={act('resume')} color="success" />
        <ActionButton label="Stop safely" title="Cancel project" destructive disabled={!c.cancel} run={act('cancel')} />
        <Button size="small" href={api.reportUrl(p.id)} target="_blank" rel="noreferrer"
          title="Built now from the stored data; the copy written at delivery is in FACTORYX_HOME/deliveries">
          {p.status === 'COMPLETED' ? 'View final report' : 'View report so far'}</Button>
      </Stack>}
      {p?.status === 'COMPLETED' && <Stack direction="row" spacing={1} sx={{ mt: 2, alignItems: 'center', flexWrap: 'wrap' }}>
        <TextField size="small" label="Merge delivery into branch" value={target} onChange={(e) => setTarget(e.target.value)} />
        <ActionButton label="Approve merge" title={`Merge ${p.workspace?.branch ?? 'the delivery'} into ${target}`} destructive
          disabled={!target.trim()} run={merge} color="success" />
        <Typography variant="caption" color="text.secondary">Fast-forward or a normal merge, never a force. Your branch is untouched until you approve.</Typography>
        {merged && <Alert severity="success">Merged: {merged}</Alert>}
      </Stack>}
    </Section>
  )
}

export function NewProject({ d, onCreated }: { d: FactoryData; onCreated: (id: string) => void }) {
  const { actor } = useActor()
  const [f, setF] = useState({ name: '', repo_path: '', requirement: '', confidential: false })
  const [err, setErr] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)
  const submit = async () => {
    setBusy(true); setErr(null)
    try {
      const p = await api.createProject({ ...f, actor })
      setF({ name: '', repo_path: '', requirement: '', confidential: false })
      d.refresh(); onCreated(p.id)
    } catch (e) { setErr(e) } finally { setBusy(false) }
  }
  return (
    <Section title="Submit requirement (new project)">
      <Stack spacing={1.5}>
        <TextField size="small" label="Project name" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
        <TextField size="small" label="Repository path (git repo, or empty folder for a new app)" value={f.repo_path}
          onChange={(e) => setF({ ...f, repo_path: e.target.value })} />
        <TextField label="Requirement" multiline minRows={4} value={f.requirement} onChange={(e) => setF({ ...f, requirement: e.target.value })} />
        <FormControlLabel control={<Checkbox checked={f.confidential} onChange={(e) => setF({ ...f, confidential: e.target.checked })} />}
          label="Confidential: only local models may see this code" />
        {!actor && <Alert severity="warning">Set your operator name (top right) first.</Alert>}
        {err != null && <Alert severity="error">{errText(err)}</Alert>}
        <Box><Button variant="contained" disabled={busy || !actor || !f.name || !f.repo_path || !f.requirement} onClick={submit}>Create project</Button></Box>
        <Typography variant="caption" color="text.secondary">The project is created IDLE; press Start to run it.</Typography>
      </Stack>
    </Section>
  )
}

export function ChangeRequests() {
  return (
    <Section title="Change requests">
      <NotBuilt what="Change requests and impact analysis" task="M06" />
      <TextField fullWidth multiline minRows={3} disabled label="Change request" sx={{ mt: 2 }} />
      <Button sx={{ mt: 1 }} variant="contained" disabled>Submit change request</Button>
    </Section>
  )
}

const RUN_COLOR = { PASSED: 'success', FAILED: 'error', BLOCKED: 'warning', NOT_RUN: 'default' } as const
const SEV_COLOR = { critical: 'error', major: 'warning', minor: 'default' } as const
const GATE_COLOR = { VERIFIED: 'success', UNVERIFIED: 'warning', BLOCKED: 'error' } as const
const COND_COLOR = { pass: 'success', missing: 'warning', fail: 'error' } as const

export function Quality({ d }: { d: FactoryData }) {
  const [open, setOpen] = useState<number | null>(null)
  const tasks = d.project.data?.tasks ?? []
  const { round, runs } = latestRound(d.testRuns.data ?? [])
  const review = latestReview(tasks)
  const gateRep = d.quality.data
  const byKind = (k: string) => {
    const rs = runs.filter((r) => r.kind === k)
    if (!rs.length) return 'not discovered'
    for (const s of ['BLOCKED', 'FAILED', 'NOT_RUN', 'PASSED'] as const) if (rs.some((r) => r.status === s)) return s
    return '—'
  }
  return (
    <>
      <Section title={`Checks${round ? ` · round ${round}` : ''}`} loading={d.testRuns.loading} error={d.testRuns.error}
        empty={!runs.length} emptyText="No checks have run yet. They run in the TESTING phase, on the integrated code.">
        <Stack direction="row" spacing={1} sx={{ mb: 2, flexWrap: 'wrap' }}>
          {['test', 'build', 'lint', 'typecheck'].map((k) => {
            const s = byKind(k)
            return <Chip key={k} label={`${k}: ${s}`} color={(RUN_COLOR as any)[s] ?? 'default'} variant="outlined" />
          })}
          {runs[0]?.commit_sha && <Chip label={`commit ${runs[0].commit_sha.slice(0, 10)}`} variant="outlined" />}
        </Stack>
        <Table size="small">
          <TableHead><TableRow><TableCell>Kind</TableCell><TableCell>Command</TableCell><TableCell>Status</TableCell>
            <TableCell>Passed / failed / skipped</TableCell><TableCell>Duration</TableCell><TableCell>Reason</TableCell><TableCell /></TableRow></TableHead>
          <TableBody>{runs.map((r) => (
            <Fragment key={r.id}>
              <TableRow>
                <TableCell>{r.kind}</TableCell>
                <TableCell sx={{ fontFamily: 'monospace', fontSize: 12 }}>{r.cwd !== '.' && `${r.cwd}$ `}{r.argv.join(' ') || '—'}</TableCell>
                <TableCell><Chip size="small" label={r.status} color={RUN_COLOR[r.status]} /></TableCell>
                <TableCell>{r.passed == null ? '—' : `${r.passed} / ${r.failed} / ${r.skipped}`}</TableCell>
                <TableCell>{fmtDur(r.duration_s)}</TableCell>
                <TableCell>{r.reason || '—'}</TableCell>
                <TableCell>{r.output && <Button size="small" onClick={() => setOpen(open === r.id ? null : r.id)}>{open === r.id ? 'Hide' : 'Output'}</Button>}</TableCell>
              </TableRow>
              {open === r.id && <TableRow><TableCell colSpan={7}>
                <Box component="pre" sx={{ fontSize: 12, maxHeight: 320, overflow: 'auto', m: 0, whiteSpace: 'pre-wrap' }}>{r.output}</Box>
              </TableCell></TableRow>}
            </Fragment>))}
          </TableBody>
        </Table>
      </Section>
      <Section title={`Code review${review ? ` · round ${review.round}` : ''}`} empty={!review}
        emptyText="No review yet. An independent reviewer checks the integrated diff in the REVIEWING phase, after the checks pass.">
        {review && <>
          <Stack direction="row" spacing={1} sx={{ mb: 1, flexWrap: 'wrap' }}>
            <StatusChip s={review.task.status} />
            {(['critical', 'major', 'minor'] as const).map((s) =>
              <Chip key={s} label={`${s}: ${review.counts[s]}`} color={review.counts[s] ? SEV_COLOR[s] : 'default'} variant="outlined" />)}
          </Stack>
          {review.task.result?.summary && <Typography variant="body2" sx={{ mb: 1 }}>{review.task.result.summary}</Typography>}
          {review.findings.length > 0 && <Table size="small">
            <TableHead><TableRow><TableCell>Severity</TableCell><TableCell>Where</TableCell><TableCell>Finding</TableCell><TableCell>Requirement</TableCell></TableRow></TableHead>
            <TableBody>{review.findings.map((f, i) => (
              <TableRow key={i}>
                <TableCell><Chip size="small" label={f.severity} color={SEV_COLOR[f.severity]} /></TableCell>
                <TableCell sx={{ fontFamily: 'monospace', fontSize: 12 }}>{f.file ? `${f.file}${f.line ? `:${f.line}` : ''}` : '—'}</TableCell>
                <TableCell>{f.message}</TableCell>
                <TableCell>{f.requirement || '—'}</TableCell>
              </TableRow>))}</TableBody>
          </Table>}
          <Typography variant="caption" color="text.secondary">Critical and major findings are sent back for repair automatically, within the repair limits.</Typography>
        </>}
      </Section>
      <Section title="Security">
        <NotBuilt what="Security audit findings" task="M05-T05" />
      </Section>
      <Section title={`Quality gate${gateRep?.status ? ` · ${gateRep.status}` : ''}`} loading={d.quality.loading} error={d.quality.error}
        empty={!gateRep?.tasks.length} emptyText="No planned tasks yet. Each task is VERIFIED only with evidence: merged, checks passed, reviewed, every criterion met.">
        <Typography variant="caption" color="text.secondary" component="div" sx={{ mb: 1 }}>
          Evidence for the current integration commit{gateRep?.commit ? ` ${gateRep.commit.slice(0, 10)}` : ''}. Missing evidence is UNVERIFIED, never assumed.
        </Typography>
        <Table size="small">
          <TableHead><TableRow><TableCell>Task</TableCell><TableCell>Verdict</TableCell><TableCell>Conditions</TableCell><TableCell>Acceptance criteria</TableCell></TableRow></TableHead>
          <TableBody>{gateRep?.tasks.map((g) => (
            <TableRow key={g.task_id}>
              <TableCell>{g.title}</TableCell>
              <TableCell><Chip size="small" label={g.status} color={GATE_COLOR[g.status]} /></TableCell>
              <TableCell>{Object.entries(g.conditions).map(([k, c]) => (
                <Tooltip key={k} title={c.detail}><Chip size="small" variant="outlined" sx={{ m: 0.25 }} label={`${k}: ${c.state}`} color={COND_COLOR[c.state]} /></Tooltip>))}</TableCell>
              <TableCell>{g.criteria.map((c, i) => (
                <Typography key={i} variant="body2">{c.met === true ? '✔' : c.met === false ? '✘' : '?'} {c.text}
                  {c.evidence && <Typography component="span" variant="caption" color="text.secondary"> · {c.evidence}</Typography>}</Typography>))}</TableCell>
            </TableRow>))}</TableBody>
        </Table>
      </Section>
    </>
  )
}

export function Interventions({ d }: { d: FactoryData }) {
  const { actor } = useActor()
  const maxRetries = d.config.data?.max_retries ?? 3
  const queue = decisions(d.project.data, d.project.data?.tasks ?? [], maxRetries)
  const audit = d.audit.data ?? []
  return (
    <>
      <Section title="Decisions needing a human" empty={!queue.length} emptyText="Nothing needs a decision right now.">
        {queue.map((q) => (
          <Alert key={q.id} severity={q.status === 'FAILED' || q.status === 'failed' ? 'error' : 'warning'} sx={{ mb: 1 }}
            action={<Stack direction="row" spacing={1}>
              {q.kind === 'project' && q.status === 'BLOCKED' &&
                <ActionButton label="Resume" run={(reason) => api.action(q.id, 'resume', { actor, reason }).then(d.refresh)} />}
              {q.kind === 'project' && q.status === 'BLOCKED' &&
                <ActionButton label="Cancel" destructive run={(reason) => api.action(q.id, 'cancel', { actor, reason }).then(d.refresh)} />}
              {q.kind === 'task' &&
                <ActionButton label="Retry" run={(reason) => api.taskTransition(q.id, 'pending', { actor, reason }).then(d.refresh)} />}
              {q.kind === 'task' &&
                <ActionButton label="Cancel task" destructive run={(reason) => api.taskTransition(q.id, 'cancelled', { actor, reason }).then(d.refresh)} />}
            </Stack>}>
            <b>{q.kind === 'project' ? 'Project' : 'Task'} “{q.title}” is {q.status}.</b> {q.reason}
          </Alert>
        ))}
      </Section>
      <Section title="Human action audit" loading={d.audit.loading} error={d.audit.error} empty={!audit.length} emptyText="No human actions yet.">
        <Table size="small">
          <TableHead><TableRow><TableCell>Time</TableCell><TableCell>Actor</TableCell><TableCell>Action</TableCell><TableCell>Reason</TableCell></TableRow></TableHead>
          <TableBody>{audit.map((e) => (
            <TableRow key={e.id}><TableCell>{new Date(e.ts * 1000).toLocaleString()}</TableCell><TableCell>{e.actor.slice(6)}</TableCell>
              <TableCell>{e.type}{e.data.to ? ` → ${e.data.to}` : ''}</TableCell><TableCell>{e.data.reason ?? '—'}</TableCell></TableRow>))}
          </TableBody>
        </Table>
      </Section>
    </>
  )
}
