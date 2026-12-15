import { useState, type ReactNode } from 'react'
import {
  apagarLista, contagem, criarLista, donoDaLista, editarLista, escondivelDe, ICONES, indice, lerDesejos, lerListas,
  meusPresentes, type Desejo, type Lista,
} from './api'
import { Desejos } from './Desejos'
import { MeusPresentes } from './MeusPresentes'
import type { Eu } from '../eu'
import { lerPessoas, type Pessoa } from '../pessoas'
import { useDados } from '../dados'
import { useVoltar } from '../voltar'
import { comMarcas, FormularioNovaLista, IconeDaLista, IndiceDeListas, type AcoesDaLista, type Aparencia } from '../listas'

// A tela inicial do módulo desejos, a parte "Desejos" das Listas (src/TelaDeListas.tsx; df-q0f5n.5, desenho aprovado: o índice
// agrupado por dono): as listas fixadas no alto, depois um grupo por dono (cada pessoa e os dois), cada
// lista com o seu ícone, cor, nome e quantos itens tem em aberto; as arquivadas recolhidas no fim.
// "+ Nova lista" pede nome, tipo, dono, de quem fica escondida, ícone e cor. Tocar numa lista abre a
// tela dela (Desejos.tsx), com voltar; segurar o dedo nela abre a edição (df-shar0; na tela da lista, o
// ícone com lápis): nome, ícone e cor, fixar, arquivar e apagar a lista vazia. O índice fica montado e escondido enquanto uma lista está aberta, e relê ao
// voltar (src/dados.ts). A página do índice, a linha, a edição e o formulário são de src/listas.tsx.
// No alto, a entrada fixa "Meus presentes" (df-pgm5t) diz quantos presentes que marquei faltam dar e
// abre a tela deles (MeusPresentes.tsx), com os mesmos dados do índice.

type Dados = { listas: Lista[]; pessoas: Pessoa[]; desejos: Desejo[] }
// Uma função do módulo, estável: a releitura da tela depende dela.
const lerDados = (): Promise<Dados> =>
  Promise.all([lerListas(), lerPessoas(), lerDesejos()]).then(([listas, pessoas, desejos]) => ({ listas, pessoas, desejos }))
type Props = Readonly<{ aberta: boolean; eu: Eu; partes?: ReactNode }>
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

/** A entrada fixa no alto do índice: "Meus presentes" e quantos faltam dar. */
function EntradaDosPresentes({ faltam, abrir }: Readonly<{ faltam: number; abrir: () => void }>) {
  return (
    <button type="button" onClick={abrir} aria-label="Meus presentes"
      className="w-full min-h-14 rounded-[20px] bg-cartao px-4 py-2 flex items-center gap-3 text-left">
      <IconeDaLista lista={{ icone: '🎁', cor: 'var(--color-marca)' }} />
      <span className="flex-1 min-w-0 font-semibold">Meus presentes</span>
      <span className="shrink-0 text-secundario">{faltam === 0 ? 'nada a dar' : `${faltam} a dar`}</span>
    </button>
  )
}

export function Listas({ aberta, eu, partes }: Props) {
  const [listaAberta, setListaAberta] = useState<Lista | null>(null)
  const [criando, setCriando] = useState(false)
  const [vendoPresentes, setVendoPresentes] = useState(false)
  const { carga, ocupado, falha, reler, alterar, tentar } = useDados(aberta && listaAberta === null, lerDados, 'as listas')

  const dados = carga.fase === 'ok' ? carga.valor : null
  const pessoas = dados?.pessoas ?? []
  const { fixadas, grupos, arquivadas } = indice(dados?.listas ?? [], pessoas)
  const presentes = meusPresentes(dados?.desejos ?? [], dados?.listas ?? [], pessoas)

  const trocar = (lista: Lista | null) => {
    setListaAberta(lista)
    window.scrollTo(0, 0)
  }
  // O voltar do celular fecha a lista aberta (volta ao índice) e a lista nova (src/voltar.ts); escondida pela outra
  // parte das Listas, a lista nova não é um passo.
  useVoltar(listaAberta !== null, () => trocar(null))
  useVoltar(aberta && criando, () => setCriando(false))
  const verPresentes = (ver: boolean) => {
    setVendoPresentes(ver)
    window.scrollTo(0, 0)
  }
  useVoltar(vendoPresentes, () => verPresentes(false))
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
      <IndiceDeListas titulo="Desejos" aberta={aberta} partes={partes} oculto={listaAberta !== null || vendoPresentes} carga={carga} falha={falha} ocupado={ocupado} tentar={tentar}
        secoes={[{ chave: 'fixadas', rotulo: 'Fixadas', listas: fixadas }, ...grupos]} arquivadas={arquivadas}
        linha={linha} icones={ICONES} acoes={acoes} abrir={trocar}
        criando={criando} aoCriar={() => setCriando(true)}
        novaLista={<NovaListaDeDesejos pessoas={pessoas} eu={eu.id} ocupado={ocupado} alterar={alterar} fechar={() => setCriando(false)} />}
        topo={<EntradaDosPresentes faltam={presentes.faltam} abrir={() => verPresentes(true)} />} />
      {vendoPresentes && (
        <MeusPresentes grupos={presentes.grupos} faltam={presentes.faltam} ocupado={ocupado} aoVoltar={() => verPresentes(false)}
          alterar={(acao, antes) => alterar(acao, antes && (v => ({ ...v, desejos: antes(v.desejos) })))} />
      )}
      {listaAberta && <Desejos key={listaAberta.id} aberta={aberta} eu={eu} lista={listaAberta} aoVoltar={() => trocar(null)} aoApagar={reler} />}
    </>
  )
}
