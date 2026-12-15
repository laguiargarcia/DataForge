import { useCallback, useRef, useState, type FormEvent } from 'react'
import {
  adicionar, apagar, apagarLista, editarLista, ICONES, categorizar, CORREDORES, desfazerLimpeza, foraDaLista, lerCarimbo, lerHistorico, lerItens, lerListas, LIMITE, limparComprados, marcar, porCorredor, separar, sugerir,
  type Comprado, type Item, type Lista as ListaDeCompras,
} from './api'
import { useDados } from '../dados'
import { useDesfazer } from '../desfazer'
import { Esqueleto } from '../Esqueleto'
import { Canto } from '../Canto'
import { classeBotao, classeDiscreto, classeFolgaDoPolegar, comMarcas, EdicaoDaLista, IconeDaLista, Lapis, PertoDoPolegar, Voltar } from '../listas'
import { useVoltar } from '../voltar'

// A tela de uma lista de compras (df-8x0m.23.20.3, df-jck71.2), para a tela de um iPhone: o voltar
// para o índice, o ícone e o nome da lista no alto, o ícone com um lápis: tocá-lo edita a lista (nome, ícone, cor, fixar,
// arquivar, apagar a vazia, que volta ao índice; df-2cxyr); adicionar um item nela (o campo fica embaixo,
// perto do polegar, df-8p78f), marcar e desmarcar comprado, apagar um, levar os comprados dela ao
// histórico (com desfazer) e comprar de novo do histórico (df-ah1t0); os que faltam vêm por corredor, com quantos faltam em cada um, e cada um
// muda de corredor na própria linha (df-mjn1g). As listas são de todos: a tela é lida ao abrir e de
// novo cada vez que ela ou a página volta a aparecer (src/dados.ts). Quem a monta dá `key` com o id
// da lista: a tela de outra lista começa do zero.

type Dados = { itens: Item[]; listas: ListaDeCompras[]; historico: Comprado[] }

const LIMITE_HISTORICO = 30   // os comprados por último que o histórico mostra
const LIMITE_SUGESTOES = 8
// Quem entrou, só o que a lista usa: o nome, para não repetir o de quem vê em cada item.
type Quem = Readonly<{ nome: string }>
type Props = Readonly<{ aberta: boolean; eu: Quem; lista: ListaDeCompras; aoVoltar: () => void }>


const Xis = () => (
  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" /></svg>
)

type Alterar = (acao: () => Promise<unknown>, antes?: (itens: Item[]) => Item[]) => void

// Uma função do módulo, estável: a releitura da tela depende dela.
const lerDados = (): Promise<Dados> =>
  Promise.all([lerItens(), lerListas(), lerHistorico()]).then(([itens, listas, historico]) => ({ itens, listas, historico }))

type LinhaProps = Readonly<{ item: Item; eu: Quem; ocupado: boolean; alterar: Alterar; comCorredor?: boolean }>

// Quem pôs o item vai na mesma linha, menor, e só quando não foi quem está vendo: cabem mais itens na tela.
function Linha({ item, eu, ocupado, alterar, comCorredor = false }: LinhaProps) {
  const deOutro = item.adicionado_por && item.adicionado_por !== eu.nome
  return (
    <li className="flex items-center border-b border-linha last:border-b-0">
      <label className="flex-1 min-w-0 flex items-center gap-3 pl-4 py-2 min-h-14 cursor-pointer">
        <input type="checkbox" aria-label={item.texto} checked={item.comprado} disabled={ocupado}
          onChange={() => alterar(() => marcar(item.id, !item.comprado),
            itens => itens.map(i => (i.id === item.id ? { ...i, comprado: !item.comprado } : i)))}
          className="w-6 h-6 shrink-0 accent-entrada" />
        <span className="min-w-0 break-words">
          <span className={item.comprado ? 'line-through text-secundario' : ''}>{item.texto}</span>
          {deOutro && <span className="ml-2 text-[13px] text-secundario">{item.adicionado_por}</span>}
        </span>
      </label>
      {comCorredor && (
        <select aria-label={`Corredor de ${item.texto}`} value={item.categoria ?? ''} disabled={ocupado}
          onChange={e => {
            const categoria = e.target.value || null
            alterar(() => categorizar(item.id, categoria), itens => itens.map(i => (i.id === item.id ? { ...i, categoria } : i)))
          }}
          className="w-32 h-11 shrink-0 rounded-[10px] bg-faixa px-2 text-[14px] text-texto disabled:opacity-40">
          <option value="">Sem corredor</option>
          {CORREDORES.map(c => <option key={c} value={c}>{c}</option>)}
        </select>
      )}
      <button type="button" aria-label={`Apagar ${item.texto}`} disabled={ocupado}
        onClick={() => alterar(() => apagar(item.id), itens => itens.filter(i => i.id !== item.id))}
        className="w-11 h-11 mr-1 shrink-0 rounded-[999px] flex items-center justify-center text-secundario disabled:opacity-40">
        <Xis />
      </button>
    </li>
  )
}

export function Lista({ aberta, eu, lista: doIndice, aoVoltar }: Props) {
  const { carga, ocupado, falha, alterar: alterarDados, tentar } = useDados(aberta, lerDados, 'a lista', lerCarimbo)
  // As mudanças otimistas das linhas mexem só nos itens.
  const alterar = useCallback<Alterar>((acao, antes) =>
    alterarDados(acao, antes && (v => ({ ...v, itens: antes(v.itens) }))), [alterarDados])
  const [texto, setTexto] = useState('')
  const [editando, setEditando] = useState(false)
  useVoltar(editando, () => setEditando(false))
  const { aviso, oferecer } = useDesfazer()
  const campo = useRef<HTMLInputElement>(null)

  // O campo limpa na hora e, quando a pessoa digitava, fica com o foco para o próximo item (também pelo
  // botão, que se desabilita com o campo vazio); um toque num frequente não abre o teclado. Se o servidor
  // recusar, o texto volta. Adicionar não espera outra mudança terminar (não olha `ocupado`): quem vai
  // ditando a compra põe um item atrás do outro.
  const acrescentar = (novo: string) => {
    if (texto.trim()) campo.current?.focus()
    setTexto('')
    alterar(() => adicionar(novo, lista.id).catch((e: unknown) => {
      setTexto(atual => atual || novo)
      throw e
    }))
  }
  const enviar = (evento: FormEvent) => {
    evento.preventDefault()
    if (texto.trim()) acrescentar(texto.trim())
  }

  const dados = carga.fase === 'ok' ? carga.valor : null
  // A lista como o servidor a manda agora (a outra pessoa pode tê-la renomeado); até lá, a que o índice deu.
  const lista = dados?.listas.find(l => l.id === doIndice.id) ?? doIndice
  const { faltam, comprados } = separar(dados?.itens ?? [], lista.id)
  // O histórico desta lista sem o que já está nela de novo; dele vêm os frequentes (campo vazio) e as
  // sugestões ao digitar, comparando sem acento nem caixa (df-w96xp).
  const historico = foraDaLista(dados?.historico ?? [], lista.id, [...faltam, ...comprados])
  const sugeridos = sugerir(historico, texto, LIMITE_SUGESTOES)
  const recentes = historico.slice(0, LIMITE_HISTORICO)
  const grupos = porCorredor(faltam)
  const agrupada = grupos.some(g => g.corredor !== null)   // sem nenhum corredor, a lista fica como era

  // Limpar não pergunta: os comprados vão ao histórico e o aviso oferece desfazer.
  const oferecerDevolver = (ids: string[]) => {
    if (ids.length === 0) return
    oferecer(ids.length === 1 ? '1 item foi para o histórico' : `${ids.length} itens foram para o histórico`,
      () => alterar(() => desfazerLimpeza(ids)))
  }
  const limpar = () => alterar(
    () => limparComprados(lista.id).then(oferecerDevolver),
    itens => itens.filter(i => !(i.lista_id === lista.id && i.comprado)))

  return (
    <div className="min-h-dvh bg-fundo font-sans text-[16px] text-texto">
      <header className="sticky top-0 z-10 bg-fundo pt-[max(12px,env(safe-area-inset-top))] pb-3 px-4">
        <div className="max-w-[480px] mx-auto flex flex-col gap-2">
          <div className="flex items-center gap-2">
            <Voltar aoVoltar={aoVoltar} />
            {/* O ícone da lista é o botão que a edita, com um lápis pequeno no canto: o título não perde largura. */}
            <button type="button" aria-label={`Editar ${lista.nome}`} aria-expanded={editando} onClick={() => setEditando(e => !e)}
              className="relative w-11 h-11 shrink-0 flex items-center justify-center">
              <IconeDaLista lista={lista} />
              <span aria-hidden="true" className="absolute right-0 bottom-0 w-5 h-5 rounded-[999px] bg-cartao border border-linha flex items-center justify-center text-texto">
                <Lapis tamanho={12} />
              </span>
            </button>
            <h1 className="m-0 flex-1 min-w-0 font-titulo text-[26px] leading-tight font-bold text-acento break-words">{lista.nome}</h1>
            <Canto />
          </div>
        </div>
      </header>

      <PertoDoPolegar>
        <form className="flex gap-2" onSubmit={enviar}>
          <input ref={campo} type="text" aria-label="Novo item" placeholder="Novo item" value={texto} maxLength={LIMITE}
            enterKeyHint="done" autoComplete="off" onChange={e => setTexto(e.target.value)}
            className="flex-1 min-w-0 h-11 px-4 rounded-[999px] bg-cartao font-sans text-[16px] text-texto placeholder:text-secundario" />
          <button type="submit" className={classeBotao} disabled={!texto.trim()}>Adicionar</button>
        </form>
        {sugeridos.length > 0 && (
          <ul aria-label={texto.trim() ? 'Sugestões' : 'Frequentes'} className="m-0 mt-2 -mx-4 px-4 list-none flex gap-2 overflow-x-auto">
            {sugeridos.map(c => (
              <li key={c.texto} className="shrink-0">
                {/* Ocupado, o toque espera: dois toques rápidos não põem o item duas vezes. */}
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
          <div className="rounded-[20px] bg-cartao pt-3">
            <EdicaoDaLista lista={lista} vazia={dados !== null && faltam.length + comprados.length === 0} ocupado={ocupado} icones={ICONES}
              salvar={mudancas => alterarDados(() => editarLista(lista.id, mudancas).then(() => setEditando(false)))}
              marcar={marcas => { setEditando(false); alterarDados(() => editarLista(lista.id, marcas), comMarcas<ListaDeCompras, Dados>(lista.id, marcas)) }}
              apagar={() => alterarDados(() => apagarLista(lista.id).then(aoVoltar))} fechar={() => setEditando(false)} />
          </div>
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
            <p className="m-0 rounded-[20px] bg-cartao px-4 py-6 text-secundario">A lista está vazia. Escreva acima o que falta comprar.</p>
          )}
          {faltam.length > 0 && (
            <ul aria-label="A comprar" className="m-0 p-0 list-none flex flex-col gap-3">
              {grupos.map(({ corredor, itens }) => (
                <li key={corredor ?? ''} className="flex flex-col gap-1">
                  {agrupada && (
                    <h2 className="m-0 px-1 flex justify-between gap-3 text-[14px] font-semibold text-secundario">
                      <span>{corredor ?? 'Sem corredor'}</span>
                      <span>{itens.length}<span className="sr-only"> a comprar</span></span>
                    </h2>
                  )}
                  <ul aria-label={corredor ?? 'Sem corredor'} className="m-0 p-0 list-none rounded-[20px] bg-cartao overflow-hidden">
                    {itens.map(i => <Linha key={i.id} item={i} eu={eu} ocupado={ocupado} alterar={alterar} comCorredor />)}
                  </ul>
                </li>
              ))}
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
                {comprados.map(i => <Linha key={i.id} item={i} eu={eu} ocupado={ocupado} alterar={alterar} />)}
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
                      onClick={() => alterar(() => adicionar(c.texto, lista.id))} className={`${classeDiscreto} text-acento`}>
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
