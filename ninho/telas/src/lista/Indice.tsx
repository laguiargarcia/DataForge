import { useMemo, useState, type ReactNode } from 'react'
import { apagarLista, criarLista, editarLista, ICONES, indice, lerItens, lerListas, PARTES, separar, type Item, type Lista as ListaDeCompras } from './api'
import { Lista } from './Lista'
import { useDados } from '../dados'
import { useVoltar } from '../voltar'
import { comMarcas, FormularioNovaLista, IndiceDeListas, type AcoesDaLista } from '../listas'

// A tela inicial do módulo lista, a parte "Compras" das Listas (src/TelaDeListas.tsx; df-jck71.2, desenho aprovado: o índice
// como o de Desejos, sem grupos por dono, porque as listas de compras são de todos): as fixadas no
// alto, depois as outras, cada lista com o seu ícone, cor, nome e quantos itens faltam comprar; as
// arquivadas recolhidas no fim. "+ Nova lista" pede nome, ícone e cor; segurar o dedo numa lista abre a
// edição dela (renomeia, muda ícone e cor, fixa, arquiva e apaga a lista vazia; df-2cxyr: sem lápis, que
// fica no ícone da tela da lista). Tocar numa lista abre a tela dela (Lista.tsx), com voltar.
// O índice fica montado e escondido enquanto uma lista está aberta, e relê ao voltar (src/dados.ts).

type Dados = { listas: ListaDeCompras[]; itens: Item[] }
// Uma função do módulo, estável: a releitura da tela depende dela.
const lerDados = (): Promise<Dados> => Promise.all([lerListas(), lerItens()]).then(([listas, itens]) => ({ listas, itens }))
type Props = Readonly<{ aberta: boolean; eu: Readonly<{ id: string; nome: string }>; partes?: ReactNode }>
type Alterar = (acao: () => Promise<unknown>) => void

/** A lista nova de Compras: nome, ícone e cor. Fecha só quando o servidor criou: recusada, a lista
 * fica no formulário, com o aviso. */
function NovaListaDeCompras({ ocupado, alterar, fechar }: Readonly<{ ocupado: boolean; alterar: Alterar; fechar: () => void }>) {
  return (
    <FormularioNovaLista icones={ICONES} ocupado={ocupado} fechar={fechar}
      criar={aparencia => alterar(() => criarLista(aparencia).then(fechar))} />
  )
}

export function Indice({ aberta, eu, partes }: Props) {
  const [listaAberta, setListaAberta] = useState<ListaDeCompras | null>(null)
  const [criando, setCriando] = useState(false)
  // Sem rede o índice mostra a cópia local do que leu, para a pessoa chegar à lista (df-4x4ht.11); as mudanças
  // dele ainda pedem rede (df-4x4ht.12).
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
  const acoes: AcoesDaLista<ListaDeCompras> = {
    salvar: (lista, mudancas) => alterar(() => editarLista(lista.id, mudancas)),
    marcar: (lista, marcas) => alterar(() => editarLista(lista.id, marcas), comMarcas<ListaDeCompras, Dados>(lista.id, marcas)),
    apagar: lista => alterar(() => apagarLista(lista.id), v => ({ ...v, listas: v.listas.filter(l => l.id !== lista.id) })),
  }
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
        novaLista={<NovaListaDeCompras ocupado={ocupado} alterar={alterar} fechar={() => setCriando(false)} />} />
      {listaAberta && <Lista key={listaAberta.id} aberta={aberta} eu={eu} lista={listaAberta} aoVoltar={() => trocar(null)} />}
    </>
  )
}
