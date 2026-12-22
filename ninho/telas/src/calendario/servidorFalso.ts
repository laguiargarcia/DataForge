import type { Dia, Item, ItemDoDia, NovoItem } from './api'
import { somar } from './dias'

// O servidor do calendário de mentira dos testes das telas (df-8j22x.18): guarda os itens e responde as rotas que elas pedem.

export const RUI = { id: 'p-rui', nome: 'rui', modulos: ['calendario', 'lista'], admin: false }
const PESSOAS = [{ id: RUI.id, nome: RUI.nome }, { id: 'p-lia', nome: 'lia' }]

/** O último dia em que o item está: terminando às 00:00, o de antes de `ate` (_ultimo_dia em ninho/calendario/itens.py). */
const ultimoDia = (ate: string, fim: string | null) => (fim === '00:00' ? somar(ate, -1) : ate)

export class ServidorFalso {
  itens: Item[] = []
  quem: typeof RUI | null = RUI
  pedidos: string[] = []
  /** A resposta que troca a de um pedido ("POST /api/calendario/itens"), enquanto estiver aqui. */
  trocas = new Map<string, () => Response | Promise<Response>>()
  constructor(public hoje: string) {}

  novo(item: Partial<Item> & Pick<Item, 'titulo' | 'tipo'>) {
    const vazio = { id: String(this.itens.length + 1), de: this.hoje, ate: this.hoje, inicio: null, fim: null, dono: RUI.id, escondido: false }
    this.itens.push({ ...vazio, ...item })
  }

  private dias(de: string, ate: string): Dia[] {
    const dias: Dia[] = []
    for (let dia = de; dia <= ate; dia = somar(dia, 1)) {
      const doDia = this.itens.filter(i => i.de !== null && i.ate !== null && i.de <= dia && dia <= ultimoDia(i.ate, i.fim))
      dias.push({ dia, itens: doDia.map((i): ItemDoDia => ({ ...i, ocorrencia: i.de ?? dia })) })
    }
    return dias
  }

  private criar(item: NovoItem) {
    this.novo(item)
    return Response.json(this.itens.at(-1), { status: 201 })
  }

  fetch = async (url: string, opcoes?: RequestInit): Promise<Response> => {
    const [caminho, busca] = url.split('?')
    const pedido = `${opcoes?.method ?? 'GET'} ${caminho}`
    this.pedidos.push(pedido)
    const troca = this.trocas.get(pedido)
    if (troca) return troca()
    switch (pedido) {
      case 'GET /api/eu': return this.quem ? Response.json(this.quem) : Response.json({ detail: 'sem sessão' }, { status: 401 })
      case 'GET /api/pessoas': return Response.json({ pessoas: PESSOAS })
      case 'GET /api/calendario/carimbo': return Response.json({ carimbo: String(this.itens.length) })
      case 'GET /api/calendario/dias': {
        const p = new URLSearchParams(busca)
        return Response.json({ hoje: this.hoje, dias: this.dias(p.get('de') ?? '', p.get('ate') ?? '') })
      }
      case 'POST /api/calendario/itens': return this.criar(JSON.parse(String(opcoes?.body)) as NovoItem)
      case 'POST /api/entrar': this.quem = RUI; break
      case 'POST /api/sair': this.quem = null; break
    }
    return new Response(null, { status: 204 })
  }
}

/** O que o jsdom não tem e a tela usa: abrir um <dialog>, capturar o dedo e rolar a página. */
export function completarOJsdom() {
  HTMLDialogElement.prototype.showModal = function () { this.open = true }
  HTMLElement.prototype.setPointerCapture = () => undefined
  window.scrollTo = () => undefined
}
