// As pessoas da casa (GET /api/pessoas, ninho/servidor/app.py; a rota responde sem sessão): quem o "Quem é você?"
// oferece, e para qualquer tela de quem entrou: de quem é um desejo, de quem é uma conta nos Bancos, de quem são os
// dados das Finanças que o admin vê.

import { pedir } from './pedido'

export type Pessoa = { id: string; nome: string }

/** Todas as pessoas da casa, `{id, nome}`, na ordem em que foram criadas. */
export const lerPessoas = () => pedir<{ pessoas: Pessoa[] }>('GET', 'api/pessoas').then(c => c.pessoas)
