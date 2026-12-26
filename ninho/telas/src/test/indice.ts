// O que os testes dos dois índices de listas têm em comum (Compras: src/lista/Indice.test.tsx; Desejos:
// src/desejos/Listas.test.tsx): o servidor de mentira, como achar e editar uma linha, e os casos que são os mesmos nas
// duas telas, porque o índice e a mudança de uma lista são código comum (src/listas.tsx).
import { cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import type { Eu } from '../eu'
import { enviar, pendentes, recusadas } from '../guarda/fila'

export type Pedido = { metodo: string; caminho: string; corpo: unknown }
/** Se há rede, se o servidor responde (mudo: recebe o pedido e cala), o que responde a uma mudança (o padrão: 204) e
 * as mudanças que recebeu. */
type Rede = { rede: boolean; mudo: boolean; resposta: (pedido: Pedido) => Response; mudancas: Pedido[] }

/** O servidor de mentira de um arquivo de teste. Antes de cada teste ele volta a ter rede e o que `comeco` dá, e o
 * `fetch` passa a ser ele; depois de cada teste a tela é desmontada e as trocas desfeitas. `leituras` responde a
 * cada GET, pelo caminho. */
export function servidorDeMentira<T extends object>(leituras: Record<string, () => unknown>, comeco: () => T): T & Rede {
  const servidor = {} as T & Rede
  beforeEach(() => {
    Object.assign(servidor, { rede: true, mudo: false, resposta: () => new Response(null, { status: 204 }), mudancas: [] }, comeco())
    vi.stubGlobal('fetch', vi.fn(async (caminho: string, opcoes?: RequestInit) => {
      if (!servidor.rede) throw new TypeError('Failed to fetch')
      if (servidor.mudo) return new Promise<Response>(() => undefined)
      const metodo = opcoes?.method ?? 'GET'
      if (metodo === 'GET') return new Response(JSON.stringify(leituras[caminho]()))
      const pedido = { metodo, caminho, corpo: typeof opcoes?.body === 'string' ? JSON.parse(opcoes.body) : undefined }
      servidor.mudancas.push(pedido)
      return servidor.resposta(pedido)
    }))
    window.scrollTo = () => undefined
    Element.prototype.scrollIntoView = () => undefined
  })
  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
    Reflect.deleteProperty(navigator, 'standalone')
  })
  return servidor
}

export const recusa = (detail: string) => new Response(JSON.stringify({ detail }), { status: 422 })
export const linha = (nome: string) => screen.findByRole('button', { name: nome })
/** Os nomes das listas de uma seção, na ordem: o botão de cada linha, sem os da edição aberta nela. */
export const nomesDe = (rotulo: string) =>
  Array.from(screen.getByRole('list', { name: rotulo }).querySelectorAll(':scope > li > button'), b => b.getAttribute('aria-label'))
/** O que a fila da pessoa tem, sem o que a fila põe (o op_id, de quem é e a hora). */
export const naFilaDe = async (pessoaId: string) =>
  (await pendentes(pessoaId)).map(({ metodo, rota, corpo, descricao }) => ({ metodo, rota, corpo, descricao }))

/** Segura o dedo na linha da lista até a edição dela abrir. */
export async function editar(nome: string) {
  fireEvent.pointerDown(await linha(nome))
  return screen.findByRole('form', { name: `Editar ${nome}` })
}

/** O que muda de um índice para o outro nos casos que os dois têm iguais. */
export type Indice = {
  /** Põe o índice na tela. */
  montar: () => void
  /** Monta o índice e espera a cópia do que ele leu: é sobre ela que uma mudança da fila se refaz. */
  abrir: () => Promise<void>
  eu: () => Eu
  servidor: Rede
  /** A rota das listas do módulo, como a fila a guarda: "api/lista/listas". */
  rota: string
  /** As listas que a cópia da pessoa tem. */
  copia: () => Promise<{ id: string }[] | undefined>
  /** Duas listas da mesma seção do índice (`secao`), na ordem em que aparecem; `fixada` é o nome da segunda na
   * seção das fixadas. `resto` é a seção das que não estão fixadas, quando alguma está. */
  secao: string
  resto: string
  primeira: { id: string; nome: string }
  segunda: { id: string; nome: string; fixada: string }
}

/** O caso de fixar a segunda lista, chamar a primeira de <novoNome> e arquivá-la, sem rede; `naCopia` dá as listas
 * que a cópia tem no fim. */
export function fixaRenomeiaEArquivaSemRede(indice: Indice, novoNome: string, naCopia: () => unknown[]) {
  it('fixar, renomear e arquivar pelo índice aparecem no toque, e cada mudança leva só o campo mudado', async () => {
    const { primeira, segunda, servidor, rota } = indice
    await indice.abrir()
    servidor.rede = false

    fireEvent.click(within(await editar(segunda.nome)).getByRole('button', { name: 'Fixar no alto' }))
    expect(nomesDe('Fixadas')).toEqual([segunda.fixada])
    expect(nomesDe(indice.resto)).toEqual([primeira.nome])

    const edicao = await editar(primeira.nome)
    fireEvent.change(within(edicao).getByRole('textbox', { name: 'Nome da lista' }), { target: { value: novoNome } })
    fireEvent.click(within(edicao).getByRole('button', { name: 'Salvar' }))
    expect(nomesDe(indice.resto)).toEqual([novoNome])

    fireEvent.click(within(screen.getByRole('form', { name: `Editar ${novoNome}` })).getByRole('button', { name: 'Arquivar' }))
    expect(screen.getByText('Arquivadas (1)')).toBeTruthy()
    expect(screen.queryByRole('list', { name: indice.resto })).toBeNull()

    await waitFor(async () => expect(await naFilaDe(indice.eu().id)).toEqual([
      { metodo: 'PATCH', rota: `${rota}/${segunda.id}`, corpo: { fixada: true }, descricao: `Fixar a lista ${segunda.nome}` },
      { metodo: 'PATCH', rota: `${rota}/${primeira.id}`, corpo: { nome: novoNome }, descricao: `Chamar de ${novoNome} a lista ${primeira.nome}` },
      { metodo: 'PATCH', rota: `${rota}/${primeira.id}`, corpo: { arquivada: true }, descricao: `Arquivar a lista ${novoNome}` },
    ]))
    // A cópia tem as três mudanças: a página recarregada sem rede as mostra.
    await waitFor(async () => expect(await indice.copia()).toEqual(naCopia()))
    expect(servidor.mudancas).toEqual([])
  })
}

/** O caso de apagar a segunda lista sem rede e o servidor recusar: `ficam` são os ids que a cópia tem sem ela, e
 * `encher` é a outra pessoa pondo algo na lista antes de a rede voltar. */
export function apagaERecusadaSemRede(indice: Indice, ficam: string[], encher: () => void) {
  it('apagar some com a lista no toque e espera na fila; recusada pelo servidor, a lista volta e a recusa fica guardada', async () => {
    const { primeira, segunda, servidor } = indice
    const eu = indice.eu()
    const apagar = `Apagar a lista ${segunda.nome}`
    await indice.abrir()
    servidor.rede = false
    fireEvent.click(within(await editar(segunda.nome)).getByRole('button', { name: 'Apagar lista' }))
    expect(nomesDe(indice.secao)).toEqual([primeira.nome])
    await waitFor(async () => expect(await naFilaDe(eu.id)).toEqual([
      { metodo: 'DELETE', rota: `${indice.rota}/${segunda.id}`, corpo: undefined, descricao: apagar },
    ]))
    await waitFor(async () => expect((await indice.copia())?.map(l => l.id)).toEqual(ficam))

    encher()
    servidor.resposta = () => recusa('a lista tem itens: só uma lista vazia se apaga')
    servidor.rede = true
    await enviar(eu)

    await waitFor(() => expect(nomesDe(indice.secao)).toEqual([primeira.nome, segunda.nome]))
    expect(await recusadas(eu.id)).toMatchObject([
      { descricao: apagar, status: 422, mensagem: 'a lista tem itens: só uma lista vazia se apaga' },
    ])
    expect(await pendentes(eu.id)).toEqual([])
  })
}

/** A lista nova de `criaEMudaDireto`: o nome; `criar` preenche e manda o formulário; `guardar` põe no servidor de
 * mentira a lista do corpo que ele recebeu e a devolve; `noCorpo` é o que o corpo leva além do id. */
type Nova = { nome: string; criar: (nome: string) => void; guardar: (corpo: object) => object; noCorpo: () => object }

/** Os casos do navegador que não guarda (src/guarda/leitura.ts::podeGuardar), para o describe que os chama: tudo
 * vai direto ao servidor, e nada fica na fila. */
export function criaEMudaDireto(indice: Indice, nova: Nova) {
  beforeEach(() => {
    Object.defineProperty(navigator, 'standalone', { value: false, configurable: true })
  })

  it('criar vai direto ao servidor, com o id feito no aparelho: recusada, o formulário fica aberto com o aviso; criada, fecha', async () => {
    const { servidor } = indice
    const rota = `/${indice.rota}`
    indice.montar()
    await linha(indice.primeira.nome)
    servidor.resposta = () => recusa('o nome é obrigatório')
    nova.criar(nova.nome)
    expect((await screen.findByRole('alert')).textContent).toContain('o nome é obrigatório')
    expect(screen.getByRole('form', { name: 'Nova lista' })).toBeTruthy()
    // A lista aparece no toque e sai quando a tela relê, depois do aviso.
    await waitFor(() => expect(screen.queryByRole('button', { name: nova.nome })).toBeNull())

    servidor.resposta = ({ corpo }) => new Response(JSON.stringify(nova.guardar(corpo as object)), { status: 201 })
    fireEvent.click(screen.getByRole('button', { name: 'Criar lista' }))
    await waitFor(() => expect(screen.queryByRole('form', { name: 'Nova lista' })).toBeNull())
    expect(await linha(nova.nome)).toBeTruthy()
    expect(servidor.mudancas.map(m => [m.metodo, m.caminho])).toEqual([['POST', rota], ['POST', rota]])
    expect(servidor.mudancas[1].corpo).toMatchObject({ id: expect.stringMatching(/^[0-9a-f]{32}$/), ...nova.noCorpo() })
    expect(await pendentes(indice.eu().id)).toEqual([])
  })

  it('fixar e apagar vão direto ao servidor, só com o que mudou', async () => {
    const { primeira, segunda, servidor } = indice
    const rota = `/${indice.rota}/${segunda.id}`
    indice.montar()
    await linha(primeira.nome)
    fireEvent.click(within(await editar(segunda.nome)).getByRole('button', { name: 'Fixar no alto' }))
    await waitFor(() => expect(servidor.mudancas).toEqual([{ metodo: 'PATCH', caminho: rota, corpo: { fixada: true } }]))
    // O servidor de mentira não guarda a mudança: relida, a lista volta à seção dela, e a edição dela abre de novo.
    await waitFor(() => expect(nomesDe(indice.secao)).toEqual([primeira.nome, segunda.nome]))
    await waitFor(() => expect(screen.getByRole('button', { name: segunda.nome }).hasAttribute('disabled')).toBe(false))
    fireEvent.click(within(await editar(segunda.nome)).getByRole('button', { name: 'Apagar lista' }))
    await waitFor(() => expect(servidor.mudancas[1]).toEqual({ metodo: 'DELETE', caminho: rota, corpo: undefined }))
    expect(await pendentes(indice.eu().id)).toEqual([])
  })
}
