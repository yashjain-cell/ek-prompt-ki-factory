// "How it works" guide. Read-only: renders guide.json and never calls the backend.
// To change or extend the guide, edit guide.json; these components only lay it out.
import type { ReactNode } from 'react'
import {
  Accordion, AccordionDetails, AccordionSummary, Alert, Box, Button, Card, CardContent, Chip, Stack, Typography,
} from '@mui/material'
import AccountTree from '@mui/icons-material/AccountTree'
import AddCircleOutline from '@mui/icons-material/AddCircleOutline'
import ArrowForward from '@mui/icons-material/ArrowForward'
import AutoAwesome from '@mui/icons-material/AutoAwesome'
import Build from '@mui/icons-material/Build'
import CallSplit from '@mui/icons-material/CallSplit'
import ChangeCircle from '@mui/icons-material/ChangeCircle'
import Code from '@mui/icons-material/Code'
import Dashboard from '@mui/icons-material/Dashboard'
import DataUsage from '@mui/icons-material/DataUsage'
import ExpandMore from '@mui/icons-material/ExpandMore'
import FactCheck from '@mui/icons-material/FactCheck'
import HelpOutline from '@mui/icons-material/HelpOutline'
import Lightbulb from '@mui/icons-material/Lightbulb'
import LocalShipping from '@mui/icons-material/LocalShipping'
import Memory from '@mui/icons-material/Memory'
import PanTool from '@mui/icons-material/PanTool'
import PlayArrow from '@mui/icons-material/PlayArrow'
import Psychology from '@mui/icons-material/Psychology'
import RateReview from '@mui/icons-material/RateReview'
import Schedule from '@mui/icons-material/Schedule'
import Science from '@mui/icons-material/Science'
import SmartToy from '@mui/icons-material/SmartToy'
import Timeline from '@mui/icons-material/Timeline'
import VerifiedUser from '@mui/icons-material/VerifiedUser'
import ViewKanban from '@mui/icons-material/ViewKanban'
import WarningAmber from '@mui/icons-material/WarningAmber'
import guideJson from './guide.json'

// ---------------------------------------------------------------- content model (the shape of guide.json)
export interface IconText { icon: string; title: string; text: string }
export interface WorkflowStep {
  id: string; icon: string; title: string; phase: string; tab: string
  what: string; input: string; output: string; responsible: string
}
export interface TabGuide {
  name: string; icon: string; purpose: string; can: string[]; how: string; when: string; next: string; status?: string
}
export interface Guide {
  version: number; title: string
  intro: { headline: string; summary: string; why: IconText[] }
  capabilities: IconText[]
  workflow: { lead: string; steps: WorkflowStep[]; hold: { title: string; text: string } }
  tabs: TabGuide[]
  gettingStarted: { steps: { title: string; text: string }[]; example: { title: string; text: string; note: string } }
  tips: { icon: string; text: string }[]
  faq: { q: string; a: string }[]
  comingSoon: { title: string; text: string }[]
}

export const guide: Guide = guideJson      // the compiler checks guide.json against the model above

// Icon names used in guide.json. An unknown name falls back to a neutral icon rather than breaking the page.
export const ICONS: Record<string, typeof AutoAwesome> = {
  help: HelpOutline, verified: VerifiedUser, models: Memory, human: PanTool, agents: SmartToy, branch: CallSplit,
  testing: Science, repair: Build, review: RateReview, gate: FactCheck, delivery: LocalShipping, dashboard: Dashboard,
  create: AddCircleOutline, start: PlayArrow, analyze: Psychology, plan: AccountTree, code: Code, tasks: ViewKanban,
  tokens: DataUsage, activity: Timeline, change: ChangeCircle, tip: Lightbulb, warning: WarningAmber,
}
const Icon = ({ name, color = 'primary' }: { name: string; color?: 'primary' | 'warning' | 'success' | 'inherit' }) => {
  const C = ICONS[name] ?? AutoAwesome
  return <C color={color} aria-hidden />
}

const SECTIONS = [
  ['what', 'What it is'], ['capabilities', 'What it can do'], ['workflow', 'Workflow'], ['tabs', 'The tabs'],
  ['start', 'Get started'], ['faq', 'FAQ'],
] as const
const sectionId = (id: string) => `guide-${id}`

// ---------------------------------------------------------------- reusable building blocks
function GuideSection({ id, title, lead, children }: { id: string; title: string; lead?: string; children: ReactNode }) {
  return (
    <Box component="section" id={sectionId(id)} aria-labelledby={`${sectionId(id)}-title`} sx={{ mb: 5, scrollMarginTop: 120 }}>
      <Typography id={`${sectionId(id)}-title`} variant="h5" component="h2" sx={{ fontWeight: 700, mb: lead ? 0.5 : 2 }}>{title}</Typography>
      {lead && <Typography color="text.secondary" sx={{ mb: 2 }}>{lead}</Typography>}
      {children}
    </Box>
  )
}

const grid = (lg: number) => ({ display: 'grid', gap: 2, gridTemplateColumns: { xs: 'minmax(0, 1fr)', sm: 'repeat(2, minmax(0, 1fr))', lg: `repeat(${lg}, minmax(0, 1fr))` } })

function IconCard({ item }: { item: IconText }) {
  return (
    <Card variant="outlined" sx={{ height: '100%' }}>
      <CardContent>
        <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center', mb: 1 }}>
          <Icon name={item.icon} />
          <Typography variant="subtitle1" component="h3" sx={{ fontWeight: 600 }}>{item.title}</Typography>
        </Stack>
        <Typography variant="body2" color="text.secondary">{item.text}</Typography>
      </CardContent>
    </Card>
  )
}

function Labelled({ label, children }: { label: string; children: ReactNode }) {
  return (
    <Box sx={{ mb: 1 }}>
      <Typography variant="overline" color="text.secondary" sx={{ lineHeight: 1.6 }}>{label}</Typography>
      <Typography variant="body2">{children}</Typography>
    </Box>
  )
}

function OpenTab({ tab, onOpenTab }: { tab: string; onOpenTab?: (tab: string) => void }) {
  if (!onOpenTab) return null
  return <Button size="small" endIcon={<ArrowForward />} onClick={() => onOpenTab(tab)}>Open {tab}</Button>
}

function StepCard({ step, n, last, onOpenTab }: { step: WorkflowStep; n: number; last: boolean; onOpenTab?: (tab: string) => void }) {
  return (
    <Box component="li" sx={{ display: 'flex', gap: 2, listStyle: 'none' }}>
      <Box sx={{ display: 'flex', flexDirection: 'column', alignItems: 'center' }}>
        <Box aria-hidden sx={{ width: 36, height: 36, borderRadius: '50%', bgcolor: 'primary.main', color: 'primary.contrastText',
          display: 'grid', placeItems: 'center', fontWeight: 700, flexShrink: 0 }}>{n}</Box>
        {!last && <Box sx={{ width: 2, flex: 1, bgcolor: 'divider', my: 0.5 }} />}
      </Box>
      <Card variant="outlined" sx={{ flex: 1, minWidth: 0, mb: 2 }}>
        <CardContent>
          <Stack direction="row" spacing={1} sx={{ alignItems: 'center', flexWrap: 'wrap', rowGap: 1, mb: 1 }}>
            <Icon name={step.icon} />
            <Typography variant="h6" component="h3" sx={{ fontWeight: 600 }}>{step.title}</Typography>
            <Chip size="small" variant="outlined" label={step.phase} />
          </Stack>
          <Typography sx={{ mb: 1.5 }}>{step.what}</Typography>
          <Box sx={{ display: 'grid', gap: 1, gridTemplateColumns: { xs: 'minmax(0, 1fr)', md: 'repeat(3, minmax(0, 1fr))' } }}>
            <Labelled label="You provide">{step.input}</Labelled>
            <Labelled label="You get">{step.output}</Labelled>
            <Labelled label="Done by">{step.responsible}</Labelled>
          </Box>
          <OpenTab tab={step.tab} onOpenTab={onOpenTab} />
        </CardContent>
      </Card>
    </Box>
  )
}

function TabCard({ t, onOpenTab }: { t: TabGuide; onOpenTab?: (tab: string) => void }) {
  const coming = t.status === 'coming'
  return (
    <Card variant="outlined" sx={{ height: '100%', display: 'flex', flexDirection: 'column', opacity: coming ? 0.85 : 1 }}>
      <CardContent sx={{ flex: 1 }}>
        <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center', mb: 1 }}>
          <Icon name={t.icon} />
          <Typography variant="subtitle1" component="h3" sx={{ fontWeight: 600 }}>{t.name}</Typography>
          {coming && <Chip size="small" icon={<Schedule />} label="Coming later" />}
        </Stack>
        <Typography variant="body2" sx={{ mb: 1 }}>{t.purpose}</Typography>
        <Accordion disableGutters elevation={0} sx={{ '&:before': { display: 'none' }, bgcolor: 'transparent' }}>
          <AccordionSummary expandIcon={<ExpandMore />} sx={{ px: 0 }}>
            <Typography variant="body2" color="primary">Details</Typography>
          </AccordionSummary>
          <AccordionDetails sx={{ px: 0 }}>
            <Typography variant="overline" color="text.secondary">What you can do</Typography>
            <Box component="ul" sx={{ mt: 0, pl: 2.5 }}>
              {t.can.map((c) => <Typography key={c} component="li" variant="body2">{c}</Typography>)}
            </Box>
            <Labelled label="How it works">{t.how}</Labelled>
            <Labelled label="When to use it">{t.when}</Labelled>
            <Labelled label="What happens next">{t.next}</Labelled>
          </AccordionDetails>
        </Accordion>
      </CardContent>
      {!coming && <Box sx={{ px: 1, pb: 1 }}><OpenTab tab={t.name} onOpenTab={onOpenTab} /></Box>}
    </Card>
  )
}

// ---------------------------------------------------------------- the page
export function HowItWorks({ onOpenTab, content = guide }: { onOpenTab?: (tab: string) => void; content?: Guide }) {
  const g = content
  const jump = (id: string) => document.getElementById(sectionId(id))?.scrollIntoView?.({ behavior: 'smooth', block: 'start' })
  return (
    <Box sx={{ maxWidth: 1200, mx: 'auto', overflowWrap: 'anywhere' }}>
      <Card sx={{ mb: 3, color: 'primary.contrastText', background: (t) => `linear-gradient(135deg, ${t.palette.primary.dark}, ${t.palette.primary.main})` }}>
        <CardContent sx={{ p: { xs: 3, md: 5 } }}>
          <Stack direction="row" spacing={1} sx={{ alignItems: 'center', mb: 1 }}>
            <AutoAwesome aria-hidden />
            <Typography variant="overline">{g.title}</Typography>
          </Stack>
          <Typography variant="h4" component="h1" sx={{ fontWeight: 700, mb: 2, fontSize: { xs: '1.6rem', md: '2.1rem' } }}>{g.intro.headline}</Typography>
          <Typography sx={{ opacity: 0.92, maxWidth: 900 }}>{g.intro.summary}</Typography>
        </CardContent>
      </Card>

      <Stack component="nav" aria-label="Guide sections" direction="row" sx={{ flexWrap: 'wrap', gap: 1, mb: 4 }}>
        {SECTIONS.map(([id, label]) => <Chip key={id} label={label} clickable variant="outlined" onClick={() => jump(id)} />)}
      </Stack>

      <GuideSection id="what" title="Why FactoryX">
        <Box sx={grid(4)}>{g.intro.why.map((w) => <IconCard key={w.title} item={w} />)}</Box>
      </GuideSection>

      <GuideSection id="capabilities" title="What the factory can do">
        <Box sx={grid(4)}>{g.capabilities.map((c) => <IconCard key={c.title} item={c} />)}</Box>
      </GuideSection>

      <GuideSection id="workflow" title="The workflow, step by step" lead={g.workflow.lead}>
        <Box component="ol" sx={{ p: 0, m: 0 }}>
          {g.workflow.steps.map((s, i) => <StepCard key={s.id} step={s} n={i + 1} last={i === g.workflow.steps.length - 1} onOpenTab={onOpenTab} />)}
        </Box>
        <Alert severity="info" icon={<PanTool />}><b>{g.workflow.hold.title}.</b> {g.workflow.hold.text}</Alert>
      </GuideSection>

      <GuideSection id="tabs" title="What each tab is for">
        <Box sx={grid(3)}>{g.tabs.map((t) => <TabCard key={t.name} t={t} onOpenTab={onOpenTab} />)}</Box>
      </GuideSection>

      <GuideSection id="start" title="Get started">
        <Box sx={{ display: 'grid', gap: 3, gridTemplateColumns: { xs: 'minmax(0, 1fr)', md: 'minmax(0, 3fr) minmax(0, 2fr)' } }}>
          <Box component="ol" sx={{ m: 0, pl: 3 }}>
            {g.gettingStarted.steps.map((s) => (
              <Box component="li" key={s.title} sx={{ mb: 1.5 }}>
                <Typography sx={{ fontWeight: 600 }}>{s.title}</Typography>
                <Typography variant="body2" color="text.secondary">{s.text}</Typography>
              </Box>))}
          </Box>
          <Stack spacing={2}>
            <Card variant="outlined">
              <CardContent>
                <Typography variant="overline" color="text.secondary">{g.gettingStarted.example.title}</Typography>
                <Typography sx={{ fontFamily: 'monospace', fontSize: 14, my: 1, p: 1.5, bgcolor: 'action.hover', borderRadius: 1 }}>
                  {g.gettingStarted.example.text}</Typography>
                <Typography variant="body2" color="text.secondary">{g.gettingStarted.example.note}</Typography>
              </CardContent>
            </Card>
            {g.tips.map((t) => (
              <Alert key={t.text} severity={t.icon === 'warning' ? 'warning' : 'success'} icon={<Icon name={t.icon} color="inherit" />}>
                {t.text}</Alert>))}
          </Stack>
        </Box>
      </GuideSection>

      <GuideSection id="faq" title="Frequently asked questions">
        {g.faq.map((f) => (
          <Accordion key={f.q} variant="outlined" disableGutters sx={{ mb: 1, '&:before': { display: 'none' } }}>
            <AccordionSummary expandIcon={<ExpandMore />}><Typography sx={{ fontWeight: 600 }}>{f.q}</Typography></AccordionSummary>
            <AccordionDetails><Typography variant="body2">{f.a}</Typography></AccordionDetails>
          </Accordion>))}
        <Typography variant="h6" component="h3" sx={{ mt: 4, mb: 1, fontWeight: 600 }}>Not available yet</Typography>
        <Box sx={grid(4)}>
          {g.comingSoon.map((c) => <IconCard key={c.title} item={{ icon: 'change', ...c }} />)}
        </Box>
      </GuideSection>
    </Box>
  )
}
