import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { Briefcase, Building2, CalendarDays, Inbox, LayoutDashboard, LogOut, Menu, Settings, Sparkles, type LucideIcon } from 'lucide-react'
import { Button, buttonVariants } from '@/components/ui/button'
import { Sheet, SheetContent, SheetHeader, SheetTitle } from '@/components/ui/sheet'
import { api, ROLES } from '@/lib/api'
import { Toaster } from '@/components/ui/sonner'
import { ChatSheet } from '@/components/ChatSheet'
import { GlobalSearch } from '@/components/GlobalSearch'
import { RequireAuth, useAuth, useCan } from '@/lib/auth'
import AcceptInvite from '@/pages/AcceptInvite'
import Calendar from '@/pages/Calendar'
import CandidateDetail from '@/pages/CandidateDetail'
import Clients from '@/pages/Clients'
import Dashboard from '@/pages/Dashboard'
import Flows from '@/pages/Flows'
import Interviews from '@/pages/Interviews'
import Jobs from '@/pages/Jobs'
import Login from '@/pages/Login'
import Approvals from '@/pages/Approvals'
import Mailboxes, { MailboxCallback } from '@/pages/Mailboxes'
import Org from '@/pages/Org'
import Outbox from '@/pages/Outbox'
import SsoComplete from '@/pages/SsoComplete'
import Team from '@/pages/Team'

/** The rail has five places; a place with several pages shows them as tabs at the top. Every page keeps its own URL. */
interface Tab { to: string; label: string; show?: boolean }
interface Group { label: string; icon: LucideIcon; tabs: Tab[] }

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
  const [menuOpen, setMenuOpen] = useState(false)
  const { me, logout } = useAuth()
  const can = useCan()
  const { pathname } = useLocation()
  const isAdmin = can('org.manage')
  const pending = useQuery({ queryKey: ['ai-actions', 'count'], queryFn: () => api.aiActions('pending', { limit: 1 }), refetchInterval: 30000 }).data?.total ?? 0
  useEffect(() => { // "Schedule interview" etc. on the dashboard ask the agent without owning the chat
    const open = () => setChatOpen(true)
    window.addEventListener('tag:ask', open)
    return () => window.removeEventListener('tag:ask', open)
  }, [])
  const groups: Group[] = ([
    { label: 'Dashboard', icon: LayoutDashboard, tabs: [{ to: '/', label: 'Dashboard' }] },
    { label: 'Jobs', icon: Briefcase, tabs: [{ to: '/jobs', label: 'Jobs' }] },
    { label: 'Inbox', icon: Inbox, tabs: [{ to: '/approvals', label: 'Approvals' }, { to: '/interviews', label: 'Interviews' }, { to: '/outbox', label: 'Sent mail' }] },
    { label: 'Clients', icon: Building2, tabs: [{ to: '/clients', label: 'Clients', show: can('jobs.manage') }, { to: '/flows', label: 'Hiring flows', show: can('jobs.manage') }] },
    { label: 'Settings', icon: Settings, tabs: [{ to: '/mailboxes', label: 'Mailboxes' }, { to: '/org', label: 'Organisation', show: can('workload.view') }, { to: '/team', label: 'Team', show: isAdmin }] },
  ] as Group[]).map((g) => ({ ...g, tabs: g.tabs.filter((t) => t.show !== false) })).filter((g) => g.tabs.length)
  const on = (to: string) => (to === '/' ? pathname === '/' : pathname === to || pathname.startsWith(to + '/'))
  const group = groups.find((g) => g.tabs.some((t) => on(t.to))) ?? (pathname.startsWith('/mailbox-callback') ? groups.find((g) => g.label === 'Settings') : undefined)
  const navItems = (rail: boolean) => (
    <nav className={rail ? 'flex flex-col items-center gap-3' : 'flex flex-col gap-1'} aria-label="Main">
      {groups.map(({ label, icon: Icon, tabs }) => {
        const active = group?.label === label
        return (
          <Link key={label} to={tabs[0].to} onClick={() => setMenuOpen(false)} aria-current={active ? 'page' : undefined}
            className={rail ? 'group flex w-full flex-col items-center gap-1 text-[11px] text-sidebar-foreground/70 hover:text-sidebar-foreground aria-[current=page]:font-medium aria-[current=page]:text-sidebar-foreground'
              : `flex items-center gap-3 rounded-lg px-3 py-2 text-sm ${active ? 'bg-muted font-medium' : 'text-muted-foreground hover:bg-muted/60'}`}>
            <span className={`relative grid place-items-center ${rail ? `size-10 rounded-xl ${active ? 'bg-sidebar-primary shadow-lg shadow-sidebar-primary/40' : 'group-hover:bg-white/10'}` : 'size-4'}`}>
              <Icon className="size-5" />
              {label === 'Inbox' && pending > 0 && <span className="absolute -top-1 -right-1 grid min-w-4 place-items-center rounded-full bg-red-500 px-1 text-[10px] font-medium text-white" aria-label={`${pending} waiting for approval`}>{pending}</span>}
            </span>
            {label}
          </Link>
        )
      })}
    </nav>
  )
  return (
    <div className="flex min-h-screen bg-muted/40">
      <aside className="sticky top-0 hidden h-screen w-24 shrink-0 flex-col items-center gap-6 bg-sidebar py-5 md:flex">
        <Link to="/" aria-label="TAG home" className="grid size-11 place-items-center rounded-2xl bg-sidebar-primary text-sidebar-primary-foreground"><Sparkles className="size-5" /></Link>
        {navItems(true)}
      </aside>
      <Sheet open={menuOpen} onOpenChange={setMenuOpen}>
        <SheetContent side="left" className="p-4">
          <SheetHeader className="p-0"><SheetTitle className="flex items-center gap-2"><Sparkles className="size-5" /> TAG</SheetTitle></SheetHeader>
          {navItems(false)}
        </SheetContent>
      </Sheet>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-16 items-center gap-3 px-4 md:px-8">
          <Button variant="ghost" size="icon" className="md:hidden" aria-label="Open menu" onClick={() => setMenuOpen(true)}><Menu /></Button>
          <GlobalSearch />
          <div className="ml-auto flex items-center gap-3">
            <Link to="/calendar" className={buttonVariants()}>
              <CalendarDays /> Calendar
            </Link>
            <div className="flex items-center gap-2 rounded-xl border bg-background py-1 pr-1 pl-2">
              <span className="grid size-8 place-items-center rounded-full bg-primary/10 text-xs font-semibold text-primary">{initials(me?.user.name || me?.user.email || '?')}</span>
              <span className="hidden leading-tight sm:block">
                <span className="block text-sm font-medium">{me?.user.name || me?.user.email}</span>
                <span className="block text-xs text-muted-foreground">{roleLabel(me?.role)} · {me?.tenant.name}</span>
              </span>
              <Button variant="ghost" size="icon" aria-label="Sign out" title="Sign out" onClick={logout}><LogOut /></Button>
            </div>
          </div>
        </header>
        <main className="flex-1 px-4 pb-24 md:px-8">
          {group && group.tabs.length > 1 && (
            <nav aria-label={group.label} className="mb-4 flex gap-1 border-b">
              {group.tabs.map((t) => (
                <Link key={t.to} to={t.to} aria-current={on(t.to) ? 'page' : undefined}
                  className={`-mb-px border-b-2 px-3 py-2 text-sm ${on(t.to) ? 'border-primary font-medium' : 'border-transparent text-muted-foreground hover:text-foreground'}`}>
                  {t.label}
                </Link>
              ))}
            </nav>
          )}
          <Routes>
            <Route path="/" element={<Dashboard />} />
            <Route path="/candidates" element={<Navigate to="/" replace />} />
            <Route path="/pipeline" element={<Navigate to="/" replace />} />
            <Route path="/tasks" element={<Navigate to="/" replace />} />
            <Route path="/clients" element={can('jobs.manage') ? <Clients /> : <Navigate to="/" replace />} />
            <Route path="/flows" element={can('jobs.manage') ? <Flows /> : <Navigate to="/" replace />} />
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

const initials = (s: string) => s.split(/[\s@.]+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join('')
const roleLabel = (r?: string) => ROLES.find((x) => x.value === r)?.label ?? ''
