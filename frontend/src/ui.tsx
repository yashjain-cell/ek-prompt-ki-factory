// Reusable building blocks: panel states, stat tiles, bar chart, the reason/confirm dialog.
import { createContext, useContext, useState, type ReactNode } from 'react'
import {
  Alert, Box, Button, Card, CardContent, Chip, CircularProgress, Dialog, DialogActions, DialogContent,
  DialogContentText, DialogTitle, TextField, Tooltip, Typography,
} from '@mui/material'
import { ApiError } from './api'

/** Loading / error / empty / content, in that order. Every panel goes through this. */
export function Section({ title, loading, error, empty, emptyText, actions, children }: {
  title: string; loading?: boolean; error?: unknown; empty?: boolean; emptyText?: string
  actions?: ReactNode; children?: ReactNode
}) {
  let body: ReactNode = children
  if (error) body = <Alert severity="error">{errText(error)}</Alert>
  else if (loading) body = <Box sx={{ py: 3, textAlign: 'center' }}><CircularProgress size={24} aria-label="loading" /></Box>
  else if (empty) body = <Typography color="text.secondary" sx={{ py: 2 }}>{emptyText ?? 'Nothing yet.'}</Typography>
  return (
    <Card variant="outlined" sx={{ mb: 2 }}>
      <CardContent>
        <Box sx={{ display: 'flex', alignItems: 'center', mb: 1.5, gap: 1 }}>
          <Typography variant="h6" sx={{ flex: 1 }}>{title}</Typography>{actions}
        </Box>
        {body}
      </CardContent>
    </Card>
  )
}

export const errText = (e: unknown) =>
  e instanceof ApiError ? `${e.body.code}: ${e.body.message}` : e instanceof Error ? e.message : String(e)

/** Shown where the backend data source doesn't exist yet. Honest, not a placeholder metric. */
export function NotBuilt({ what, task }: { what: string; task: string }) {
  return <Alert severity="info" variant="outlined">{what} is not produced by the backend yet ({task}). Nothing is shown rather than made up.</Alert>
}

export function Stat({ label, value, hint, estimate }: { label: string; value: ReactNode; hint?: string; estimate?: boolean }) {
  return (
    <Card variant="outlined" sx={{ minWidth: 150, flex: '1 1 150px' }}>
      <CardContent sx={{ py: 1.5, '&:last-child': { pb: 1.5 } }}>
        <Typography variant="caption" color="text.secondary">{label}{estimate && ' (estimate)'}</Typography>
        <Typography variant="h5" sx={{ fontVariantNumeric: 'tabular-nums' }}>{value}</Typography>
        {hint && <Typography variant="caption" color="text.secondary">{hint}</Typography>}
      </CardContent>
    </Card>
  )
}

export const MockChip = () => <Chip size="small" color="warning" variant="outlined" label="MOCK provider — not an AI model" />

const STATUS_COLOR: Record<string, 'default' | 'primary' | 'success' | 'warning' | 'error' | 'info'> = {
  done: 'success', COMPLETED: 'success', running: 'primary', review: 'info', pending: 'default', IDLE: 'default',
  failed: 'error', FAILED: 'error', blocked: 'warning', BLOCKED: 'warning', PAUSED: 'warning',
  cancelled: 'default', CANCELLED: 'default',
}
export const StatusChip = ({ s }: { s: string }) =>
  <Chip size="small" label={s} color={STATUS_COLOR[s] ?? 'primary'} variant={s === s.toUpperCase() ? 'filled' : 'outlined'} />

/** Single-series horizontal bars: one hue, no legend, value as text, hover tooltip per bar. */
export function BarList({ rows, unit = 'tokens' }: { rows: { key: string; value: number; tip?: string }[]; unit?: string }) {
  const max = Math.max(1, ...rows.map((r) => r.value))
  return (
    <Box role="table">
      {rows.map((r) => (
        <Tooltip key={r.key} title={r.tip ?? `${r.key}: ${r.value.toLocaleString()} ${unit}`} placement="top-start">
          <Box role="row" sx={{ display: 'grid', gridTemplateColumns: 'minmax(120px, 30%) 1fr 90px', gap: 1, alignItems: 'center', py: 0.5 }}>
            <Typography role="cell" variant="body2" noWrap title={r.key}>{r.key}</Typography>
            <Box sx={{ height: 12, borderRadius: '0 4px 4px 0', bgcolor: 'primary.main', width: `${(r.value / max) * 100}%`, minWidth: r.value ? 2 : 0 }} />
            <Typography role="cell" variant="body2" sx={{ textAlign: 'right', fontVariantNumeric: 'tabular-nums' }}>{r.value.toLocaleString()}</Typography>
          </Box>
        </Tooltip>
      ))}
    </Box>
  )
}

// ---------------------------------------------------------------- operator identity + audited actions
export const ActorContext = createContext<{ actor: string; setActor: (a: string) => void }>({ actor: '', setActor: () => {} })
export const useActor = () => useContext(ActorContext)

/**
 * Button that asks for a reason (always: every human action is audited) and, when `destructive`,
 * an explicit confirmation. Calls `run(reason)` and reports errors inline.
 */
export function ActionButton({ label, title, run, destructive, disabled, variant = 'outlined', color, size = 'small' }: {
  label: string; title?: string; run: (reason: string) => Promise<unknown>; destructive?: boolean; disabled?: boolean
  variant?: 'outlined' | 'contained' | 'text'; color?: 'primary' | 'error' | 'warning' | 'success' | 'inherit'; size?: 'small' | 'medium'
}) {
  const { actor } = useActor()
  const [open, setOpen] = useState(false)
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<unknown>(null)
  const go = async () => {
    setBusy(true); setErr(null)
    try { await run(reason.trim()); setOpen(false); setReason('') } catch (e) { setErr(e) } finally { setBusy(false) }
  }
  return (
    <>
      <Button size={size} variant={variant} color={color ?? (destructive ? 'error' : 'primary')} disabled={disabled}
        onClick={() => setOpen(true)}>{label}</Button>
      <Dialog open={open} onClose={() => !busy && setOpen(false)} fullWidth maxWidth="sm">
        <DialogTitle>{title ?? label}</DialogTitle>
        <DialogContent>
          {destructive && <DialogContentText color="error" sx={{ mb: 2 }}>This can't be undone. Please confirm.</DialogContentText>}
          {!actor && <Alert severity="warning" sx={{ mb: 2 }}>Set your operator name (top right) first. Every action is audited.</Alert>}
          <TextField autoFocus fullWidth label="Reason (recorded in the audit log)" value={reason}
            onChange={(e) => setReason(e.target.value)} multiline minRows={2} />
          {err != null && <Alert severity="error" sx={{ mt: 2 }}>{errText(err)}</Alert>}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setOpen(false)} disabled={busy}>Back</Button>
          <Button variant="contained" color={destructive ? 'error' : 'primary'} disabled={busy || !reason.trim() || !actor}
            onClick={go}>{destructive ? `Confirm ${label.toLowerCase()}` : label}</Button>
        </DialogActions>
      </Dialog>
    </>
  )
}
