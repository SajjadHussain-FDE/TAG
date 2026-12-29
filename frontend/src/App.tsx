import { Navigate, Route, Routes } from 'react-router-dom'
import Shell from '@/components/app/Shell'
import { Toaster } from '@/components/ui/sonner'
import { RequireAuth, useCan } from '@/lib/auth'
import AcceptInvite from '@/pages/AcceptInvite'
import Analytics from '@/pages/Analytics'
import { Inbox, Review } from '@/pages/Approvals'
import Dashboard from '@/pages/Dashboard'
import { DocumentList, GeneratePdf } from '@/pages/Documents'
import Format from '@/pages/Format'
import Tracker from '@/pages/Tracker'
import { JdDetail, JdEdit, JdList } from '@/pages/Jds'
import Login from '@/pages/Login'
import Mailboxes, { MailboxCallback } from '@/pages/Mailboxes'
import { MatchDetail, Ranked, Validation } from '@/pages/Matching'
import { Builder, ResumeList } from '@/pages/Optimization'
import { CandidateDetail, Library } from '@/pages/Resumes'
import SsoComplete from '@/pages/SsoComplete'
import Team from '@/pages/Team'

export default function App() {
  return (
    <>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="/accept-invite" element={<AcceptInvite />} />
        <Route path="/sso-complete" element={<SsoComplete />} />
        <Route path="/*" element={<RequireAuth><Product /></RequireAuth>} />
      </Routes>
      <Toaster richColors />
    </>
  )
}

function Product() {
  const isAdmin = useCan()('org.manage')
  return (
    <Shell>
      <Routes>
        <Route path="/" element={<Dashboard />} />
        <Route path="/jds" element={<JdList />} />
        <Route path="/jds/new" element={<JdEdit />} />
        <Route path="/jds/:jdId" element={<JdDetail />} />
        <Route path="/jds/:jdId/edit" element={<JdEdit />} />
        <Route path="/resumes" element={<Library />} />
        <Route path="/resumes/:candidateId" element={<CandidateDetail />} />
        <Route path="/matching" element={<Ranked />} />
        <Route path="/matching/:jdId" element={<Ranked />} />
        <Route path="/matching/:jdId/:candidateId" element={<MatchDetail />} />
        <Route path="/matching/:jdId/:candidateId/validation" element={<Validation />} />
        <Route path="/format/:jdId" element={<Format />} />
        <Route path="/tracker/:jdId" element={<Tracker />} />
        <Route path="/optimization" element={<ResumeList />} />
        <Route path="/optimization/:resumeId" element={<Builder />} />
        <Route path="/approvals" element={<Inbox />} />
        <Route path="/approvals/:submissionId" element={<Review />} />
        <Route path="/documents" element={<DocumentList />} />
        <Route path="/documents/:resumeId" element={<GeneratePdf />} />
        <Route path="/analytics" element={<Analytics />} />
        {/* Mailbox connections are not in the menu; the pages stay reachable and the OAuth callback still lands here. */}
        <Route path="/mailboxes" element={<Mailboxes />} />
        <Route path="/mailbox-callback" element={<MailboxCallback />} />
        <Route path="/team" element={isAdmin ? <Team /> : <Navigate to="/" replace />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Shell>
  )
}
