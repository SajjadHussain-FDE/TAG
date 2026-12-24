import { useAuth } from '@/lib/auth'

export default function Home() {
  const { me } = useAuth()
  return (
    <div className="mx-auto max-w-6xl">
      <h1 className="text-xl font-semibold">Home</h1>
      <p className="text-sm text-muted-foreground">Signed in to {me?.tenant.name}.</p>
    </div>
  )
}
