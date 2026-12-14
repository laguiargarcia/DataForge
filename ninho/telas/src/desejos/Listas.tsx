import { useState, type ReactNode } from 'react'
import {
  apagarLista, contagem, criarLista, donoDaLista, editarLista, escondivelDe, ICONES, indice, lerDesejos, lerListas,
  type Desejo, type Lista,
} from './api'
import { Desejos } from './Desejos'
import type { Eu } from '../eu'
import { lerPessoas, type Pessoa } from '../pessoas'
import { useDados } from '../dados'
import { useVoltar } from '../voltar'
import { comMarcas, FormularioNovaLista, IndiceDeListas, type AcoesDaLista, type Aparencia } from '../listas'

// A tela inicial do módulo desejos, rotulado "Listas" na barra (df-q0f5n.5, desenho aprovado: o índice
// agrupado por dono): as listas fixadas no alto, depois um grupo por dono (cada pessoa e os dois), cada
// lista com o seu ícone, cor, nome e quantos itens tem em aberto; as arquivadas recolhidas no fim.
// "+ Nova lista" pede nome, tipo, dono, de quem fica escondida, ícone e cor. Tocar numa lista abre a
// tela dela (Desejos.tsx), com voltar; o lápis abre a edição: nome, ícone e cor, fixar, arquivar e
// apagar a lista vazia. O índice fica montado e escondido enquanto uma lista está aberta, e relê ao
// voltar (src/dados.ts). A página do índice, a linha, a edição e o formulário são de src/listas.tsx.

type Dados = { listas: Lista[]; pessoas: Pessoa[]; desejos: Desejo[] }
// Uma função do módulo, estável: a releitura da tela depende dela.
const lerDados = (): Promise<Dados> =>
  Promise.all([lerListas(), lerPessoas(), lerDesejos()]).then(([listas, pessoas, desejos]) => ({ listas, pessoas, desejos }))
type Props = Readonly<{ aberta: boolean; eu: Eu }>
type Alterar = (acao: () => Promise<unknown>, antes?: (valor: Dados) => Dados) => void

const classeSelect = 'flex-1 min-w-0 h-11 px-4 rounded-[999px] bg-fundo text-texto disabled:opacity-40'
const classePilula = (ligada: boolean) =>
  `h-11 px-4 rounded-[999px] font-semibold ${ligada ? 'bg-marca text-texto' : 'bg-fundo text-secundario'}`

function Rotulado({ rotulo, children }: Readonly<{ rotulo: string; children: ReactNode }>) {
  return (
    <label className="flex items-center gap-3">
      <span className="shrink-0 text-secundario">{rotulo}</span>
      {children}
    </label>
  )
}

type NovaProps = Readonly<{ pessoas: readonly Pessoa[]; eu: string; ocupado: boolean; alterar: Alterar; fechar: () => void }>

/** A lista nova de Desejos: além de nome, ícone e cor, o tipo, o dono e de quem fica escondida. */
function NovaListaDeDesejos({ pessoas, eu, ocupado, alterar, fechar }: NovaProps) {
  const [tipo, setTipo] = useState<Lista['tipo']>('simples')
  const [dono, setDono] = useState<string | null>(pessoas.some(p => p.id === eu) ? eu : null)
  const [escondida, setEscondida] = useState('')
  const escondiveis = escondivelDe(pessoas, dono, eu)
  const escondida_de = escondiveis.some(p => p.id === escondida) ? escondida : null

  // Fecha só quando o servidor criou: recusada, a lista fica no formulário, com o aviso.
  const criar = (aparencia: Aparencia) => alterar(() => criarLista({ ...aparencia, tipo, dono, escondida_de }).then(fechar))

  return (
    <FormularioNovaLista icones={ICONES} ocupado={ocupado} criar={criar} fechar={fechar}>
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
    </FormularioNovaLista>
  )
}

export function Listas({ aberta, eu }: Props) {
  const [listaAberta, setListaAberta] = useState<Lista | null>(null)
  const [criando, setCriando] = useState(false)
  const { carga, ocupado, falha, reler, alterar, tentar } = useDados(aberta && listaAberta === null, lerDados, 'as listas')

  const dados = carga.fase === 'ok' ? carga.valor : null
  const pessoas = dados?.pessoas ?? []
  const { fixadas, grupos, arquivadas } = indice(dados?.listas ?? [], pessoas)

  const trocar = (lista: Lista | null) => {
    setListaAberta(lista)
    window.scrollTo(0, 0)
  }
  // O voltar do celular fecha a lista aberta (volta ao índice) e a lista nova (src/voltar.ts).
  useVoltar(listaAberta !== null, () => trocar(null))
  useVoltar(criando, () => setCriando(false))
  const acoes: AcoesDaLista<Lista> = {
    salvar: (lista, mudancas) => alterar(() => editarLista(lista.id, mudancas)),
    marcar: (lista, marcas) => alterar(() => editarLista(lista.id, marcas), comMarcas<Lista, Dados>(lista.id, marcas)),
    apagar: lista => alterar(() => apagarLista(lista.id), v => ({ ...v, listas: v.listas.filter(l => l.id !== lista.id) })),
  }
  // Nos grupos por dono o dono não se repete; nas fixadas e nas arquivadas, que juntam donos, ele aparece.
  const linha = (lista: Lista, chave: string) => {
    const dono = chave === 'fixadas' || chave === 'arquivadas' ? donoDaLista(lista, pessoas) : ''
    const escondida = lista.escondida_de && pessoas.find(p => p.id === lista.escondida_de)?.nome
    return {
      ...contagem(dados?.desejos ?? [], lista.id), rotulo: dono ? `${lista.nome} · ${dono}` : lista.nome, sub: dono,
      selo: escondida ? `sem ${escondida}` : undefined,
    }
  }

  return (
    <>
      <IndiceDeListas titulo="Listas" oculto={listaAberta !== null} carga={carga} falha={falha} ocupado={ocupado} tentar={tentar}
        secoes={[{ chave: 'fixadas', rotulo: 'Fixadas', listas: fixadas }, ...grupos]} arquivadas={arquivadas}
        linha={linha} icones={ICONES} acoes={acoes} abrir={trocar}
        criando={criando} aoCriar={() => setCriando(true)}
        novaLista={<NovaListaDeDesejos pessoas={pessoas} eu={eu.id} ocupado={ocupado} alterar={alterar} fechar={() => setCriando(false)} />} />
      {listaAberta && <Desejos key={listaAberta.id} aberta={aberta} eu={eu} lista={listaAberta} aoVoltar={() => trocar(null)} aoApagar={reler} />}
    </>
  )
}
