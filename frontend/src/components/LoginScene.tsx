import { useEffect, useSyncExternalStore } from 'react'
import { Activity, Check, FileCheck, KeyRound, Lock, Shield } from 'lucide-react'
import { motion, useAnimationControls } from 'motion/react'

const reducedMotionQuery = '(prefers-reduced-motion: reduce)'
function subscribeReducedMotion(update: () => void) {
  const query = window.matchMedia(reducedMotionQuery)
  query.addEventListener('change', update)
  return () => query.removeEventListener('change', update)
}
function getReducedMotion() { return window.matchMedia(reducedMotionQuery).matches }

const nodes = [
  { name: 'Direct Access Guard', Icon: Lock, position: 'access' },
  { name: 'Capability Studio', Icon: KeyRound, position: 'capability' },
  { name: 'Tamper-Evident Audit', Icon: FileCheck, position: 'audit' },
  { name: 'Runtime Health', Icon: Activity, position: 'health' },
]

/** Decorative capability illustration, not a live security-status indicator. */
export function LoginScene() {
  const reduced = useSyncExternalStore(subscribeReducedMotion, getReducedMotion, () => true)
  const shield = useAnimationControls()
  const orbit = useAnimationControls()
  useEffect(() => {
    const update = () => {
      shield.stop(); orbit.stop()
      if (!reduced && !document.hidden) {
        void shield.start({ y: [0, -12, 0], transition: { duration: 6, ease: 'easeInOut', repeat: Infinity } })
        void orbit.start({ rotate: 360, transition: { duration: 45, ease: 'linear', repeat: Infinity } })
      } else if (reduced) {
        shield.set({ y: 0 }); orbit.set({ rotate: 0 })
      }
    }
    update()
    document.addEventListener('visibilitychange', update)
    return () => { document.removeEventListener('visibilitychange', update); shield.stop(); orbit.stop() }
  }, [reduced, shield, orbit])

  return <div className="signin-visual" aria-hidden="true">
    <div className="signin-scene">
      <div className="scene-halo"/>
      <div className="scene-floor"><div className="floor-circuit circuit-one"/><div className="floor-circuit circuit-two"/><div className="floor-circuit circuit-three"/></div>
      <div className="scene-orbit-plane"><div className="scene-outer-track"/><div className="scene-inner-track"/>
        <motion.div className="scene-moving-orbit" animate={orbit}><i/><i/><i/></motion.div>
      </div>
      <div className="scene-pedestal"><div className="pedestal-base"/><div className="pedestal-middle"/><div className="pedestal-top"/><div className="pedestal-light"/></div>
      <div className="shield-orbit"/>
      <motion.div className="scene-shield" animate={shield}>
        <Shield className="glass-shield-back" strokeWidth={1.1}/>
        <Shield className="glass-shield-front" strokeWidth={.8} fill="url(#signin-glass)">
          <defs><linearGradient id="signin-glass" x1="0" y1="0" x2=".85" y2="1"><stop offset="0" stopColor="#CFF5FF" stopOpacity=".9"/><stop offset=".4" stopColor="#A5C9FA" stopOpacity=".8"/><stop offset="1" stopColor="#9D8BEF" stopOpacity=".88"/></linearGradient></defs>
        </Shield>
        <Shield className="glass-shield-inner" strokeWidth={.65}/><Check className="glass-shield-check" strokeWidth={2.7}/>
        <span className="shield-reflection"/>
      </motion.div>
      {nodes.map(({ name, Icon, position }) => <div className={`scene-node node-${position}`} key={name}>
        <div className="node-platform"/><div className="node-glow"/><div className="node-glass"><Icon strokeWidth={1.35}/></div>
      </div>)}
    </div>
  </div>
}
