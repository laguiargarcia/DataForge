import { comDono, lerPainel, marcarDono, semDono, type Conta } from './api'
import { useDados } from '../dados'
import { Esqueleto } from '../Esqueleto'
import { useContext } from 'react'
import { AjustesDaCasca, Canto, CLASSE_TITULO, TituloDosAjustes } from '../Canto'
import { Saude } from './Saude'
import { useVoltar } from '../voltar'
import type { Pessoa } from '../desejos/api'

// O painel de controle do admin (df-8x0m.23.6.8.9): lista as contas que o pipeline publicou e diz de
// quem é cada uma. Abre pelos Ajustes, e o voltar volta a eles (df-kzeez). Só quem tem a marca de admin o vê (src/eu.ts::permitidos), e as rotas
// recusam os outros com 403 (docs/architecture-v2/people-and-visibility.md, "Finances per person").
// Marcar é uma edição das finanças: vale na próxima rodada do pipeline. Enquanto alguma marca difere do
// dono publicado, a rota diz `pendente` e o painel avisa, também depois de recarregar (df-8x0m.23.6.8.12).
// No topo, o último backup e o último deploy, com a falha em destaque até um sucesso a limpar (src/admin/Saude.tsx, df-fghwr).

type Props = Readonly<{ aberta: boolean }>

const classeBotao = 'h-11 px-5 rounded-[999px] bg-marca text-texto font-semibold shrink-0 disabled:opacity-40'
const SEM_DONO = ''

function Linha({ conta, pessoas, ocupado, marcar }: Readonly<{
  conta: Conta; pessoas: readonly Pessoa[]; ocupado: boolean; marcar: (pessoa: string | null) => void
}>) {
  return (
    <li className="px-4 py-3 flex flex-col gap-2 border-b border-linha last:border-b-0 min-[480px]:flex-row min-[480px]:items-center">
      <div className="flex-1 min-w-0">
        <span className="block font-semibold break-words">{conta.nome}</span>
        <span className="block text-[13px] text-secundario break-words">{conta.instituicao} · {conta.tipo}</span>
      </div>
      <select aria-label={`De quem é ${conta.nome}`} value={conta.pessoa_id ?? SEM_DONO} disabled={ocupado}
        onChange={e => marcar(e.target.value === SEM_DONO ? null : e.target.value)}
        className={`w-full min-[480px]:w-44 shrink-0 h-11 rounded-[10px] px-3 ${conta.pessoa_id ? 'bg-faixa text-texto' : 'bg-alerta-fundo text-alerta font-semibold'}`}>
        <option value={SEM_DONO}>Sem dono</option>
        {pessoas.map(p => <option key={p.id} value={p.id}>{p.nome}</option>)}
      </select>
    </li>
  )
}

export function Painel({ aberta }: Props) {
  // Aberto pelos Ajustes, volta a eles; sendo a tela inicial (um admin sem módulos), não tem para onde.
  const ajustes = useContext(AjustesDaCasca)
  const pelosAjustes = ajustes !== null && ajustes.inicial !== 'admin'
  const voltar = () => ajustes?.voltarAosAjustes()
  useVoltar(aberta && pelosAjustes, voltar)
  const { carga, ocupado, falha, alterar, tentar } = useDados(aberta, lerPainel, 'as contas')

  const marcar = (conta: Conta, pessoa: string | null) =>
    alterar(() => marcarDono(conta.account_uuid, pessoa),
      d => ({ ...d, contas: comDono(d.contas, conta.account_uuid, pessoa) }))

  const sem = carga.fase === 'ok' ? semDono(carga.valor.contas).length : 0

  return (
    <div className="min-h-dvh bg-fundo font-sans text-[16px] text-texto">
      <header className="sticky top-0 z-10 bg-fundo pt-[max(12px,env(safe-area-inset-top))] pb-3 px-4">
        <div className="max-w-[480px] mx-auto">
          {pelosAjustes ? <TituloDosAjustes titulo="Painel" aoVoltar={voltar} /> : (
            <div className="flex items-center justify-between gap-3">
              <h1 className={CLASSE_TITULO}>Painel</h1>
              <Canto />
            </div>
          )}
        </div>
      </header>

      <main className="max-w-[480px] mx-auto px-4 pb-[max(24px,env(safe-area-inset-bottom))] flex flex-col gap-3">
        <Saude aberta={aberta} />
        {falha && <p role="alert" className="m-0 rounded-[20px] bg-alerta-fundo px-4 py-3 text-alerta break-words">{falha}</p>}
        {carga.fase === 'ok' && carga.valor.pendente && (
          <output className="block rounded-[20px] bg-ativa px-4 py-3">
            Há marcas que ainda não valem. Valem na próxima rodada das finanças: a diária, ou um Aplicar de quem ganhou ou perdeu a conta.
          </output>
        )}

        <section className="flex flex-col gap-3" aria-label="Contas">
          <h2 className="m-0 text-[16px] font-semibold text-secundario">De quem é cada conta</h2>
          {carga.fase === 'carregando' && <Esqueleto />}
          {carga.fase === 'erro' && (
            <div className="rounded-[20px] bg-cartao px-4 py-6 flex flex-col gap-3 items-start">
              <p className="m-0 break-words">Não foi possível carregar as contas: {carga.mensagem}</p>
              <button type="button" className={classeBotao} onClick={tentar}>Tentar de novo</button>
            </div>
          )}
          {carga.fase === 'ok' && carga.valor.contas.length === 0 && (
            <p className="m-0 rounded-[20px] bg-cartao px-4 py-6 text-secundario">Nenhuma conta publicada ainda. Elas chegam com a rodada das finanças.</p>
          )}
          {sem > 0 && (
            <p className="m-0 text-[14px] text-secundario">
              {sem === 1 ? '1 conta sem dono.' : `${sem} contas sem dono.`}
            </p>
          )}
          {carga.fase === 'ok' && carga.valor.contas.length > 0 && (
            <ul aria-label="Contas publicadas" className="m-0 p-0 list-none rounded-[20px] bg-cartao overflow-hidden">
              {carga.valor.contas.map(c => (
                <Linha key={c.account_uuid} conta={c} pessoas={carga.valor.pessoas} ocupado={ocupado}
                  marcar={pessoa => marcar(c, pessoa)} />
              ))}
            </ul>
          )}
        </section>
      </main>
    </div>
  )
}
