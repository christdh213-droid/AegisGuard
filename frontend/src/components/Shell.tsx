import { Activity as Pulse, CircleHelp, FileCheck2, Home, KeyRound, LogOut, MessageSquareText, Monitor, MonitorPlay, Settings2, ShieldCheck, ShieldHalf, UserRound } from 'lucide-react'
import { useRuntime } from '../api/runtime'
import { useCopy } from '../copy/context'
import { Button } from './ui/button'
import { CopyToggle } from './CopyTools'
import type { ReactNode } from 'react'
export function Shell({ children, contrast, onContrast, onLogout, path, onNavigate }: { children: ReactNode; contrast: boolean; onContrast: () => void; onLogout: () => void; path: string; onNavigate: (path: string) => void }) {
  const { session, status, streamOnline } = useRuntime()
  const { t } = useCopy()
  const nav = [{ path: '/', key: 'overview', Icon: Home }, { path: '/protections', key: 'protections', Icon: ShieldCheck }, { path: '/reviews', key: 'reviews', Icon: MessageSquareText }, { path: '/presenter', key: 'presenter', Icon: MonitorPlay }, { path: '/activity', key: 'activity', Icon: FileCheck2 }, { path: '/permissions', key: 'permissions', Icon: KeyRound }, { path: '/settings', key: 'settings', Icon: Settings2 }]
  return <div className={`app-shell${contrast ? ' stage-contrast' : ''}`}><a className="skip-link" data-testid="skip-link" href="#main-content">{t('skip')}</a>
    <header className="topbar"><a className="wordmark" href="/" onClick={event => { event.preventDefault(); onNavigate('/') }} aria-label="AegisGate"><span className="brand-shield"><ShieldHalf size={31}/></span>AegisGate</a><div className="header-tools"><CopyToggle/><Button variant="ghost" className="contrast-button" aria-pressed={contrast} onClick={onContrast}><Monitor size={17}/>{t('contrast')}</Button><span className="header-operator" data-testid="header-operator" data-user-content><UserRound size={18}/>{session.display_name ?? session.operator.replace('operator_', '')}</span><Button variant="ghost" aria-label={t('signOut')} onClick={onLogout}><LogOut size={18}/></Button></div></header>
    <aside className="sidebar"><div className="sidebar-heading">{t('workspace')}</div><nav aria-label="Main navigation">{nav.map(({ path: href, key, Icon }) => <a key={href} data-testid={`nav-${key}`} className={`nav-item${path === href ? ' active' : ''}`} href={href} aria-current={path === href ? 'page' : undefined} onClick={event => { event.preventDefault(); onNavigate(href) }}><Icon/><span>{t(key)}</span>{href === '/reviews' && status && status.pending_count > 0 ? <span className="nav-count">{status.pending_count}</span> : null}</a>)}</nav><div className="sidebar-bottom"><div className="sidebar-note"><CircleHelp size={17}/><p>{t('motto')}</p></div><div className="connection"><Pulse size={15}/>{t(status?.gateway && streamOnline ? 'connected' : 'offline')}</div></div></aside>
    <div className="workspace"><main id="main-content" tabIndex={-1}>{children}</main><footer className="page-footer"><ShieldCheck size={15}/><span>AegisGate</span><span>·</span><span>{t('motto')}</span></footer></div>
  </div>
}
