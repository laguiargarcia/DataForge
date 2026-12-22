import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import '../index.css'
import { Casca } from './Casca'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Casca />
  </StrictMode>,
)
