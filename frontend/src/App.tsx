import { useState } from 'react'
import { Link, Navigate, NavLink, Route, Routes } from 'react-router-dom'
import { Bot, Mail, Briefcase, Building2, CalendarClock, CalendarDays, CheckSquare, Columns3, Inbox, LayoutDashboard, LogOut, Network, ShieldCheck, Sparkles, Users } from 'lucide-react'
import { Button, buttonVariants } from '@/components/ui/button'
import { Toaster } from '@/components/ui/sonner'
import { ChatSheet } from '@/components/ChatSheet'
import { RequireAuth, useAuth, useCan } from '@/lib/auth'
import AcceptInvite from '@/pages/AcceptInvite'
import Calendar from '@/pages/Calendar'
import Candidates from '@/pages/Candidates'
import CandidateDetail from '@/pages/CandidateDetail'
import Clients from '@/pages/Clients'
import Dashboard from '@/pages/Dashboard'
import Interviews from '@/pages/Interviews'
import Jobs from '@/pages/Jobs'
import Login from '@/pages/Login'
import Approvals from '@/pages/Approvals'
import Mailboxes, { MailboxCallback } from '@/pages/Mailboxes'
import Org from '@/pages/Org'
import Outbox from '@/pages/Outbox'
import Pipeline from '@/pages/Pipeline'
import SsoComplete from '@/pages/SsoComplete'
import Tasks from '@/pages/Tasks'
import Team from '@/pages/Team'

const nav = [
  { to: '/', label: 'Dashboard', icon: LayoutDashboard, end: true },
  { to: '/pipeline', label: 'Pipeline', icon: Columns3, end: false },
  { to: '/candidates', label: 'Candidates', icon: Users, end: true },
  { to: '/jobs', label: 'Jobs', icon: Briefcase, end: false },
  { to: '/tasks', label: 'Tasks', icon: CheckSquare, end: false },
  { to: '/interviews', label: 'Interviews', icon: CalendarClock, end: false },
  { to: '/approvals', label: 'Approvals', icon: Bot, end: false },
  { to: '/mailboxes', label: 'Mailboxes', icon: Mail, end: false },
  { to: '/outbox', label: 'Outbox', icon: Inbox, end: false },
]

export default function App() {
  return (
    <>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="/accept-invite" element={<AcceptInvite />} />
        <Route path="/sso-complete" element={<SsoComplete />} />
        <Route path="/*" element={<RequireAuth><Shell /></RequireAuth>} />
      </Routes>
      <Toaster richColors />
    </>
  )
}

function Shell() {
  const [chatOpen, setChatOpen] = useState(false)
  const { me, logout } = useAuth()
  const can = useCan()
  const isAdmin = can('org.manage')
  const items = [
    ...nav,
    ...(can('jobs.manage') ? [{ to: '/clients', label: 'Clients', icon: Building2, end: false }] : []),
    ...(can('workload.view') ? [{ to: '/org', label: 'Organisation', icon: Network, end: false }] : []),
    ...(isAdmin ? [{ to: '/team', label: 'Team', icon: ShieldCheck, end: false }] : []),
  ]
  return (
    <div className="flex min-h-screen bg-muted/30">
      <aside className="hidden w-56 shrink-0 flex-col border-r bg-background p-4 md:flex">
        <div className="mb-6 flex items-center gap-2 px-2 text-lg font-semibold">
          <Sparkles className="size-5" /> TAG <span className="text-xs font-normal text-muted-foreground">v0.5</span>
        </div>
        <nav className="flex flex-col gap-1">
          {items.map(({ to, label, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              className={({ isActive }) =>
                `flex items-center gap-2 rounded-md px-2 py-2 text-sm ${isActive ? 'bg-muted font-medium' : 'text-muted-foreground hover:bg-muted/60'}`
              }
            >
              <Icon className="size-4" /> {label}
            </NavLink>
          ))}
        </nav>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-14 items-center justify-between border-b bg-background px-6">
          <div className="text-sm"><span className="font-medium">{me?.tenant.name}</span> <span className="text-muted-foreground">· Recruitment coordination agent</span></div>
          <div className="flex items-center gap-3">
            <span className="hidden text-sm text-muted-foreground sm:inline">{me?.user.email}</span>
            <Link to="/calendar" className={buttonVariants()}>
              <CalendarDays /> Calendar
            </Link>
            <Button variant="outline" onClick={logout}><LogOut /> Sign out</Button>
          </div>
        </header>
        <main className="flex-1 p-6 pb-24">
          <Routes>
            <Route path="/" element={<Dashboard />} />
            <Route path="/candidates" element={<Candidates />} />
            <Route path="/pipeline" element={<Pipeline />} />
            <Route path="/tasks" element={<Tasks />} />
            <Route path="/clients" element={can('jobs.manage') ? <Clients /> : <Navigate to="/" replace />} />
            <Route path="/candidates/:id" element={<CandidateDetail />} />
            <Route path="/calendar" element={<Calendar />} />
            <Route path="/interviews" element={<Interviews />} />
            <Route path="/outbox" element={<Outbox />} />
            <Route path="/approvals" element={<Approvals />} />
            <Route path="/mailboxes" element={<Mailboxes />} />
            <Route path="/mailbox-callback" element={<MailboxCallback />} />
            <Route path="/jobs" element={<Jobs />} />
            <Route path="/org" element={can('workload.view') ? <Org /> : <Navigate to="/" replace />} />
            <Route path="/team" element={isAdmin ? <Team /> : <Navigate to="/" replace />} />
          </Routes>
        </main>
      </div>
      <Button size="lg" className="fixed right-6 bottom-6 z-40 h-11 rounded-full px-5 shadow-lg" onClick={() => setChatOpen(true)}>
        <Sparkles /> Ask TAG
      </Button>
      <ChatSheet open={chatOpen} onOpenChange={setChatOpen} />
    </div>
  )
}
