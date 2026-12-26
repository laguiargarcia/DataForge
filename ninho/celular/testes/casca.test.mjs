import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { beforeEach, test } from 'node:test';
import { iniciar, normalizarEndereco, responde } from '../www/casca.js';

const NINHO = 'https://casa.tailabc.ts.net';

// O aparelho de mentira: o que a página guarda, as partes dela, para onde trocou, o que liberou e o
// status que o ninho dá (sem rede, até o teste dizer outra coisa).
let guardado;
let partes;
let trocas;
let permitidos;
let status;

function por(nome, valor) {
  Object.defineProperty(globalThis, nome, { value: valor, configurable: true, writable: true });
}

beforeEach(() => {
  guardado = new Map();
  partes = {};
  trocas = [];
  permitidos = [];
  status = async () => { throw new Error('sem rede'); };
  por('localStorage', {
    getItem: (chave) => guardado.get(chave) ?? null,
    setItem: (chave, valor) => guardado.set(chave, valor),
    removeItem: (chave) => guardado.delete(chave),
  });
  por('document', { getElementById: (id) => (partes[id] ??= { hidden: false, value: '', addEventListener() {}, focus() {} }) });
  por('location', { hash: '', replace: (url) => trocas.push(url) });
  por('Capacitor', { Plugins: {
    CapacitorHttp: { get: async ({ url }) => ({ status: await status(url) }) },
    Rede: { permitir: async (pedido) => permitidos.push(pedido) },
  } });
});

// Abre a página de entrada com o relógio na mão do teste.
function abrir(t) {
  t.mock.timers.enable({ apis: ['setTimeout', 'Date'] });
  iniciar();
}

// Deixa a página chegar à próxima espera dela e passa o tempo.
async function passar(t, ms) {
  await new Promise(setImmediate);
  t.mock.timers.tick(ms);
  await new Promise(setImmediate);
}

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

test('responde quando o ninho dá um status abaixo de 500, e não num 502 nem quando a rede falha', async () => {
  const pedidos = [];
  assert.equal(await responde('https://casa.tailabc.ts.net', async (url) => { pedidos.push(url); return 401; }), true);
  assert.deepEqual(pedidos, ['https://casa.tailabc.ts.net/api/eu']);
  assert.equal(await responde('https://casa.tailabc.ts.net', async () => 200), true);
  assert.equal(await responde('https://casa.tailabc.ts.net', async () => 502), false);
  assert.equal(await responde('https://casa.tailabc.ts.net', async () => { throw new Error('sem rede'); }), false);
});

test('sem endereço guardado, ou com um que não passa no molde, pergunta o endereço', async (t) => {
  abrir(t);
  assert.equal(partes.pedir.hidden, false);
  assert.equal(partes.ligando.hidden, true);

  guardado.set('ninho.endereco', 'https://exemplo.com');
  iniciar();
  await passar(t, 6000);
  assert.equal(partes.pedir.hidden, false);
  assert.deepEqual(trocas, []);
});

test('o ninho respondeu: troca na hora, só para ele, e guarda que abriu neste aparelho', async (t) => {
  status = async () => 401;
  guardado.set('ninho.endereco', NINHO);
  abrir(t);
  await passar(t, 0);
  assert.deepEqual(trocas, [NINHO]);
  assert.deepEqual(permitidos, [{ endereco: NINHO }]);
  assert.equal(guardado.get('ninho.abriu'), NINHO);
});

test('já abriu neste aparelho e não responde: troca para o endereço depois da espera curta', async (t) => {
  guardado.set('ninho.endereco', NINHO).set('ninho.abriu', NINHO);
  abrir(t);
  await passar(t, 2000);
  assert.deepEqual(trocas, []);   // o Tailscale ainda pode estar ligando
  assert.equal(partes.ligando.hidden, false);
  await passar(t, 2000);
  assert.deepEqual(trocas, [NINHO]);
  assert.deepEqual(permitidos, [{ endereco: NINHO }]);
});

test('já abriu e o ninho dá 502 (parado no meio de um deploy): troca do mesmo jeito, depois da espera', async (t) => {
  status = async () => 502;
  guardado.set('ninho.endereco', NINHO).set('ninho.abriu', NINHO);
  abrir(t);
  await passar(t, 2000);
  assert.deepEqual(trocas, []);
  await passar(t, 2000);
  assert.deepEqual(trocas, [NINHO]);
  assert.equal(guardado.get('ninho.abriu'), NINHO);
});

test('nunca abriu: segue em Ligando a rede da casa, com a ajuda depois de um tempo, até o ninho responder', async (t) => {
  guardado.set('ninho.endereco', NINHO);
  abrir(t);
  for (let segundos = 0; segundos < 12; segundos += 2) await passar(t, 2000);
  assert.equal(partes.ajuda.hidden, true);
  await passar(t, 2000);
  assert.equal(partes.ajuda.hidden, false);
  assert.equal(partes.ligando.hidden, false);
  assert.deepEqual(trocas, []);
  assert.equal(guardado.has('ninho.abriu'), false);

  status = async () => 200;
  await passar(t, 2000);
  assert.deepEqual(trocas, [NINHO]);
  assert.equal(guardado.get('ninho.abriu'), NINHO);
});

test('o que abriu foi outro endereço: o de agora espera a resposta, como quem nunca abriu', async (t) => {
  guardado.set('ninho.endereco', NINHO).set('ninho.abriu', 'https://outra.tailabc.ts.net');
  abrir(t);
  for (let segundos = 0; segundos < 8; segundos += 2) await passar(t, 2000);
  assert.deepEqual(trocas, []);
});

test('a página de erro da casca manda de volta, e a de entrada esquece que abriu e espera a resposta', async (t) => {
  const { server } = JSON.parse(readFileSync(new URL('../capacitor.config.json', import.meta.url), 'utf8'));
  const erro = readFileSync(new URL(`../www/${server.errorPath}`, import.meta.url), 'utf8');
  const [, volta] = /<a class="botao" href="index\.html(#[^"]+)">Tentar de novo<\/a>/.exec(erro);

  guardado.set('ninho.endereco', NINHO).set('ninho.abriu', NINHO);
  location.hash = volta;
  abrir(t);
  assert.equal(guardado.has('ninho.abriu'), false);
  for (let segundos = 0; segundos < 8; segundos += 2) await passar(t, 2000);
  assert.deepEqual(trocas, []);
  assert.equal(partes.ligando.hidden, false);
});
