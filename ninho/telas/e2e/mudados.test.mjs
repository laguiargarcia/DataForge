import { describe, expect, it } from 'vitest'
import { alvos, ler, linhasMudadas, repeticoes } from './mudados.mjs'

const SPEC = `import { test, expect } from '@playwright/test'
const ajuda = (n: number) => n + 1

test('um', async ({ page }) => {
  expect(ajuda(1)).toBe(2)
})

test.describe('grupo', () => {
  test('dois', async () => {
    expect(1).toBe(1)
  })
})

for (let i = 0; i < 3; i++) {
  test(\`três #\${i}\`, async () => {})
}
`

const HELPERS = `import { test, expect } from '@playwright/test'

// soma um
function mais(n: number) { return n + 1 }
const dobro = (n: number) => mais(n) * 2
const nada = () => 0

test('usa mais', async () => {
  expect(mais(1)).toBe(2)
})

test('usa dobro', async () => {
  expect(dobro(1)).toBe(4)
})

test('não usa', async () => {})
`
const novas = linhas => ({ novas: linhas })

describe('ler', () => {
  it('acha cada test(...), dentro de describe e de laço, com as linhas em que começa e acaba', () => {
    expect(ler(SPEC).testes.map(t => t.faixa)).toEqual([[4, 6], [9, 11], [15, 15]])
  })
  it('acha cada helper, o que declara e o que usa', () => {
    const { helpers } = ler(HELPERS)
    expect(helpers.map(h => [h.faixa, h.declara])).toEqual([[[4, 4], ['mais']], [[5, 5], ['dobro']], [[6, 6], ['nada']]])
    expect(helpers[1].usa.has('mais')).toBe(true)
    expect(ler("const NOME = 'x', N = 2").helpers[0].declara).toEqual(['NOME', 'N'])
  })
  it.each([
    ['const x = f()'], ["process.env.TZ = 'UTC'"], ['const { a } = objeto'], ['export function f() {}'], ['class C {}'], ['type T = string'],
  ])('%s não é helper: mudá-lo manda o arquivo todo', comando => {
    expect(ler(comando).helpers).toEqual([])
    expect(alvos(`${comando}\n${HELPERS}`, novas([1]))).toEqual({ linhas: null, quantos: 3 })
  })
})

describe('alvos', () => {
  it('uma linha mudada dentro de testes repete só esses testes, pela linha em que cada um começa', () => {
    expect(alvos(SPEC, novas([5, 10, 11]))).toEqual({ linhas: [4, 9], quantos: 2 })
  })
  it('um helper mudado repete só os testes que o usam', () => {
    expect(alvos(SPEC, novas([2]))).toEqual({ linhas: [4], quantos: 1 })
    expect(alvos(HELPERS, novas([5]))).toEqual({ linhas: [12], quantos: 1 })
  })
  it('um helper usado por outro helper repete também os testes desse outro', () => {
    expect(alvos(HELPERS, novas([4]))).toEqual({ linhas: [8, 12], quantos: 2 })
  })
  it('um helper que nenhum teste usa não repete nada', () => {
    expect(alvos(HELPERS, novas([6]))).toEqual({ linhas: [], quantos: 0 })
  })
  it('comentário ou linha em branco entre comandos não conta', () => {
    expect(alvos(HELPERS, novas([2, 3, 7]))).toEqual({ linhas: [], quantos: 0 })
  })
  it('um import, ou um helper que um beforeEach usa, repete o arquivo inteiro', () => {
    expect(alvos(HELPERS, novas([1]))).toEqual({ linhas: null, quantos: 3 })
    const antes = HELPERS + `test.beforeEach(() => { nada() })\n`
    expect(alvos(antes, novas([6]))).toEqual({ linhas: null, quantos: 3 })
  })
  it('uma linha de describe fora dos testes repete o arquivo inteiro', () => {
    expect(alvos(SPEC, novas([8]))).toEqual({ linhas: null, quantos: 3 })
  })
  it('uma remoção pura dentro de um teste repete o teste; entre comandos, o arquivo inteiro', () => {
    expect(alvos(HELPERS, novas([8.5]))).toEqual({ linhas: [8], quantos: 1 })
    expect(alvos(HELPERS, novas([6.5]))).toEqual({ linhas: null, quantos: 3 })
  })
})

describe('alvos, com o lado velho', () => {
  const VELHA = `import { test } from '@playwright/test'

test.beforeEach(async ({ page }) => { await page.goto('/x') })
const barra = (p: { x: number }) => p.x

test('a', async ({ page }) => { barra({ x: 1 }) })
`
  it('um beforeEach trocado por um helper repete o arquivo inteiro', () => {
    const NOVA = VELHA.replace("test.beforeEach(async ({ page }) => { await page.goto('/x') })",
      "async function abrir(page) { await page.goto('/x') }")
    expect(alvos(NOVA, { novas: [3], velhas: [3] }, VELHA)).toEqual({ linhas: null, quantos: 1 })
  })
  it('um helper mudado, com a linha velha também num helper, repete só os testes que o usam', () => {
    const NOVA = VELHA.replace('p.x', 'p.x + 0')
    expect(alvos(NOVA, { novas: [4], velhas: [4] }, VELHA)).toEqual({ linhas: [6], quantos: 1 })
  })
  it('um teste apagado inteiro não repete o arquivo: o lado velho diz que era um teste', () => {
    const NOVA = VELHA.replace("test('a', async ({ page }) => { barra({ x: 1 }) })\n", '')
    expect(alvos(NOVA, { novas: [5.5], velhas: [6] }, VELHA)).toEqual({ linhas: [], quantos: 0 })
  })
  it('linhas que saíram de um teste ou de um comentário não pedem nada além do lado novo', () => {
    expect(alvos(VELHA, { novas: [6], velhas: [2, 6] }, VELHA)).toEqual({ linhas: [6], quantos: 1 })
  })
})

describe('linhasMudadas', () => {
  it('lê as linhas novas e as velhas de cada trecho, uma remoção pura marca o ponto entre duas linhas, e pula o arquivo apagado', () => {
    const diff = [
      'diff --git a/e2e/a.spec.ts b/e2e/a.spec.ts',
      '--- a/e2e/a.spec.ts',
      '+++ b/e2e/a.spec.ts',
      '@@ -10,0 +12,3 @@ test(',
      '+++ uma linha nova que começa com ++',
      '@@ -20 +25 @@',
      '@@ -30,2 +40,0 @@',
      'diff --git a/e2e/b.spec.ts b/e2e/b.spec.ts',
      '--- a/e2e/b.spec.ts',
      '+++ /dev/null',
      '@@ -1,3 +0,0 @@',
      'diff --git a/e2e/c.spec.ts b/e2e/c.spec.ts',
      '--- /dev/null',
      '+++ b/e2e/c.spec.ts',
      '@@ -0,0 +1,2 @@',
    ].join('\n')
    expect(Object.fromEntries(linhasMudadas(diff))).toEqual({
      'e2e/a.spec.ts': { novas: [12, 13, 14, 25, 40.5], velhas: [20, 30, 31] },
      'e2e/c.spec.ts': { novas: [1, 2], velhas: [] },
    })
  })
})

describe('repeticoes', () => {
  it('reparte o orçamento entre os testes, entre 3 e 50 vezes', () => {
    expect([1, 3, 19, 1000].map(repeticoes)).toEqual([50, 50, 7, 3])
  })
})
