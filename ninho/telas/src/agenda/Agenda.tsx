import { useState } from 'react'
import {
  agruparPorDia, aviso, copiadoEm, filtrar, filtros, janela, lerEventos, marcas, quemE, semEventos, tituloDe, tituloDoDia, TODOS,
  type Agenda as Resposta, type Dia, type EventoDoDia,
} from './api'
import { lerPessoas, type Pessoa } from '../pessoas'
import { useDados } from '../dados'
import { Logo } from '../Logo'

// A tela do módulo agenda (df-8x0m.23.21.6), para a tela de um iPhone, no molde da Lista: os próximos
// dias com evento, cada um com a hora (ou "dia inteiro"), o título e de quem é, e um filtro de uma
// escolha no alto: Todos, Em conjunto ou uma pessoa. Só leitura: o Google é o dono dos eventos e esta
// tela não cria, muda nem apaga nenhum. Os dois veem tudo (os eventos pessoais do outro também). O dia
// de um evento é o do aparelho (src/agenda/api.ts), e a lista é lida ao abrir a tela e de novo cada
// vez que ela ou a página volta a aparecer (src/dados.ts).

type Dados = { agenda: Resposta; pessoas: Pessoa[]; hoje: string; ultimo: string }
type Props = Readonly<{ aberta: boolean }>

// Uma função do módulo, estável: a releitura da tela depende dela. O dia de hoje é o de quando se lê.
const lerDados = (): Promise<Dados> => {
  const { primeiro, ultimo, de, ate } = janela(new Date())
  return Promise.all([lerEventos(de, ate), lerPessoas()])
    .then(([agenda, pessoas]) => ({ agenda, pessoas, hoje: primeiro, ultimo }))
}

const classeBotao = 'h-11 px-5 rounded-[999px] bg-marca text-texto font-semibold shrink-0 disabled:opacity-40'
const classeCartao = 'm-0 rounded-[20px] bg-cartao px-4 py-6 text-secundario'

// As marcas ficam fora da árvore de acessibilidade: o nome de quem é já está escrito ao lado.
function Marcas({ chave, pessoas }: Readonly<{ chave: string; pessoas: readonly Pessoa[] }>) {
  const lista = marcas(chave, pessoas)
  if (lista.length === 0) return null
  return (
    <span aria-hidden="true" className="flex gap-0.5 shrink-0">
      {lista.map(m => (
        <span key={m.id} style={{ backgroundColor: m.cor }}
          className="w-6 h-6 rounded-[999px] flex items-center justify-center text-[12px] font-semibold text-texto">
          {m.inicial}
        </span>
      ))}
    </span>
  )
}

function Linha({ item, pessoas }: Readonly<{ item: EventoDoDia; pessoas: readonly Pessoa[] }>) {
  const { evento, quando } = item
  const dono = quemE(evento.de_quem, pessoas)
  return (
    <li className="flex gap-3 px-4 py-3 min-h-14 border-b border-linha last:border-b-0">
      <span className="w-[5.5rem] shrink-0 text-secundario">{quando}</span>
      <Marcas chave={evento.de_quem} pessoas={pessoas} />
      <span className="flex-1 min-w-0">
        <span className="block font-semibold break-words">{tituloDe(evento)}</span>
        {evento.local && <span className="block text-[14px] text-secundario break-words">{evento.local}</span>}
        {dono && <span className="block text-[13px] text-secundario break-words">{dono}</span>}
      </span>
    </li>
  )
}

function DiaDeEventos({ dia, hoje, pessoas }: Readonly<{ dia: Dia; hoje: string; pessoas: readonly Pessoa[] }>) {
  const titulo = tituloDoDia(dia.dia, hoje)
  return (
    <section aria-label={titulo} className="flex flex-col gap-2">
      <h2 className="m-0 pt-2 text-[16px] font-semibold text-acento">{titulo}</h2>
      <ul className="m-0 p-0 list-none rounded-[20px] bg-cartao overflow-hidden">
        {dia.eventos.map(i => <Linha key={`${i.evento.fonte}|${i.evento.id}`} item={i} pessoas={pessoas} />)}
      </ul>
    </section>
  )
}

function Eventos({ dados, escolha }: Readonly<{ dados: Dados; escolha: string }>) {
  const { agenda, pessoas, hoje, ultimo } = dados
  if (agenda.sem_conta) {
    return (
      <p className={classeCartao}>
        Ainda não há conta do Google ligada à agenda. Ela é ligada no servidor da casa, não por aqui.
      </p>
    )
  }
  const dias = agruparPorDia(filtrar(agenda.eventos, escolha), hoje, ultimo)
  const texto = aviso(agenda, pessoas, copiadoEm(agenda.copiado_em))
  return (
    <>
      {texto && <p className="m-0 rounded-[20px] bg-ativa px-4 py-3 text-[14px] text-texto break-words">{texto}</p>}
      {dias.length === 0 && <p className={classeCartao}>{semEventos(escolha, pessoas)}</p>}
      {dias.map(d => <DiaDeEventos key={d.dia} dia={d} hoje={hoje} pessoas={pessoas} />)}
    </>
  )
}

export function Agenda({ aberta }: Props) {
  const { carga, falha, tentar } = useDados(aberta, lerDados, 'a agenda')
  const [escolha, setEscolha] = useState(TODOS)
  const dados = carga.fase === 'ok' ? carga.valor : null
  // Uma pessoa que saiu da casa deixa o filtro dela sem evento: volta a Todos em vez de ficar vazio.
  const escolhas = filtros(dados?.pessoas ?? [])
  const atual = escolhas.some(f => f.chave === escolha) ? escolha : TODOS

  return (
    <div className="min-h-dvh bg-fundo font-sans text-[16px] text-texto">
      <header className="sticky top-0 z-10 bg-fundo pt-[max(12px,env(safe-area-inset-top))] pb-3 px-4">
        <div className="max-w-[480px] mx-auto flex flex-col gap-2">
          <div className="flex items-center justify-between gap-3">
            <h1 className="m-0 font-titulo text-[30px] leading-tight font-bold text-acento">Agenda</h1>
            <Logo />
          </div>
          {dados && !dados.agenda.sem_conta && (
            <fieldset aria-label="De quem" className="m-0 p-0 border-0 min-w-0">
              <div className="flex flex-wrap gap-2">
                {escolhas.map(f => (
                  <button key={f.chave} type="button" aria-pressed={f.chave === atual} onClick={() => setEscolha(f.chave)}
                    className={`h-11 px-4 rounded-[999px] font-semibold max-w-full flex items-center gap-2 ${f.chave === atual ? 'bg-marca text-texto' : 'bg-cartao text-secundario'}`}>
                    <Marcas chave={f.chave} pessoas={dados.pessoas} />
                    <span className="truncate">{f.rotulo}</span>
                  </button>
                ))}
              </div>
            </fieldset>
          )}
        </div>
      </header>

      <main className="max-w-[480px] mx-auto px-4 pb-[max(24px,env(safe-area-inset-bottom))] flex flex-col gap-3">
        {falha && <p role="alert" className="m-0 rounded-[20px] bg-alerta-fundo px-4 py-3 text-alerta break-words">{falha}</p>}

        <section className="flex flex-col gap-3" aria-label="Eventos">
          {carga.fase === 'carregando' && <output className={`block ${classeCartao}`}>Carregando…</output>}
          {carga.fase === 'erro' && (
            <div className="rounded-[20px] bg-cartao px-4 py-6 flex flex-col gap-3 items-start">
              <p className="m-0 break-words">Não foi possível carregar a agenda: {carga.mensagem}</p>
              <button type="button" className={classeBotao} onClick={tentar}>
                Tentar de novo
              </button>
            </div>
          )}
          {dados && <Eventos dados={dados} escolha={atual} />}
        </section>
      </main>
    </div>
  )
}
