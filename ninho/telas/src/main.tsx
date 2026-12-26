import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import { App } from './App'
import { Versao } from './guarda/Versao'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
    <Versao />
  </StrictMode>,
)
