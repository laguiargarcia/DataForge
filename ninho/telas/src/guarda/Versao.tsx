import { useRef } from 'react'
import { useRegisterSW } from 'virtual:pwa-register/react'
import { classeBotao, classeDiscreto } from '../listas'

/** Registra o service worker que guarda os arquivos das telas (vite.config.ts) e avisa quando ele baixou uma
 * versão nova: ela só entra, recarregando a página, no toque da pessoa em Atualizar, para um formulário aberto
 * não se perder. "Depois" tira o aviso até a página abrir de novo; sem o toque, a versão entra na próxima vez
 * que o app abrir. O aviso fica no alto, sobre o cabeçalho: embaixo ficam o campo e os botões de cada tela.
 * O service worker é um só para todas as páginas abertas (o ninho, o calendário, outra aba): a troca pedida numa
 * chega a todas, e só a que recebeu o toque recarrega. As outras seguem com o aviso, e nelas o toque só recarrega. */
export function Versao() {
  const tocou = useRef(false)
  const trocadaPorOutra = useRef(false)
  const { needRefresh: [haNova, setHaNova], updateServiceWorker } = useRegisterSW({
    onNeedReload() {
      if (tocou.current) {
        location.reload()
        return
      }
      trocadaPorOutra.current = true
      setHaNova(true)
    },
  })
  const atualizar = () => {
    if (trocadaPorOutra.current) {
      location.reload()
      return
    }
    tocou.current = true
    // Uma página que o service worker ainda não controla (a primeira abertura no aparelho) não é avisada da
    // troca: pede e recarrega ela mesma.
    const semControle = navigator.serviceWorker.controller === null
    void updateServiceWorker().then(() => {
      if (semControle) location.reload()
    })
  }
  // Sem papel de status: a região existe desde o começo para o leitor de tela anunciar o aviso quando ele entra,
  // e o status de cada tela (o Desfazer, o aplicar) segue sendo o único dela.
  return (
    <div aria-live="polite" className="fixed inset-x-0 z-30 px-4 pointer-events-none top-[max(8px,env(safe-area-inset-top))]">
      {haNova && (
        <div className="max-w-[480px] mx-auto rounded-[20px] bg-texto text-fundo pl-4 pr-1 py-1 min-h-[52px] flex items-center gap-1 shadow-lg pointer-events-auto">
          <p className="m-0 flex-1 min-w-0 break-words">Há uma versão nova.</p>
          <button type="button" onClick={() => setHaNova(false)} className={classeDiscreto}>Depois</button>
          <button type="button" onClick={atualizar} className={classeBotao}>Atualizar</button>
        </div>
      )}
    </div>
  )
}
