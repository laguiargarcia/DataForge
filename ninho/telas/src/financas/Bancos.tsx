import { useCallback, useEffect, useState } from 'react'
import { DoisToques } from '../DoisToques'
import type { Eu } from '../eu'
import { lerPessoas, type Pessoa } from '../pessoas'
import { diaEHora } from '../quando'
import { COPIA, desconectarBanco, lerBancos, lerDonos, marcarDono, marcarParado, type Banco, type Bancos as Conexoes, type ContaDoBanco, type Donos } from './api'
import { mensagem } from './aplicar'
import { AvisoDaCopia } from './AvisoDaCopia'
import { AtualizarBanco } from './AtualizarBanco'
import { ofereceParado, pedeAtencao, rotuloDoEstado, semBanco } from './bancosLogica'
import { ConectarBanco } from './ConectarBanco'
import { useLeitura } from './leitura'

// A parte Bancos do módulo finanças (df-qrc49.9): as conexões de banco de quem entrou, cada uma com as contas, a
// última atualização e o estado em palavras. Quem conectou diz que sabe que o banco parou (o aviso some) e
// desconecta, com dois toques: o servidor apaga a conexão no Pluggy e ela sai da coleta; e atualiza o banco agora
// (src/financas/AtualizarBanco.tsx). O admin vê as de todos,
// com o nome de quem conectou, só para ler, e diz de quem é cada conta (df-qrc49.11): a de um banco, entre as pessoas
// da casa (escolher quem conectou tira a marca); a que nenhuma conexão de hoje trouxe, num cartão à parte, com "Sem
// dono" quando ninguém conectou o banco dela. A troca é uma edição das finanças, e o aviso fica até a rodada. Sem a
// leitura dos donos a parte segue de pé, sem os seletores: o Conectar um banco não depende dela. Os outros leem de quem é a conta que não é de quem
// conectou. Abaixo da lista, o Conectar um banco (src/financas/ConectarBanco.tsx). Nada aqui passa pelo Aplicar.
// Sem resposta do servidor a parte só mostra, com o aviso de quando é a cópia: os donos, o "Sei que está parado", o
// Atualizar agora, o link, o Desconectar e o Conectar um banco ficam desligados (df-4x4ht.16).

type Props = Readonly<{
  eu: Eu
  /** A cada leitura: se uma conexão de quem entrou pede atenção (a bolinha dos Ajustes). */
  aoLer?: (atencao: boolean) => void
  /** A coleta de um banco recém-conectado, ou de um atualizado agora, acabou: as outras partes têm dados novos. */
  aoColetar?: () => void
}>

/** `donos`: as contas publicadas com o dono, que só o admin lê; `semDonos`: por que essa leitura falhou. */
type Dados = Conexoes & { pessoas: Pessoa[]; donos: Donos | null; semDonos: string | null }
const SO_BANCOS = { donos: null, semDonos: null }
const ler = async (admin: boolean): Promise<Dados> => {
  const dosDonos = admin
    ? lerDonos().then(donos => ({ donos, semDonos: null }), (e: unknown) => ({ donos: null, semDonos: mensagem(e) }))
    : SO_BANCOS
  const [conexoes, pessoas, lidos] = await Promise.all([lerBancos(), lerPessoas(), dosDonos])
  return { ...conexoes, pessoas, ...lidos }
}
/** O que a parte lê, e a bolinha dos Ajustes também (src/financas/Financas.tsx): as duas guardam a mesma cópia. */
export const lerDeQuemEntrou = () => ler(false)
export const lerDoAdmin = () => ler(true)

const SOLTAS = 'soltas'
const LINHA_DA_CONTA = 'py-2 border-t border-linha flex flex-col gap-2 min-[480px]:flex-row min-[480px]:items-center'

/** O seletor do admin. `padrao` é quem conectou o banco da conta, para quem ela volta sem a marca: escolhê-lo tira a
 * marca; sem ele há o "Sem dono". */
function Dono({ conta, pessoas, padrao, ocupado, marcar }: Readonly<{
  conta: ContaDoBanco; pessoas: readonly Pessoa[]; padrao: string | null; ocupado: boolean; marcar: (pessoa: string | null) => void
}>) {
  return (
    <select aria-label={`De quem é ${conta.nome}`} value={conta.pessoa_id ?? ''} disabled={ocupado}
      onChange={e => marcar(e.target.value === '' || e.target.value === padrao ? null : e.target.value)}
      className={`w-full min-[480px]:w-44 shrink-0 h-11 rounded-[10px] px-3 ${conta.pessoa_id ? 'bg-faixa text-texto' : 'bg-alerta-fundo text-alerta font-semibold'}`}>
      {padrao === null && <option value="">Sem dono</option>}
      {pessoas.map(p => <option key={p.id} value={p.id}>{p.nome}</option>)}
    </select>
  )
}

function Selo({ b }: Readonly<{ b: Banco }>) {
  let cor = 'bg-faixa text-secundario'
  if (pedeAtencao(b)) cor = 'bg-alerta-fundo text-alerta'
  else if (b.estado === 'atualizado') cor = 'bg-ativa text-acento'
  return <span className={`inline-flex px-2.5 py-0.5 rounded-[999px] text-[13px] font-semibold ${cor}`}>{rotuloDoEstado(b, new Date())}</span>
}

export function Bancos({ eu, aoLer, aoColetar }: Props) {
  const { carga, carregar, soCopia, lidaEm } = useLeitura(eu.admin ? lerDoAdmin : lerDeQuemEntrou, 0, COPIA.bancos)
  const [ocupado, setOcupado] = useState<number | typeof SOLTAS | null>(null)   // o cartão com um pedido no caminho
  const [falha, setFalha] = useState<{ numero: number | typeof SOLTAS; mensagem: string } | null>(null)
  const atencao = carga.fase === 'ok' ? carga.valor.atencao : null
  useEffect(() => { if (atencao !== null) aoLer?.(atencao) }, [atencao, aoLer])

  const relerCalado = useCallback(() => { void carregar(true) }, [carregar])
  if (carga.fase === 'carregando') return <p className="m-0 px-4 py-6 text-secundario">Carregando…</p>
  if (carga.fase === 'erro') {
    return (
      <div role="alert" className="rounded-[20px] bg-cartao px-4 py-6 flex flex-col gap-3 items-start">
        <p className="m-0">Não foi possível carregar os bancos: {carga.mensagem}</p>
        <button type="button" className="h-11 px-5 rounded-[999px] bg-marca text-texto font-semibold"
          onClick={() => carregar(false)}>Tentar de novo</button>
      </div>
    )
  }

  // Cada mudança relê a lista, também a que o servidor recusa (o banco pode ter sido desconectado em outro aparelho):
  // o estado e a bolinha são do servidor.
  const mudar = (numero: number | typeof SOLTAS, pedido: Promise<unknown>) => {
    setOcupado(numero)
    setFalha(null)
    void pedido.catch((e: unknown) => setFalha({ numero, mensagem: mensagem(e) }))
      .then(() => carregar(true)).finally(() => setOcupado(null))
  }
  const { bancos, pessoas, donos, semDonos } = carga.valor
  const nomeDe = (id: string | null) => pessoas.find(p => p.id === id)?.nome ?? 'outra pessoa'
  const soltas = donos ? semBanco(donos.contas, bancos) : []
  const parado = ocupado !== null || soCopia   // um pedido no caminho, ou nenhum teria como chegar
  return (
    <div className="flex flex-col gap-3">
    {soCopia && <AvisoDaCopia lidaEm={lidaEm} aoTentar={() => carregar(false)} />}
    {donos?.pendente && (
      <output className="block rounded-[20px] bg-ativa px-4 py-3">Há trocas de dono não aplicadas.</output>
    )}
    {semDonos !== null && (
      <p role="alert" className="m-0 rounded-[20px] bg-alerta-fundo text-alerta px-4 py-3 break-words">Não foi possível carregar de quem é cada conta: {semDonos}</p>
    )}
    {bancos.length === 0 && <p className="m-0 rounded-[20px] bg-cartao px-4 py-6 text-secundario">Nenhum banco conectado.</p>}
    {bancos.length > 0 && (
    <ul aria-label="Bancos conectados" className="m-0 p-0 list-none flex flex-col gap-3">
      {bancos.map(b => {
        const meu = b.pessoa_id === eu.id
        const nome = b.banco ?? 'Banco novo'
        return (
          <li key={b.numero} className="rounded-[20px] bg-cartao px-4 py-4 flex flex-col gap-3 min-w-0">
            <div className="flex flex-col gap-1 items-start">
              <h2 className="m-0 text-[18px] font-semibold break-words">{nome}</h2>
              <Selo b={b} />
              {!meu && <span className="text-[14px] text-secundario break-words">De {nomeDe(b.pessoa_id)}</span>}
              {b.atualizado_em && <span className="text-[14px] text-secundario">Atualizado em {diaEHora(new Date(b.atualizado_em))}</span>}
            </div>
            {b.contas.length > 0 && (
              <ul aria-label={`Contas de ${nome}`} className="m-0 p-0 list-none flex flex-col">
                {b.contas.map(c => (
                  <li key={c.account_uuid} className={LINHA_DA_CONTA}>
                    <span className="flex-1 min-w-0 break-words">{c.nome}</span>
                    {donos && <Dono conta={c} pessoas={pessoas} padrao={b.pessoa_id} ocupado={parado}
                      marcar={pessoa => mudar(b.numero, marcarDono(c.account_uuid, pessoa))} />}
                    {!donos && c.pessoa_id !== b.pessoa_id && <span className="text-[14px] text-secundario break-words">De {nomeDe(c.pessoa_id)}</span>}
                  </li>
                ))}
              </ul>
            )}
            {meu && ofereceParado(b) && (
              <label className="min-h-11 flex items-center justify-between gap-3">
                <span>Sei que está parado</span>
                <input type="checkbox" role="switch" checked={b.parado_aceito} disabled={parado} className="size-5 accent-acento"
                  onChange={e => mudar(b.numero, marcarParado(b.numero, e.target.checked))} />
              </label>
            )}
            {meu && <AtualizarBanco banco={b} desligado={soCopia} aoMudar={relerCalado} aoColetar={aoColetar} />}
            {meu && (
              <div className="flex justify-end">
                <DoisToques rotulo="Desconectar" confirmar="Desconectar?" aviso="Toque em Desconectar de novo para confirmar."
                  disabled={parado} aoConfirmar={() => mudar(b.numero, desconectarBanco(b.numero))} />
              </div>
            )}
            {falha?.numero === b.numero && <p role="alert" className="m-0 text-[14px] text-alerta break-words">{falha.mensagem}</p>}
          </li>
        )
      })}
    </ul>
    )}
    {soltas.length > 0 && (
      <section aria-labelledby="contas-sem-banco" className="rounded-[20px] bg-cartao px-4 py-4 flex flex-col gap-3 min-w-0">
        <h2 id="contas-sem-banco" className="m-0 text-[18px] font-semibold">Contas sem banco</h2>
        <ul className="m-0 p-0 list-none flex flex-col">
          {soltas.map(c => (
            <li key={c.account_uuid} className={LINHA_DA_CONTA}>
              <div className="flex-1 min-w-0">
                <span className="block break-words">{c.nome}</span>
                <span className="block text-[13px] text-secundario break-words">{c.instituicao} · {c.tipo}</span>
              </div>
              <Dono conta={c} pessoas={pessoas} padrao={c.pessoa_do_item} ocupado={parado}
                marcar={pessoa => mudar(SOLTAS, marcarDono(c.account_uuid, pessoa))} />
            </li>
          ))}
        </ul>
        {falha?.numero === SOLTAS && <p role="alert" className="m-0 text-[14px] text-alerta break-words">{falha.mensagem}</p>}
      </section>
    )}
    <ConectarBanco desligado={soCopia} aoMudar={relerCalado} aoColetar={aoColetar} />
    </div>
  )
}
