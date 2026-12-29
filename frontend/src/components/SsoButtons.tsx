import { useQuery } from '@tanstack/react-query'
import { buttonVariants } from '@/components/ui/button'
import { api } from '@/lib/api'

const LABEL = { google: 'Google', microsoft: 'Microsoft' } as const

// Plain links, not fetches: the browser must leave for the provider and come back. Hidden until the server has keys for a provider.
export function SsoButtons({ invite }: { invite?: string }) {
  const { data } = useQuery({ queryKey: ['providers'], queryFn: api.providers, staleTime: 60_000 })
  const on = (Object.keys(LABEL) as (keyof typeof LABEL)[]).filter((p) => data?.[p])
  if (on.length === 0) return null
  return (
    <div className="grid gap-2">
      {on.map((p) => (
        <a key={p} className={buttonVariants({ variant: 'outline' })} href={`/api/auth/sso/${p}/start${invite ? `?invite=${encodeURIComponent(invite)}` : ''}`}>
          Continue with {LABEL[p]}
        </a>
      ))}
      <div className="flex items-center gap-2 text-xs text-muted-foreground"><span className="h-px flex-1 bg-border" />or<span className="h-px flex-1 bg-border" /></div>
    </div>
  )
}

const SSO_ERRORS: Record<string, string> = {
  no_account: 'No TAG account matches that Google/Microsoft account. Ask your Manager for an invite, then use the invite link.',
  email_unverified: "That Google/Microsoft account's email is not verified, so it can't be used for this invite. Set a password below instead.",
  email_mismatch: 'That account uses a different email than the invite was sent to.',
  invite_invalid: 'This invite is invalid or already used. Ask your Manager for a new one.',
  identity_in_use: 'That Google/Microsoft account is already linked to another TAG user.',
  denied: 'Sign-in was cancelled.',
  expired: 'The sign-in took too long or was opened in a different browser. Please try again.',
}
export const ssoErrorText = (code: string | null) => (code ? (SSO_ERRORS[code] ?? 'Sign-in with Google/Microsoft failed. Please try again.') : '')
