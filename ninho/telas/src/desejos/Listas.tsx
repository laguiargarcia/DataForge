import { useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from 'react'
import {
  apagarLista, contagem, CORES, criarLista, donoDaLista, editarLista, escondivelDe, ICONES, indice, lerDesejos, lerListas,
  LIMITE_NOME, type Desejo, type EdicaoLista, type Lista,
} from './api'
import { Desejos, IconeDaLista } from './Desejos'
import type { Eu } from '../eu'
import { lerPessoas, type Pessoa } from '../pessoas'
import { useDados } from '../dados'
import { Logo } from '../Logo'

// A tela inicial do módulo desejos, rotulado "Listas" na barra (df-q0f5n.5, desenho aprovado: o índice
// agrupado por dono): as listas fixadas no alto, depois um grupo por dono (cada pessoa e os dois), cada
// lista com o seu ícone, cor, nome e quantos itens tem em aberto; as arquivadas recolhidas no fim.
// "+ Nova lista" pede nome, tipo, dono, de quem fica escondida, ícone e cor. Tocar numa lista abre a
// tela dela (Desejos.tsx), com voltar; o botão ao lado abre a edição: nome, ícone e cor, fixar,
// arquivar e apagar a lista vazia. O índice fica montado e escondido enquanto uma lista está aberta, e
// relê ao voltar (src/dados.ts).

type Dados = { listas: Lista[]; pessoas: Pessoa[]; desejos: Desejo[] }
// Uma função do módulo, estável: a releitura da tela depende dela.
const lerDados = (): Promise<Dados> =>
  Promise.all([lerListas(), lerPessoas(), lerDesejos()]).then(([listas, pessoas, desejos]) => ({ listas, pessoas, desejos }))
type Props = Readonly<{ aberta: boolean; eu: Eu }>
type Alterar = (acao: () => Promise<unknown>, antes?: (valor: Dados) => Dados) => void

const classeBotao = 'h-11 px-5 rounded-[999px] bg-marca text-texto font-semibold shrink-0 disabled:opacity-40'
const classeDiscreto = 'h-11 px-4 rounded-[999px] font-medium shrink-0 disabled:opacity-40'
const classeCampo = 'w-full min-w-0 h-11 px-4 rounded-[999px] bg-fundo font-sans text-[16px] text-texto placeholder:text-secundario'
const classeSelect = 'flex-1 min-w-0 h-11 px-4 rounded-[999px] bg-fundo text-texto disabled:opacity-40'
const classePilula = (ligada: boolean) =>
  `h-11 px-4 rounded-[999px] font-semibold ${ligada ? 'bg-marca text-texto' : 'bg-fundo text-secundario'}`

const Lapis = () => (
  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M4 20h4L19 9l-4-4L4 16v4zM13 7l4 4" /></svg>
)

const mudada = (id: string, mudancas: EdicaoLista) =>
  (v: Dados): Dados => ({ ...v, listas: v.listas.map(l => (l.id === id ? { ...l, ...mudancas } : l)) })

type Aparencia = { nome: string; icone: string; cor: string }
const CAMPOS = ['nome', 'icone', 'cor'] as const
const aparenciaDe = (lista: Lista): Aparencia => ({ nome: lista.nome, icone: lista.icone, cor: lista.cor })

/** Nome, ícone e cor: o que a lista nova pede e a edição muda. Ícone e cor são botões que ficam
 * marcados, com o nome da cor para quem não a vê. */
function CamposDaAparencia({ valor, mudar }: Readonly<{ valor: Aparencia; mudar: (v: Aparencia) => void }>) {
  return (
    <>
      <input type="text" aria-label="Nome da lista" placeholder="Nome da lista" value={valor.nome} maxLength={LIMITE_NOME}
        enterKeyHint="done" autoComplete="off" onChange={e => mudar({ ...valor, nome: e.target.value })} className={classeCampo} />
      <fieldset aria-label="Ícone" className="m-0 p-0 border-0 min-w-0 flex flex-wrap gap-1">
        {ICONES.map(icone => (
          <button key={icone} type="button" aria-pressed={valor.icone === icone} onClick={() => mudar({ ...valor, icone })}
            className={`w-11 h-11 rounded-[12px] text-[20px] ${valor.icone === icone ? 'bg-marca' : 'bg-fundo'}`}>
            {icone}
          </button>
        ))}
      </fieldset>
      <fieldset aria-label="Cor" className="m-0 p-0 border-0 min-w-0 flex flex-wrap gap-1">
        {CORES.map(({ cor, nome }) => (
          <button key={cor} type="button" aria-label={nome} aria-pressed={valor.cor === cor} onClick={() => mudar({ ...valor, cor })}
            style={{ backgroundColor: cor }}
            className={`w-11 h-11 rounded-[999px] border-[3px] ${valor.cor === cor ? 'border-texto' : 'border-transparent'}`} />
        ))}
      </fieldset>
    </>
  )
}

function Rotulado({ rotulo, children }: Readonly<{ rotulo: string; children: ReactNode }>) {
  return (
    <label className="flex items-center gap-3">
      <span className="shrink-0 text-secundario">{rotulo}</span>
      {children}
    </label>
  )
}

type NovaProps = Readonly<{ pessoas: readonly Pessoa[]; eu: string; ocupado: boolean; alterar: Alterar; fechar: () => void }>

function FormularioNovaLista({ pessoas, eu, ocupado, alterar, fechar }: NovaProps) {
  const [aparencia, setAparencia] = useState<Aparencia>({ nome: '', icone: ICONES[0], cor: CORES[0].cor })
  const [tipo, setTipo] = useState<Lista['tipo']>('simples')
  const [dono, setDono] = useState<string | null>(pessoas.some(p => p.id === eu) ? eu : null)
  const [escondida, setEscondida] = useState('')
  const escondiveis = escondivelDe(pessoas, dono, eu)
  const escondida_de = escondiveis.some(p => p.id === escondida) ? escondida : null
  const nome = aparencia.nome.trim()

  // Fecha só quando o servidor criou: recusada, a lista fica no formulário, com o aviso.
  const criar = (evento: FormEvent) => {
    evento.preventDefault()
    if (!nome) return
    alterar(() => criarLista({ ...aparencia, nome, tipo, dono, escondida_de }).then(fechar))
  }

  return (
    <form aria-label="Nova lista" onSubmit={criar} className="rounded-[20px] bg-cartao px-4 py-4 flex flex-col gap-3">
      <CamposDaAparencia valor={aparencia} mudar={setAparencia} />
      <fieldset aria-label="Tipo" className="m-0 p-0 border-0 min-w-0 flex flex-wrap gap-2">
        <button type="button" aria-pressed={tipo === 'desejos'} onClick={() => setTipo('desejos')} className={classePilula(tipo === 'desejos')}>
          Desejos
        </button>
        <button type="button" aria-pressed={tipo === 'simples'} onClick={() => setTipo('simples')} className={classePilula(tipo === 'simples')}>
          Simples
        </button>
      </fieldset>
      <Rotulado rotulo="De quem">
        <select value={dono ?? ''} onChange={e => setDono(e.target.value || null)} className={classeSelect}>
          {pessoas.map(p => <option key={p.id} value={p.id}>{p.nome}</option>)}
          <option value="">Nós dois</option>
        </select>
      </Rotulado>
      {escondiveis.length > 0 && (
        <Rotulado rotulo="Escondida de">
          <select value={escondida_de ?? ''} onChange={e => setEscondida(e.target.value)} className={classeSelect}>
            <option value="">Ninguém</option>
            {escondiveis.map(p => <option key={p.id} value={p.id}>{p.nome}</option>)}
          </select>
        </Rotulado>
      )}
      <div className="flex flex-wrap justify-end gap-2">
        <button type="button" onClick={fechar} className={`${classeDiscreto} text-secundario`}>Cancelar</button>
        <button type="submit" disabled={ocupado || !nome} className={classeBotao}>Criar lista</button>
      </div>
    </form>
  )
}

type EdicaoProps = Readonly<{ lista: Lista; vazia: boolean; ocupado: boolean; alterar: Alterar; fechar: () => void }>

function EdicaoDaLista({ lista, vazia, ocupado, alterar, fechar }: EdicaoProps) {
  const [aparencia, setAparencia] = useState(() => aparenciaDe(lista))
  // Cada campo segue o servidor enquanto a pessoa não mexeu nele (a outra pode ter renomeado a lista):
  // salvar manda só o que ela mudou, nunca desfaz a mudança da outra.
  const vista = useRef(aparenciaDe(lista))
  useEffect(() => {
    const agora = aparenciaDe(lista)
    setAparencia(atual => Object.fromEntries(CAMPOS.map(campo =>
      [campo, atual[campo].trim() === vista.current[campo] ? agora[campo] : atual[campo]])) as Aparencia)
    vista.current = agora
  }, [lista])
  const nome = aparencia.nome.trim()
  const nova = { ...aparencia, nome }
  const mudancas = CAMPOS.filter(campo => nova[campo] !== lista[campo])
    .reduce<EdicaoLista>((m, campo) => ({ ...m, [campo]: nova[campo] }), {})
  const salvar = (evento: FormEvent) => {
    evento.preventDefault()
    if (!nome || Object.keys(mudancas).length === 0) return
    alterar(() => editarLista(lista.id, mudancas))
  }
  // Fixar e arquivar mudam a lista de lugar já no toque; a edição fecha.
  const marcar = (mudanca: EdicaoLista) => {
    fechar()
    alterar(() => editarLista(lista.id, mudanca), mudada(lista.id, mudanca))
  }

  return (
    <form aria-label={`Editar ${lista.nome}`} onSubmit={salvar} className="px-4 pb-4 pt-1 flex flex-col gap-3">
      <CamposDaAparencia valor={aparencia} mudar={setAparencia} />
      <div className="flex flex-wrap items-center gap-2">
        <button type="submit" disabled={ocupado || !nome || Object.keys(mudancas).length === 0} className={classeBotao}>Salvar</button>
        <button type="button" disabled={ocupado} onClick={() => marcar({ fixada: !lista.fixada })} className={`${classeDiscreto} bg-fundo text-texto`}>
          {lista.fixada ? 'Desafixar' : 'Fixar no alto'}
        </button>
        <button type="button" disabled={ocupado} onClick={() => marcar({ arquivada: !lista.arquivada })} className={`${classeDiscreto} bg-fundo text-texto`}>
          {lista.arquivada ? 'Desarquivar' : 'Arquivar'}
        </button>
        {/* Só a lista vazia se apaga (o servidor recusa as outras): nada se perde, sem pedir confirmação. */}
        {vazia && (
          <button type="button" disabled={ocupado} className={`${classeDiscreto} text-alerta`}
            onClick={() => { fechar(); alterar(() => apagarLista(lista.id), v => ({ ...v, listas: v.listas.filter(l => l.id !== lista.id) })) }}>
            Apagar lista
          </button>
        )}
      </div>
    </form>
  )
}

type LinhaProps = Readonly<{
  lista: Lista; dados: Dados; comDono: boolean; editando: boolean; alternar: () => void; fechar: () => void
  abrir: () => void; ocupado: boolean; alterar: Alterar
}>

function LinhaDaLista({ lista, dados, comDono, editando, alternar, fechar, abrir, ocupado, alterar }: LinhaProps) {
  const { abertos, todos } = contagem(dados.desejos, lista.id)
  const dono = comDono ? donoDaLista(lista, dados.pessoas) : ''
  const escondida = lista.escondida_de && dados.pessoas.find(p => p.id === lista.escondida_de)?.nome
  const descricao = useId()
  // O nome do botão é o da lista (com o dono, onde as listas não estão agrupadas por ele); quem está
  // fora dela e quantos itens tem em aberto vão na descrição.
  return (
    <li className="border-b border-linha last:border-b-0">
      <div className="flex items-center">
        <button type="button" onClick={abrir} aria-label={dono ? `${lista.nome} · ${dono}` : lista.nome} aria-describedby={descricao}
          className="flex-1 min-w-0 min-h-14 pl-4 pr-2 py-2 flex items-center gap-3 text-left">
          <IconeDaLista lista={lista} />
          <span className="flex-1 min-w-0 flex flex-col">
            <span className="break-words font-semibold">{lista.nome}</span>
            {dono && <span className="text-[14px] text-secundario truncate">{dono}</span>}
          </span>
          <span id={descricao} className="shrink-0 flex items-center gap-2 text-secundario">
            {escondida && <span className="rounded-[8px] bg-faixa px-2 text-[13px]">sem {escondida}</span>}
            <span>{abertos}<span className="sr-only"> em aberto</span></span>
          </span>
        </button>
        <button type="button" aria-label={`Editar ${lista.nome}`} aria-expanded={editando} onClick={alternar}
          className="w-11 h-11 mr-2 shrink-0 rounded-[999px] flex items-center justify-center text-secundario">
          <Lapis />
        </button>
      </div>
      {editando && <EdicaoDaLista lista={lista} vazia={todos === 0} ocupado={ocupado} alterar={alterar} fechar={fechar} />}
    </li>
  )
}

export function Listas({ aberta, eu }: Props) {
  const [listaAberta, setListaAberta] = useState<Lista | null>(null)
  const { carga, ocupado, falha, alterar, tentar } = useDados(aberta && listaAberta === null, lerDados, 'as listas')
  const [editando, setEditando] = useState<string | null>(null)
  const [criando, setCriando] = useState(false)

  const dados = carga.fase === 'ok' ? carga.valor : null
  const { fixadas, grupos, arquivadas } = indice(dados?.listas ?? [], dados?.pessoas ?? [])

  const trocar = (lista: Lista | null) => {
    setListaAberta(lista)
    setEditando(null)
    window.scrollTo(0, 0)
  }
  const linhas = (listas: readonly Lista[], comDono: boolean, rotulo: string) => dados && (
    <ul aria-label={rotulo} className="m-0 p-0 list-none rounded-[20px] bg-cartao overflow-hidden">
      {listas.map(l => (
        <LinhaDaLista key={l.id} lista={l} dados={dados} comDono={comDono} editando={editando === l.id}
          alternar={() => setEditando(e => (e === l.id ? null : l.id))} fechar={() => setEditando(null)}
          abrir={() => trocar(l)} ocupado={ocupado} alterar={alterar} />
      ))}
    </ul>
  )
  const grupo = (chave: string, rotulo: string, conteudo: ReactNode) => (
    <section key={chave} aria-label={rotulo} className="flex flex-col gap-1">
      <h2 className="m-0 px-1 text-[14px] font-semibold text-secundario">{rotulo}</h2>
      {conteudo}
    </section>
  )

  return (
    <>
      <div hidden={listaAberta !== null} className="min-h-dvh bg-fundo font-sans text-[16px] text-texto">
        <header className="sticky top-0 z-10 bg-fundo pt-[max(12px,env(safe-area-inset-top))] pb-3 px-4">
          <div className="max-w-[480px] mx-auto flex items-center justify-between gap-3">
            <h1 className="m-0 font-titulo text-[30px] leading-tight font-bold text-acento">Listas</h1>
            <Logo />
          </div>
        </header>

        <main className="max-w-[480px] mx-auto px-4 pb-[max(24px,env(safe-area-inset-bottom))] flex flex-col gap-4">
          {falha && <p role="alert" className="m-0 rounded-[20px] bg-alerta-fundo px-4 py-3 text-alerta break-words">{falha}</p>}
          {carga.fase === 'carregando' && <p className="m-0 rounded-[20px] bg-cartao px-4 py-6 text-secundario">Carregando…</p>}
          {carga.fase === 'erro' && (
            <div className="rounded-[20px] bg-cartao px-4 py-6 flex flex-col gap-3 items-start">
              <p className="m-0 break-words">Não foi possível carregar as listas: {carga.mensagem}</p>
              <button type="button" className={classeBotao} onClick={tentar}>Tentar de novo</button>
            </div>
          )}
          {fixadas.length > 0 && grupo('fixadas', 'Fixadas', linhas(fixadas, true, 'Fixadas'))}
          {grupos.map(g => grupo(g.chave, g.rotulo, linhas(g.listas, false, g.rotulo)))}
          {dados && (criando
            ? <FormularioNovaLista pessoas={dados.pessoas} eu={eu.id} ocupado={ocupado} alterar={alterar} fechar={() => setCriando(false)} />
            : (
              <button type="button" onClick={() => { setCriando(true); setEditando(null) }} className={`${classeBotao} self-start`}>
                + Nova lista
              </button>
            ))}
          {/* As arquivadas ficam recolhidas no fim: dá para abrir, desarquivar ou apagar a vazia. */}
          {arquivadas.length > 0 && (
            <details className="flex flex-col gap-3">
              <summary className="cursor-pointer py-3 font-semibold text-secundario">Arquivadas ({arquivadas.length})</summary>
              {linhas(arquivadas, true, 'Arquivadas')}
            </details>
          )}
        </main>
      </div>
      {listaAberta && <Desejos key={listaAberta.id} aberta={aberta} eu={eu} lista={listaAberta} aoVoltar={() => trocar(null)} />}
    </>
  )
}
