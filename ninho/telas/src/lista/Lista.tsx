import { useCallback, useMemo, useRef, useState, type FormEvent } from 'react'
import {
  adicionar, apagar, apagarLista, comDepois, comLista, editarLista, ICONES, desfazerLimpeza, foraDaLista, lerCarimbo, lerHistorico, lerItens, lerListas, LIMITE, limparComprados, mandar, marcar,
  ordenar, PARTES, semLista, separar, sugerir, type Comprado, type Item, type Lista as ListaDeCompras,
} from './api'
import { useDados } from '../dados'
import { novoId, type Mudanca } from '../guarda/fila'
import { podeGuardar } from '../guarda/leitura'
import { useDesfazer } from '../desfazer'
import { Esqueleto } from '../Esqueleto'
import { Canto } from '../Canto'
import {
  classeBotao, classeDiscreto, classeFolgaDoPolegar, EdicaoNaTela, IconeQueEdita, PertoDoPolegar, Voltar, type AcoesDaLista, type Aparencia, type Marcas,
} from '../listas'
import { useVoltar } from '../voltar'

// A tela de uma lista de compras (df-8x0m.23.20.3, df-jck71.2), para a tela de um iPhone: o voltar
// para o índice, o ícone e o nome da lista no alto, o ícone com um lápis: tocá-lo edita a lista (nome, ícone, cor, fixar,
// arquivar, apagar a vazia, que volta ao índice; df-2cxyr); adicionar um item nela (o campo fica embaixo,
// perto do polegar, df-8p78f), marcar e desmarcar comprado, apagar um, levar os comprados dela ao
// histórico (com desfazer) e comprar de novo do histórico (df-ah1t0). As listas são de todos: a tela é lida ao abrir e de
// novo cada vez que ela ou a página volta a aparecer (src/dados.ts). Quem a monta dá `key` com o id
// da lista: a tela de outra lista começa do zero.
// Sem rede (df-4x4ht.11) ela mostra a cópia local do que leu (os itens, as listas e o histórico), e cada mudança
// nos itens aparece no toque e espera na fila, que a manda quando há rede (src/guarda): a que o servidor recusar
// aparece na lista das recusadas da casca. A edição da lista no alto também (df-4x4ht.12): o nome novo, a marca e o
// apagar aparecem no toque.

type Dados = { itens: Item[]; listas: ListaDeCompras[]; historico: Comprado[] }

const LIMITE_HISTORICO = 30   // os comprados por último que o histórico mostra
const LIMITE_SUGESTOES = 8
// Quem entrou, só o que a lista usa: o id, de quem são a cópia e a fila, e o nome, para não repetir o de quem vê em cada item.
type Quem = Readonly<{ id: string; nome: string }>
type Props = Readonly<{ aberta: boolean; eu: Quem; lista: ListaDeCompras; aoVoltar: () => void }>

const Xis = () => (
  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" /></svg>
)

// Uma mudança nos itens: `antes` a mostra no toque e a refaz na cópia, e ela vai para a fila. `direto` é como ela
// vai ao servidor no navegador que não guarda (src/guarda/leitura.ts::podeGuardar): se não vier, com `mandar`.
type Mudar = (mudanca: Mudanca, antes: (itens: Item[]) => Item[], direto?: () => Promise<unknown>) => void

// Uma função do módulo, estável: a releitura da tela depende dela.
const lerDados = (): Promise<Dados> =>
  Promise.all([lerItens(), lerListas(), lerHistorico()]).then(([itens, listas, historico]) => ({ itens, listas, historico }))

type LinhaProps = Readonly<{ item: Item; eu: Quem; ocupado: boolean; mudar: Mudar }>

// Quem pôs o item vai na mesma linha, menor, e só quando não foi quem está vendo: cabem mais itens na tela.
function Linha({ item, eu, ocupado, mudar }: LinhaProps) {
  const deOutro = item.adicionado_por && item.adicionado_por !== eu.nome
  // A hora da marca é tirada no toque, uma vez: a mudança é refeita na cópia e tem de dar o mesmo lá.
  const alternar = () => {
    const comprado = !item.comprado
    const comprado_em = comprado ? new Date().toISOString() : null
    mudar(marcar(item, comprado), itens => ordenar(itens.map(i => (i.id === item.id ? { ...i, comprado, comprado_em } : i))))
  }
  return (
    <li className="flex items-center border-b border-linha last:border-b-0">
      <label className="flex-1 min-w-0 flex items-center gap-3 pl-4 py-2 min-h-14 cursor-pointer">
        <input type="checkbox" aria-label={item.texto} checked={item.comprado} disabled={ocupado}
          onChange={alternar}
          className="w-6 h-6 shrink-0 accent-entrada" />
        <span className="min-w-0 break-words">
          <span className={item.comprado ? 'line-through text-secundario' : ''}>{item.texto}</span>
          {deOutro && <span className="ml-2 text-[13px] text-secundario">{item.adicionado_por}</span>}
        </span>
      </label>
      <button type="button" aria-label={`Apagar ${item.texto}`} disabled={ocupado}
        onClick={() => mudar(apagar(item), itens => itens.filter(i => i.id !== item.id))}
        className="w-11 h-11 mr-1 shrink-0 rounded-[999px] flex items-center justify-center text-secundario disabled:opacity-40">
        <Xis />
      </button>
    </li>
  )
}

export function Lista({ aberta, eu, lista: doIndice, aoVoltar }: Props) {
  const copia = useMemo(() => ({ pessoa: eu.id, partes: PARTES }), [eu.id])
  const { carga, ocupado, falha, alterar, tentar } = useDados(aberta, lerDados, 'a lista', lerCarimbo, copia)
  // As mudanças das linhas mexem só nos itens.
  const mudar = useCallback<Mudar>((mudanca, antes, direto = () => mandar(mudanca)) =>
    alterar(direto, v => ({ ...v, itens: antes(v.itens) }), mudanca), [alterar])
  const [texto, setTexto] = useState('')
  const [editando, setEditando] = useState(false)
  useVoltar(editando, () => setEditando(false))
  const { aviso, oferecer } = useDesfazer()
  const campo = useRef<HTMLInputElement>(null)
  const dados = carga.fase === 'ok' ? carga.valor : null

  // Põe <novo> na lista aberta, com o id feito aqui: aparece no alto dos que faltam no toque. `aoFalhar` roda
  // quando a mudança foi direto ao servidor e ele não a fez; a que a fila manda e o servidor recusa aparece nas
  // recusadas da casca.
  const por = (novo: string, aoFalhar?: () => void) => {
    const item: Item = {
      id: novoId(), texto: novo, comprado: false, adicionado_por: eu.nome, criado_em: new Date().toISOString(), comprado_em: null, lista_id: lista.id,
    }
    const mudanca = adicionar(item)
    mudar(mudanca, itens => [item, ...itens], () => mandar(mudanca).catch((e: unknown) => {
      aoFalhar?.()
      throw e
    }))
  }
  // O campo limpa na hora e, quando a pessoa digitava, fica com o foco para o próximo item (também pelo
  // botão, que se desabilita com o campo vazio); um toque num frequente não abre o teclado. Se a mudança foi
  // direto ao servidor e ele recusou, o texto volta. Adicionar não espera outra mudança terminar (não olha
  // `ocupado`): quem vai ditando a compra põe um item atrás do outro. Mas espera a lista chegar (até lá o campo não
  // aceita texto): sem ela na tela a mudança não teria como ir para a fila e iria direto ao servidor, sem prazo.
  const acrescentar = (novo: string) => {
    if (texto.trim()) campo.current?.focus()
    setTexto('')
    por(novo, () => setTexto(atual => atual || novo))
  }
  const enviar = (evento: FormEvent) => {
    evento.preventDefault()
    if (dados && texto.trim()) acrescentar(texto.trim())
  }

  // A lista como o servidor a manda agora (a outra pessoa pode tê-la renomeado); até lá, a que o índice deu.
  const lista = dados?.listas.find(l => l.id === doIndice.id) ?? doIndice
  const { faltam, comprados } = separar(dados?.itens ?? [], lista.id)
  // O histórico desta lista sem o que já está nela de novo; dele vêm os frequentes (campo vazio) e as
  // sugestões ao digitar, comparando sem acento nem caixa (df-w96xp).
  const historico = foraDaLista(dados?.historico ?? [], lista.id, [...faltam, ...comprados])
  const sugeridos = sugerir(historico, texto, LIMITE_SUGESTOES)
  const recentes = historico.slice(0, LIMITE_HISTORICO)

  // A edição no alto mexe só nas listas. Salva, ela fecha; apagada a lista, a tela volta ao índice: quando, é o
  // `comDepois` que diz.
  const fecharEdicao = () => setEditando(false)
  const mudarListas = (mudanca: Mudanca, antes: (listas: ListaDeCompras[]) => ListaDeCompras[], depois?: () => void) =>
    alterar(depois ? comDepois(mudanca, depois) : () => mandar(mudanca), v => ({ ...v, listas: antes(v.listas) }), mudanca)
  const editar = (l: ListaDeCompras, mudancas: Partial<Aparencia> & Marcas, depois?: () => void) =>
    mudarListas(editarLista(l, mudancas), comLista(l.id, mudancas), depois)
  const acoesDaLista: AcoesDaLista<ListaDeCompras> = {
    salvar: (l, mudancas) => editar(l, mudancas, fecharEdicao),
    marcar: (l, marcas) => editar(l, marcas),
    apagar: l => mudarListas(apagarLista(l), semLista(l.id), aoVoltar),
  }

  // Limpar não pergunta: os comprados vão ao histórico e o aviso oferece desfazer. Desfeita, os <limpos> voltam à
  // lista, salvo os que já estiverem nela (a limpeza que o servidor recusou).
  const oferecerDevolver = (limpos: Item[]) => {
    if (limpos.length === 0) return
    oferecer(limpos.length === 1 ? '1 item foi para o histórico' : `${limpos.length} itens foram para o histórico`,
      () => mudar(desfazerLimpeza(lista, limpos.map(i => i.id)), itens => ordenar([...itens, ...limpos.filter(l => !itens.some(i => i.id === l.id))])))
  }
  // Vão os comprados que a pessoa via, e não os que estiverem comprados quando a mudança chegar ao servidor. No
  // navegador que guarda a limpeza não espera o servidor, e o Desfazer é oferecido já, com esses; no que não
  // guarda, só quando o servidor responde, com os que ele limpou. Nunca nas duas horas: a fila que não conseguiu
  // guardar manda a limpeza direto, com o Desfazer já oferecido.
  const limpar = () => {
    const ids = comprados.map(i => i.id)
    const mudanca = limparComprados(lista, ids)
    const noToque = podeGuardar()
    if (noToque) oferecerDevolver(comprados)
    mudar(mudanca, itens => itens.filter(i => !ids.includes(i.id)),
      () => mandar<{ limpos: string[] }>(mudanca).then(({ limpos }) => {
        if (!noToque) oferecerDevolver(comprados.filter(i => limpos.includes(i.id)))
      }))
  }

  return (
    <div className="min-h-dvh bg-fundo font-sans text-[16px] text-texto">
      <header className="sticky top-0 z-10 bg-fundo pt-[max(12px,env(safe-area-inset-top))] pb-3 px-4">
        <div className="max-w-[480px] mx-auto flex flex-col gap-2">
          <div className="flex items-center gap-2">
            <Voltar aoVoltar={aoVoltar} />
            <IconeQueEdita lista={lista} editando={editando} alternar={() => setEditando(e => !e)} />
            <h1 className="m-0 flex-1 min-w-0 font-titulo text-[26px] leading-tight font-bold text-acento break-words">{lista.nome}</h1>
            <Canto />
          </div>
        </div>
      </header>

      <PertoDoPolegar>
        <form className="flex gap-2" onSubmit={enviar}>
          <input ref={campo} type="text" aria-label="Novo item" placeholder="Novo item" value={texto} maxLength={LIMITE}
            enterKeyHint="done" autoComplete="off" disabled={!dados} onChange={e => setTexto(e.target.value)}
            className="flex-1 min-w-0 h-11 px-4 rounded-[999px] bg-cartao font-sans text-[16px] text-texto placeholder:text-secundario disabled:opacity-40" />
          <button type="submit" className={classeBotao} disabled={!texto.trim()}>Adicionar</button>
        </form>
        {sugeridos.length > 0 && (
          <ul aria-label={texto.trim() ? 'Sugestões' : 'Frequentes'} className="m-0 mt-2 -mx-4 px-4 list-none flex gap-2 overflow-x-auto">
            {sugeridos.map(c => (
              <li key={c.texto} className="shrink-0">
                {/* O item entra na lista no toque e sai daqui: dois toques rápidos não o põem duas vezes. */}
                <button type="button" disabled={ocupado} onClick={() => acrescentar(c.texto)}
                  className="h-11 px-4 rounded-[999px] bg-cartao border border-linha text-texto disabled:opacity-40">
                  {c.texto}
                </button>
              </li>
            ))}
          </ul>
        )}
      </PertoDoPolegar>

      <main className={`max-w-[480px] mx-auto px-4 ${classeFolgaDoPolegar} flex flex-col gap-3`}>
        {falha && <p role="alert" className="m-0 rounded-[20px] bg-alerta-fundo px-4 py-3 text-alerta break-words">{falha}</p>}
        {editando && (
          <EdicaoNaTela lista={lista} vazia={dados !== null && faltam.length + comprados.length === 0} ocupado={ocupado} icones={ICONES}
            acoes={acoesDaLista} fechar={fecharEdicao} />
        )}

        <section className="flex flex-col gap-3" aria-label="Itens da lista">
          {carga.fase === 'carregando' && <Esqueleto />}
          {carga.fase === 'erro' && (
            <div className="rounded-[20px] bg-cartao px-4 py-6 flex flex-col gap-3 items-start">
              <p className="m-0 break-words">Não foi possível carregar a lista: {carga.mensagem}</p>
              <button type="button" className={classeBotao} onClick={tentar}>
                Tentar de novo
              </button>
            </div>
          )}
          {dados && faltam.length + comprados.length === 0 && (
            <p className="m-0 rounded-[20px] bg-cartao px-4 py-6 text-secundario">A lista está vazia.</p>
          )}
          {faltam.length > 0 && (
            <ul aria-label="A comprar" className="m-0 p-0 list-none rounded-[20px] bg-cartao overflow-hidden">
              {faltam.map(i => <Linha key={i.id} item={i} eu={eu} ocupado={ocupado} mudar={mudar} />)}
            </ul>
          )}
          {comprados.length > 0 && (
            <>
              <div className="flex items-center justify-between gap-3 pt-2">
                <h2 className="m-0 text-[16px] font-semibold text-secundario">Comprados</h2>
                <button type="button" disabled={ocupado} onClick={limpar} className={`${classeDiscreto} text-acento`}>
                  Limpar comprados
                </button>
              </div>
              <ul aria-label="Comprados" className="m-0 p-0 list-none rounded-[20px] bg-cartao overflow-hidden">
                {comprados.map(i => <Linha key={i.id} item={i} eu={eu} ocupado={ocupado} mudar={mudar} />)}
              </ul>
            </>
          )}
          {recentes.length > 0 && (
            <details className="flex flex-col gap-3">
              <summary className="cursor-pointer py-3 font-semibold text-secundario">Histórico ({recentes.length})</summary>
              <ul aria-label="Histórico" className="m-0 p-0 list-none rounded-[20px] bg-cartao overflow-hidden">
                {recentes.map(c => (
                  <li key={c.texto} className="flex items-center gap-2 min-h-14 pl-4 pr-1 border-b border-linha last:border-b-0">
                    <span className="flex-1 min-w-0 break-words">{c.texto}</span>
                    <button type="button" aria-label={`Comprar de novo ${c.texto}`} disabled={ocupado}
                      onClick={() => por(c.texto)} className={`${classeDiscreto} text-acento`}>
                      Comprar de novo
                    </button>
                  </li>
                ))}
              </ul>
            </details>
          )}
        </section>
      </main>
      {aviso}
    </div>
  )
}
