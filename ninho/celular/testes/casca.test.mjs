import assert from 'node:assert/strict';
import { test } from 'node:test';
import { normalizarEndereco, responde } from '../www/casca.js';

test('aceita a máquina da rede privada e devolve só a origem, em https', () => {
  assert.deepEqual(normalizarEndereco('  https://casa.tailabc.ts.net/qualquer?x=1 '), { endereco: 'https://casa.tailabc.ts.net' });
  assert.deepEqual(normalizarEndereco('casa.tailabc.ts.net'), { endereco: 'https://casa.tailabc.ts.net' });
  assert.deepEqual(normalizarEndereco('HTTPS://Casa.TailABC.ts.net'), { endereco: 'https://casa.tailabc.ts.net' });
});

test('recusa o vazio, o que não é endereço, o http e o que não é da rede privada', () => {
  for (const texto of ['', '   ', 'http://casa.tailabc.ts.net', 'https://exemplo.com', 'https://tailabc.ts.net',
    'https://a.b.casa.tailabc.ts.net', 'https://casa.tailabc.ts.net.exemplo.com', 'https://[::1', 'ftp://casa.tailabc.ts.net']) {
    assert.ok(normalizarEndereco(texto).erro, texto);
  }
});

test('responde quando o pedido chega e não responde quando a rede falha', async () => {
  const pedidos = [];
  assert.equal(await responde('https://casa.tailabc.ts.net', async (url, opcoes) => { pedidos.push([url, opcoes.mode]); }), true);
  assert.deepEqual(pedidos, [['https://casa.tailabc.ts.net/api/eu', 'no-cors']]);
  assert.equal(await responde('https://casa.tailabc.ts.net', async () => { throw new TypeError('Failed to fetch'); }), false);
});
