import { useRegisterSW } from 'virtual:pwa-register/react'
import { classeBotao } from '../listas'

/** Registra o service worker que guarda os arquivos das telas (vite.config.ts) e avisa quando ele baixou uma
 * versão nova: ela só entra, recarregando a página, no toque da pessoa, para um formulário aberto não se
 * perder. Sem o toque, entra na próxima vez que o app abrir. O aviso fica onde fica o Desfazer
 * (src/desfazer.tsx), atrás dele. */
export function Versao() {
  const { needRefresh: [haNova], updateServiceWorker } = useRegisterSW()
  return (
    <output className="block fixed inset-x-0 z-20 px-4 pointer-events-none bottom-[calc(68px+var(--altura-do-polegar,0px)+env(safe-area-inset-bottom))]">
      {haNova && (
        <div className="max-w-[480px] mx-auto rounded-[20px] bg-texto text-fundo pl-4 pr-1 py-1 min-h-[52px] flex items-center gap-2 shadow-lg pointer-events-auto">
          <p className="m-0 flex-1 min-w-0 break-words">Há uma versão nova.</p>
          <button type="button" onClick={() => void updateServiceWorker()} className={classeBotao}>Atualizar</button>
        </div>
      )}
    </output>
  )
}
