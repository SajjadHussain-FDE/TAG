import { useEffect, useRef, useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Send } from 'lucide-react'
import { toast } from 'sonner'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { ScrollArea } from '@/components/ui/scroll-area'
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from '@/components/ui/sheet'
import { api, type AgentAction } from '@/lib/api'

interface Turn { role: 'user' | 'agent'; text: string; actions?: AgentAction[] }

const SUGGESTIONS = [
  'Schedule an interview with Priya next Tuesday at 2pm',
  'Chase Priya for her ID proof',
  'Who is missing documents?',
]

export function ChatSheet({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const qc = useQueryClient()
  const [turns, setTurns] = useState<Turn[]>([])
  const [text, setText] = useState('')
  const bottom = useRef<HTMLDivElement>(null)

  const chat = useMutation({
    mutationFn: (message: string) => api.chat(message),
    onSuccess: (r) => {
      setTurns((t) => [...t, { role: 'agent', text: r.reply, actions: r.actions }])
      qc.invalidateQueries() // agent may have changed anything
    },
    onError: (e: Error) => toast.error(e.message),
  })

  useEffect(() => bottom.current?.scrollIntoView({ behavior: 'smooth' }), [turns, chat.isPending])

  const submit = (msg: string) => {
    if (!msg.trim() || chat.isPending) return
    setTurns((t) => [...t, { role: 'user', text: msg }])
    setText('')
    chat.mutate(msg)
  }

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent className="flex w-full flex-col gap-0 sm:max-w-md">
        <SheetHeader>
          <SheetTitle>Ask TAG</SheetTitle>
          <SheetDescription>Tell the agent what to coordinate. It emails, schedules and updates records for you.</SheetDescription>
        </SheetHeader>
        <ScrollArea className="min-h-0 flex-1 px-4">
          <div className="flex flex-col gap-3 pb-4">
            {turns.length === 0 && (
              <div className="flex flex-col gap-2">
                {SUGGESTIONS.map((s) => (
                  <Button key={s} variant="outline" size="sm" className="h-auto justify-start py-2 whitespace-normal text-left" onClick={() => submit(s)}>
                    {s}
                  </Button>
                ))}
              </div>
            )}
            {turns.map((t, i) => (
              <div key={i} className={t.role === 'user' ? 'self-end' : 'self-start'}>
                <div className={`max-w-[85%] rounded-lg px-3 py-2 text-sm ${t.role === 'user' ? 'ml-auto bg-primary text-primary-foreground' : 'bg-muted'}`}>
                  {t.text || <em className="text-muted-foreground">(no reply)</em>}
                </div>
                {t.actions && t.actions.length > 0 && (
                  <div className="mt-1 flex flex-wrap gap-1">
                    {t.actions.map((a, j) => (
                      <Badge key={j} variant="outline" title={a.result} className={a.result.startsWith('Error') ? 'border-red-300 text-red-700' : ''}>
                        {a.tool.replace(/_/g, ' ')}
                      </Badge>
                    ))}
                  </div>
                )}
              </div>
            ))}
            {chat.isPending && <div className="text-sm text-muted-foreground">TAG is working…</div>}
            <div ref={bottom} />
          </div>
        </ScrollArea>
        <form className="flex gap-2 border-t p-4" onSubmit={(e) => { e.preventDefault(); submit(text) }}>
          <Input value={text} onChange={(e) => setText(e.target.value)} placeholder="e.g. Reschedule Marcus to Friday 10am" />
          <Button type="submit" size="icon" disabled={chat.isPending || !text.trim()}><Send /></Button>
        </form>
      </SheetContent>
    </Sheet>
  )
}
