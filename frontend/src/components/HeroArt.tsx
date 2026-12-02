import './hero.css'

export type HeroTone = 'secure' | 'review' | 'offline' | 'danger'
const SHIELD = 'M300 74 C318 88 340 95 362 96 C368 96 372 100 372 106 L372 140 C372 180 344 209 304 225 C301 226 299 226 296 225 C256 209 228 180 228 140 L228 106 C228 100 232 96 238 96 C260 95 282 88 300 74 Z'
const FACE = 'M300 86 C316 97 336 104 360 106 L360 140 C360 174 336 198 300 213 C264 198 240 174 240 140 L240 106 C264 104 284 97 300 86 Z'

// Decorative only: the security state is always stated in text next to this art.
// A checkmark appears only for the secure state; other states get their own glyph.
export function HeroArt({ tone, shieldOff }: { tone: HeroTone; shieldOff: boolean }) {
  const glyph = tone === 'secure' ? 'M269 149 L290 170 L333 127' : shieldOff ? 'M274 123 L326 175' : tone === 'offline' ? 'M276 149 L324 149' : 'M300 121 L300 156 M300 176 L300 177'
  return <svg className={`hero-art tone-${tone}`} data-testid="hero-art" viewBox="0 0 600 300" aria-hidden="true" focusable="false">
    <defs>
      <radialGradient id="hero-glow"><stop offset="0" className="glow-core"/><stop offset=".55" className="glow-mid"/><stop offset="1" className="glow-edge"/></radialGradient>
      <linearGradient id="hero-shield" x1="0" y1="0" x2=".55" y2="1"><stop offset="0" className="shield-from"/><stop offset="1" className="shield-to"/></linearGradient>
      <filter id="hero-drop" x="-40%" y="-40%" width="180%" height="190%"><feDropShadow dx="0" dy="9" stdDeviation="9" floodColor="#4F6BD8" floodOpacity=".28"/></filter>
      <filter id="hero-soft" x="-30%" y="-30%" width="160%" height="170%"><feDropShadow dx="0" dy="6" stdDeviation="12" floodColor="#6366F1" floodOpacity=".16"/></filter>
      <filter id="hero-dot" x="-200%" y="-200%" width="500%" height="500%"><feGaussianBlur stdDeviation="3.5"/></filter>
    </defs>
    <ellipse cx="300" cy="150" rx="260" ry="150" fill="url(#hero-glow)"/>
    <g className="hero-rings" fill="none">
      <circle className="ring-ticks" cx="300" cy="150" r="142"/>
      <circle className="ring-lavender" cx="300" cy="150" r="132"/>
      <circle className="ring-blue" cx="300" cy="150" r="118"/>
      <circle className="ring-cyan" cx="300" cy="150" r="104"/>
      <path className="arc-lavender" d="M 182 150 A 118 118 0 0 1 300 32"/>
      <path className="arc-cyan" d="M 404 150 A 104 104 0 0 1 300 254"/>
      <path className="ring-rail" d="M 52 150 H 150 M 450 150 H 548"/>
    </g>
    <circle className="medallion" cx="300" cy="150" r="92" filter="url(#hero-soft)"/>
    <circle className="medallion-rim" cx="300" cy="150" r="84"/>
    <g className="hero-dots">
      {([[168, 150, 6, 'lavender'], [393.3, 66.6, 5, 'cyan'], [417, 135, 3.5, 'blue'], [233, 263.7, 4.5, 'blue'], [374, 256, 5, 'cyan']] as const).map(([x, y, r, colour]) => <g key={`${x}-${y}`} className={`dot-${colour}`}><circle className="dot-halo" cx={x} cy={y} r={r + 3} filter="url(#hero-dot)"/><circle className="dot-core" cx={x} cy={y} r={r}/></g>)}
    </g>
    <g filter="url(#hero-drop)"><path className="shield-body" d={SHIELD} fill="url(#hero-shield)"/></g>
    <path className="shield-bevel" d={FACE}/>
    <path className="shield-glyph" d={glyph}/>
  </svg>
}
