// Os testes de navegador que um PR mudou, para o CI rodá-los repetidos (df-dht4f): um teste que falha
// de vez em quando passa uma vez no PR e só aparece no main, travando o deploy de todos (df-h3lyp).
//
//   node e2e/mudados.mjs <base>     (de ninho/telas; base: o ref do git, ex.: origin/main)
//
// Imprime, um por linha, os argumentos do `playwright test`: --repeat-each=N e depois cada teste mudado
// como arquivo:linha. Uma mudança numa declaração de topo (function, const, let: um helper) repete os
// testes que a usam, direto ou por outro helper (df-31kds). Qualquer outra mudança fora de todo test(...)
// (import, beforeEach, código de describe) pode afetar qualquer teste do arquivo, e aí vai o arquivo
// inteiro. Linha só de comentário ou em branco entre comandos não conta. Nada mudado: não imprime nada.
import { execFileSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { parseAst } from 'vite'

// Quantas rodadas de teste cabem a mais no job (~1,4 s cada no CI), e os limites de N: 50 vezes pegam
// um teste que falha 4% das vezes em 87% dos PRs.
const ORCAMENTO = 150, MINIMO = 3, MAXIMO = 50

const dentro = (faixa, linha) => faixa[0] <= linha && linha <= faixa[1]

/** Os nomes que um comando de topo declara, quando ele é uma declaração (function, const, let); senão null. */
function declara(comando) {
  if (comando.type === 'FunctionDeclaration') return [comando.id.name]
  const ids = comando.type === 'VariableDeclaration' ? comando.declarations.map(d => d.id) : []
  return ids.length && ids.every(id => id.type === 'Identifier') ? ids.map(id => id.name) : null
}

/** O spec lido: cada chamada test(...) (dentro de describe ou laço) e cada declaração de topo, com sua
 * faixa de linhas [início, fim] e os nomes que usa; os nomes que o resto do código de topo usa (import,
 * beforeEach, describe fora dos testes); e a faixa de cada comando de topo. */
export function ler(fonte) {
  const linha = offset => fonte.slice(0, offset).split('\n').length
  const faixa = no => [linha(no.start), linha(no.end)]
  const testes = [], helpers = [], solto = new Set()
  const visitar = (no, usa) => {
    if (Array.isArray(no)) return no.forEach(n => visitar(n, usa))
    if (!no || typeof no.type !== 'string') return
    if (no.type === 'Identifier') usa.add(no.name)
    if (no.type === 'CallExpression' && no.callee.type === 'Identifier' && no.callee.name === 'test') {
      testes.push({ faixa: faixa(no), usa: (usa = new Set()) })
    }
    for (const [chave, valor] of Object.entries(no)) if (chave !== 'parent' && typeof valor === 'object') visitar(valor, usa)
  }
  const { body } = parseAst(fonte, { lang: 'ts' })
  for (const comando of body) {
    const nomes = declara(comando)
    if (nomes) helpers.push({ faixa: faixa(comando), declara: nomes, usa: new Set() })
    visitar(comando, nomes ? helpers.at(-1).usa : solto)
  }
  return { testes, helpers, solto, comandos: body.map(faixa) }
}

/** Os alvos de um arquivo: a linha de cada teste que uma linha mudada toca, direto ou por um helper
 * mudado, ou o arquivo todo (null); com quantos testes isso dá. Uma remoção pura vem como o ponto entre
 * duas linhas (`linhasMudadas`): só conta como de um teste ou helper com as duas linhas dentro dele. */
export function alvos(fonte, mudadas) {
  const { testes, helpers, solto, comandos } = ler(fonte)
  const todos = { linhas: null, quantos: testes.length }
  const escolhidos = new Set(), mudados = new Set()
  for (const l of mudadas) {
    const teste = testes.find(t => dentro(t.faixa, l)), helper = helpers.find(h => dentro(h.faixa, l))
    if (teste) escolhidos.add(teste)
    else if (helper) helper.declara.forEach(n => mudados.add(n))
    else if (!Number.isInteger(l) || comandos.some(f => dentro(f, l))) return todos
  }
  const usaMudado = usa => [...usa].some(n => mudados.has(n))
  for (let antes = -1; antes !== mudados.size;) {   // o helper que usa um helper mudado também mudou
    antes = mudados.size
    for (const h of helpers) if (usaMudado(h.usa)) h.declara.forEach(n => mudados.add(n))
  }
  if (usaMudado(solto)) return todos
  for (const t of testes) if (usaMudado(t.usa)) escolhidos.add(t)
  const linhas = [...new Set([...escolhidos].map(t => t.faixa[0]))].sort((a, b) => a - b)
  return { linhas, quantos: linhas.length }
}

/** As linhas mudadas, do lado novo, de cada arquivo de um `git diff --unified=0`. Uma remoção pura
 * depois da linha n marca o ponto entre ela e a seguinte, n + 0,5. */
export function linhasMudadas(diff) {
  const porArquivo = new Map()
  let arquivo = null, cabecalho = false   // o +++ do arquivo só vale entre o diff --git e o primeiro @@
  for (const l of diff.split('\n')) {
    if (l.startsWith('diff --git ')) cabecalho = true
    if (l.startsWith('@@')) cabecalho = false
    if (cabecalho && l.startsWith('+++ ')) arquivo = l === '+++ /dev/null' ? null : l.slice(6)
    const trecho = /^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@/.exec(l)
    if (!trecho || !arquivo) continue
    const inicio = Number(trecho[1]), quantas = trecho[2] === undefined ? 1 : Number(trecho[2])
    const linhas = porArquivo.get(arquivo) ?? []
    if (quantas === 0) linhas.push(inicio + 0.5)
    for (let i = 0; i < quantas; i++) linhas.push(inicio + i)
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
  const diff = execFileSync('git', ['diff', '--unified=0', '--relative', '--diff-filter=d', `${base}...HEAD`, '--', 'e2e/*.spec.ts'],
    { encoding: 'utf8' })
  let quantos = 0
  const args = []
  for (const [arquivo, mudadas] of linhasMudadas(diff)) {
    const { linhas, quantos: n } = alvos(readFileSync(arquivo, 'utf8'), mudadas)
    quantos += n
    args.push(...(linhas ? linhas.map(l => `${arquivo}:${l}`) : [arquivo]))
  }
  if (args.length) console.log([`--repeat-each=${repeticoes(quantos)}`, ...args].join('\n'))
}
