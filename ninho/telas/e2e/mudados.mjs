// Os testes de navegador que um PR mudou, para o CI rodá-los repetidos (df-dht4f): um teste que falha
// de vez em quando passa uma vez no PR e só aparece no main, travando o deploy de todos (df-h3lyp).
//
//   node e2e/mudados.mjs <base>     (de ninho/telas; base: o ref do git, ex.: origin/main)
//
// Imprime, um por linha, os argumentos do `playwright test`: --repeat-each=N e depois cada teste mudado
// como arquivo:linha. Uma mudança fora de todo test(...) (import, helper, beforeEach) pode afetar
// qualquer teste do arquivo, e aí vai o arquivo inteiro. Nada mudado: não imprime nada.
import { execFileSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { parseAst } from 'vite'

// Quantas rodadas de teste cabem a mais no job (~1,4 s cada no CI), e os limites de N: 50 vezes pegam
// um teste que falha 4% das vezes em 87% dos PRs.
const ORCAMENTO = 150, MINIMO = 3, MAXIMO = 50

/** As faixas de linha [início, fim] de cada chamada test(...) do código, dentro de describe ou laço. */
export function testes(fonte) {
  const linha = offset => fonte.slice(0, offset).split('\n').length
  const faixas = []
  const visitar = no => {
    if (Array.isArray(no)) return no.forEach(visitar)
    if (!no || typeof no.type !== 'string') return
    if (no.type === 'CallExpression' && no.callee.type === 'Identifier' && no.callee.name === 'test') {
      faixas.push([linha(no.start), linha(no.end)])
      return
    }
    for (const [chave, valor] of Object.entries(no)) if (chave !== 'parent' && typeof valor === 'object') visitar(valor)
  }
  visitar(parseAst(fonte, { lang: 'ts' }))
  return faixas
}

/** Os alvos de um arquivo: a linha de cada teste que uma linha mudada toca, ou o arquivo todo (null)
 * quando uma linha mudada cai fora de todos; com quantos testes isso dá. */
export function alvos(fonte, mudadas) {
  const faixas = testes(fonte)
  const dentro = l => faixas.find(([a, b]) => a <= l && l <= b)
  if (mudadas.some(l => !dentro(l))) return { linhas: null, quantos: faixas.length }
  const linhas = [...new Set(mudadas.map(l => dentro(l)[0]))].sort((a, b) => a - b)
  return { linhas, quantos: linhas.length }
}

/** As linhas mudadas, do lado novo, de cada arquivo de um `git diff --unified=0`. Uma remoção pura
 * marca a linha onde ela estava. Uma linha acrescentada em branco não conta: é a que separa um teste novo
 * do vizinho, e contaria como mudança fora de todo teste, repetindo o arquivo inteiro (df-27rx1). */
export function linhasMudadas(diff) {
  const porArquivo = new Map()
  let arquivo = null, cabecalho = false   // o +++ do arquivo só vale entre o diff --git e o primeiro @@
  let proxima = 0                          // a linha nova da próxima linha `+` do trecho
  const emBranco = new Map()
  for (const l of diff.split('\n')) {
    if (l.startsWith('diff --git ')) cabecalho = true
    if (l.startsWith('@@')) cabecalho = false
    if (cabecalho && l.startsWith('+++ ')) arquivo = l === '+++ /dev/null' ? null : l.slice(6)
    if (!cabecalho && arquivo && l.startsWith('+')) {
      if (l.slice(1).trim() === '') emBranco.set(arquivo, [...(emBranco.get(arquivo) ?? []), proxima])
      proxima++
    }
    const trecho = /^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@/.exec(l)
    if (!trecho || !arquivo) continue
    const inicio = Number(trecho[1]), quantas = trecho[2] === undefined ? 1 : Number(trecho[2])
    proxima = inicio
    const linhas = porArquivo.get(arquivo) ?? []
    for (let i = 0; i < Math.max(quantas, 1); i++) linhas.push(Math.max(inicio + i, 1))
    porArquivo.set(arquivo, linhas)
  }
  for (const [nome, linhas] of porArquivo) {
    const brancas = new Set(emBranco.get(nome))
    const restam = linhas.filter(n => !brancas.has(n))
    if (restam.length) porArquivo.set(nome, restam)
    else porArquivo.delete(nome)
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
