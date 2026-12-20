// A checagem da coleta ao abrir a tela de Finanças (df-7p0bm.4): a tela pede ao servidor a coleta condicional
// (POST /api/financas/coleta, origem tela) e, quando há uma rodada a seguir, segue-a até o fim, como o Aplicar. Tudo
// em segundo plano: o que a pessoa vê é uma palavra ao lado da idade do dado (src/financas/Avisos.tsx), e os dados
// relidos no fim. Uma checagem que falha não mostra nada: a idade do dado continua dizendo a verdade.
import { type Execucao, type PedidoDeColeta } from './api'
import { acabou, Aplicador, type Guarda } from './aplicar'

/** O que a linha da idade do dado diz da coleta: nada, que uma rodada anda, ou que o pipeline está ocupado com outra coisa. */
export type EstadoDaColeta = 'nada' | 'atualizando' | 'depois'
export const TEXTO_DA_COLETA: Record<EstadoDaColeta, string> = {
  nada: '',
  atualizando: 'Atualizando…',
  depois: 'Atualiza na próxima coleta.',
}

export type Motor = {
  pedirColeta: () => Promise<PedidoDeColeta>
  andamento: (runId: string, esperar: number) => Promise<Execucao>
}

// A rodada não fica guardada no aparelho: a página recarregada pede de novo, e o servidor responde com a mesma.
const SEM_GUARDA: Guarda = { ler: () => null, guardar: () => undefined, esquecer: () => undefined }

export class Checagem {
  private checando = false
  private readonly seguidor: Aplicador

  constructor(
    private readonly motor: Motor,
    private readonly mostrar: (estado: EstadoDaColeta) => void,
    dormir?: (ms: number) => Promise<void>,
  ) {
    const pedirAplicar = () => Promise.reject(new Error('a checagem da coleta não pede o aplicar'))
    this.seguidor = new Aplicador({ pedirAplicar, andamento: motor.andamento }, SEM_GUARDA, { aoMudar: () => undefined, aoPerderContato: () => undefined }, dormir)
  }

  /** Pede a checagem e segue a rodada, se houver; `true` quando uma rodada seguida acabou e há o que reler. Com
   * uma checagem em curso, não pede outra. */
  async checar(): Promise<boolean> {
    if (this.checando) return false
    this.checando = true
    try {
      return await this.seguir()
    } catch {
      this.mostrar('nada')
      return false
    } finally {
      this.checando = false
    }
  }

  /** A tela foi desmontada (a pessoa saiu): quem estiver seguindo a rodada para no próximo passo. */
  parar(): void {
    this.seguidor.parar()
  }

  private async seguir(): Promise<boolean> {
    const { run_id, motivo } = await this.motor.pedirColeta()
    if (run_id === null) {
      this.mostrar(motivo === 'ocupado' ? 'depois' : 'nada')
      return false
    }
    // Dentro do piso, a rodada de antes: só há o que seguir se ela ainda anda (a página recarregada no meio dela).
    if (motivo === 'recente' && acabou(await this.motor.andamento(run_id, 0))) {
      this.mostrar('nada')
      return false
    }
    this.mostrar('atualizando')
    const fim = await this.seguidor.seguirPedida(run_id)
    this.mostrar('nada')
    return fim?.tipo === 'acabou'
  }
}
