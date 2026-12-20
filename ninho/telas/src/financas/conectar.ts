// Conectar um banco (df-qrc49.10): a tela pede ao servidor o token, abre o Pluggy Connect só com o MeuPluggy, manda ao
// servidor o id da conexão que o Connect criou e segue a coleta que o servidor pediu. Reconectar é o mesmo caminho:
// o servidor reconhece as mesmas contas e troca a conexão velha pela nova.
//
// O id chega de dois jeitos (conferido ao vivo, df-qrc49.1). No PC, pelo aviso de sucesso do Connect. No celular, o
// login do banco sai da página e volta a ela RECARREGADA, com ?itemId= no endereço, e o Connect não avisa nada: a
// casca vê a volta ao abrir (`voltouDoBanco`), abre os Bancos e tira o id do endereço. O id só passa pela memória da
// tela até o pedido: nunca é mostrado nem guardado pela tela. Esse endereço é pedido ao servidor, que corta o id do
// seu log de acesso (ninho/servidor/app.py::SemItemNoLog).
import { ErroPedido } from '../pedido'
import { registrarBanco, type BancoRegistrado } from './api'
import { PAUSA } from './aplicar'

/** O conector do MeuPluggy: o único que o Connect oferece aqui. */
const MEU_PLUGGY = 200
const UUID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i
/** Quantas vezes mandar o id enquanto o servidor responde 425 (o banco ainda não listou as contas no Pluggy). */
export const TENTATIVAS = 10

const lerDaVolta = () => {
  const id = new URLSearchParams(globalThis.location?.search ?? '').get('itemId')
  return id !== null && UUID.test(id) ? id : null
}
let daVolta = lerDaVolta()

/** Se a página abriu na volta do login de um banco, com o id ainda por registrar. */
export const voltouDoBanco = () => daVolta !== null
/** O id que veio no endereço da volta, uma vez só. */
export function tomarItemDaVolta(): string | null {
  const id = daVolta
  daVolta = null
  return id
}

/** Para onde o login do banco volta no celular: esta tela, sem o que o endereço leva. Só em HTTPS (o servidor recusa outro). */
export const enderecoDeRetorno = (onde: Pick<Location, 'protocol' | 'origin' | 'pathname'> = location) =>
  (onde.protocol === 'https:' ? onde.origin + onde.pathname : null)

export type AvisosDoWidget = {
  /** O Connect criou a conexão. */
  conectar: (itemId: string) => void
  /** A pessoa fechou o Connect. */
  fechar: () => void
  /** O Connect não conseguiu abrir. */
  falhar: (mensagem: string) => void
}
export type Widget = (token: string, avisos: AvisosDoWidget) => Promise<void>

/** Abre o Pluggy Connect por cima da tela. O pacote só é baixado no primeiro toque. Um erro DENTRO do Connect (a
 * senha do banco recusada) é ele que mostra, e a pessoa tenta de novo ali: só o que o impede de abrir vem para cá. */
export const abrirConnect: Widget = async (token, avisos) => {
  const { PluggyConnect } = await import('pluggy-connect-sdk')
  await new PluggyConnect({
    connectToken: token,
    connectorIds: [MEU_PLUGGY],
    language: 'pt',
    onSuccess: ({ item }) => avisos.conectar(item.id),
    onError: erro => { if (erro.code) avisos.falhar(erro.message) },
    onClose: avisos.fechar,
  }).init()
}

const dormirMs = (ms: number) => new Promise<void>(r => setTimeout(r, ms))

/** Manda o id ao servidor; enquanto ele responde 425, espera e manda de novo. */
export async function registrar(itemId: string, dormir: (ms: number) => Promise<void> = dormirMs): Promise<BancoRegistrado> {
  for (let tentativa = 1; ; tentativa++) {
    try {
      return await registrarBanco(itemId)
    } catch (error) {
      if (!(error instanceof ErroPedido && error.status === 425) || tentativa === TENTATIVAS) throw error
      await dormir(PAUSA)
    }
  }
}
