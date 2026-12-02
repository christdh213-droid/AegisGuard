import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import '@fontsource-variable/inter'
import '@fontsource/jetbrains-mono/400.css'
import './index.css'
import { App } from './App'
import { CopyProvider } from './copy/context'

createRoot(document.getElementById('root')!).render(<StrictMode><CopyProvider><App/></CopyProvider></StrictMode>)
