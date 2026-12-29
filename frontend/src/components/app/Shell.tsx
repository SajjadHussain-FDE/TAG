import { useLayoutEffect, useState, type ReactNode } from 'react'
import { Link, NavLink } from 'react-router-dom'
import { LogOut, Menu } from 'lucide-react'
import { Steps } from '@/components/app/Steps'
import { Button } from '@/components/ui/button'
import { Sheet, SheetContent, SheetTitle } from '@/components/ui/sheet'
import { roleLabel } from '@/lib/api'
import { useAuth, useCan } from '@/lib/auth'

// The work itself runs left to right along the steps (Steps.tsx); the menu only holds the places you start from.
const NAV = [['/', 'Dashboard'], ['/jds', 'JD'], ['/resumes', 'Resume Library']]

export default function Shell({ children }: { children: ReactNode }) {
  const [menuOpen, setMenuOpen] = useState(false)
  const { me, logout } = useAuth()
  const isAdmin = useCan()('org.manage')

  // The product theme sits on <body> so dialogs and toasts (rendered outside this tree) get it too, while the
  // login and platform admin screens keep theirs.
  useLayoutEffect(() => {
    document.body.classList.add('app')
    return () => document.body.classList.remove('app')
  }, [])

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
      <div className="mt-auto flex items-center gap-1 border-t border-white/15 pt-3">
        <div className="min-w-0 flex-1 px-1 leading-tight">
          <span className="block truncate text-sm font-medium text-white" title={me?.user.name || me?.user.email}>{me?.user.name || me?.user.email}</span>
          <span className="block truncate text-xs text-white/60">{me?.tenant.name}</span>
          <span className="mt-1 inline-block rounded-md bg-white/15 px-2 py-0.5 text-xs font-semibold text-white">{me && roleLabel(me.role)}</span>
        </div>
        <Button variant="ghost" size="icon" className="text-white/75 hover:bg-white/10 hover:text-white" aria-label="Sign out" title="Sign out" onClick={logout}><LogOut /></Button>
      </div>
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
        <header className="flex h-14 items-center px-4 md:hidden">
          <Button variant="ghost" size="icon" aria-label="Open menu" onClick={() => setMenuOpen(true)}><Menu /></Button>
        </header>
        <main className="mx-auto w-full max-w-6xl flex-1 px-4 pb-10 md:px-8 md:pt-6">
          <Steps />
          {children}
        </main>
      </div>
    </div>
  )
}
