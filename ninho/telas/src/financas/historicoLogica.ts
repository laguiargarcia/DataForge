// Os textos de uma linha da parte O que mudou: a frase da mudança e quem a fez.
import { type Historico, type Mudanca } from './api'

const SAIU = 'alguém que saiu do ninho'

const nome = (id: string, h: Historico) => h.pessoas[id] ?? SAIU

/** Quem fez a mudança: o nome, o comando do servidor (sem autor) ou quem já saiu da casa. */
export const autorDe = (m: Mudanca, h: Historico) => (m.autor === null ? 'o comando do servidor' : nome(m.autor, h))

const categoria = (c: Record<string, string>) => `${c.subcategoria} (${c.categoria}, ${c.tipo})`
const dono = (lado: Record<string, string> | null, h: Historico) => (lado ? nome(lado.pessoa, h) : 'ninguém')

/** A frase da mudança, do antes para o depois. */
export function frase(m: Mudanca, h: Historico): string {
  const { antes, depois } = m
  if (m.o_que === 'dono') {
    const conta = h.contas[m.chave] ?? 'uma conta que não está mais publicada'
    return `Dono de ${conta}: ${dono(antes, h)} → ${dono(depois, h)}`
  }
  if (m.o_que === 'correcao') {
    if (antes && depois) return `Corrigiu um lançamento: ${antes.subcategoria} → ${depois.subcategoria}`
    return depois ? `Corrigiu um lançamento para ${depois.subcategoria}` : `Desfez a correção de um lançamento (era ${antes?.subcategoria})`
  }
  if (antes && depois) return `Mudou a categoria ${categoria(antes)} → ${categoria(depois)}`
  return depois ? `Criou a categoria ${categoria(depois)}` : `Apagou a categoria ${antes ? categoria(antes) : ''}`
}
