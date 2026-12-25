import { useEffect, useRef, useState, type ReactNode } from 'react'
import { mensagem, useDados } from '../dados'
import { Esqueleto } from '../Esqueleto'
import { lerPessoas, type Pessoa } from '../pessoas'
import { lerCarimbo, lerDias, lerSemData, mudar, novoId, type Item, type ItemDoDia, type Mudanca } from './api'
import { Cabecalho } from './Cabecalho'
import { Criar } from './Criar'
import { UmDia } from './Dia'
import { curto, nomeDoDia, proximosSete, somar } from './dias'
import { passa, type De } from './Filtro'
import { useFocoQueFica } from './foco'
import { INICIO } from './Formulario'
import { classeDia, dizerDia, RostoDoDia } from './Marcas'
import { ondeFicou, useMudancas } from './mudancas'
import { BotaoCriar, classeDoMais, NaoLeu } from './pecas'
import { usePuxar } from './puxar'
import { useDiaQueVira, useRelogio } from './relogio'

// A tela Sem data (df-8j22x.23): os afazeres sem dia e, no alto, os próximos sete dias, com as marcas do que têm. Pelos dois
// tracinhos um afazer se arrasta até um deles; quem não arrasta escolhe o dia na folha do item, com um toque nele. O que se fez
// hoje fica nos Feitos, e depois só no dia em que se fez.

async function lerDados() {
  const [{ hoje, itens }, pessoas] = await Promise.all([lerSemData(), lerPessoas()])
  const { dias } = await lerDias(hoje, somar(hoje, 6))
  return { hoje, itens, pessoas, dias }
}

type DiasProps = Readonly<{ hoje: string; itensDe: (dia: string) => readonly ItemDoDia[]; sobre: string | undefined }>

/** Os próximos sete dias, cada um à espera do que se solta nele. */
const ProximosDias = ({ hoje, itensDe, sobre }: DiasProps) => (
  <ul aria-label="Próximos sete dias" className="list-none max-w-[444px] mx-auto mt-2 mb-0 grid grid-cols-7 gap-[3px] rounded-[20px] bg-cartao px-[5px] py-1.5">
    {proximosSete(hoje).map(dia => (
      <li key={dia} data-dia={dia} className={`${classeDia} ${dia === sobre ? 'bg-marca' : ''}`}>
        <span className="sr-only">{dizerDia(dia, hoje, itensDe(dia))}</span>
        <span aria-hidden="true" className="contents">
          <RostoDoDia deste={dia} hoje={hoje} lidos={itensDe(dia)} escolhido={dia === sobre} nome={nomeDoDia(dia)} />
        </span>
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
}>

export function SemData({ aberta, eu, de, conta, filtro, aoLerPessoas }: Props) {
  const { dia: noAparelho } = useRelogio(aberta)
  const { carga, falha, reler, tentar } = useDados(aberta, lerDados, 'o calendário', lerCarimbo)
  const [criando, setCriando] = useState(false)
  const [levando, setLevando] = useState<ReadonlySet<string>>(new Set())   // os que se soltaram num dia, até a leitura que já não os traz
  const dados = carga.fase === 'ok' ? carga.valor : null
  const { relerAgora, avisar, falhar, alternar, comMarca, estaSaindo, editar, falhas, porCima } = useMudancas({ dados, reler, eu })
  const hoje = dados?.hoje ?? null
  useEffect(() => { if (dados) aoLerPessoas(dados.pessoas) }, [dados, aoLerPessoas])
  useDiaQueVira(aberta, hoje, noAparelho, reler)
  const conteudo = useRef<HTMLDivElement>(null)
  const foco = useFocoQueFica(conteudo, hoje)

  const levar = (item: ItemDoDia, dia: string) => {
    if (!hoje) return
    const op = novoId()
    falhar(item.id)
    setLevando(l => new Set(l).add(item.id))
    mudar(item.id, { de: dia }, op).then(
      novo => {
        avisar(ondeFicou(novo.de, hoje), [op])
        return relerAgora()
      },
      (e: unknown) => {
        falhar(item.id, `Não foi possível levar “${item.titulo}” para ${curto(dia, hoje)}: ${mensagem(e)}`)
        return relerAgora(true)
      },
    ).finally(() => setLevando(l => new Set([...l].filter(id => id !== item.id))))
  }
  const { sobre, tracinhos, fantasma } = usePuxar(levar)

  const aoCriar = (item: Item & Mudanca) => {
    setCriando(false)
    if (hoje) avisar(item.de === null ? 'Criado sem data' : `Criado para ${curto(item.de, hoje)}`, [item.op_id])
    void relerAgora()
  }

  const itens = dados?.itens.filter(i => passa(i, de) && !levando.has(i.id)).map(comMarca)
  const faltam = itens?.filter(i => !i.feito).length
  const itensDe = (dia: string) => dados?.dias.find(d => d.dia === dia)?.itens.filter(i => passa(i, de)) ?? []
  const outro = dados?.pessoas.find(p => p.id === de && p.id !== eu)
  return (
    <div className={classeDoMais}>
      <Cabecalho titulo="Sem data" sub={faltam === undefined ? undefined : `${faltam} ${faltam === 1 ? 'afazer' : 'afazeres'}`} filtro={filtro}
        dias={hoje && <ProximosDias hoje={hoje} itensDe={itensDe} sobre={sobre} />} aviso={falhas}>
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
        <Criar dia={dados.hoje} inicio={INICIO} semData dono={outro?.id ?? eu} eu={eu} pessoas={dados.pessoas} aoCriar={aoCriar} aoFechar={() => setCriando(false)} />
      )}
      {porCima}
      {fantasma}
    </div>
  )
}
