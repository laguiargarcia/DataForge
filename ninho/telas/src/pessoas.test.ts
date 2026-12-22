import { afterEach, expect, it, vi } from 'vitest'
import { lerPessoas } from './pessoas'

afterEach(() => vi.unstubAllGlobals())

it('lê as pessoas da casa, relativo à página', async () => {
  const pessoas = [{ id: 'id-ana', nome: 'ana' }, { id: 'id-beto', nome: 'beto' }]
  const f = vi.fn(async (_url: string, _opcoes?: RequestInit) => new Response(JSON.stringify({ pessoas }), { status: 200 }))
  vi.stubGlobal('fetch', f)
  expect(await lerPessoas()).toEqual(pessoas)
  expect(f.mock.calls[0]).toEqual(['/api/pessoas', { method: 'GET' }])
})
