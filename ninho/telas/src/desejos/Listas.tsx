import { useMemo, useState, type ReactNode } from 'react'
import {
  apagarLista, contagem, criarLista, donoDaLista, editarLista, escondivelDe, ICONES, indice, lerTudo, meusPresentes, PARTES, pedidoDoPresente,
  type Dados, type Desejo, type Lista, type PedidoDoPresente,
} from './api'
import { Desejos } from './Desejos'
import { MeusPresentes } from './MeusPresentes'
import type { Eu } from '../eu'
import type { Pessoa } from '../pessoas'
import { mandar, useDados } from '../dados'
import { novoId, type Mudanca } from '../guarda/fila'
import { useVoltar } from '../voltar'
import {
  comLista, FormularioNovaLista, IconeDaLista, IndiceDeListas, mudarListas, semLista, type AcoesDaLista, type Aparencia, type Marcas,
} from '../listas'

// A tela inicial do módulo desejos, a parte "Desejos" das Listas (src/TelaDeListas.tsx; df-q0f5n.5, desenho aprovado: o índice
// agrupado por dono): as listas fixadas no alto, depois um grupo por dono (cada pessoa e os dois), cada
// lista com o seu ícone, cor, nome e quantos itens tem em aberto; as arquivadas recolhidas no fim.
// "+ Nova lista" pede nome, dono, de quem fica escondida, ícone e cor. Tocar numa lista abre a
// tela dela (Desejos.tsx), com voltar; segurar o dedo nela abre a edição (df-shar0; na tela da lista, o
// ícone com lápis): nome, ícone e cor, fixar, arquivar e apagar a lista vazia. O índice fica montado e escondido enquanto uma lista está aberta, e relê ao
// voltar (src/dados.ts). A página do índice, a linha, a edição e o formulário são de src/listas.tsx.
// No alto, a entrada fixa "Meus presentes" (df-pgm5t) diz quantos presentes que marquei faltam dar e
// abre a tela deles (MeusPresentes.tsx), com os mesmos dados do índice.
// Sem rede (df-4x4ht.13, df-4x4ht.14) o índice mostra a cópia local do que leu, a mesma da tela de uma lista
// (src/desejos/api.ts::PARTES), e é por ele que se chega a uma lista com a página reaberta sem rede. Criar, editar,
// fixar, arquivar e apagar uma lista aparecem no toque e esperam na fila (src/guarda): a lista criada sem rede abre
// e recebe desejos. O passo de um presente, em "Meus presentes", também espera na fila (df-4x4ht.18), sem a tela o
// mostrar feito.

type Props = Readonly<{ aberta: boolean; eu: Eu; partes?: ReactNode }>
// Uma mudança nas listas: `antes` a mostra no toque e a refaz na cópia, e ela vai para a fila. `depois` é o que a
// tela faz quando a mudança está feita (src/listas.tsx::mudarListas).
type Mudar = (mudanca: Mudanca, antes: (listas: Lista[]) => Lista[], depois?: () => void) => void

const classeSelect = 'flex-1 min-w-0 h-11 px-4 rounded-[999px] bg-fundo text-texto disabled:opacity-40'

function Rotulado({ rotulo, children }: Readonly<{ rotulo: string; children: ReactNode }>) {
  return (
    <label className="flex items-center gap-3">
      <span className="shrink-0 text-secundario">{rotulo}</span>
      {children}
    </label>
  )
}

type NovaProps = Readonly<{ pessoas: readonly Pessoa[]; eu: string; ocupado: boolean; mudar: Mudar; fechar: () => void }>

/** A lista nova de Desejos: além de nome, ícone e cor, o dono e de quem fica escondida, com o id feito aqui. Entra
 * no fim das listas no toque, e o formulário fecha com ela guardada na fila; no navegador que não guarda, só quando
 * o servidor criou: recusada, a lista fica no formulário, com o aviso. */
function NovaListaDeDesejos({ pessoas, eu, ocupado, mudar, fechar }: NovaProps) {
  const [dono, setDono] = useState<string | null>(pessoas.some(p => p.id === eu) ? eu : null)
  const [escondida, setEscondida] = useState('')
  const escondiveis = escondivelDe(pessoas, dono, eu)
  const escondida_de = escondiveis.some(p => p.id === escondida) ? escondida : null

  const criar = (aparencia: Aparencia) => {
    const lista: Lista = { id: novoId(), ...aparencia, dono, escondida_de, fixada: false, arquivada: false }
    mudar(criarLista(lista), listas => [...listas, lista], fechar)
  }

  return (
    <FormularioNovaLista icones={ICONES} ocupado={ocupado} criar={criar} fechar={fechar}>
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
  const copia = useMemo(() => ({ pessoa: eu.id, partes: PARTES }), [eu.id])
  const { carga, ocupado, falha, reler, alterar, tentar } = useDados<Dados>(aberta && listaAberta === null, lerTudo, 'as listas', undefined, copia)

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
  const mudar: Mudar = (mudanca, antes, depois) => mudarListas(alterar, mudanca, antes, depois)
  // Um pedido sobre o presente vai para a fila e fica escrito no desejo, sem mexer na marca: quem a decide é o servidor.
  const marcar = (desejo: Desejo, pedido: PedidoDoPresente) => {
    const mudanca = pedido.feita(desejo)
    alterar(() => mandar(mudanca), v => ({ ...v, desejos: pedidoDoPresente(desejo, pedido)(v.desejos) }), mudanca)
  }
  const editar = (lista: Lista, mudancas: Partial<Aparencia> & Marcas) => mudar(editarLista(lista, mudancas), comLista(lista.id, mudancas))
  const acoes: AcoesDaLista<Lista> = { salvar: editar, marcar: editar, apagar: lista => mudar(apagarLista(lista), semLista(lista.id)) }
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
        novaLista={<NovaListaDeDesejos pessoas={pessoas} eu={eu.id} ocupado={ocupado} mudar={mudar} fechar={() => setCriando(false)} />}
        topo={<EntradaDosPresentes faltam={presentes.faltam} abrir={() => verPresentes(true)} />} />
      {vendoPresentes && (
        <MeusPresentes grupos={presentes.grupos} faltam={presentes.faltam} ocupado={ocupado} falha={falha} marcar={marcar}
          aoVoltar={() => verPresentes(false)} />
      )}
      {listaAberta && <Desejos key={listaAberta.id} aberta={aberta} eu={eu} lista={listaAberta} aoVoltar={() => trocar(null)} aoApagar={reler} />}
    </>
  )
}
