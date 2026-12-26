// O pedido ao servidor do ninho, comum a todos os módulos e à casca. A página vem do mesmo servidor,
// e quem entrou tem uma sessão num cookie que o navegador manda sozinho em cada pedido: nada aqui
// trata de quem a pessoa é. Os endereços ("api/...") são contados da raiz do servidor (naRaiz).
// Um 401 quer dizer que não há sessão (nunca houve, venceu ou foi encerrada): além de recusar o
// pedido, avisa a casca, que troca as telas pelo "Quem é você?" (src/Entrar.tsx).

/** Pedido recusado, com a mensagem que a tela mostra e o status HTTP. */
export class ErroPedido extends Error {
  readonly status: number
  /** A mensagem é o `detail` que o servidor do ninho deu, e não a que se faz aqui só com o status. */
  readonly doNinho: boolean

  constructor(mensagem: string, status: number, doNinho = false) {
    super(mensagem)
    this.status = status
    this.doNinho = doNinho
  }
}

/** A resposta do servidor não chegou: o fetch rejeitou (sem rede), o corpo parou no meio do caminho ou o prazo dado
 * a `pedir` estourou. */
export class SemResposta extends Error {}

const ouvintesDaResposta = new Set<(respondido: boolean) => void>()

/** Avisa de cada pedido de `pedir`: `true` quando o servidor do ninho respondeu, mesmo recusando; `false` quando
 * a resposta dele não chegou: o fetch rejeitou, o corpo parou no meio do caminho, o prazo estourou ou veio um 5xx
 * sem o `detail` do ninho (o 502 do `tailscale serve` num deploy). Um 5xx com o `detail` é resposta: o ninho
 * disse, por exemplo, que o Pluggy está fora do ar. É por onde o aviso de sem rede sabe se há rede até o servidor
 * (src/guarda/rede.ts); quem decide se mostra a cópia ou tenta de novo segue perguntando ao `semResposta`.
 * Devolve como parar de ouvir. */
export function aoResponder(ouvinte: (respondido: boolean) => void): () => void {
  ouvintesDaResposta.add(ouvinte)
  return () => {
    ouvintesDaResposta.delete(ouvinte)
  }
}

function avisar(respondido: boolean): void {
  for (const ouvinte of ouvintesDaResposta) ouvinte(respondido)
}

// Quantas respostas do ninho já chegaram: um pedido que fica sem resposta só avisa se nenhuma chegou desde que ele
// saiu. O que saiu antes da última resposta pode ser notícia mais velha que ela: a leitura que ficou pendurada com
// a rede fora só desiste minutos depois de a rede voltar, e acenderia o aviso numa tela parada. O preço: a queda
// de verdade que pega um pedido saído antes da última resposta só aparece no próximo que ficar sem resposta.
let respostas = 0

function chegouResposta(): void {
  respostas += 1
  avisar(true)
}

const eRespostaDoNinho = (e: unknown) => (e instanceof ErroPedido ? e.status < 500 || e.doNinho : !(e instanceof SemResposta))

let semSessao: (() => void) | null = null
// Conta as trocas de sessão (alguém entrou, alguém saiu): a resposta de um pedido feito numa sessão
// que já não é a da tela não avisa nada, ou o 401 atrasado da sessão velha derrubaria a nova.
let epoca = 0

/** A casca avisa que a sessão da tela mudou: os pedidos ainda em voo são da anterior. */
export function sessaoMudou(): void {
  epoca += 1
}

/** A casca diz o que fazer quando um pedido volta sem sessão; devolve como parar de ouvir. */
export function aoFicarSemSessao(aviso: () => void): () => void {
  semSessao = aviso
  return () => { if (semSessao === aviso) semSessao = null }
}

// Um id vira um segmento só: "/" e também "." viram %XX, para "." e ".." não serem lidos como
// segmentos de ponto e levarem o pedido a outra rota.
export const segmento = (valor: string) => encodeURIComponent(valor).replaceAll('.', '%2E')

// Um Blob (o PDF de um extrato) vai cru, com o tipo que ele traz; o resto vai em JSON.
function opcoesDe(metodo: string, corpo: unknown): RequestInit {
  if (corpo === undefined) return { method: metodo }
  if (corpo instanceof Blob) return { method: metodo, headers: { 'content-type': corpo.type }, body: corpo }
  return { method: metodo, headers: { 'content-type': 'application/json' }, body: JSON.stringify(corpo) }
}

/** O endereço de um pedido, contado da raiz do servidor: a página pode estar noutra pasta (/calendario/). */
export const naRaiz = (endereco: string) => `/${endereco}`

async function fazer<T>(endereco: string, opcoes: RequestInit): Promise<T> {
  const feitoNa = epoca
  const r = await fetch(naRaiz(endereco), opcoes).catch((e: unknown) => {
    throw new SemResposta(e instanceof Error ? e.message : String(e), { cause: e })
  })
  if (!r.ok) {
    if (r.status === 401 && feitoNa === epoca) semSessao?.()
    const detalhe = await r.json().then((c: { detail?: unknown }) => c.detail, () => undefined)
    if (typeof detalhe === 'string') throw new ErroPedido(detalhe, r.status, true)
    throw new ErroPedido(`Falha no pedido: HTTP ${r.status}`, r.status)
  }
  if (r.status === 204) return undefined as T
  // O corpo que chegou inteiro e não é JSON é defeito do servidor; o que não chegou inteiro (a rede caiu no meio)
  // é falta de resposta.
  return r.json().catch((e: unknown) => {
    if (e instanceof SyntaxError) throw e
    throw new SemResposta(e instanceof Error ? e.message : String(e), { cause: e })
  }) as Promise<T>
}

/** Faz o pedido e devolve o corpo JSON (nada num 204); recusado, lança ErroPedido com a mensagem
 * do servidor (`detail`) ou, sem ela, o status; sem rede, lança SemResposta. Com `prazo` (ms), desiste de um
 * servidor que não responde, também com SemResposta: ele pode ter atendido, então só o usa quem pode mandar o
 * mesmo de novo. */
export async function pedir<T>(metodo: string, endereco: string, corpo?: unknown, prazo?: number): Promise<T> {
  const opcoes = opcoesDe(metodo, corpo)
  const respostasAoSair = respostas
  try {
    const lido = await noPrazo<T>(endereco, opcoes, prazo)
    chegouResposta()
    return lido
  } catch (e) {
    if (eRespostaDoNinho(e)) chegouResposta()
    else if (respostas === respostasAoSair) avisar(false)
    throw e
  }
}

function noPrazo<T>(endereco: string, opcoes: RequestInit, prazo: number | undefined): Promise<T> {
  if (prazo === undefined) return fazer(endereco, opcoes)
  const signal = AbortSignal.timeout(prazo)
  return fazer<T>(endereco, { ...opcoes, signal }).catch((e: unknown) => {
    // A recusa cujo status chegou dentro do prazo segue sendo a recusa, mesmo sem o corpo dela ter chegado.
    if (signal.aborted && !(e instanceof ErroPedido)) throw new SemResposta('o servidor não respondeu a tempo')
    throw e
  })
}

/** Verdade quando o pedido ficou sem resposta do servidor do ninho: o fetch rejeitou (sem rede), o corpo parou no
 * meio do caminho, o prazo estourou ou veio um 5xx (um deploy para o servidor, e o `tailscale serve` responde 502). É como a fila, a casca e as
 * leituras sabem que não há rede. Uma recusa do servidor (401, 404, 422) é resposta, e qualquer outro erro (um
 * corpo que não é JSON, um defeito de quem chamou) não é falta de rede. */
export function semResposta(e: unknown): boolean {
  if (e instanceof ErroPedido) return e.status >= 500
  return e instanceof SemResposta
}
