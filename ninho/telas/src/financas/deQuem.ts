import { createContext, useCallback, useEffect, useMemo, useState } from 'react'
import { lerPessoas, type Pessoa } from '../pessoas'
import type { Eu } from '../eu'
import { diaEHora } from '../quando'
import { mudarEndereco } from '../voltar'

// De quem são os dados que a tela de finanças mostra (df-8x0m.23.6.8.10). null é quem entrou: a tela
// pede sem ?pessoa= e tudo se grava como antes. Só o admin escolhe outra pessoa, ou as contas sem dono,
// e então a tela só lê: o servidor recusa toda escrita com ?pessoa= de outra pessoa, também a dele
// (docs/architecture-v2/published-tables.md, "Routes of the house server"). A escolha é da casca
// (df-hncv6): o seletor fica nos Ajustes, só para o admin, e a tela de Finanças a recebe por VistaDaCasca.

/** O ?pessoa= das linhas das contas que ninguém marcou (ninho/financas/rotas.py::SEM_DONO). */
export const SEM_DONO = 'sem-dono'

/** A escolha do endereço (?pessoa=): vale só para o admin, e o próprio id é o mesmo que não pedir. */
export function deQuemInicial(eu: Eu, pedida: string | null): string | null {
  if (!eu.admin || !pedida || pedida === eu.id) return null
  return pedida
}

/** Com a lista de pessoas na mão, uma escolha que a casa não tem volta para quem entrou. */
export function deQuemValido(escolha: string | null, pessoas: readonly Pessoa[]): string | null {
  if (escolha === null || escolha === SEM_DONO) return escolha
  return pessoas.some(p => p.id === escolha) ? escolha : null
}

/** A escolha em vigor. `pessoas`: as da casa, só para o admin; undefined enquanto não veio, null quando não veio. */
export type Vista = { deQuem: string | null; pessoas: Pessoa[] | null | undefined; escolher: (deQuem: string | null) => void }

export const VistaDaCasca = createContext<Vista>({ deQuem: null, pessoas: null, escolher: () => undefined })

/** A escolha do admin, para a casca: começa no ?pessoa= do endereço, onde fica para recarregar a página na
 * mesma pessoa; um ?pessoa= que não vale (de quem não é admin, ou de quem a casa não tem) sai dele. Sem
 * ninguém dentro (`eu` null) o endereço fica como está. */
export function useDeQuem(eu: Eu | null): Vista {
  const [pedida, setPedida] = useState(() => new URLSearchParams(location.search).get('pessoa'))
  const [pessoas, setPessoas] = useState<Pessoa[] | null | undefined>(undefined)
  const admin = eu?.admin ?? false
  useEffect(() => {
    if (!admin) return
    lerPessoas().then(setPessoas, () => setPessoas(null))
  }, [admin])
  const inicial = eu ? deQuemInicial(eu, pedida) : null
  const deQuem = pessoas ? deQuemValido(inicial, pessoas) : inicial
  useEffect(() => {
    if (!eu) return
    mudarEndereco(endereco => {
      if (deQuem === null) endereco.delete('pessoa')
      else endereco.set('pessoa', deQuem)
    })
  }, [eu, deQuem])
  const escolher = useCallback((escolha: string | null) => setPedida(escolha), [])
  return useMemo(() => ({ deQuem, pessoas, escolher }), [deQuem, pessoas, escolher])
}

export type Opcao = { valor: string; rotulo: string }

/** As opções do seletor: quem entrou (valor vazio), as outras pessoas da casa e as contas sem dono. Sem a
 * lista (não veio), a escolha de agora fica como "Outra pessoa", para o seletor não mentir. */
export function opcoesDeQuem(eu: Eu, pessoas: readonly Pessoa[] | null, escolha: string | null): Opcao[] {
  let outras: Opcao[] = []
  if (pessoas) outras = pessoas.filter(p => p.id !== eu.id).map(p => ({ valor: p.id, rotulo: p.nome }))
  else if (escolha !== null && escolha !== SEM_DONO) outras = [{ valor: escolha, rotulo: 'Outra pessoa' }]
  return [{ valor: '', rotulo: `${eu.nome} (você)` }, ...outras, { valor: SEM_DONO, rotulo: 'Sem dono' }]
}

/** O que a tela diz quando o admin olha dados que não são dele: por que nada ali se grava. */
export function avisoSoLeitura(escolha: string, pessoas: readonly Pessoa[] | null): string {
  if (escolha === SEM_DONO) {
    return 'Você está vendo as contas sem dono, só para ler.'
  }
  const nome = pessoas?.find(p => p.id === escolha)?.nome
  if (!nome) return 'Você está vendo as finanças de outra pessoa, só para ler.'
  return `Você está vendo as finanças de ${nome}, só para ler.`
}

/** O que uma parte diz quando o servidor não responde e ela mostra o que o aparelho guardou (df-4x4ht.16): de
 * quando é, e por que nada ali se grava. */
export const avisoDaCopia = (lidaEm: string) =>
  `O ninho não respondeu: você vê o que este aparelho leu em ${diaEHora(new Date(lidaEm))}. Mudar, enviar e aplicar pedem rede.`

/** O que a parte Extratos diz no lugar do envio e da lista: o servidor só dá a quem entrou os extratos dela. */
export const extratosSoLeitura = (escolha: string) => (escolha === SEM_DONO
  ? 'O extrato de uma conta sem dono se envia nos seus Extratos: nos Ajustes, escolha você em "Ver as finanças de".'
  : 'Os extratos ficam com quem os enviou: só ela vê a lista dela e envia um PDF.')
