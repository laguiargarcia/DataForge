import { useCallback, useEffect, useState, type ComponentType } from 'react'
import { Painel } from './admin/Painel'
import { Desejos } from './desejos/Desejos'
import { Entrar } from './Entrar'
import { lerEuOuNinguem, permitidos, sair, telaAberta, type Eu } from './eu'
import { Financas } from './financas/Financas'
import { Lista } from './lista/Lista'
import { aoFicarSemSessao, sessaoMudou } from './pedido'

// A casca do ninho (df-8x0m.23.20.2): a barra embaixo troca entre os módulos, cada um com a sua tela
// em src/<modulo>/. Um módulo novo entra acrescentando um item em MODULOS; o primeiro é a tela inicial.
// Cada tela recebe `aberta`: montada o tempo todo, ela sabe quando aparece (a Lista relê ao abrir);
// e `eu`, quem entrou (os Desejos abrem na parte dessa pessoa).
// A casca pergunta quem entrou antes de montar qualquer tela: só os módulos da pessoa aparecem na
// barra e só as telas deles são montadas (df-8x0m.23.6.3). Sem sessão (ninguém entrou, ela venceu ou
// foi encerrada, o que qualquer pedido descobre por um 401), a casca tira as telas e mostra o
// formulário de login; o "Sair" da barra encerra a sessão deste aparelho (df-8x0m.23.31.5).
// O painel do admin (`soAdmin`) entra na barra pela marca de admin, não por um módulo da pessoa
// (df-8x0m.23.6.8.9).

type Modulo = { id: string; rotulo: string; Tela: ComponentType<{ aberta: boolean; eu: Eu }>; soAdmin?: boolean }
type Carga = { fase: 'carregando' } | { fase: 'fora' } | { fase: 'erro'; mensagem: string } | { fase: 'ok'; eu: Eu }

const MODULOS: Modulo[] = [
  { id: 'financas', rotulo: 'Finanças', Tela: Financas },
  { id: 'lista', rotulo: 'Compras', Tela: Lista },
  { id: 'desejos', rotulo: 'Desejos', Tela: Desejos },
  { id: 'admin', rotulo: 'Painel', Tela: Painel, soAdmin: true },
]

const telaPedida = () => new URLSearchParams(location.search).get('tela')
/** O tamanho da pílula de um item da barra, pela largura do item (100cqw): a folga dos lados é 6 % dela
 * (até 16 px) e a letra o que sobra dividido pela largura do rótulo mais largo, "Compras", que mede 4,4
 * vezes o tamanho da letra em Quicksand 600 no Chromium; 4,6 deixa margem para outro motor de fonte. */
const PILULA = 'px-[min(16px,6cqw)] py-1.5 text-[length:min(16px,calc(86cqw/4.6))]'
/** Quanto (ms) o "Sair?" espera pelo segundo toque antes de voltar a "Sair". */
const PRAZO_SAIR = 4000

function Aviso({ texto, botao }: Readonly<{ texto: string; botao?: { rotulo: string; aoTocar: () => void } }>) {
  return (
    <main className="min-h-dvh bg-fundo font-sans text-[16px] text-texto px-4 pt-[max(24px,env(safe-area-inset-top))]">
      <div className="max-w-[480px] mx-auto rounded-[14px] bg-cartao px-4 py-6 flex flex-col gap-3 items-start">
        <p className="m-0 break-words">{texto}</p>
        {botao && (
          <button type="button" onClick={botao.aoTocar} className="h-11 px-5 rounded-[999px] bg-marca text-texto font-semibold">
            {botao.rotulo}
          </button>
        )}
      </div>
    </main>
  )
}

export function App() {
  const [carga, setCarga] = useState<Carga>({ fase: 'carregando' })
  const [escolhida, setEscolhida] = useState(telaPedida)

  const entrar = useCallback(() => {
    sessaoMudou()
    setCarga({ fase: 'carregando' })
    lerEuOuNinguem().then(eu => setCarga(eu ? { fase: 'ok', eu } : { fase: 'fora' }),
      (e: unknown) => setCarga({ fase: 'erro', mensagem: e instanceof Error ? e.message : String(e) }))
  }, [])
  useEffect(entrar, [entrar])
  // Só quem está dentro pode ficar sem sessão: enquanto a casca pergunta quem entrou, é a resposta
  // dessa pergunta que decide.
  useEffect(() => aoFicarSemSessao(() => setCarga(c => (c.fase === 'ok' ? { fase: 'fora' } : c))), [])

  // O primeiro toque pede a confirmação no próprio botão, que volta ao normal sozinho; o segundo sai.
  const [saindo, setSaindo] = useState(false)
  const dentro = carga.fase === 'ok'
  useEffect(() => {
    if (!dentro) return setSaindo(false)   // quem entrar depois acha o botão no estado normal
    if (!saindo) return
    const prazo = setTimeout(() => setSaindo(false), PRAZO_SAIR)
    return () => clearTimeout(prazo)
  }, [saindo, dentro])
  // A tela sai na hora, com ou sem resposta do servidor (sem rede, a sessão fica lá até vencer ou
  // ser encerrada), e não leva a tela nem o mês desta pessoa para quem entrar depois.
  const encerrar = () => {
    sair().catch(() => undefined)
    sessaoMudou()
    setEscolhida(null)
    history.replaceState(null, '', location.pathname)
    setCarga({ fase: 'fora' })
  }
  const tocarSair = () => {
    setSaindo(!saindo)
    if (saindo) encerrar()
  }

  const modulos = carga.fase === 'ok' ? permitidos(MODULOS, carga.eu) : []
  // Um ?tela= de um módulo que a pessoa não tem cai no primeiro que ela tem.
  const tela = telaAberta(modulos, escolhida)
  const inicial = modulos[0]?.id

  // Só o ?tela= é da casca: o resto do endereço (o ?mes= das finanças) fica, e a volta acha o mesmo mês.
  useEffect(() => {
    if (tela === null) return
    const endereco = new URLSearchParams(location.search)
    if (tela === inicial) endereco.delete('tela')
    else endereco.set('tela', tela)
    const busca = endereco.toString()
    history.replaceState(null, '', busca ? `?${busca}` : location.pathname)
  }, [tela, inicial])

  if (carga.fase === 'carregando') return <Aviso texto="Carregando…" />
  if (carga.fase === 'fora') return <Entrar aoEntrar={entrar} />
  if (carga.fase === 'erro') return <Aviso texto={`Não foi possível saber quem entrou: ${carga.mensagem}`} botao={{ rotulo: 'Tentar de novo', aoTocar: entrar }} />
  if (tela === null) {
    return <Aviso texto={`${carga.eu.nome}, você ainda não tem acesso a nenhuma parte do ninho.`}
      botao={{ rotulo: 'Sair', aoTocar: encerrar }} />
  }

  return (
    <>
      {/* As telas ficam montadas e só a aberta aparece: trocar de módulo não perde o que a outra tinha
          (o mês, uma linha aberta, um aplicar em curso). */}
      <div className="pb-[calc(56px+env(safe-area-inset-bottom))]">
        {modulos.map(({ id, Tela }) => (
          <div key={id} hidden={id !== tela}><Tela aberta={id === tela} eu={carga.eu} /></div>
        ))}
      </div>
      <nav aria-label="Módulos"
        className="fixed bottom-0 inset-x-0 z-20 bg-cartao border-t border-linha pb-[env(safe-area-inset-bottom)]">
        <ul className="m-0 p-0 list-none max-w-[480px] mx-auto flex">
          {modulos.map(({ id, rotulo }) => (
            <li key={id} className="flex-1 min-w-0 @container">
              <button type="button" aria-current={id === tela ? 'page' : undefined} onClick={() => setEscolhida(id)}
                className={`w-full h-14 flex items-center justify-center font-semibold ${id === tela ? 'text-texto' : 'text-secundario'}`}>
                {/* O item ativo ganha o azul da marca de fundo, numa pílula: o texto fica no tom escuro. A pílula e
                    a letra se medem pela largura do item (cqw), não da tela: com poucos itens ficam em 16 px; com
                    muitos num iPhone estreito, encolhem juntas para o rótulo mais longo caber no item. */}
                <span className={`${PILULA} rounded-[999px] whitespace-nowrap ${id === tela ? 'bg-marca' : ''}`}>{rotulo}</span>
              </button>
            </li>
          ))}
          <li>
            <button type="button" onClick={tocarSair}
              className={`h-14 px-3 min-[360px]:px-4 flex items-center justify-center text-[14px] font-semibold ${saindo ? 'text-alerta' : 'text-secundario'}`}>
              {saindo ? 'Sair?' : 'Sair'}
            </button>
            {/* Para quem ouve a tela: o que o "Sair?" quer dizer. */}
            <span aria-live="polite" className="sr-only">{saindo ? 'Toque em Sair de novo para confirmar.' : ''}</span>
          </li>
        </ul>
      </nav>
    </>
  )
}
