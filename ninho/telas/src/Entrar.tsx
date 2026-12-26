import { useCallback, useEffect, useRef, useState } from 'react'
import { Esqueleto } from './Esqueleto'
import { entrar } from './eu'
import { Logo } from './Logo'
import { ErroPedido } from './pedido'
import { lerPessoas, type Pessoa } from './pessoas'

// "Quem é você?" (df-szrn9), no lugar do formulário de nome e segredo: o ninho roda no PC da casa e só se
// alcança pela rede privada dela, então um toque no nome basta. O aparelho guarda a escolha no cookie da
// sessão, e a pergunta só volta quando a sessão acaba ou a pessoa toca em "Trocar de pessoa" nos Ajustes.

type Props = Readonly<{ aoEntrar: () => void }>
type Carga = { fase: 'carregando' } | { fase: 'erro'; aviso: string } | { fase: 'ok'; pessoas: Pessoa[] }

const SEM_REDE = 'Não foi possível falar com o ninho. Confira a rede e tente de novo.'
export const COM_DEFEITO = 'O ninho respondeu com um erro. Tente de novo daqui a pouco.'
/** O ninho respondeu e recusou (um 503, um 500): a rede está boa, o defeito é do servidor. */
const aviso = (erro: unknown) => (erro instanceof ErroPedido ? COM_DEFEITO : SEM_REDE)

export function Entrar({ aoEntrar }: Props) {
  const [carga, setCarga] = useState<Carga>({ fase: 'carregando' })
  const [entrando, setEntrando] = useState<string | null>(null)
  const [falha, setFalha] = useState<string | null>(null)
  // Dois toques seguidos chegam antes de a tela desligar os botões: quem segura o segundo é esta marca.
  const emVoo = useRef(false)

  const ler = useCallback(() => {
    setCarga({ fase: 'carregando' })
    lerPessoas().then(pessoas => setCarga({ fase: 'ok', pessoas }), (e: unknown) => setCarga({ fase: 'erro', aviso: aviso(e) }))
  }, [])
  useEffect(ler, [ler])

  function escolher(pessoa: Pessoa) {
    if (emVoo.current) return
    emVoo.current = true
    setEntrando(pessoa.id)
    setFalha(null)
    entrar(pessoa.nome).then(
      certo => {
        if (certo) return aoEntrar()
        // O nome mudou ou a pessoa saiu da casa depois que a lista foi lida: a lista nova diz quem há.
        setFalha(`${pessoa.nome} não está mais no ninho com esse nome.`)
        ler()
      },
      (e: unknown) => setFalha(aviso(e)),
    ).finally(() => { emVoo.current = false; setEntrando(null) })
  }

  return (
    <main className="min-h-dvh bg-fundo font-sans text-[16px] text-texto px-4 pt-[max(48px,env(safe-area-inset-top))] pb-8">
      <div className="max-w-[360px] mx-auto flex flex-col items-center gap-6">
        <Logo largura={132} />
        <section aria-labelledby="quem-e-voce" className="w-full flex flex-col gap-4">
          <h1 id="quem-e-voce" className="m-0 font-titulo text-[30px] leading-tight font-bold text-acento text-center">Quem é você?</h1>
          {falha && <p role="alert" className="m-0 px-4 py-3 rounded-[12px] bg-alerta-fundo text-alerta">{falha}</p>}
          {carga.fase === 'carregando' && <Esqueleto linhas={2} />}
          {carga.fase === 'erro' && (
            <>
              <p role="alert" className="m-0 px-4 py-3 rounded-[12px] bg-alerta-fundo text-alerta">{carga.aviso}</p>
              <button type="button" onClick={ler} className="h-12 rounded-[999px] bg-marca text-texto font-semibold text-center">
                Tentar de novo
              </button>
            </>
          )}
          {carga.fase === 'ok' && carga.pessoas.length === 0 && (
            <p className="m-0 px-4 py-3 rounded-[12px] bg-cartao text-secundario text-center">
              Ainda não há ninguém no ninho. As pessoas são criadas no PC da casa.
            </p>
          )}
          {carga.fase === 'ok' && carga.pessoas.length > 0 && (
            <ul className="m-0 p-0 list-none flex flex-col gap-3">
              {carga.pessoas.map(pessoa => (
                <li key={pessoa.id}>
                  <button type="button" disabled={entrando !== null} onClick={() => escolher(pessoa)}
                    className="w-full min-h-14 px-5 py-3 rounded-[20px] bg-cartao border border-linha text-[18px] font-semibold text-center break-words disabled:opacity-40">
                    {pessoa.nome}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </main>
  )
}
