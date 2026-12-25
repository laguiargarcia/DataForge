import { useState, type KeyboardEvent } from 'react'
import { CORES, EscolhaDeCor } from '../listas'
import { apagarEtiqueta, criarEtiqueta, desfazer, LIMITE_DA_ETIQUETA, mudarEtiqueta, type Etiqueta } from './api'
import { useMandados } from './mandados'

// As etiquetas da casa nas folhas Criar e Editar (df-8j22x.24): escolher uma, e ali mesmo criar, mudar ou apagar. O que se faz
// com uma etiqueta vale na hora, sem esperar o item, e tem o seu Desfazer aqui: o aviso da tela fica atrás da folha.

/** O tom fino da cor de uma etiqueta; sem etiqueta, undefined. */
export const escura = (cor?: string) => CORES.find(c => c.cor === cor)?.escura

/** O que uma mudança de etiqueta fez e os ids com que se desfaz. */
type Feito = Readonly<{ texto: string; ops: readonly string[] }>

/** Manda uma mudança e prende a folha até a resposta; se falhar, a folha diz "Não foi possível <oQue>". */
type Mandar = (oQue: string, pedido: () => Promise<void>) => void

type PainelProps = Readonly<{
  /** A que se muda; sem ela, cria uma. */
  etiqueta?: Etiqueta
  ocupada: boolean
  mandar: Mandar
  /** Deu certo: com a etiqueta como ficou, ou null quando se apagou. */
  pronto: (nova: Etiqueta | null, feito: Feito) => Promise<void>
}>

function Painel({ etiqueta, ocupada, mandar, pronto }: PainelProps) {
  const [nome, setNome] = useState(etiqueta?.nome ?? '')
  const [cor, setCor] = useState<string>(etiqueta?.cor ?? CORES[0].cor)
  const mandados = useMandados()
  const limpo = nome.trim()
  const salvar = () => {
    if (!limpo || ocupada) return
    const { op, ops } = mandados(JSON.stringify([limpo, cor]))
    if (etiqueta) {
      mandar('salvar a etiqueta', async () => pronto(await mudarEtiqueta({ id: etiqueta.id, nome: limpo, cor }, op), { texto: 'Etiqueta salva', ops }))
    } else {
      mandar('criar a etiqueta', async () => pronto(await criarEtiqueta({ id: op, nome: limpo, cor }), { texto: 'Etiqueta criada', ops }))
    }
  }
  const apagar = ({ id }: Etiqueta) => {
    const { op, ops } = mandados('apagar')
    mandar('apagar a etiqueta', async () => {
      await apagarEtiqueta(id, op)
      await pronto(null, { texto: 'Etiqueta apagada', ops })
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
  const [painel, setPainel] = useState<'nova' | 'editar' | null>(null)
  const [feito, setFeito] = useState<Feito | null>(null)
  const escolhida = etiquetas.find(e => e.id === atual)
  const abrir = (qual: typeof painel) => { setPainel(painel === qual ? null : qual); setFeito(null) }
  const tocar = (id: string) => {
    escolher(id === atual ? null : id)
    setPainel(null)
  }
  const pronto = async (nova: Etiqueta | null, novoFeito: Feito) => {
    await reler()
    if (nova) escolher(nova.id)
    setPainel(null)
    setFeito(novoFeito)
  }
  const voltar = ({ ops }: Feito) => mandar('desfazer', async () => {
    await desfazer(ops)
    await reler()
    setFeito(null)
  })
  return (
    <>
      <fieldset aria-label="Etiqueta" disabled={ocupada} className="m-0 p-0 min-w-0 flex flex-wrap gap-[7px]">
        {etiquetas.map(({ id, nome, cor }) => (
          <button key={id} type="button" aria-pressed={id === atual} onClick={() => tocar(id)}
            style={id === atual ? { backgroundColor: cor } : undefined}
            className={`${classeChip} ${id === atual ? 'shadow-[inset_0_0_0_2px_var(--color-texto)]' : 'bg-cartao'}`}>
            <span aria-hidden="true" style={{ backgroundColor: escura(cor) }} className="size-3.5 shrink-0 rounded-full" />
            <span className="min-w-0 [overflow-wrap:anywhere]">{nome}</span>
          </button>
        ))}
        <button type="button" aria-expanded={painel === 'nova'} onClick={() => abrir('nova')} className={`${classeChip} text-acento`}>Nova etiqueta</button>
        {escolhida && <button type="button" aria-expanded={painel === 'editar'} onClick={() => abrir('editar')} className={`${classeChip} text-acento`}>Editar etiqueta</button>}
      </fieldset>
      {painel === 'nova' && <Painel key="nova" ocupada={ocupada} mandar={mandar} pronto={pronto} />}
      {painel === 'editar' && escolhida && <Painel key={escolhida.id} etiqueta={escolhida} ocupada={ocupada} mandar={mandar} pronto={pronto} />}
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
