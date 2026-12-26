import { useCallback } from 'react'
import { diaEHora } from '../quando'
import { COPIA, lerHistorico, type DeQuem } from './api'
import { AvisoDaCopia } from './AvisoDaCopia'
import { SEM_DONO } from './deQuem'
import { autorDe, frase } from './historicoLogica'
import { useLeitura } from './leitura'

// A parte O que mudou do módulo finanças (df-1jt6e): cada mudança nas categorias, nas correções e nos donos das
// contas, do mais novo ao mais velho, com quando e quem. O servidor só acrescenta linhas: nada aqui se edita.

type Props = Readonly<{
  /** De quem é o histórico (null: de quem entrou). */
  pessoa: DeQuem
}>

export function Historico({ pessoa }: Props) {
  if (pessoa === SEM_DONO) {
    return <p className="m-0 rounded-[20px] bg-cartao px-4 py-6 text-secundario">As contas sem dono não têm edições: o que muda nelas fica no histórico de quem for marcado dono no Painel.</p>
  }
  return <DaPessoa pessoa={pessoa} />
}

function DaPessoa({ pessoa }: Props) {
  const ler = useCallback(() => lerHistorico(pessoa), [pessoa])
  const { carga, carregar, soCopia, lidaEm } = useLeitura(ler, 0, COPIA.historico(pessoa))

  if (carga.fase === 'carregando') return <p className="m-0 px-4 py-6 text-secundario">Carregando…</p>
  if (carga.fase === 'erro') {
    return (
      <div role="alert" className="rounded-[20px] bg-cartao px-4 py-6 flex flex-col gap-3 items-start">
        <p className="m-0">Não foi possível carregar o que mudou: {carga.mensagem}</p>
        <button type="button" className="h-11 px-5 rounded-[999px] bg-marca text-texto font-semibold"
          onClick={() => carregar(false)}>Tentar de novo</button>
      </div>
    )
  }

  const h = carga.valor
  return (
    <>
    {soCopia && <AvisoDaCopia lidaEm={lidaEm} aoTentar={() => carregar(false)} />}
    <section className="rounded-[20px] bg-cartao py-3 flex flex-col" aria-label="O que mudou">
      {h.historico.length === 0 && <p className="m-0 px-4 py-3 text-secundario">Nenhuma mudança ainda.</p>}
      <ul className="m-0 p-0 list-none">
        {h.historico.map(m => (
          <li key={m.id} className="border-t border-linha px-4 py-2.5 flex flex-col gap-0.5">
            <span className="break-words">{frase(m, h)}</span>
            <span className="text-[14px] text-secundario">{diaEHora(new Date(m.quando))} · {autorDe(m, h)}</span>
          </li>
        ))}
      </ul>
    </section>
    </>
  )
}
