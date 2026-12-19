// Cliente das rotas do painel de controle do admin (df-8x0m.23.6.8.9): as contas que o pipeline
// publicou, cada uma com o dono (GET e PUT /api/admin/contas, ninho/financas/rotas.py; contrato em
// docs/architecture-v2/edits.md, "The owner of each account"), e as pessoas da casa, de quem a conta
// pode ser. O account_uuid leva dígitos reais: vai sempre no corpo, nunca no caminho, que o log de
// acesso da prod guarda.

import { lerPessoas, type Pessoa } from '../desejos/api'
import { pedir } from '../pedido'

/** Uma conta publicada; `pessoa_id` é o id do dono, ou null quando ninguém foi marcado. */
export type Conta = { account_uuid: string; nome: string; instituicao: string; tipo: string; pessoa_id: string | null }
/** `pendente`: alguma marca ainda difere do dono que a última rodada publicou (falta aplicar). */
export type Painel = { contas: Conta[]; pendente: boolean; pessoas: Pessoa[] }

const CONTAS = 'api/admin/contas'

/** As contas e as pessoas, juntas: a tela só se monta com as duas. */
export const lerPainel = async (): Promise<Painel> => {
  const { contas, pendente } = await pedir<Omit<Painel, 'pessoas'>>('GET', CONTAS)
  return { contas, pendente, pessoas: await lerPessoas() }
}

/** Diz de quem é a conta; `null` tira a marca, e a conta volta a quem conectou o banco dela (sem dono, se
 * ninguém conectou). Responde o dono que ficou. Vale nas finanças depois do próximo "aplicar". */
export const marcarDono = (account_uuid: string, pessoa_id: string | null) =>
  pedir<Pick<Conta, 'account_uuid' | 'pessoa_id'>>('PUT', CONTAS, { account_uuid, pessoa_id })

export const semDono = (contas: readonly Conta[]) => contas.filter(c => c.pessoa_id === null)

/** As contas com o dono de `account_uuid` trocado: a marca aparece no toque, antes da resposta. */
export const comDono = (contas: readonly Conta[], account_uuid: string, pessoa_id: string | null) =>
  contas.map(c => (c.account_uuid === account_uuid ? { ...c, pessoa_id } : c))
