import { describe, expect, it } from 'vitest'
import { alvos, linhasMudadas, repeticoes, testes } from './mudados.mjs'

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

describe('testes', () => {
  it('acha cada test(...), dentro de describe e de laço, com as linhas em que começa e acaba', () => {
    expect(testes(SPEC)).toEqual([[4, 6], [9, 11], [15, 15]])
  })
})

describe('alvos', () => {
  it('uma linha mudada dentro de testes repete só esses testes, pela linha em que cada um começa', () => {
    expect(alvos(SPEC, [5, 10, 11])).toEqual({ linhas: [4, 9], quantos: 2 })
  })
  it('uma linha mudada fora de todo teste (o helper) repete o arquivo inteiro', () => {
    expect(alvos(SPEC, [5, 2])).toEqual({ linhas: null, quantos: 3 })
  })
})

describe('linhasMudadas', () => {
  it('lê as linhas novas de cada trecho, uma remoção pura marca onde estava, e pula o arquivo apagado', () => {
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
    expect(Object.fromEntries(linhasMudadas(diff))).toEqual({ 'e2e/a.spec.ts': [12, 13, 14, 25, 40], 'e2e/c.spec.ts': [1, 2] })
  })
})

describe('linhasMudadas com linhas em branco', () => {
  it('um teste novo com a linha em branco que o separa do vizinho marca só as linhas do teste', () => {
    const diff = [
      'diff --git a/e2e/a.spec.ts b/e2e/a.spec.ts',
      '--- a/e2e/a.spec.ts',
      '+++ b/e2e/a.spec.ts',
      '@@ -8,0 +9,4 @@ test(',
      "+test('novo', async () => {",
      '+  expect(1).toBe(1)',
      '+})',
      '+',
    ].join('\n')
    expect(Object.fromEntries(linhasMudadas(diff))).toEqual({ 'e2e/a.spec.ts': [9, 10, 11] })
  })

  it('só linhas em branco acrescentadas não mudam nenhum teste', () => {
    const diff = ['diff --git a/e2e/a.spec.ts b/e2e/a.spec.ts', '--- a/e2e/a.spec.ts', '+++ b/e2e/a.spec.ts',
      '@@ -8,0 +9 @@', '+   '].join('\n')
    expect(Object.fromEntries(linhasMudadas(diff))).toEqual({})
  })

  it('apagar uma linha em branco ainda marca onde ela estava', () => {
    const diff = ['diff --git a/e2e/a.spec.ts b/e2e/a.spec.ts', '--- a/e2e/a.spec.ts', '+++ b/e2e/a.spec.ts',
      '@@ -8 +7,0 @@', '-'].join('\n')
    expect(Object.fromEntries(linhasMudadas(diff))).toEqual({ 'e2e/a.spec.ts': [7] })
  })
})

describe('repeticoes', () => {
  it('reparte o orçamento entre os testes, entre 3 e 50 vezes', () => {
    expect([1, 3, 19, 1000].map(repeticoes)).toEqual([50, 50, 7, 3])
  })
})
