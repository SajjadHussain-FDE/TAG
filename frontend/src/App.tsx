import { useState } from 'react'
import { Link, NavLink, Route, Routes } from 'react-router-dom'
import { CalendarClock, CalendarDays, Inbox, Sparkles, Users } from 'lucide-react'
import { Button, buttonVariants } from '@/components/ui/button'
import { Toaster } from '@/components/ui/sonner'
import { ChatSheet } from '@/components/ChatSheet'
import Calendar from '@/pages/Calendar'
import Candidates from '@/pages/Candidates'
import CandidateDetail from '@/pages/CandidateDetail'
import Interviews from '@/pages/Interviews'
import Outbox from '@/pages/Outbox'

const nav = [
  { to: '/', label: 'Candidates', icon: Users, end: true },
  { to: '/interviews', label: 'Interviews', icon: CalendarClock, end: false },
  { to: '/outbox', label: 'Outbox', icon: Inbox, end: false },
]

export default function App() {
  const [chatOpen, setChatOpen] = useState(false)
  return (
    <div className="flex min-h-screen bg-muted/30">
      <aside className="hidden w-56 shrink-0 flex-col border-r bg-background p-4 md:flex">
        <div className="mb-6 flex items-center gap-2 px-2 text-lg font-semibold">
          <Sparkles className="size-5" /> TAG <span className="text-xs font-normal text-muted-foreground">v0.5</span>
        </div>
        <nav className="flex flex-col gap-1">
          {nav.map(({ to, label, icon: Icon, end }) => (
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
          <div className="text-sm text-muted-foreground">Recruitment coordination agent</div>
          <Link to="/calendar" className={buttonVariants()}>
            <CalendarDays /> Calendar
          </Link>
        </header>
        <main className="flex-1 p-6 pb-24">
          <Routes>
            <Route path="/" element={<Candidates />} />
            <Route path="/candidates/:id" element={<CandidateDetail />} />
            <Route path="/calendar" element={<Calendar />} />
            <Route path="/interviews" element={<Interviews />} />
            <Route path="/outbox" element={<Outbox />} />
          </Routes>
        </main>
      </div>
      <Button size="lg" className="fixed right-6 bottom-6 z-40 h-11 rounded-full px-5 shadow-lg" onClick={() => setChatOpen(true)}>
        <Sparkles /> Ask TAG
      </Button>
      <ChatSheet open={chatOpen} onOpenChange={setChatOpen} />
      <Toaster richColors />
    </div>
  )
}
