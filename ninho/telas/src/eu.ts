// Quem entrou e quais módulos pode abrir (GET /api/eu, ninho/servidor/app.py), e como entrar e sair
// (POST /api/entrar e /api/sair). A casca lê quem entrou antes de montar as telas: a barra mostra só
// os módulos da pessoa (docs/architecture-v2/people-and-visibility.md, "The session").

import { ErroPedido, naRaiz, pedir, semResposta } from './pedido'

/** `id` é o da pessoa em /api/pessoas: as Listas oferecem a ela o presente nas listas dos outros. `admin`: a marca de quem
 * administra o ninho, que abre o painel de controle (df-8x0m.23.6.8.9). */
export type Eu = { id: string; nome: string; modulos: string[]; admin: boolean }

/** Quanto a casca espera o servidor dizer quem entrou, ou receber a saída: depois disso é como estar sem rede. O
 * mesmo que a casca Android espera antes de abrir o ninho sem resposta (ninho/celular/www/casca.js). */
const PRAZO = 4000

// A saída que o servidor ainda não recebeu fica marcada no localStorage: vale para as duas páginas (o ninho e o
// calendário) e sobrevive a fechar o app. Num navegador que recusa o localStorage, a saída só vale se chegar na hora.
const SAIDA_PENDENTE = 'ninho.saida-pendente'

/** A pessoa saiu e o servidor ainda não sabe: ninguém está dentro neste aparelho. */
export function haSaidaPendente(): boolean {
  try {
    return localStorage.getItem(SAIDA_PENDENTE) !== null
  } catch {
    return false
  }
}

function marcarSaidaPendente(pendente: boolean): void {
  try {
    if (pendente) localStorage.setItem(SAIDA_PENDENTE, '1')
    else localStorage.removeItem(SAIDA_PENDENTE)
  } catch {
    // Sem localStorage não há onde marcar.
  }
}

// Qualquer resposta do servidor encerra a saída; sem resposta, ela segue pendente.
async function mandarSaida(): Promise<void> {
  await pedir<void>('POST', 'api/sair', undefined, PRAZO).catch((e: unknown) => {
    if (semResposta(e)) throw e
  })
  marcarSaidaPendente(false)
}

/** Quem entrou, ou null quando não há sessão (o 401 do servidor); qualquer outra recusa é erro, e sem resposta no
 * prazo é SemResposta. Uma saída pendente (`sair`) vai antes: enquanto ela não chega, o cookie de quem saiu segue
 * valendo, e o servidor diria que essa pessoa ainda está dentro. */
export async function lerEuOuNinguem(): Promise<Eu | null> {
  if (haSaidaPendente()) await mandarSaida()
  try {
    return await pedir<Eu>('GET', 'api/eu', undefined, PRAZO)
  } catch (e) {
    if (e instanceof ErroPedido && e.status === 401) return null
    throw e
  }
}

/** Abre a sessão da pessoa desse nome (df-szrn9: o nome basta): true quando entrou, false quando o
 * servidor diz que ninguém tem esse nome (401, ou 422 para um corpo fora da forma). O cookie da sessão
 * é do navegador: a página nunca o vê. Não passa por `pedir`: um 401 aqui é um nome que não há mais,
 * não uma sessão perdida. */
export async function entrar(nome: string): Promise<boolean> {
  const r = await fetch(naRaiz('api/entrar'), {
    method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ nome }),
  })
  if (r.ok) {
    // O cookie agora é o da sessão nova: uma saída pendente de quem estava antes a encerraria.
    marcarSaidaPendente(false)
    return true
  }
  if (r.status === 401 || r.status === 422) return false
  throw new ErroPedido(`Falha no pedido: HTTP ${r.status}`, r.status)
}

/** O maior nome que o servidor guarda (ninho/servidor/pessoas.py, LIMITE_NOME). */
export const LIMITE_NOME = 50

/** Troca o nome de quem entrou (PUT /api/eu/nome): quem a pessoa passa a ser, como em GET /api/eu. O
 * servidor recusa, com o motivo, um nome que outra pessoa tem ou que não pode ser guardado. */
export const trocarNome = (nome: string) => pedir<Eu>('PUT', 'api/eu/nome', { nome })

/** Encerra a sessão deste navegador no servidor. Sem resposta (sem rede), a saída fica pendente no aparelho e vai
 * antes da próxima pergunta de quem entrou (`lerEuOuNinguem`): sem isso, quem saiu sem rede entraria de novo quando
 * ela voltasse. */
export function sair(): Promise<void> {
  marcarSaidaPendente(true)
  return mandarSaida()
}

/** Os módulos da casca que a pessoa tem, na ordem da casca: um que junta módulos do servidor (`de`) quando ela
 * tem algum deles. Um `soAdmin` (o painel) não é um módulo da pessoa: vem da marca de admin. */
export function permitidos<T extends { id: string; soAdmin?: boolean; de?: readonly string[] }>(todos: readonly T[], eu: Eu): T[] {
  return todos.filter(m => (m.soAdmin ? eu.admin : (m.de ?? [m.id]).some(id => eu.modulos.includes(id))))
}

/** A tela a abrir: a pedida no endereço, se a pessoa a tem; senão a primeira que ela tem; null sem nenhuma. */
export function telaAberta(modulos: readonly { id: string }[], pedida: string | null): string | null {
  return modulos.find(m => m.id === pedida)?.id ?? modulos[0]?.id ?? null
}
