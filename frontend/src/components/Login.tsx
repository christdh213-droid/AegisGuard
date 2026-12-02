import { useState, type FormEvent } from 'react'
import { ArrowRight, Lock, Monitor, ShieldHalf, User } from 'lucide-react'
import { mutation, request, type Session } from '../api/client'
import { Button } from './ui/button'
import { LoginScene } from './LoginScene'
import './signin.css'
import { useCopy } from '../copy/context'
import { CopyToggle, ErrorNotice } from './CopyTools'

export function Login({ onLogin, ended, contrast, onContrast }: { onLogin: (session: Session) => void; ended?: boolean; contrast: boolean; onContrast: () => void }) {
  const { t } = useCopy()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)
  async function submit(event: FormEvent) {
    event.preventDefault(); setBusy(true); setError(null)
    try {
      const bootstrap = await request<{ csrf_token: string }>('/auth/csrf')
      const session = await mutation<Session>('/auth/login', bootstrap.csrf_token, { username, password })
      setPassword(''); onLogin(session)
    } catch (caught) { setError(caught) }
    finally { setBusy(false) }
  }
  return <main className={`signin-layout${contrast ? ' stage-contrast' : ''}`}>
    <a className="skip-link" data-testid="skip-link" href="#signin-form">{t('skip')}</a>
    <div className="signin-copy-toggle"><CopyToggle/></div>
    <div className="signin-grid" aria-hidden="true"/>
    <Button variant="ghost" className="signin-contrast" aria-pressed={contrast} onClick={onContrast}><Monitor size={17} aria-hidden="true"/>{t('contrast')}<span className={`toggle-track${contrast ? ' on' : ''}`} aria-hidden="true"><span/></span></Button>
    <LoginScene/>
    <div className="signin-auth">
      <section className="signin-card" id="signin-form" tabIndex={-1} aria-labelledby="login-title">
        <div className="signin-brand"><ShieldHalf size={37} strokeWidth={1.6} aria-hidden="true"/><span>AegisGate</span></div>
        <div className="signin-heading"><h1 id="login-title">{t('signInTitle')}</h1><p>{t('signInSubtitle')}</p></div>
        {ended && !error ? <p className="form-error" role="status" data-testid="session-ended">{t('sign_in_required')}</p> : null}
        <form onSubmit={submit} aria-busy={busy}>
          <label htmlFor="username">{t('username')}</label><div className="signin-input"><User size={20} strokeWidth={1.75} aria-hidden="true"/><input data-user-content data-testid="username" id="username" name="username" autoComplete="username" placeholder={t('username')} value={username} onChange={event => setUsername(event.target.value)} required aria-describedby={error ? 'signin-error' : undefined} aria-invalid={Boolean(error)}/></div>
          <label htmlFor="password">{t('password')}</label><div className="signin-input"><Lock size={20} strokeWidth={1.75} aria-hidden="true"/><input data-user-content id="password" name="password" type="password" autoComplete="current-password" placeholder={t('password')} value={password} onChange={event => setPassword(event.target.value)} required aria-describedby={error ? 'signin-error' : undefined} aria-invalid={Boolean(error)}/></div>
          {error ? <div id="signin-error"><ErrorNotice error={error}/></div> : null}
          <Button className="signin-submit" type="submit" disabled={busy}>{t(busy ? 'signingIn' : 'signIn')}<ArrowRight size={19} aria-hidden="true"/></Button>
        </form>
        <p className="signin-session-note"><Lock size={13} aria-hidden="true"/>{t('privateSession')}</p>
      </section>
    </div>
  </main>
}
