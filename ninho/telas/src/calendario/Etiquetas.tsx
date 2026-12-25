import { useEffect, useRef, useState, type KeyboardEvent } from 'react'
import { CORES, EscolhaDeCor } from '../listas'
import { apagarEtiqueta, criarEtiqueta, desfazer, LIMITE_DA_ETIQUETA, mudarEtiqueta, type Etiqueta } from './api'
import { useMandados } from './mandados'

// As etiquetas da casa nas folhas Criar e Editar (df-8j22x.24): escolher uma, e ali mesmo criar, mudar ou apagar. O que se faz
// com uma etiqueta vale na hora, sem esperar o item, e tem o seu Desfazer aqui: o aviso da tela fica atrás da folha.

/** O tom fino da cor de uma etiqueta; sem etiqueta, undefined. */
export const escura = (cor?: string) => CORES.find(c => c.cor === cor)?.escura

/** O que uma mudança de etiqueta fez, os ids com que se desfaz e, numa criada, a escolhida de antes, que volta com ela desfeita. */
type Feito = Readonly<{ texto: string; ops: readonly string[]; criada?: Readonly<{ id: string; antes: string | null }> }>

/** Manda uma mudança e prende a folha até a resposta; se falhar, a folha diz "Não foi possível <oQue>". */
type Mandar = (oQue: string, pedido: () => Promise<void>) => void

type PainelProps = Readonly<{
  /** A que se muda, como era ao abrir; sem ela, cria uma. */
  etiqueta?: Etiqueta
  ocupada: boolean
  mandar: Mandar
  /** A mudança valeu; com o id, a etiqueta se criou agora. */
  pronto: (texto: string, ops: readonly string[], criada?: string) => Promise<void>
  fechar: () => void
}>

function Painel({ etiqueta, ocupada, mandar, pronto, fechar }: PainelProps) {
  const [nome, setNome] = useState(etiqueta?.nome ?? '')
  const [cor, setCor] = useState<string>(etiqueta?.cor ?? CORES[0].cor)
  const mandados = useMandados()
  // Só vai o que se mudou, para não desfazer o que o outro mudou no resto; o já mandado vai de novo, mesmo de volta ao que era:
  // sem resposta, pode ter valido.
  const idos = useRef(new Set<'nome' | 'cor'>())
  const limpo = nome.trim()
  const criar = () => {
    const { op, ops } = mandados(JSON.stringify([limpo, cor]))
    mandar('criar a etiqueta', async () => {
      await criarEtiqueta({ id: op, nome: limpo, cor })
      await pronto('Etiqueta criada', ops, op)
    })
  }
  const mudar = (antes: Etiqueta) => {
    if (limpo !== antes.nome) idos.current.add('nome')
    if (cor !== antes.cor) idos.current.add('cor')
    if (idos.current.size === 0) return fechar()
    const parte = { ...(idos.current.has('nome') && { nome: limpo }), ...(idos.current.has('cor') && { cor }) }
    const { op, ops } = mandados(JSON.stringify(parte))
    mandar('salvar a etiqueta', async () => {
      await mudarEtiqueta(antes.id, parte, op)
      await pronto('Etiqueta salva', ops)
    })
  }
  const salvar = () => {
    if (!limpo || ocupada) return
    if (etiqueta) mudar(etiqueta)
    else criar()
  }
  const apagar = ({ id }: Etiqueta) => {
    const { op, ops } = mandados('apagar')
    mandar('apagar a etiqueta', async () => {
      await apagarEtiqueta(id, op)
      await pronto('Etiqueta apagada', ops)
    })
  }
  // O Enter do campo é o do painel, não o da folha, que enviaria o item.
  const aoTeclar = (e: KeyboardEvent) => {
    if (e.key !== 'Enter') return
    e.preventDefault()
    salvar()
  }
  return (
    <fieldset aria-label={etiqueta ? 'Editar etiqueta' : 'Nova etiqueta'} disabled={ocupada} className="m-0 min-w-0 flex flex-col gap-2.5 rounded-[16px] bg-cartao p-3.5">
      <input type="text" aria-label="Nome da etiqueta" placeholder="Nome da etiqueta" value={nome} maxLength={LIMITE_DA_ETIQUETA}
        autoComplete="off" enterKeyHint="done" onChange={e => setNome(e.target.value)} onKeyDown={aoTeclar}
        className="w-full min-w-0 h-11 px-3.5 rounded-[11px] bg-faixa placeholder:text-secundario" />
      <EscolhaDeCor atual={cor} escolher={setCor} />
      <div className="flex flex-wrap gap-2">
        {etiqueta && <button type="button" onClick={() => apagar(etiqueta)} className="h-11 px-4 rounded-full bg-fundo font-semibold text-alerta">Apagar etiqueta</button>}
        <button type="button" disabled={!limpo} onClick={salvar} className="flex-1 h-11 px-4 rounded-full bg-marca font-semibold text-center whitespace-nowrap disabled:text-texto/50">
          {etiqueta ? 'Salvar etiqueta' : 'Criar etiqueta'}
        </button>
      </div>
    </fieldset>
  )
}

const classeChip = 'min-w-0 min-h-11 px-3.5 rounded-full font-semibold inline-flex items-center gap-[7px]'

type Props = Readonly<{
  etiquetas: readonly Etiqueta[]
  /** O id da escolhida. */
  atual: string | null
  escolher: (id: string | null) => void
  /** A folha espera uma resposta: nada aqui se toca. */
  ocupada: boolean
  mandar: Mandar
  /** Relê as etiquetas depois de uma mudança; falha quando não conseguiu. */
  reler: () => Promise<void>
}>

export function Etiquetas({ etiquetas, atual, escolher, ocupada, mandar, reler }: Props) {
  // A que se edita fica guardada: apagada sem que a resposta chegue, ela some da lista, e o painel ainda tem de tentar de novo.
  const [painel, setPainel] = useState<'nova' | Etiqueta | null>(null)
  const [feito, setFeito] = useState<Feito | null>(null)
  const escolhida = etiquetas.find(e => e.id === atual)
  const editando = painel === 'nova' ? null : painel
  const fechar = () => setPainel(null)
  const abrir = (qual: typeof painel) => { setPainel(qual); setFeito(null) }
  // O botão tocado some ou fica desligado enquanto o pedido vai: no fim, o foco volta para as etiquetas.
  const grupo = useRef<HTMLFieldSetElement>(null)
  const foiDaqui = useRef(false)
  useEffect(() => {
    if (ocupada || !foiDaqui.current) return
    foiDaqui.current = false
    const alvo = grupo.current?.querySelector<HTMLElement>('[aria-pressed=true]') ?? grupo.current?.querySelector<HTMLElement>('[aria-expanded]')
    alvo?.focus({ preventScroll: true })
  }, [ocupada])
  const mandarDaqui: Mandar = (oQue, pedido) => { foiDaqui.current = true; mandar(oQue, pedido) }
  const tocar = (id: string) => {
    escolher(id === atual ? null : id)
    fechar()
  }
  const pronto = async (texto: string, ops: readonly string[], criada?: string) => {
    await reler()
    if (criada) escolher(criada)
    fechar()
    setFeito({ texto, ops, criada: criada ? { id: criada, antes: atual } : undefined })
  }
  const voltar = ({ ops, criada }: Feito) => mandarDaqui('desfazer', async () => {
    await desfazer(ops)
    await reler()
    if (criada && criada.id === atual) escolher(criada.antes)
    setFeito(null)
  })
  return (
    <>
      <fieldset ref={grupo} aria-label="Etiqueta" disabled={ocupada} className="m-0 p-0 min-w-0 flex flex-wrap gap-[7px]">
        {etiquetas.map(({ id, nome, cor }) => (
          <button key={id} type="button" aria-pressed={id === atual} onClick={() => tocar(id)}
            style={id === atual ? { backgroundColor: cor } : undefined}
            className={`${classeChip} ${id === atual ? 'shadow-[inset_0_0_0_2px_var(--color-texto)]' : 'bg-cartao'}`}>
            <span aria-hidden="true" style={id === atual ? undefined : { backgroundColor: escura(cor) }} className="size-3.5 shrink-0 rounded-full bg-texto" />
            <span className="min-w-0 [overflow-wrap:anywhere]">{nome}</span>
          </button>
        ))}
        <button type="button" aria-expanded={painel === 'nova'} onClick={() => (painel === 'nova' ? fechar() : abrir('nova'))} className={`${classeChip} text-acento`}>Nova etiqueta</button>
        {escolhida && <button type="button" aria-expanded={editando !== null} onClick={() => (editando ? fechar() : abrir(escolhida))} className={`${classeChip} text-acento`}>Editar etiqueta</button>}
      </fieldset>
      {painel && <Painel key={editando?.id ?? 'nova'} etiqueta={editando ?? undefined} ocupada={ocupada} mandar={mandarDaqui} pronto={pronto} fechar={fechar} />}
      <output className="block empty:hidden">
        {feito && (
          <span className="flex items-center gap-2 px-1 text-secundario">
            <span className="flex-1">{feito.texto}</span>
            <button type="button" disabled={ocupada} onClick={() => voltar(feito)} className="h-11 px-3 font-bold text-acento">Desfazer</button>
          </span>
        )}
      </output>
    </>
  )
}
