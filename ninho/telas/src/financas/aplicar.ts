// "Aplicar": pede ao servidor o job que refaz as categorias e acompanha a execução até ela acabar.
// Um aplicar em curso nunca vira dois (df-8x0m.23.13.10): o Aplicador recusa um segundo pedido
// enquanto o primeiro vive, um erro ao acompanhar volta a acompanhar o mesmo id, e o id fica guardado
// no aparelho até o fim, para a página recarregada retomar a mesma execução.
// Um pedido cuja resposta se perdeu também não: o servidor responde ao seguinte com a execução em curso
// quando ela dá o mesmo, ou com a que pôs na fila enquanto ela não começou, e é essa que a tela segue
// (df-8x0m.23.57, df-6p3iu).
import { ErroPedido } from '../pedido'
import { type Execucao } from './api'

/** Quanto cada pedido de andamento segura a resposta: poucos pedidos, e um aviso a cada passo. */
export const ESPERA = 20
/** Quanto esperar (ms) antes de tentar acompanhar de novo, depois de um erro ao acompanhar. */
export const PAUSA = 3000

export type Motor = {
  pedirAplicar: () => Promise<Execucao>
  andamento: (runId: string, esperar: number) => Promise<Execucao>
}

/** Onde mora o id da execução em curso, da resposta do pedido até o estado final. */
export type Guarda = {
  ler: () => string | null
  guardar: (runId: string) => void
  esquecer: () => void
}

export type Avisos = {
  aoMudar: (e: Execucao) => void
  /** O acompanhar caiu; a execução segue e o Aplicador tenta de novo, com o mesmo id. */
  aoPerderContato: (erro: unknown) => void
}

export type Fim =
  | { tipo: 'acabou'; execucao: Execucao }
  | { tipo: 'naoComecou'; erro: unknown }
  /** O id guardado não é de uma execução que o servidor conheça. */
  | { tipo: 'esquecida' }
  /** A tela deixou de acompanhar (saiu da página, ou a sessão acabou); a execução segue no servidor
   * e o id fica guardado, para a tela que abrir depois retomá-la. O aplicar é da casa, não da pessoa. */
  | { tipo: 'parada' }

/** Acabou quando o motor diz a hora do fim (vale para sucesso e falha). */
export const acabou = (e: Execucao) => e.finished_at != null

export const mensagem = (e: unknown) => (e instanceof Error ? e.message : String(e))

const dormirMs = (ms: number) => new Promise<void>(r => setTimeout(r, ms))

// 404: o servidor não conhece o id; 422: o guardado nem é um id. Os dois não têm o que acompanhar.
const desconhecida = (erro: unknown) => erro instanceof ErroPedido && (erro.status === 404 || erro.status === 422)
// 401: não há mais sessão. Insistir só bateria no servidor sem sessão até alguém entrar de novo.
const semSessao = (erro: unknown) => erro instanceof ErroPedido && erro.status === 401

export class Aplicador {
  private emCurso = false
  // Cada `parar` abre uma vida nova: o que estava seguindo percebe que é da vida velha e sai.
  private vida = 0

  constructor(
    private readonly motor: Motor,
    private readonly guarda: Guarda,
    private readonly avisos: Avisos,
    private readonly dormir: (ms: number) => Promise<void> = dormirMs,
  ) {}

  /** Pede uma execução e a segue até o fim; `null`, sem pedir nada, quando uma já está em curso. */
  iniciar(): Promise<Fim> | null {
    return this.travado(async () => {
      const vida = this.vida
      let execucao: Execucao
      try {
        execucao = await this.motor.pedirAplicar()
      } catch (erro) {
        return { tipo: 'naoComecou', erro }
      }
      if (!acabou(execucao)) this.guarda.guardar(execucao.run_id)
      // A tela foi embora com o pedido a caminho: a execução começou, e quem a segue é o `retomar` da tela seguinte.
      if (vida !== this.vida) return { tipo: 'parada' }
      this.avisos.aoMudar(execucao)
      if (acabou(execucao)) return { tipo: 'acabou', execucao }
      return this.seguir(execucao.run_id, ESPERA)
    })
  }

  /** Volta a seguir a execução do id guardado (página recarregada); `null` sem id ou se já segue uma. */
  retomar(): Promise<Fim> | null {
    const runId = this.guarda.ler()
    if (runId === null) return null
    return this.travado(() => this.seguir(runId, 0))
  }

  /** Segue uma execução que a tela já tem (o envio de um extrato a pede junto com o PDF) e guarda o id,
   * como `iniciar`; `null`, sem seguir, quando uma já está em curso. */
  seguirPedida(runId: string): Promise<Fim> | null {
    return this.travado(async () => {
      this.guarda.guardar(runId)
      return this.seguir(runId, ESPERA)
    })
  }

  /** A tela foi embora: quem estiver seguindo uma execução para no próximo passo, sem mais pedidos,
   * e termina em 'parada'. O id guardado fica; depois disso `retomar` e `iniciar` valem de novo. */
  parar(): void {
    this.vida += 1
    this.emCurso = false
  }

  private travado(trabalho: () => Promise<Fim>): Promise<Fim> | null {
    if (this.emCurso) return null
    this.emCurso = true
    const vida = this.vida
    return trabalho().finally(() => { if (vida === this.vida) this.emCurso = false })
  }

  /** O que um erro ao acompanhar quer dizer: o fim, ou `null` (depois da pausa) para tentar de novo. */
  private async aoFalhar(erro: unknown, vida: number): Promise<Fim | null> {
    if (vida !== this.vida || semSessao(erro)) return { tipo: 'parada' }
    if (desconhecida(erro)) {
      this.guarda.esquecer()
      return { tipo: 'esquecida' }
    }
    this.avisos.aoPerderContato(erro)
    await this.dormir(PAUSA)
    return vida === this.vida ? null : { tipo: 'parada' }
  }

  private async seguir(runId: string, primeiraEspera: number): Promise<Fim> {
    let espera = primeiraEspera
    const vida = this.vida
    for (;;) {
      let execucao: Execucao
      try {
        execucao = await this.motor.andamento(runId, espera)
      } catch (erro) {
        const fim = await this.aoFalhar(erro, vida)
        if (fim) return fim
        continue
      }
      if (vida !== this.vida) return { tipo: 'parada' }
      this.avisos.aoMudar(execucao)
      if (acabou(execucao)) {
        this.guarda.esquecer()
        return { tipo: 'acabou', execucao }
      }
      espera = ESPERA
    }
  }
}

/** A guarda no localStorage: sobrevive a recarregar, a fechar e reabrir a aba e vale para as outras
 * abas da mesma tela. Sem armazenamento (aba privada, bloqueado), só não lembra. */
export function guardaLocal(chave: string): Guarda {
  const tentar = <T>(fazer: () => T, senao: T): T => {
    try { return fazer() } catch { return senao }
  }
  return {
    ler: () => tentar(() => localStorage.getItem(chave), null),
    guardar: runId => tentar(() => localStorage.setItem(chave, runId), undefined),
    esquecer: () => tentar(() => localStorage.removeItem(chave), undefined),
  }
}

/** O texto da faixa enquanto o aplicar anda, e quando ele falha. */
export function textoAndamento(e: Execucao): string {
  if (e.state === 'success') return 'Aplicado.'
  if (e.state === 'failed') {
    const onde = e.failed_task ? ` na tarefa ${e.failed_task}` : ''
    const motivo = e.reason ? `: ${e.reason}` : '.'
    return `O aplicar falhou${onde}${motivo}`
  }
  if (e.state === 'running') return 'Aplicando: recalculando as categorias…'
  // Sem começar: quase sempre porque outra rodada, em geral a coleta, segura o workspace (df-1ngo6).
  return 'Aplicando: esperando a atualização em curso terminar…'
}

/** A faixa enquanto o acompanhar está sem contato: o aplicar não parou. */
export const textoSemContato = (erro: unknown) =>
  `O aplicar segue, mas o servidor não respondeu (${mensagem(erro)}). Tentando acompanhar de novo…`

/** O aviso que fica depois do fim; `null` quando não há o que avisar. */
export function textoFim(fim: Fim): string | null {
  if (fim.tipo === 'naoComecou') return `O aplicar não começou: ${mensagem(fim.erro)}`
  if (fim.tipo === 'acabou' && fim.execucao.state !== 'success') return textoAndamento(fim.execucao)
  return null
}
