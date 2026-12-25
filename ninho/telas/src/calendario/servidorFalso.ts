import type { Dia, Etiqueta, Item, ItemDoDia, NovoItem } from './api'
import { entre, somar } from './dias'

// O servidor do calendário de mentira dos testes das telas (df-8j22x.18): guarda os itens e responde as rotas que elas pedem.

export const RUI = { id: 'p-rui', nome: 'rui', modulos: ['calendario', 'lista'], admin: false }
const PESSOAS = [{ id: RUI.id, nome: RUI.nome }, { id: 'p-lia', nome: 'lia' }]

/** O último dia em que o item está: terminando às 00:00, o de antes de `ate` (_ultimo_dia em ninho/calendario/itens.py). */
const ultimoDia = (ate: string, fim: string | null) => (fim === '00:00' ? somar(ate, -1) : ate)

export class ServidorFalso {
  itens: Item[] = []
  etiquetas: Etiqueta[] = []
  quem: typeof RUI | null = RUI
  pedidos: string[] = []
  /** O id de cada mudança pedida, na ordem, também das que `trocas` respondeu. */
  ops: string[] = []
  private readonly feitos = new Set<string>()
  private readonly antes = new Map<string, { itens: Item[]; etiquetas: Etiqueta[]; feitos: string[] }>()
  /** A resposta que troca a de um pedido ("POST /api/calendario/itens"), enquanto estiver aqui. */
  trocas = new Map<string, () => Response | Promise<Response>>()
  /** Os pedidos que o servidor atende e cuja resposta se perde, uma vez cada. */
  semResposta = new Set<string>()
  constructor(public hoje: string) {}

  novo(item: Partial<Item> & Pick<Item, 'titulo' | 'tipo'>) {
    const vazio = { id: String(this.itens.length + 1), de: this.hoje, ate: this.hoje, inicio: null, fim: null, dono: RUI.id, etiqueta_id: null, escondido: false }
    this.itens.push({ ...vazio, ...item })
  }

  marcado(id: string) { this.feitos.add(id) }

  desmarcado(id: string) { this.feitos.delete(id) }

  private doDia(i: Item): ItemDoDia {
    const etiqueta_id = this.etiquetas.some(e => e.id === i.etiqueta_id) ? i.etiqueta_id : null
    return { ...i, etiqueta_id, ocorrencia: i.de, feito: this.feitos.has(i.id) }
  }

  private atrasados(): ItemDoDia[] {
    return this.itens.filter(i => i.tipo === 'afazer' && i.ate !== null && i.ate < this.hoje && !this.feitos.has(i.id)).map(i => this.doDia(i))
  }

  /** Muda e guarda como era, para Desfazer; o mesmo id de novo guarda só a primeira vez. */
  private mudar(op_id: string, acao: () => object | undefined, status = 200) {
    if (!this.antes.has(op_id)) this.antes.set(op_id, { itens: [...this.itens], etiquetas: [...this.etiquetas], feitos: [...this.feitos] })
    return Response.json({ ...acao(), op_id }, { status })
  }

  private desfazer(op_id: string) {
    const antes = this.antes.get(op_id)
    if (!antes) return Response.json({ detail: 'essa mudança não existe' }, { status: 404 })
    this.itens = antes.itens
    this.etiquetas = antes.etiquetas
    this.feitos.clear()
    for (const id of antes.feitos) this.feitos.add(id)
    return Response.json({ op_id })
  }

  private mudarItem(pedido: string, corpo: Partial<Item>, op_id: string) {
    const [metodo, caminho] = pedido.split(' ')
    const id = caminho.split('/')[4]
    if (metodo === 'PATCH') {
      return this.mudar(op_id, () => {
        const soODia = corpo.de === undefined ? {} : { ate: corpo.de }
        this.itens = this.itens.map(i => (i.id === id ? { ...i, ...soODia, ...corpo, id } : i))
        return this.itens.find(i => i.id === id)
      })
    }
    if (!caminho.endsWith('/feito')) {
      return this.mudar(op_id, () => {
        this.itens = this.itens.filter(i => i.id !== id)
        return undefined
      })
    }
    return this.mudar(op_id, () => {
      const antes = this.feitos.has(id)
      if (metodo === 'PUT') this.marcado(id)
      else this.desmarcado(id)
      return { mudou: this.feitos.has(id) !== antes }
    })
  }

  private mudarEtiqueta(pedido: string, corpo: Partial<Etiqueta>, op_id: string) {
    const [metodo, caminho] = pedido.split(' ')
    const id = caminho.split('/')[4]
    return this.mudar(op_id, () => {
      this.etiquetas = metodo === 'DELETE' ? this.etiquetas.filter(e => e.id !== id) : this.etiquetas.map(e => (e.id === id ? { ...e, ...corpo } : e))
      return this.etiquetas.find(e => e.id === id)
    })
  }

  /** Um feito vem no dia em que se fez (aqui, hoje) e, sendo de um dia só, também no dele. */
  private esta(i: Item, dia: string) {
    if (this.feitos.has(i.id)) return dia === this.hoje || (i.de === i.ate && i.de === dia)
    if (i.de === null || i.ate === null) return false
    return i.de <= dia && dia <= ultimoDia(i.ate, i.fim)
  }

  private dias(de: string, ate: string): Dia[] {
    const dias: Dia[] = []
    for (let dia = de; dia <= ate; dia = somar(dia, 1)) {
      dias.push({ dia, itens: this.itens.filter(i => this.esta(i, dia)).map(i => this.doDia(i)) })
    }
    return dias
  }

  fetch = async (url: string, opcoes?: RequestInit): Promise<Response> => {
    const resposta = await this.atender(url, opcoes)
    if (this.semResposta.delete(`${opcoes?.method ?? 'GET'} ${url.split('?')[0]}`)) throw new TypeError('sem rede')
    return resposta
  }

  private async atender(url: string, opcoes?: RequestInit): Promise<Response> {
    const [caminho, busca] = url.split('?')
    const pedido = `${opcoes?.method ?? 'GET'} ${caminho}`
    this.pedidos.push(pedido)
    const { op_id: mandado, ...corpo } = JSON.parse(typeof opcoes?.body === 'string' ? opcoes.body : '{}') as Partial<NovoItem> & { op_id?: string }
    const op_id = mandado ?? corpo.id ?? new URLSearchParams(busca).get('op_id') ?? ''
    if (op_id) this.ops.push(op_id)
    const troca = this.trocas.get(pedido)
    if (troca) return troca()
    switch (pedido) {
      case 'GET /api/eu': return this.quem ? Response.json(this.quem) : Response.json({ detail: 'sem sessão' }, { status: 401 })
      case 'GET /api/pessoas': return Response.json({ pessoas: PESSOAS })
      case 'GET /api/calendario/carimbo': return Response.json({ carimbo: JSON.stringify([this.itens, this.etiquetas, [...this.feitos]]) })
      case 'GET /api/calendario/dias': {
        const p = new URLSearchParams(busca)
        const [de, ate] = [p.get('de') ?? '', p.get('ate') ?? '']
        if (entre(de, ate) >= 42) return Response.json({ detail: 'o intervalo de de a ate tem de ter de 1 a 42 dias' }, { status: 422 })
        const temHoje = de <= this.hoje && this.hoje <= ate
        return Response.json({ hoje: this.hoje, dias: this.dias(de, ate), ...(temHoje ? { atrasados: this.atrasados() } : {}) })
      }
      case 'GET /api/calendario/sem-data':
        return Response.json({ hoje: this.hoje, itens: this.itens.filter(i => i.de === null).map(i => this.doDia(i)) })
      case 'POST /api/calendario/itens': return this.mudar(op_id, () => {
        this.novo(corpo as NovoItem)
        return this.itens.at(-1)
      }, 201)
      case 'GET /api/calendario/etiquetas': return Response.json({ etiquetas: this.etiquetas })
      case 'POST /api/calendario/etiquetas': return this.mudar(op_id, () => {
        this.etiquetas = [...this.etiquetas, corpo as Etiqueta]
        return this.etiquetas.at(-1)
      }, 201)
      case 'POST /api/calendario/desfazer': return this.desfazer(op_id)
      case 'POST /api/entrar': this.quem = RUI; break
      case 'POST /api/sair': this.quem = null; break
    }
    if (caminho.startsWith('/api/calendario/itens/')) return this.mudarItem(pedido, corpo, op_id)
    if (caminho.startsWith('/api/calendario/etiquetas/')) return this.mudarEtiqueta(pedido, corpo as Partial<Etiqueta>, op_id)
    return new Response(null, { status: 204 })
  }
}

/** O que o jsdom não tem e a tela usa: abrir um <dialog>, capturar o dedo e rolar a página. */
export function completarOJsdom() {
  HTMLDialogElement.prototype.showModal = function () { this.open = true }
  HTMLElement.prototype.setPointerCapture = () => undefined
  window.scrollTo = () => undefined
}
