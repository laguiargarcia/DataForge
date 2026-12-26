import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react'
import { andamento, lerBancos, ligarBanco, paginaNoPluggy, pedirColetaDoBanco, type Banco } from './api'
import { mensagem } from './aplicar'
import { Espera, TEXTO_DO_FIM } from './atualizar'

// O Atualizar agora de um banco e o link dele no Meu Pluggy (df-qrc49.13). O toque abre, em outra aba, a página do
// banco no Meu Pluggy (a das conexões, enquanto a pessoa não colou o link deste banco), onde ela o atualiza; aqui a
// tela espera o dado novo (src/financas/atualizar.ts) e diz como acabou. O link é colado uma vez e fica no servidor:
// a tela só sabe se ele existe. `desligado` (o servidor não responde; df-4x4ht.16): nada começa nem se guarda, e a
// espera que já estava em curso segue.

type Estado = { fase: 'parado' } | { fase: 'esperando' } | { fase: 'fim'; texto: string } | { fase: 'falha'; mensagem: string }

type Props = Readonly<{
  banco: Banco
  /** O servidor não responde: o Atualizar agora e o link não são oferecidos. */
  desligado: boolean
  /** O link mudou, ou a espera acabou: a lista é relida. */
  aoMudar: () => void
  /** O dado novo chegou: as outras partes de Finanças têm o que reler. */
  aoColetar?: () => void
}>

const SECUNDARIO = 'h-11 px-5 rounded-[999px] bg-cartao border border-linha text-texto font-semibold disabled:opacity-40'

const PRINCIPAL = 'h-11 px-5 rounded-[999px] bg-marca text-texto font-semibold disabled:opacity-40'

export function AtualizarBanco({ banco, desligado, aoMudar, aoColetar }: Props) {
  const { numero } = banco
  const [estado, setEstado] = useState<Estado>({ fase: 'parado' })
  const [colando, setColando] = useState(false)
  const [link, setLink] = useState('')
  const [gravando, setGravando] = useState(false)
  const [recusa, setRecusa] = useState<string | null>(null)
  const espera = useMemo(() => new Espera({
    pedirColeta: pedirColetaDoBanco, andamento,
    atualizadoEm: async () => (await lerBancos()).bancos.find(b => b.numero === numero)?.atualizado_em ?? null,
  }), [numero])
  useEffect(() => () => espera.parar(), [espera])
  const avisos = useRef({ aoMudar, aoColetar })
  useEffect(() => { avisos.current = { aoMudar, aoColetar } })

  // O toque segue o seu caminho (o endereço abre na outra aba); aqui só começa a espera, uma de cada vez.
  const esperar = async () => {
    if (estado.fase === 'esperando') return
    setEstado({ fase: 'esperando' })
    try {
      const fim = await espera.esperar()
      if (fim === 'parada') return
      avisos.current.aoMudar()
      if (fim === 'chegou') avisos.current.aoColetar?.()
      setEstado({ fase: 'fim', texto: TEXTO_DO_FIM[fim] })
    } catch (error) {
      setEstado({ fase: 'falha', mensagem: mensagem(error) })
    }
  }

  // O link tem a sua própria recusa: guardar não mexe na espera, que pode estar em curso.
  const gravar = async (novo: string | null) => {
    setGravando(true)
    setRecusa(null)
    try {
      await ligarBanco(numero, novo)
      setColando(false)
      setLink('')
      avisos.current.aoMudar()
    } catch (error) {
      setRecusa(mensagem(error))
    } finally {
      setGravando(false)
    }
  }
  const guardar = (e: FormEvent) => {
    e.preventDefault()
    void gravar(link.trim())
  }

  return (
    <div className="flex flex-col gap-2 items-start">
      {/* Uma ligação não se desliga: sem o servidor, o botão desligado fica no lugar dela. */}
      {desligado ? <button type="button" disabled className={PRINCIPAL}>Atualizar agora</button> : (
        <a href={paginaNoPluggy(numero)} target="_blank" rel="noreferrer" onClick={() => void esperar()}
          className={`${PRINCIPAL} inline-flex items-center no-underline`}>Atualizar agora</a>
      )}
      {estado.fase === 'esperando' && <output className="block w-full rounded-[14px] bg-ativa px-4 py-3 break-words">Esperando o banco atualizar…</output>}
      {estado.fase === 'fim' && <output className="block w-full rounded-[14px] bg-faixa px-4 py-3 break-words">{estado.texto}</output>}
      {estado.fase === 'falha' && <p role="alert" className="m-0 text-[14px] text-alerta break-words">{estado.mensagem}</p>}
      {!colando && (
        <button type="button" disabled={desligado} className="min-h-11 text-acento underline text-left disabled:opacity-40" onClick={() => setColando(true)}>
          {banco.link ? 'Trocar o link do Meu Pluggy' : 'Colar o link do Meu Pluggy'}
        </button>
      )}
      {colando && (
        <form onSubmit={guardar} className="w-full flex flex-col gap-2">
          <input type="url" required value={link} onChange={e => setLink(e.target.value)} maxLength={300} autoComplete="off"
            aria-label="Link deste banco no Meu Pluggy" placeholder="https://passport.pluggy.ai/connections/…"
            className="w-full h-11 rounded-[10px] bg-faixa px-3 text-[16px] text-texto" />
          {recusa !== null && <p role="alert" className="m-0 text-[14px] text-alerta break-words">{recusa}</p>}
          <div className="flex flex-wrap gap-2">
            <button type="submit" disabled={gravando || desligado} className={PRINCIPAL}>Guardar</button>
            {banco.link && <button type="button" disabled={gravando || desligado} className={SECUNDARIO} onClick={() => void gravar(null)}>Tirar o link</button>}
            <button type="button" disabled={gravando} className={SECUNDARIO} onClick={() => { setColando(false); setLink(''); setRecusa(null) }}>Cancelar</button>
          </div>
        </form>
      )}
    </div>
  )
}
