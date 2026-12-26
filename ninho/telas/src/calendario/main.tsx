import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import '../index.css'
import { Versao } from '../guarda/Versao'
import { Casca } from './Casca'

// Fechar uma folha tira a entrada dela do histórico (src/voltar.ts), e o navegador poria de volta a rolagem de antes dela: o
// dia do item criado abriria no meio. A folha não rola a página de trás, e não há rolagem a devolver.
history.scrollRestoration = 'manual'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Casca />
    <Versao />
  </StrictMode>,
)
