import { useLayoutEffect, useState, type FormEvent, type ReactNode } from 'react'
import { Link, NavLink, useNavigate } from 'react-router-dom'
import { LogOut, Menu, Search } from 'lucide-react'
import { Steps } from '@/components/app/Steps'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Sheet, SheetContent, SheetTitle } from '@/components/ui/sheet'
import { ROLES } from '@/lib/api'
import { useAuth, useCan } from '@/lib/auth'

// The work itself runs left to right along the steps (Steps.tsx); the menu only holds the places you start from.
const NAV = [['/', 'Dashboard'], ['/jds', 'JD'], ['/resumes', 'Resume Library']]

export default function Shell({ children }: { children: ReactNode }) {
  const [menuOpen, setMenuOpen] = useState(false)
  const { me, logout } = useAuth()
  const isAdmin = useCan()('org.manage')
  const go = useNavigate()

  // The product theme sits on <body> so dialogs and toasts (rendered outside this tree) get it too, while the
  // login and platform admin screens keep theirs.
  useLayoutEffect(() => {
    document.body.classList.add('app')
    return () => document.body.classList.remove('app')
  }, [])

  const search = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    const q = String(new FormData(e.currentTarget).get('q') ?? '').trim()
    go(`/jds${q ? `?q=${encodeURIComponent(q)}` : ''}`)
  }
  const nav = (
    <>
      <Link to="/" onClick={() => setMenuOpen(false)} className="px-3 text-base leading-tight font-bold tracking-wide text-white">INTELLI<br />TALENT AI</Link>
      <nav aria-label="Main" className="mt-6 flex flex-col gap-1">
        {[...NAV, ...(isAdmin ? [['/team', 'Settings']] : [])].map(([to, label]) => (
          <NavLink key={to} to={to} end={to === '/'} onClick={() => setMenuOpen(false)}
            className={({ isActive }) => `rounded-md px-3 py-2.5 text-sm ${isActive ? 'bg-sidebar-primary font-semibold text-white' : 'text-white/75 hover:bg-white/10 hover:text-white'}`}>
            {label}
          </NavLink>
        ))}
      </nav>
    </>
  )
  return (
    <div className="flex min-h-screen">
      <aside className="sticky top-0 hidden h-screen w-52 shrink-0 flex-col overflow-y-auto bg-sidebar p-3 pt-6 md:flex">{nav}</aside>
      <Sheet open={menuOpen} onOpenChange={setMenuOpen}>
        <SheetContent side="left" showCloseButton={false} className="bg-sidebar p-3 pt-6">
          <SheetTitle className="sr-only">Menu</SheetTitle>
          {nav}
        </SheetContent>
      </Sheet>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-16 items-center gap-3 px-4 md:px-8">
          <Button variant="ghost" size="icon" className="md:hidden" aria-label="Open menu" onClick={() => setMenuOpen(true)}><Menu /></Button>
          <form role="search" onSubmit={search} className="relative hidden w-72 sm:block">
            <Search className="pointer-events-none absolute top-2 left-2.5 size-4 text-muted-foreground" />
            <Input name="q" aria-label="Search customer or JD" placeholder="Search customer or JD" className="bg-card pl-8" />
          </form>
          <div className="ml-auto flex items-center gap-3">
            <span className="rounded-md bg-[#eef4fd] px-3 py-1 text-xs font-semibold text-primary">{ROLES.find((r) => r.value === me?.role)?.label}</span>
            <span className="hidden text-right leading-tight sm:block">
              <span className="block text-sm font-medium">{me?.user.name || me?.user.email}</span>
              <span className="block text-xs text-muted-foreground">{me?.tenant.name}</span>
            </span>
            <Button variant="ghost" size="icon" aria-label="Sign out" title="Sign out" onClick={logout}><LogOut /></Button>
          </div>
        </header>
        <main className="mx-auto w-full max-w-6xl flex-1 px-4 pb-10 md:px-8">
          <Steps />
          {children}
        </main>
      </div>
    </div>
  )
}
