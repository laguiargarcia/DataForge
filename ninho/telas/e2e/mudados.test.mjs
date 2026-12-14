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
const NOME = 'x'

test('usa mais', async () => {
  expect(mais(1)).toBe(2)
})

test('usa dobro', async () => {
  expect(dobro(1)).toBe(4)
})

test('não usa', async () => {})
`

describe('ler', () => {
  it('acha cada test(...), dentro de describe e de laço, com as linhas em que começa e acaba', () => {
    expect(ler(SPEC).testes.map(t => t.faixa)).toEqual([[4, 6], [9, 11], [15, 15]])
  })
  it('acha cada declaração de topo, o que declara e o que usa', () => {
    const { helpers } = ler(HELPERS)
    expect(helpers.map(h => [h.faixa, h.declara])).toEqual([[[4, 4], ['mais']], [[5, 5], ['dobro']], [[6, 6], ['NOME']]])
    expect(helpers[1].usa.has('mais')).toBe(true)
  })
})

describe('alvos', () => {
  it('uma linha mudada dentro de testes repete só esses testes, pela linha em que cada um começa', () => {
    expect(alvos(SPEC, [5, 10, 11])).toEqual({ linhas: [4, 9], quantos: 2 })
  })
  it('um helper mudado repete só os testes que o usam', () => {
    expect(alvos(SPEC, [2])).toEqual({ linhas: [4], quantos: 1 })
    expect(alvos(HELPERS, [5])).toEqual({ linhas: [12], quantos: 1 })
  })
  it('um helper usado por outro helper repete também os testes desse outro', () => {
    expect(alvos(HELPERS, [4])).toEqual({ linhas: [8, 12], quantos: 2 })
  })
  it('um helper que nenhum teste usa não repete nada', () => {
    expect(alvos(HELPERS, [6])).toEqual({ linhas: [], quantos: 0 })
  })
  it('comentário ou linha em branco entre comandos não conta', () => {
    expect(alvos(HELPERS, [2, 3, 7])).toEqual({ linhas: [], quantos: 0 })
  })
  it('um import, ou um helper que um beforeEach usa, repete o arquivo inteiro', () => {
    expect(alvos(HELPERS, [1])).toEqual({ linhas: null, quantos: 3 })
    const antes = HELPERS + `test.beforeEach(() => { NOME })\n`
    expect(alvos(antes, [6])).toEqual({ linhas: null, quantos: 3 })
  })
  it('uma linha de describe fora dos testes repete o arquivo inteiro', () => {
    expect(alvos(SPEC, [8])).toEqual({ linhas: null, quantos: 3 })
  })
  it('uma remoção pura dentro de um teste repete o teste; entre comandos, o arquivo inteiro', () => {
    expect(alvos(HELPERS, [8.5])).toEqual({ linhas: [8], quantos: 1 })
    expect(alvos(HELPERS, [6.5])).toEqual({ linhas: null, quantos: 3 })
  })
})

describe('linhasMudadas', () => {
  it('lê as linhas novas de cada trecho, uma remoção pura marca o ponto entre duas linhas, e pula o arquivo apagado', () => {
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
    expect(Object.fromEntries(linhasMudadas(diff))).toEqual({ 'e2e/a.spec.ts': [12, 13, 14, 25, 40.5], 'e2e/c.spec.ts': [1, 2] })
  })
})

describe('repeticoes', () => {
  it('reparte o orçamento entre os testes, entre 3 e 50 vezes', () => {
    expect([1, 3, 19, 1000].map(repeticoes)).toEqual([50, 50, 7, 3])
  })
})
