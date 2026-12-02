import { useEffect, useRef, useState } from 'react'
import { isSigningOut, mutation, SESSION_ENDED, setSigningOut, type Session } from './api/client'
import { Settings } from './components/Settings'
import { Permissions } from './components/Permissions'
import { RuntimeProvider } from './api/runtime'
import { Login } from './components/Login'
import { Overview } from './components/Overview'
import { Shell } from './components/Shell'
import { ReviewCenter } from './components/ReviewCenter'
import { Protections } from './components/Protections'
import { Presenter } from './components/Presenter'
import { Activity } from './components/Activity'

const route = () => ['/reviews', '/protections', '/presenter', '/activity', '/permissions', '/settings'].includes(window.location.pathname) ? window.location.pathname : '/'

export function App() {
  const [session, setSession] = useState<Session | null>(null)
  const [contrast, setContrast] = useState(false)
  const [sessionError, setSessionError] = useState<string | null>(null)
  const [path, setPath] = useState(route)
  useEffect(() => { const pop = () => setPath(route()); window.addEventListener('popstate', pop); return () => window.removeEventListener('popstate', pop) }, [])
  function navigate(next: string) {
    window.history.pushState(null, '', next); setPath(route()); window.scrollTo({ top: 0 });
    window.requestAnimationFrame(() => document.getElementById('main-content')?.focus({ preventScroll: true }))
  }
  // A session the server has ended returns to sign-in, keeping the address so signing in resumes this screen.
  const [ended, setEnded] = useState(false)
  const pending = useRef(false)
  useEffect(() => {
    if (!session) return
    const end = () => { if (!isSigningOut()) { setSession(null); setSessionError(null); setEnded(true) } }
    window.addEventListener(SESSION_ENDED, end)
    return () => window.removeEventListener(SESSION_ENDED, end)
  }, [session])
  async function logout() {
    if (!session?.csrf_token || pending.current) return
    pending.current = true; setSigningOut(true)
    try { await mutation('/auth/logout', session.csrf_token); setSession(null) }
    catch (caught) {
      setSigningOut(false)
      if ((caught as { copyCode?: string }).copyCode === 'sign_in_required') { setSession(null); setEnded(true) }
      else setSessionError(caught instanceof Error ? caught.message : 'Could not sign out.')
    } finally { pending.current = false }
  }
  function login(next: Session) { setSigningOut(false); setEnded(false); setSessionError(null); setSession(next) }
  if (!session) return <Login onLogin={login} ended={ended} contrast={contrast} onContrast={() => setContrast(value => !value)}/>
  return <RuntimeProvider session={session}><Shell contrast={contrast} onContrast={() => setContrast(value => !value)} onLogout={() => void logout()} path={path} onNavigate={navigate}>{sessionError ? <p className="form-error" role="alert">{sessionError}</p> : null}{path === '/reviews' ? <ReviewCenter onNavigate={navigate}/> : path === '/protections' ? <Protections onNavigate={navigate}/> : path === '/presenter' ? <Presenter onNavigate={navigate}/> : path === '/activity' ? <Activity/> : path === '/permissions' ? <Permissions/> : path === '/settings' ? <Settings onSignOut={() => void logout()}/> : <Overview onNavigate={navigate}/>}</Shell></RuntimeProvider>
}
