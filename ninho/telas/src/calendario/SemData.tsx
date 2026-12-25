import { useEffect, useRef, useState, type ReactNode } from 'react'
import { useDados } from '../dados'
import { Esqueleto } from '../Esqueleto'
import { lerPessoas, type Pessoa } from '../pessoas'
import { lerCarimbo, lerDias, lerEtiquetas, lerSemData, type Item, type ItemDoDia, type Mudanca } from './api'
import { Cabecalho } from './Cabecalho'
import { Criar } from './Criar'
import { UmDia } from './Dia'
import { curto, nomeDoDia, proximosSete, somar } from './dias'
import { passa, type De } from './Filtro'
import { useFocoQueFica } from './foco'
import { INICIO } from './Formulario'
import { useLevar } from './levar'
import { classeDia, dizerDia, RostoDoDia } from './Marcas'
import { useMudancas } from './mudancas'
import { BotaoCriar, classeDoMais, NaoLeu } from './pecas'
import { usePuxar } from './puxar'
import { useDiaQueVira, useRelogio } from './relogio'

// A tela Sem data (df-8j22x.23): os afazeres sem dia e, no alto, os próximos sete dias, com as marcas do que têm. Pelos dois
// tracinhos um afazer se arrasta até um deles; quem não arrasta escolhe o dia na folha do item, com um toque nele. Um toque num dos
// sete abre Hoje nele (df-8j22x.43). O que se fez hoje fica nos Feitos, e depois só no dia em que se fez.

async function lerDados() {
  const [{ hoje, itens }, pessoas, etiquetas] = await Promise.all([lerSemData(), lerPessoas(), lerEtiquetas()])
  const { dias } = await lerDias(hoje, somar(hoje, 6))
  return { hoje, itens, pessoas, etiquetas, dias }
}

type DiasProps = Readonly<{ hoje: string; itensDe: (dia: string) => readonly ItemDoDia[]; sobre: string | undefined; ver: (dia: string) => void }>

/** Os próximos sete dias: cada um recebe o que se solta nele, e um toque o abre. */
const ProximosDias = ({ hoje, itensDe, sobre, ver }: DiasProps) => (
  <ul aria-label="Próximos sete dias" className="list-none max-w-[444px] mx-auto mt-2 mb-0 grid grid-cols-7 gap-[3px] rounded-[20px] bg-cartao px-[5px] py-1.5">
    {proximosSete(hoje).map(dia => (
      <li key={dia} data-dia={dia} className="min-w-0 grid">
        <button type="button" aria-label={dizerDia(dia, hoje, itensDe(dia))} aria-current={dia === hoje ? 'date' : undefined} onClick={() => ver(dia)}
          className={`${classeDia} -outline-offset-2 ${dia === sobre ? 'bg-marca' : 'active:bg-ativa'}`}>
          <RostoDoDia deste={dia} hoje={hoje} lidos={itensDe(dia)} escolhido={dia === sobre} nome={nomeDoDia(dia)} />
        </button>
      </li>
    ))}
  </ul>
)

type Props = Readonly<{
  aberta: boolean
  /** O id de quem entrou, e de quem são os itens que se mostram. */
  eu: string; de: De
  /** O botão da conta e o filtro, da casca: ficam no alto de toda tela. */
  conta: ReactNode; filtro: ReactNode
  /** As pessoas da casa, a cada leitura: o filtro as oferece. */
  aoLerPessoas: (pessoas: readonly Pessoa[]) => void
  /** Abre Hoje num dia; null: no de hoje. */
  verDia: (dia: string | null) => void
}>

export function SemData({ aberta, eu, de, conta, filtro, aoLerPessoas, verDia }: Props) {
  const { dia: noAparelho } = useRelogio(aberta)
  const { carga, falha, reler, tentar } = useDados(aberta, lerDados, 'o calendário', lerCarimbo)
  const [criando, setCriando] = useState(false)
  const dados = carga.fase === 'ok' ? carga.valor : null
  const { relerAgora, relerEtiquetas, avisar, falhar, alternar, naTela, estaSaindo, editar, falhas, porCima } = useMudancas({ dados, reler, eu })
  const hoje = dados?.hoje ?? null
  useEffect(() => { if (dados) aoLerPessoas(dados.pessoas) }, [dados, aoLerPessoas])
  useDiaQueVira(aberta, hoje, noAparelho, reler)
  const conteudo = useRef<HTMLDivElement>(null)
  const foco = useFocoQueFica(conteudo, hoje)

  const { levar, levados } = useLevar({ lido: dados, hoje, reler: relerAgora, avisar, falhar })
  const { sobre, tracinhos, fantasma } = usePuxar(levar)

  const aoCriar = (item: Item & Mudanca) => {
    setCriando(false)
    if (hoje) avisar(item.de === null ? 'Criado sem data' : `Criado para ${curto(item.de, hoje)}`, [item.op_id])
    void relerAgora()
  }

  const itens = dados?.itens.filter(i => passa(i, de) && !levados.has(i.id)).map(naTela)
  const faltam = itens?.filter(i => !i.feito).length
  const itensDe = (dia: string) => dados?.dias.find(d => d.dia === dia)?.itens.filter(i => passa(i, de)).map(naTela) ?? []
  const afazeres = faltam === 1 ? 'afazer' : 'afazeres'
  const outro = dados?.pessoas.find(p => p.id === de && p.id !== eu)
  return (
    <div className={classeDoMais}>
      <Cabecalho titulo="Sem data" sub={faltam === undefined ? undefined : `${faltam} ${afazeres}`} filtro={filtro}
        dias={hoje && <ProximosDias hoje={hoje} itensDe={itensDe} sobre={sobre} ver={dia => verDia(dia === hoje ? null : dia)} />} aviso={falhas}>
        {conta}
      </Cabecalho>
      <main className="max-w-[480px] mx-auto px-[18px] pt-1 pb-[110px]">
        <div ref={conteudo} {...foco} className="grid gap-3.5 content-start outline-none">
          <NaoLeu carga={carga} falha={falha} reler={() => void reler()} tentar={tentar} />
          {carga.fase === 'carregando' && <Esqueleto className="rounded-[18px] bg-cartao" />}
          {itens && hoje && dados && (
            <UmDia itens={itens} dia={hoje} hoje={hoje} pessoas={dados.pessoas} vazio="Nada sem data" abrir={editar}
              alternar={alternar} estaSaindo={estaSaindo} puxador={i => !i.feito && tracinhos(i)} />
          )}
        </div>
      </main>
      {dados && <BotaoCriar aoTocar={() => setCriando(true)} />}
      {criando && dados && (
        <Criar dia={dados.hoje} inicio={INICIO} semData dono={outro?.id ?? eu} eu={eu} pessoas={dados.pessoas}
          etiquetas={dados.etiquetas} relerEtiquetas={relerEtiquetas} aoCriar={aoCriar} aoFechar={() => setCriando(false)} />
      )}
      {porCima}
      {fantasma}
    </div>
  )
}
