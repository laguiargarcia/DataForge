// O que os pedidos disseram da rede fica no módulo (src/guarda/rede.ts), de um teste para o outro do mesmo arquivo.
// Aqui o teste faz a rede do ninho cair ou voltar, com um pedido que fica sem resposta ou é respondido, sem mexer no
// `fetch` de mentira dele.
import { pedir } from '../pedido'

/** Um pedido ao ninho que o servidor responde (`responde`), ou que fica sem resposta. */
export async function redeDoNinho(responde: boolean): Promise<void> {
  const doTeste = globalThis.fetch
  globalThis.fetch = () => (responde ? Promise.resolve(Response.json({})) : Promise.reject(new TypeError('Failed to fetch')))
  try {
    await pedir('GET', 'api/eu').catch(() => undefined)
  } finally {
    globalThis.fetch = doTeste
  }
}
