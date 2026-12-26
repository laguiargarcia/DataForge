import { useMemo, useState, type ReactNode } from 'react'
import {
  apagarLista, comDepois, comLista, criarLista, editarLista, ICONES, indice, lerItens, lerListas, mandar, PARTES, semLista, separar,
  type Item, type Lista as ListaDeCompras,
} from './api'
import { Lista } from './Lista'
import { useDados } from '../dados'
import { novoId, type Mudanca } from '../guarda/fila'
import { useVoltar } from '../voltar'
import { FormularioNovaLista, IndiceDeListas, type AcoesDaLista, type Aparencia, type Marcas } from '../listas'

// A tela inicial do módulo lista, a parte "Compras" das Listas (src/TelaDeListas.tsx; df-jck71.2, desenho aprovado: o índice
// como o de Desejos, sem grupos por dono, porque as listas de compras são de todos): as fixadas no
// alto, depois as outras, cada lista com o seu ícone, cor, nome e quantos itens faltam comprar; as
// arquivadas recolhidas no fim. "+ Nova lista" pede nome, ícone e cor; segurar o dedo numa lista abre a
// edição dela (renomeia, muda ícone e cor, fixa, arquiva e apaga a lista vazia; df-2cxyr: sem lápis, que
// fica no ícone da tela da lista). Tocar numa lista abre a tela dela (Lista.tsx), com voltar.
// O índice fica montado e escondido enquanto uma lista está aberta, e relê ao voltar (src/dados.ts).
// Sem rede (df-4x4ht.11, df-4x4ht.12) ele mostra a cópia local do que leu, e criar, editar, fixar, arquivar e apagar
// uma lista aparecem no toque e esperam na fila (src/guarda): a lista criada sem rede abre e recebe itens.

type Dados = { listas: ListaDeCompras[]; itens: Item[] }
// Uma função do módulo, estável: a releitura da tela depende dela.
const lerDados = (): Promise<Dados> => Promise.all([lerListas(), lerItens()]).then(([listas, itens]) => ({ listas, itens }))
type Props = Readonly<{ aberta: boolean; eu: Readonly<{ id: string; nome: string }>; partes?: ReactNode }>
// Uma mudança nas listas: `antes` a mostra no toque e a refaz na cópia, e ela vai para a fila. `depois` é o que a
// tela faz quando a mudança está feita (src/lista/api.ts::comDepois).
type Mudar = (mudanca: Mudanca, antes: (listas: ListaDeCompras[]) => ListaDeCompras[], depois?: () => void) => void

/** A lista nova de Compras: nome, ícone e cor, com o id feito aqui. Entra no fim das listas no toque, e o formulário
 * fecha; no navegador que não guarda, só quando o servidor criou: recusada, a lista fica no formulário, com o aviso. */
function NovaListaDeCompras({ ocupado, mudar, fechar }: Readonly<{ ocupado: boolean; mudar: Mudar; fechar: () => void }>) {
  const criar = (aparencia: Aparencia) => {
    const lista: ListaDeCompras = { id: novoId(), ...aparencia, fixada: false, arquivada: false }
    mudar(criarLista(lista), listas => [...listas, lista], fechar)
  }
  return <FormularioNovaLista icones={ICONES} ocupado={ocupado} fechar={fechar} criar={criar} />
}

export function Indice({ aberta, eu, partes }: Props) {
  const [listaAberta, setListaAberta] = useState<ListaDeCompras | null>(null)
  const [criando, setCriando] = useState(false)
  const copia = useMemo(() => ({ pessoa: eu.id, partes: { listas: PARTES.listas, itens: PARTES.itens } }), [eu.id])
  const { carga, ocupado, falha, alterar, tentar } = useDados(aberta && listaAberta === null, lerDados, 'as listas', undefined, copia)

  const dados = carga.fase === 'ok' ? carga.valor : null
  const { fixadas, outras, arquivadas } = indice(dados?.listas ?? [])

  const trocar = (lista: ListaDeCompras | null) => {
    setListaAberta(lista)
    window.scrollTo(0, 0)
  }
  // O voltar do celular fecha a lista aberta (volta ao índice) e a lista nova (src/voltar.ts); escondida pela outra
  // parte das Listas, a lista nova não é um passo.
  useVoltar(listaAberta !== null, () => trocar(null))
  useVoltar(aberta && criando, () => setCriando(false))
  const mudar: Mudar = (mudanca, antes, depois) =>
    alterar(depois ? comDepois(mudanca, depois) : () => mandar(mudanca), v => ({ ...v, listas: antes(v.listas) }), mudanca)
  const editar = (lista: ListaDeCompras, mudancas: Partial<Aparencia> & Marcas) => mudar(editarLista(lista, mudancas), comLista(lista.id, mudancas))
  const acoes: AcoesDaLista<ListaDeCompras> = { salvar: editar, marcar: editar, apagar: lista => mudar(apagarLista(lista), semLista(lista.id)) }
  const linha = (lista: ListaDeCompras) => {
    const { faltam, comprados } = separar(dados?.itens ?? [], lista.id)
    return { abertos: faltam.length, todos: faltam.length + comprados.length }
  }

  return (
    <>
      <IndiceDeListas titulo="Compras" aberta={aberta} oculto={listaAberta !== null} carga={carga} falha={falha} ocupado={ocupado} tentar={tentar}
        secoes={[{ chave: 'fixadas', rotulo: 'Fixadas', listas: fixadas }, { chave: 'outras', rotulo: fixadas.length > 0 ? 'Outras' : 'Todas', listas: outras }]}
        arquivadas={arquivadas} linha={linha} icones={ICONES} acoes={acoes} abrir={trocar} partes={partes}
        criando={criando} aoCriar={() => setCriando(true)}
        novaLista={<NovaListaDeCompras ocupado={ocupado} mudar={mudar} fechar={() => setCriando(false)} />} />
      {listaAberta && <Lista key={listaAberta.id} aberta={aberta} eu={eu} lista={listaAberta} aoVoltar={() => trocar(null)} />}
    </>
  )
}
