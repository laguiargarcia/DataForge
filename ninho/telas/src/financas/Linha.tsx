import { useState } from 'react'
import { corrigir, desfazer, type Categoria, type Correcao, type Transacao } from './api'
import { brl, tipoConta } from './formato'
import { useSegurar } from '../segurar'

type Props = Readonly<{
  transacao: Transacao
  correcao: Correcao | undefined
  categorias: Categoria[]
  /** Os dados de outra pessoa: a linha só mostra, não abre para corrigir. */
  soLeitura: boolean
  aberta: boolean
  /** O toque na linha: abre ou fecha a correção; com a seleção ligada, marca ou desmarca. */
  alternar: () => void
  gravado: () => void
  /** Com a seleção ligada, se esta linha está marcada; undefined com ela desligada. */
  marcada?: boolean
  /** Segurar o dedo na linha (liga a seleção). */
  segurar?: () => void
  /** Marca este lançamento como revisado (df-8ghce.6); rejeita com o motivo se não gravou. */
  revisar: (id: string) => Promise<void>
  /** Falso nas contas sem dono: não há fila a revisar nelas, então nenhuma linha leva o ponto. */
  comMarca: boolean
}>

/** O que muda no próximo aplicar, ou null quando a linha já mostra o que está gravado. */
export function falta(t: Transacao, correcao: Correcao | undefined): string | null {
  if (correcao && (correcao.subcategoria !== t.subcategoria || !t.corrigida)) return correcao.subcategoria
  if (!correcao && t.corrigida) return 'volta à categoria das regras'
  return null
}

function porCategoria(categorias: Categoria[]): [string, Categoria[]][] {
  const grupos = new Map<string, Categoria[]>()
  for (const c of categorias) grupos.set(c.categoria, [...(grupos.get(c.categoria) ?? []), c])
  return [...grupos]
}

/** As opções de um select de categoria: as subcategorias da pessoa, agrupadas pela categoria. */
export const OpcoesDeCategoria = ({ categorias }: Readonly<{ categorias: Categoria[] }>) => porCategoria(categorias).map(([grupo, itens]) => (
  <optgroup key={grupo} label={grupo}>
    {itens.map(c => <option key={c.subcategoria} value={c.subcategoria}>{c.subcategoria}</option>)}
  </optgroup>
))

const Marca = ({ marcada }: Readonly<{ marcada: boolean }>) => (
  <span aria-hidden="true" className={`shrink-0 mt-0.5 w-6 h-6 rounded-[999px] flex items-center justify-center ${marcada ? 'bg-marca text-texto' : 'border-2 border-secundario'}`}>
    {marcada && <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round"><path d="M5 12l5 5 9-10" /></svg>}
  </span>
)

/** A marca do lançamento que ainda não foi revisado: um ponto da cor do acento, na linha do nome, e o texto só para o leitor de tela. */
const NaoRevisada = () => (
  <>
    <span aria-hidden="true" className="inline-block size-2 rounded-full bg-acento mr-2 align-middle" />
    <span className="sr-only">Não revisada. </span>
  </>
)

const mensagem = (e: unknown) => (e instanceof Error ? e.message : String(e))

export function Linha({ transacao: t, correcao, categorias, soLeitura, aberta, alternar, gravado, marcada, segurar, revisar, comMarca }: Props) {
  const { toques, segurou } = useSegurar(segurar)
  const atual = correcao?.subcategoria ?? t.subcategoria ?? ''
  const [escolhida, setEscolhida] = useState(atual)
  const [gravando, setGravando] = useState(false)
  const [erro, setErro] = useState<string | null>(null)
  const mudanca = falta(t, correcao)

  const gravar = (pedido: Promise<unknown>) => {
    setGravando(true)
    setErro(null)
    pedido.then(() => { setGravando(false); gravado() }, e => { setGravando(false); setErro(mensagem(e)) })
  }

  const revisarEsta = () => {
    setGravando(true)
    setErro(null)
    revisar(t.id).catch((e: unknown) => setErro(mensagem(e))).finally(() => setGravando(false))
  }

  const classeResumo = 'w-full flex items-start gap-3 px-4 py-3 min-h-14'
  const resumo = (
    <>
      <span className="flex-1 min-w-0">
        <span className="block font-medium truncate">{comMarca && !t.revisado && <NaoRevisada />}{t.description_normalized}</span>
        <span className="block text-[14px] text-secundario">
          {tipoConta(t.account_type)} · <span data-campo="categoria">{t.subcategoria ?? 'Sem categoria'}</span>
          {t.corrigida && <span className="text-acento"> · corrigida</span>}
        </span>
        {mudanca && <span className="block text-[14px] text-acento">→ {mudanca} (falta aplicar)</span>}
      </span>
      <span className={`shrink-0 font-medium tabular-nums ${t.amount_signed > 0 ? 'text-entrada' : ''}`}>
        {brl(t.amount_signed)}
      </span>
    </>
  )

  if (soLeitura) return <li className={`border-b border-linha last:border-b-0 text-left ${classeResumo}`}>{resumo}</li>
  return (
    <li className="border-b border-linha last:border-b-0">
      {/* Sem seleção de texto nem o balão do iPhone: segurar o dedo aqui liga a seleção das linhas. */}
      <button type="button" {...(marcada === undefined ? { 'aria-expanded': aberta } : { 'aria-pressed': marcada })} {...toques}
        onClick={() => {
          if (segurou()) return
          setEscolhida(atual)
          setErro(null)
          alternar()
        }}
        className={`${classeResumo} select-none [-webkit-touch-callout:none] ${marcada ? 'bg-ativa' : ''}`}>
        {marcada !== undefined && <Marca marcada={marcada} />}
        {resumo}
      </button>
      {aberta && (
        <div className="px-4 pb-4 flex flex-col gap-3">
          <label className="flex flex-col gap-1 text-[14px] text-secundario">
            <span>Categoria</span>
            <select value={escolhida} onChange={e => setEscolhida(e.target.value)} disabled={gravando}
              className="w-full h-11 rounded-[10px] bg-faixa px-3 text-texto">
              {!categorias.some(c => c.subcategoria === escolhida) && <option value={escolhida} disabled>Escolha</option>}
              <OpcoesDeCategoria categorias={categorias} />
            </select>
          </label>
          {erro && <p role="alert" className="m-0 text-[14px] text-alerta">{erro}</p>}
          <div className="flex flex-wrap gap-3">
            <button type="button" disabled={gravando || !escolhida || escolhida === atual}
              onClick={() => gravar(corrigir(t.id, escolhida))}
              className="h-11 px-5 rounded-[999px] bg-marca text-texto font-semibold disabled:opacity-40">
              Salvar
            </button>
            {!t.revisado && (
              <button type="button" disabled={gravando} onClick={revisarEsta}
                className="h-11 px-5 rounded-[999px] bg-cartao border border-linha text-texto font-semibold disabled:opacity-40">
                Revisado
              </button>
            )}
            {correcao && (
              <button type="button" disabled={gravando} onClick={() => gravar(desfazer(t.id))}
                className="h-11 px-4 rounded-[999px] text-acento font-medium disabled:opacity-40">
                Desfazer correção
              </button>
            )}
          </div>
        </div>
      )}
    </li>
  )
}
