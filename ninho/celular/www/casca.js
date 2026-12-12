// A página de entrada da casca Android (df-8x0m.23.8.3). Na primeira vez pergunta o endereço do
// ninho na rede da casa e o guarda no aparelho; depois espera o servidor responder pela rede privada,
// libera a navegação só para ele (RedePlugin.permitir) e troca a página pela do servidor. O pedido ao Tailscale para ligar sai do lado nativo
// (MainActivity.onStart); daqui só se pede de novo pelo botão.

const CHAVE = 'ninho.endereco';
const MAQUINA_DA_REDE = /^[a-z0-9-]+\.[a-z0-9-]+\.ts\.net$/i;   // o mesmo molde de RedePlugin.java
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

// Se o ninho responde: um status abaixo de 500 (sem sessão, /api/eu dá 401). Um 502 é o tailscale
// serve com o ninho parado, como no meio de um deploy: a rede chega, mas a página seria um erro.
export async function responde(endereco, lerStatus = statusNativo) {
  try {
    return (await lerStatus(`${endereco}/api/eu`)) < 500;
  } catch {
    return false;
  }
}

// O pedido sai pelo lado nativo (CapacitorHttp): o fetch da página, de outra origem, não leria o status.
async function statusNativo(url) {
  const { status } = await globalThis.Capacitor.Plugins.CapacitorHttp.get({ url, connectTimeout: PRAZO_MS, readTimeout: PRAZO_MS });
  return status;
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

// Só navega para um endereço que passou de novo pelo molde: o guardado no aparelho também.
async function ligar(guardado) {
  const { endereco } = normalizarEndereco(guardado ?? '');
  if (!endereco) {
    pedir();
    return;
  }
  const minha = ++tentativa;
  mostrar('ligando');
  document.getElementById('ajuda').hidden = true;
  const inicio = Date.now();
  while (minha === tentativa) {
    if (await responde(endereco)) {
      await rede()?.permitir({ endereco });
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
    void ligar(endereco);
  });
  document.getElementById('tentar').addEventListener('click', () => {
    void rede()?.conectar();
    void ligar(localStorage.getItem(CHAVE));
  });
  document.getElementById('vpn').addEventListener('click', () => void rede()?.abrirVpn());
  document.getElementById('trocar').addEventListener('click', () => {
    tentativa++;
    pedir();
  });

  if (localStorage.getItem(CHAVE)) void ligar(localStorage.getItem(CHAVE));
  else pedir();
}

if (typeof document !== 'undefined') iniciar();
