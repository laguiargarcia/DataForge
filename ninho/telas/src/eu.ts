// Quem entrou e quais módulos pode abrir (GET /api/eu, ninho/servidor/app.py), e como entrar e sair
// (POST /api/entrar e /api/sair). A casca lê quem entrou antes de montar as telas: a barra mostra só
// os módulos da pessoa (docs/architecture-v2/people-and-visibility.md, "The session").

import { ErroPedido, naRaiz, pedir } from './pedido'

/** `id` é o da pessoa em /api/pessoas: as Listas oferecem a ela o presente nas listas dos outros. `admin`: a marca de quem
 * administra o ninho, que abre o painel de controle (df-8x0m.23.6.8.9). */
export type Eu = { id: string; nome: string; modulos: string[]; admin: boolean }

/** Quem entrou, ou null quando não há sessão (o 401 do servidor); qualquer outra recusa é erro. */
export const lerEuOuNinguem = () =>
  pedir<Eu>('GET', 'api/eu').catch((e: unknown) => {
    if (e instanceof ErroPedido && e.status === 401) return null
    throw e
  })

/** Abre a sessão da pessoa desse nome (df-szrn9: o nome basta): true quando entrou, false quando o
 * servidor diz que ninguém tem esse nome (401, ou 422 para um corpo fora da forma). O cookie da sessão
 * é do navegador: a página nunca o vê. Não passa por `pedir`: um 401 aqui é um nome que não há mais,
 * não uma sessão perdida. */
export async function entrar(nome: string): Promise<boolean> {
  const r = await fetch(naRaiz('api/entrar'), {
    method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ nome }),
  })
  if (r.ok) return true
  if (r.status === 401 || r.status === 422) return false
  throw new ErroPedido(`Falha no pedido: HTTP ${r.status}`, r.status)
}

/** O maior nome que o servidor guarda (ninho/servidor/pessoas.py, LIMITE_NOME). */
export const LIMITE_NOME = 50

/** Troca o nome de quem entrou (PUT /api/eu/nome): quem a pessoa passa a ser, como em GET /api/eu. O
 * servidor recusa, com o motivo, um nome que outra pessoa tem ou que não pode ser guardado. */
export const trocarNome = (nome: string) => pedir<Eu>('PUT', 'api/eu/nome', { nome })

/** Encerra a sessão deste navegador no servidor. */
export const sair = () => pedir<void>('POST', 'api/sair')

/** Os módulos da casca que a pessoa tem, na ordem da casca: um que junta módulos do servidor (`de`) quando ela
 * tem algum deles. Um `soAdmin` (o painel) não é um módulo da pessoa: vem da marca de admin. */
export function permitidos<T extends { id: string; soAdmin?: boolean; de?: readonly string[] }>(todos: readonly T[], eu: Eu): T[] {
  return todos.filter(m => (m.soAdmin ? eu.admin : (m.de ?? [m.id]).some(id => eu.modulos.includes(id))))
}

/** A tela a abrir: a pedida no endereço, se a pessoa a tem; senão a primeira que ela tem; null sem nenhuma. */
export function telaAberta(modulos: readonly { id: string }[], pedida: string | null): string | null {
  return modulos.find(m => m.id === pedida)?.id ?? modulos[0]?.id ?? null
}
