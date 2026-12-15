// Os testes de navegador que um PR mudou, para o CI rodá-los repetidos (df-dht4f): um teste que falha
// de vez em quando passa uma vez no PR e só aparece no main, travando o deploy de todos (df-h3lyp).
//
//   node e2e/mudados.mjs <base>     (de ninho/telas; base: o ref do git, ex.: origin/main)
//
// Imprime, um por linha, os argumentos do `playwright test`: --repeat-each=N e depois cada teste mudado
// como arquivo:linha. Uma mudança num helper (function de topo, ou const/let de topo cujo valor é uma
// função ou um literal) repete os testes que o usam, direto ou por outro helper (df-31kds). Qualquer
// outra mudança fora de todo test(...) (import, beforeEach, código de describe, const de outro valor, um
// helper que um beforeEach usa), do lado novo ou do velho do diff, pode afetar qualquer teste do
// arquivo, e aí vai o arquivo inteiro. Linha só de comentário ou em branco entre comandos não conta.
// Nada mudado: não imprime nada.
import { execFileSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { parseAst } from 'vite'

// Quantas rodadas de teste cabem a mais no job (~1,4 s cada no CI), e os limites de N: 50 vezes pegam
// um teste que falha 4% das vezes em 87% dos PRs.
const ORCAMENTO = 150, MINIMO = 3, MAXIMO = 50

const dentro = (faixa, linha) => faixa[0] <= linha && linha <= faixa[1]
const usaAlgum = (usa, nomes) => [...usa].some(n => nomes.has(n))
const SEM_EFEITO = new Set(['ArrowFunctionExpression', 'FunctionExpression', 'Literal'])

/** Os nomes que um comando de topo declara, quando ele é um helper (function, ou const/let de nomes
 * simples cujos valores são funções ou literais: rodá-lo não faz nada além de criá-los); senão null. */
function declara(comando) {
  if (comando.type === 'FunctionDeclaration') return [comando.id.name]
  const ds = comando.type === 'VariableDeclaration' ? comando.declarations : []
  const helper = ds.length && ds.every(d => d.id.type === 'Identifier' && SEM_EFEITO.has(d.init?.type))
  return helper ? ds.map(d => d.id.name) : null
}

/** Junta em `usa` cada nome que o nó usa; cada test(...) dentro dele vai para `testes`, com os seus. */
function visitar(no, usa, testes, faixa) {
  if (Array.isArray(no)) return no.forEach(n => visitar(n, usa, testes, faixa))
  if (!no || typeof no.type !== 'string') return
  if (no.type === 'Identifier') usa.add(no.name)
  if (no.type === 'CallExpression' && no.callee.type === 'Identifier' && no.callee.name === 'test') {
    testes.push({ faixa: faixa(no), usa: (usa = new Set()) })
  }
  for (const [chave, valor] of Object.entries(no)) {
    if (chave !== 'parent' && typeof valor === 'object') visitar(valor, usa, testes, faixa)
  }
}

/** O spec lido: cada chamada test(...) (dentro de describe ou laço) e cada helper, com sua faixa de
 * linhas [início, fim] e os nomes que usa; os nomes que o resto do código de topo usa (import,
 * beforeEach, describe fora dos testes); e a faixa de cada comando de topo. */
export function ler(fonte) {
  const linha = offset => fonte.slice(0, offset).split('\n').length
  const faixa = no => [linha(no.start), linha(no.end)]
  const testes = [], helpers = [], solto = new Set()
  const { body } = parseAst(fonte, { lang: 'ts' })
  for (const comando of body) {
    const nomes = declara(comando), usa = nomes ? new Set() : solto
    if (nomes) helpers.push({ faixa: faixa(comando), declara: nomes, usa })
    visitar(comando, usa, testes, faixa)
  }
  return { testes, helpers, solto, comandos: body.map(faixa) }
}

/** Os testes e os nomes de helper que estas linhas tocam; null quando uma cai em outro código de topo.
 * Uma remoção pura é o ponto entre duas linhas: só é de um teste ou helper com as duas dentro dele. */
function tocados(lido, linhas) {
  const testes = new Set(), nomes = new Set()
  for (const l of linhas) {
    const teste = lido.testes.find(t => dentro(t.faixa, l)), helper = lido.helpers.find(h => dentro(h.faixa, l))
    if (teste) testes.add(teste)
    else if (helper) helper.declara.forEach(n => nomes.add(n))
    else if (!Number.isInteger(l) || lido.comandos.some(f => dentro(f, l))) return null
  }
  return { testes, nomes }
}

/** Os nomes mudados mais os de cada helper que usa um deles, direto ou por outro helper. */
function fecho(helpers, nomes) {
  for (let antes = -1; antes !== nomes.size;) {
    antes = nomes.size
    for (const h of helpers) if (usaAlgum(h.usa, nomes)) h.declara.forEach(n => nomes.add(n))
  }
  return nomes
}

/** Os alvos de um arquivo: a linha de cada teste que uma linha mudada toca, direto ou por um helper
 * mudado, ou o arquivo todo (null); com quantos testes isso dá. Do lado velho (o arquivo na base e as
 * linhas que saíram), uma linha em código de topo que não é teste nem helper manda o arquivo todo (um
 * beforeEach trocado por um helper); o resto, o lado novo já acha. */
export function alvos(fonte, { novas = [], velhas = [] }, velha = '') {
  const lido = ler(fonte)
  const todos = { linhas: null, quantos: lido.testes.length }
  // Uma remoção pura entre comandos (um teste apagado inteiro) fica para o lado velho julgar.
  const pontos = velhas.length ? novas.filter(l => Number.isInteger(l) || lido.comandos.some(f => dentro(f, l))) : novas
  const novo = tocados(lido, pontos)
  if (!novo || (velhas.length && !tocados(ler(velha), velhas))) return todos
  const nomes = fecho(lido.helpers, novo.nomes)
  if (usaAlgum(lido.solto, nomes)) return todos
  const escolhidos = [...novo.testes, ...lido.testes.filter(t => usaAlgum(t.usa, nomes))]
  const linhas = [...new Set(escolhidos.map(t => t.faixa[0]))].sort((a, b) => a - b)
  return { linhas, quantos: linhas.length }
}

/** As linhas de um trecho `@@ -velha,saiu +nova,entrou @@`, ou null se a linha não é um. Uma remoção
 * pura depois da linha n marca nas novas o ponto entre ela e a seguinte, n + 0,5. */
function trecho(linha) {
  const m = /^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@/.exec(linha)
  if (!m) return null
  const [velha, saiu, nova, entrou] = [1, 2, 3, 4].map(i => Number(m[i] ?? 1))
  const contar = (inicio, quantas) => Array.from({ length: quantas }, (_, i) => inicio + i)
  return { novas: entrou ? contar(nova, entrou) : [nova + 0.5], velhas: contar(velha, saiu) }
}

/** As linhas mudadas de cada arquivo de um `git diff --unified=0`: as novas, do lado novo, e as velhas,
 * as que saíram, do lado velho (`trecho`). */
export function linhasMudadas(diff) {
  const porArquivo = new Map()
  let arquivo = null, cabecalho = false   // o +++ do arquivo só vale entre o diff --git e o primeiro @@
  for (const l of diff.split('\n')) {
    if (l.startsWith('diff --git ')) [cabecalho, arquivo] = [true, null]
    if (l.startsWith('@@')) cabecalho = false
    if (cabecalho && l.startsWith('+++ b/')) arquivo = l.slice(6)
    const t = trecho(l)
    if (!t || !arquivo) continue
    const linhas = porArquivo.get(arquivo) ?? { novas: [], velhas: [] }
    linhas.novas.push(...t.novas)
    linhas.velhas.push(...t.velhas)
    porArquivo.set(arquivo, linhas)
  }
  return porArquivo
}

export function repeticoes(quantos) {
  return Math.min(MAXIMO, Math.max(MINIMO, Math.floor(ORCAMENTO / quantos)))
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const base = process.argv[2]
  if (!base) throw new Error('uso: node e2e/mudados.mjs <base>')
  const git = (...args) => execFileSync('git', args, { encoding: 'utf8' })
  const raiz = git('merge-base', base, 'HEAD').trim()
  // sem renomes: um arquivo renomeado chega como novo, todo mudado
  const diff = git('diff', '--unified=0', '--relative', '--no-renames', '--diff-filter=d', `${raiz}..HEAD`, '--', 'e2e/*.spec.ts')
  let quantos = 0
  const args = []
  for (const [arquivo, mudadas] of linhasMudadas(diff)) {
    const velha = mudadas.velhas.length ? git('show', `${raiz}:./${arquivo}`) : ''
    const { linhas, quantos: n } = alvos(readFileSync(arquivo, 'utf8'), mudadas, velha)
    quantos += n
    args.push(...(linhas ? linhas.map(l => `${arquivo}:${l}`) : [arquivo]))
  }
  if (args.length) console.log([`--repeat-each=${repeticoes(quantos)}`, ...args].join('\n'))
}
