import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { ErroPedido } from '../pedido'
import { andamento, pedirAplicar, pedirTokenDoConnect } from './api'
import { Aplicador, mensagem, type Guarda } from './aplicar'
import { abrirConnect, enderecoDeRetorno, registrar, tomarItemDaVolta, type Widget } from './conectar'

// O botão Conectar um banco e o que acontece depois dele (src/financas/conectar.ts): o Connect aberto, o banco sendo
// guardado, a coleta andando e o fim, cada um em poucas palavras. A lista dos bancos é relida quando o banco é
// guardado e de novo quando a coleta acaba. `desligado` (o servidor não responde; df-4x4ht.16): o botão não começa
// nada, e o que já estava em curso segue.

type Passo =
  | { fase: 'parado' }
  | { fase: 'abrindo' }                      // do toque até a pessoa fechar o Connect ou ele criar a conexão
  | { fase: 'guardando' }
  | { fase: 'coletando'; trocou: boolean }
  | { fase: 'feito'; texto: string }
  /** `itemId`: o servidor ainda não aceitou esta conexão (425 até o fim das tentativas), e a pessoa pode mandar de novo. */
  | { fase: 'falha'; mensagem: string; itemId?: string }

const feito = (trocou: boolean, resto = '') => ({ fase: 'feito', texto: `Banco ${trocou ? 'reconectado' : 'conectado'}.${resto}` }) as const
const NA_PROXIMA = ' Os dados entram na próxima coleta.'
const BOTAO = 'h-11 px-5 rounded-[999px] bg-marca text-texto font-semibold disabled:opacity-40'
// A rodada da coleta não fica guardada no aparelho: é do banco recém-conectado, não um aplicar a retomar.
const SEM_GUARDA: Guarda = { ler: () => null, guardar: () => undefined, esquecer: () => undefined }

type Props = Readonly<{
  /** A lista mudou no servidor: o banco foi guardado, ou a coleta dele acabou. */
  aoMudar: () => void
  /** A coleta acabou: as outras partes de Finanças têm dados novos. */
  aoColetar?: () => void
  /** O servidor não responde: conectar e tentar de novo não são oferecidos. */
  desligado?: boolean
  widget?: Widget
}>

export function ConectarBanco({ aoMudar, aoColetar, desligado = false, widget = abrirConnect }: Props) {
  const [passo, setPasso] = useState<Passo>({ fase: 'parado' })
  const seguidor = useMemo(() => new Aplicador({ pedirAplicar, andamento }, SEM_GUARDA, { aoMudar: () => undefined, aoPerderContato: () => undefined }), [])
  useEffect(() => () => seguidor.parar(), [seguidor])
  const avisos = useRef({ aoMudar, aoColetar })
  useEffect(() => { avisos.current = { aoMudar, aoColetar } })
  // Quem saiu da parte no meio do caminho não relê nada nem segue rodada: o banco já está, ou ficará, no servidor.
  const montado = useRef(false)
  useEffect(() => {
    montado.current = true
    return () => { montado.current = false }
  }, [])

  const guardar = useCallback(async (itemId: string) => {
    setPasso({ fase: 'guardando' })
    try {
      const { trocou, coleta } = await registrar(itemId)
      if (!montado.current) return undefined
      avisos.current.aoMudar()
      if (coleta === 'depois') return setPasso(feito(trocou, NA_PROXIMA))
      setPasso({ fase: 'coletando', trocou })
      const fim = await seguidor.seguirPedida(coleta.run_id)
      if (fim === null || fim.tipo === 'parada') return undefined
      const deuCerto = fim.tipo === 'acabou' && fim.execucao.state === 'success'
      avisos.current.aoMudar()
      if (deuCerto) avisos.current.aoColetar?.()
      return setPasso(feito(trocou, deuCerto ? '' : ` A coleta falhou.${NA_PROXIMA}`))
    } catch (error) {
      const cedo = error instanceof ErroPedido && error.status === 425
      return setPasso({ fase: 'falha', mensagem: mensagem(error), itemId: cedo ? itemId : undefined })
    }
  }, [seguidor])

  // A volta do login do banco no celular: o id veio no endereço.
  useEffect(() => {
    const id = tomarItemDaVolta()
    if (id !== null) void guardar(id)
  }, [guardar])

  const conectar = async () => {
    setPasso({ fase: 'abrindo' })
    try {
      await widget(await pedirTokenDoConnect(enderecoDeRetorno()), {
        conectar: itemId => { void guardar(itemId) },
        // Fechar só desfaz o toque: o banco que já veio segue o seu caminho, e o aviso de que o Connect não abriu fica.
        fechar: () => setPasso(p => (p.fase === 'abrindo' ? { fase: 'parado' } : p)),
        falhar: texto => setPasso({ fase: 'falha', mensagem: texto }),
      })
    } catch (error) {
      setPasso({ fase: 'falha', mensagem: mensagem(error) })
    }
  }

  const ocupado = passo.fase === 'abrindo' || passo.fase === 'guardando' || passo.fase === 'coletando'
  let andando: string | null = null
  if (passo.fase === 'guardando') andando = 'Guardando o banco…'
  else if (passo.fase === 'coletando') andando = `Banco ${passo.trocou ? 'reconectado' : 'conectado'}. Buscando os dados…`
  return (
    <div className="flex flex-col gap-3 items-start">
      {andando && <output className="block w-full rounded-[14px] bg-ativa px-4 py-3 break-words">{andando}</output>}
      {passo.fase === 'feito' && <output className="block w-full rounded-[14px] bg-cartao px-4 py-3 break-words">{passo.texto}</output>}
      {passo.fase === 'falha' && <p role="alert" className="m-0 w-full rounded-[14px] bg-alerta-fundo text-alerta px-4 py-3 break-words">{passo.mensagem}</p>}
      {passo.fase === 'falha' && passo.itemId !== undefined
        ? <button type="button" disabled={desligado} className={BOTAO} onClick={() => void guardar(passo.itemId!)}>Tentar de novo</button>
        : <button type="button" disabled={ocupado || desligado} className={BOTAO} onClick={() => void conectar()}>Conectar um banco</button>}
    </div>
  )
}
