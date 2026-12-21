// A espera do Atualizar agora de um banco (df-qrc49.13). O Pluggy não deixa atualizar um banco do Meu Pluggy pela
// API: a pessoa atualiza na página dele lá, aberta em outra aba, e o dado chega ao nosso lado em menos de um minuto.
// Enquanto isso a tela pede a coleta condicional (POST /api/financas/coleta, origem banco) de tempos em tempos: sem
// dado novo a rodada acaba em segundos sem coletar; com dado novo ela coleta, e a espera acaba quando o banco diz
// uma atualização que não é a de antes do toque, lida do servidor no toque: a lista da tela pode ser de ontem.
import { type Execucao, type PedidoDeColeta } from './api'
import { Aplicador, type Guarda } from './aplicar'

/** Quanto a tela espera o dado novo depois do toque: o tempo de a pessoa atualizar o banco na outra aba. */
export const PRAZO = 5 * 60_000
/** A pausa entre dois pedidos da coleta condicional. */
export const PAUSA = 20_000

/** Como a espera acabou: o dado novo chegou; nada chegou no prazo; o pipeline esteve ocupado até o fim (o dado entra
 * na próxima coleta); a rodada falhou; ou a tela saiu (ou já havia uma espera). */
export type FimDaEspera = 'chegou' | 'nada' | 'depois' | 'falhou' | 'parada'
export const TEXTO_DO_FIM: Record<Exclude<FimDaEspera, 'parada'>, string> = {
  chegou: 'Atualizado.',
  nada: 'Nada novo chegou.',
  depois: 'Atualiza na próxima coleta.',
  falhou: 'A coleta falhou.',
}

export type Motor = {
  pedirColeta: () => Promise<PedidoDeColeta>
  andamento: (runId: string, esperar: number) => Promise<Execucao>
  /** Quando o banco trouxe dado pela última vez, pelo que o servidor publica agora. */
  atualizadoEm: () => Promise<string | null>
}

const SEM_GUARDA: Guarda = { ler: () => null, guardar: () => undefined, esquecer: () => undefined }
const dormirMs = (ms: number) => new Promise<void>(r => setTimeout(r, ms))

export class Espera {
  private esperando = false
  private vida = 0
  private readonly seguidor: Aplicador

  constructor(
    private readonly motor: Motor,
    private readonly dormir: (ms: number) => Promise<void> = dormirMs,
    private readonly agora: () => number = Date.now,
  ) {
    const pedirAplicar = () => Promise.reject(new Error('a espera do banco não pede o aplicar'))
    this.seguidor = new Aplicador({ pedirAplicar, andamento: motor.andamento }, SEM_GUARDA, { aoMudar: () => undefined, aoPerderContato: () => undefined }, dormir)
  }

  /** Espera o banco dizer uma atualização diferente da que o servidor diz agora. Com uma espera em curso, não
   * começa outra. Um pedido recusado pelo servidor sai como erro. */
  async esperar(): Promise<FimDaEspera> {
    if (this.esperando) return 'parada'
    this.esperando = true
    const vida = this.vida
    try {
      return await this.ateChegar(vida)
    } finally {
      if (vida === this.vida) this.esperando = false
    }
  }

  /** A tela foi desmontada: a espera para no próximo passo. */
  parar(): void {
    this.vida += 1
    this.esperando = false
    this.seguidor.parar()
  }

  private async ateChegar(vida: number): Promise<FimDaEspera> {
    const limite = this.agora() + PRAZO
    const antes = await this.motor.atualizadoEm()
    let ocupado = false
    while (this.agora() < limite) {
      await this.dormir(PAUSA)
      if (vida !== this.vida) return 'parada'
      const { run_id } = await this.motor.pedirColeta()
      ocupado = run_id === null   // outra rodada, que não coleta, segura o pipeline: nada a seguir
      if (run_id === null) continue
      const fim = await this.seguidor.seguirPedida(run_id)
      if (fim === null || fim.tipo === 'parada' || vida !== this.vida) return 'parada'
      if (fim.tipo !== 'acabou' || fim.execucao.state !== 'success') return 'falhou'
      if (await this.motor.atualizadoEm() !== antes) return 'chegou'
    }
    return ocupado ? 'depois' : 'nada'
  }
}
