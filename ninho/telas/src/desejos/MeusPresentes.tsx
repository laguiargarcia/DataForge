import { AINDA_NAO_DEI, DEI, resumoDosPresentes, type Desejo, type PedidoDoPresente, type PresentesPara } from './api'
import { Canto } from '../Canto'
import { classeBotao, classeDiscreto, IconeDaLista, Voltar } from '../listas'

// "Meus presentes" (df-pgm5t): o que eu prometi dar, por pessoa, aberto pela entrada fixa no alto do
// índice de Listas. Cada presente diz, em texto, se falta dar ou se já dei, de que lista é, e leva o
// passo seguinte ("Dei") ou o que volta ("Ainda não dei"). Os dados são os do índice (Listas.tsx), que
// fica montado e escondido por baixo: a marca mudada aqui já aparece lá e na lista, e o aviso de uma mudança que
// falhou aparece aqui, que o do índice está escondido. O passo vai para a fila (df-4x4ht.18) e a linha não o mostra
// feito: diz o que a pessoa pediu e que está a enviar, no lugar do botão, até a leitura do servidor trazer a marca
// que ele decidiu (api.ts::pedidoDoPresente).

type Props = Readonly<{
  grupos: PresentesPara[]; faltam: number; ocupado: boolean; falha: string | null
  marcar: (desejo: Desejo, pedido: PedidoDoPresente) => void
  aoVoltar: () => void
}>

const classeVolta = `${classeDiscreto} bg-fundo text-texto`

export function MeusPresentes({ grupos, faltam, ocupado, falha, marcar, aoVoltar }: Props) {
  return (
    <div className="min-h-dvh bg-fundo font-sans text-[16px] text-texto">
      <header className="sticky top-0 z-10 bg-fundo pt-[max(12px,env(safe-area-inset-top))] pb-3 px-4">
        <div className="max-w-[480px] mx-auto flex items-center gap-2">
          <Voltar aoVoltar={aoVoltar} />
          <IconeDaLista lista={{ icone: '🎁', cor: 'var(--color-marca)' }} />
          <h1 className="flex-1 min-w-0 m-0 font-titulo text-[26px] leading-tight font-bold text-acento break-words">Meus presentes</h1>
          <Canto engrenagem={false} />
        </div>
      </header>

      <main className="max-w-[480px] mx-auto px-4 pb-[max(24px,env(safe-area-inset-bottom))] flex flex-col gap-4">
        {falha && <p role="alert" className="m-0 rounded-[20px] bg-alerta-fundo px-4 py-3 text-alerta break-words">{falha}</p>}
        <p className="m-0 rounded-[20px] bg-cartao px-4 py-4">{resumoDosPresentes(grupos, faltam)}</p>
        {grupos.map(g => (
          <section key={g.chave} aria-label={g.rotulo} className="flex flex-col gap-1">
            <h2 className="m-0 px-1 text-[14px] font-semibold text-secundario">{g.rotulo}</h2>
            <ul aria-label={g.rotulo} className="m-0 p-0 list-none rounded-[20px] bg-cartao overflow-hidden">
              {g.promessas.map(({ desejo, lista }) => {
                const dado = desejo.presente?.dado ?? false
                const passo = dado ? AINDA_NAO_DEI : DEI
                return (
                  <li key={desejo.id} className="border-b border-linha last:border-b-0 px-4 py-3 flex items-center gap-3">
                    <div className="flex-1 min-w-0 flex flex-col">
                      <span className="break-words font-semibold">{desejo.titulo}</span>
                      <span className="text-[14px] text-secundario truncate">{dado ? 'Dei' : 'Falta dar'} · {lista.nome}</span>
                    </div>
                    {desejo.pedido
                      ? <span className="shrink-0 max-w-[45%] text-right text-[14px] text-secundario">{desejo.pedido}: a&nbsp;enviar</span>
                      : (
                        <button type="button" disabled={ocupado} aria-label={`${passo.rotulo} ${desejo.titulo}`}
                          className={dado ? classeVolta : classeBotao} onClick={() => marcar(desejo, passo)}>
                          {passo.rotulo}
                        </button>
                      )}
                  </li>
                )
              })}
            </ul>
          </section>
        ))}
      </main>
    </div>
  )
}
