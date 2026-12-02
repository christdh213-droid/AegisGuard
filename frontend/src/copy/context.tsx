import { createContext, useContext, useState, type ReactNode } from 'react'
import { text } from './dictionary'
const Context = createContext({ technical: false, toggle: () => {}, t: (key: string, parameters?: Record<string, string | number>) => text(key, false, parameters) })
export function CopyProvider({ children }: { children: ReactNode }) {
  const [technical, setTechnical] = useState(false)
  return <Context.Provider value={{ technical, toggle: () => setTechnical(value => !value), t: (key, parameters) => text(key, technical, parameters) }}><div data-copy-mode={technical ? 'technical' : 'plain'}>{children}</div></Context.Provider>
}
export const useCopy = () => useContext(Context)
