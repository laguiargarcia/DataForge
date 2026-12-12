// A página de entrada da casca Android (df-8x0m.23.8.3). Na primeira vez pergunta o endereço do
// ninho na rede da casa e o guarda no aparelho; depois espera o servidor responder pela rede privada
// e troca a página pela do servidor. O pedido ao Tailscale para ligar sai do lado nativo
// (MainActivity.onStart); daqui só se pede de novo pelo botão.

const CHAVE = 'ninho.endereco';
const MAQUINA_DA_REDE = /^[a-z0-9-]+\.[a-z0-9-]+\.ts\.net$/i;   // o mesmo molde do allowNavigation
const INTERVALO_MS = 2000;
const PRAZO_MS = 4000;
const AJUDA_DEPOIS_MS = 12000;

// O endereço digitado, limpo: só a origem, sempre https, e só uma máquina da rede privada (outra
// abriria no navegador do celular, fora da casca). Devolve {endereco} ou {erro}.
export function normalizarEndereco(texto) {
  const limpo = texto.trim();
  if (!limpo) return { erro: 'Digite o endereço do ninho.' };
  let url;
  try {
    url = new URL(/^[a-z]+:\/\//i.test(limpo) ? limpo : `https://${limpo}`);
  } catch {
    return { erro: 'Esse endereço não é válido.' };
  }
  if (url.protocol !== 'https:' || !MAQUINA_DA_REDE.test(url.hostname)) {
    return { erro: 'Use o endereço do ninho na rede da casa: https://<máquina>.<rede>.ts.net' };
  }
  return { endereco: url.origin };
}

// Se o servidor responde. no-cors: a página da casca tem outra origem, e basta saber que a rede chega.
export async function responde(endereco, buscar = fetch) {
  try {
    await buscar(`${endereco}/api/eu`, { mode: 'no-cors', cache: 'no-store', signal: AbortSignal.timeout(PRAZO_MS) });
    return true;
  } catch {
    return false;
  }
}

function rede() {
  return globalThis.Capacitor?.Plugins?.Rede;
}

function mostrar(id) {
  for (const parte of ['pedir', 'ligando']) document.getElementById(parte).hidden = parte !== id;
}

function pedir() {
  mostrar('pedir');
  const campo = document.getElementById('endereco');
  campo.value = localStorage.getItem(CHAVE) ?? '';
  campo.focus();
}

let tentativa = 0;

async function ligar(endereco) {
  const minha = ++tentativa;
  mostrar('ligando');
  document.getElementById('ajuda').hidden = true;
  const inicio = Date.now();
  while (minha === tentativa) {
    if (await responde(endereco)) {
      location.replace(endereco);
      return;
    }
    if (Date.now() - inicio > AJUDA_DEPOIS_MS) document.getElementById('ajuda').hidden = false;
    await new Promise((pronto) => setTimeout(pronto, INTERVALO_MS));
  }
}

function iniciar() {
  document.getElementById('pedir').addEventListener('submit', (evento) => {
    evento.preventDefault();
    const { endereco, erro } = normalizarEndereco(document.getElementById('endereco').value);
    const aviso = document.getElementById('erro');
    aviso.hidden = !erro;
    aviso.textContent = erro ?? '';
    if (!endereco) return;
    localStorage.setItem(CHAVE, endereco);
    ligar(endereco);
  });
  document.getElementById('tentar').addEventListener('click', () => {
    rede()?.conectar();
    ligar(localStorage.getItem(CHAVE));
  });
  document.getElementById('vpn').addEventListener('click', () => rede()?.abrirVpn());
  document.getElementById('trocar').addEventListener('click', () => {
    tentativa++;
    pedir();
  });

  const guardado = localStorage.getItem(CHAVE);
  if (guardado) ligar(guardado);
  else pedir();
}

if (typeof document !== 'undefined') iniciar();
