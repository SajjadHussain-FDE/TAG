/** Plain-language names for the AI's proposed actions. */
const KIND: Record<string, string> = {
  'email.outreach': 'Outreach email', 'email.followup': 'Follow-up email', 'email.reminder': 'Reminder email', 'email.forward': 'Forward to client',
  'email.update': 'Client update', 'email.reply': 'Reply email', 'interview.schedule': 'Schedule interview', 'interview.reschedule': 'Reschedule interview', 'stage.change': 'Move to another step',
}
export const kindLabel = (k: string) => KIND[k] ?? k

/** What the AI may do in a step (the tools a step can allow). */
export const STAGE_ACTIONS: { v: string; l: string }[] = [
  { v: 'send_email', l: 'Send a free-form email' }, { v: 'draft_outreach', l: 'Send a template email' }, { v: 'schedule_interview', l: 'Schedule an interview' },
  { v: 'reschedule_interview', l: 'Reschedule an interview' }, { v: 'request_documents', l: 'Ask for documents' }, { v: 'notify_hiring_manager', l: 'Email the hiring manager' },
]
