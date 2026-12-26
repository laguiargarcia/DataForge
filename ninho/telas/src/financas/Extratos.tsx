import { type ChangeEvent, useCallback, useContext, useEffect, useRef, useState } from 'react'
import { Esqueleto } from '../Esqueleto'
import { andamentoExtrato, COPIA, enviarPdf, lerExtratos, pedirJobExtrato, type ExtratoGuardado } from './api'
import { Aplicador, guardaLocal, mensagem, textoSemContato, type Fim } from './aplicar'
import { AvisoDaCopia } from './AvisoDaCopia'
import { DonoDaCopia, lerGuardando, useRede, type Lida } from './leitura'
import { enviarExtrato, jobDe, rotuloGuardado, textoEnvio, textoJob, type Envio, type Job } from './extratosLogica'

// A parte Extratos do módulo finanças (df-8x0m.23.19.9): a pessoa envia o PDF do extrato da conta
// corrente, vê os que já enviou e o andamento do job `refazer` (o do Aplicar), que refaz o veredito da Conferência. O
// andamento do job é o do Aplicar
// (`aplicar.ts::Aplicador`): o id da execução fica guardado, e a página recarregada volta a segui-la.
// Para a Conferência: um job que termina chama `aoTerminar`, e ela relê. Sem resposta do servidor a parte só mostra a
// lista, com o aviso de quando é a cópia: o envio e o pedido do job ficam desligados (df-4x4ht.16).

type Carga = { fase: 'carregando' } | { fase: 'erro'; mensagem: string }
  | { fase: 'ok'; valor: ExtratoGuardado[]; daCopia: boolean; lidaEm: string }

const botao = 'h-11 px-5 rounded-[999px] bg-marca text-texto font-semibold shrink-0 disabled:opacity-40'

type Props = Readonly<{
  /** O job refazer acabou (com ou sem sucesso): as tabelas da conferência podem ter mudado. */
  aoTerminar: () => void
}>

export function Extratos({ aoTerminar }: Props) {
  const [lista, setLista] = useState<Carga>({ fase: 'carregando' })
  const [envio, setEnvio] = useState<Envio | null>(null)
  const [job, setJob] = useState<Job | null>(null)
  const [semContato, setSemContato] = useState<string | null>(null)
  const [aviso, setAviso] = useState<string | null>(null)   // o pedido do job de novo que não começou
  const seletor = useRef<HTMLInputElement>(null)
  const emEnvio = useRef(false)
  const leitura = useRef(0)
  const [aplicador] = useState(() => new Aplicador({ pedirAplicar: pedirJobExtrato, andamento: andamentoExtrato },
    guardaLocal('ninho.extrato.run_id'), {
      aoMudar: e => { setJob(jobDe(e)); setSemContato(null) },
      aoPerderContato: e => setSemContato(textoSemContato(e).replace('O aplicar segue', 'O job segue')),
    }))

  // Sem resposta do servidor, a lista é a da cópia de quem entrou (src/financas/leitura.ts). `mudou`: a leitura
  // fecha um envio ou um job, que a cópia não tem. Daí em diante, nesta tela aberta, cair na cópia é a releitura que
  // falhou (no "Tentar de novo" também), até o servidor responder uma: daí a cópia tem o envio, e uma releitura
  // pode mostrá-la. `deFundo`: a releitura que ninguém pediu (a rede voltou) ou a do aviso da cópia, que falha
  // calada e deixa a lista que estava na tela, a não ser que tome o lugar da que fecharia um envio: essa falha
  // aparece. A resposta que chega depois de a cópia ir para a tela toma o lugar dela.
  const dono = useContext(DonoDaCopia)
  const aposMudar = useRef(false)
  const carregar = useCallback((mudou: boolean, deFundo = false) => {
    const minha = ++leitura.current
    if (mudou) aposMudar.current = true
    const falhou = (e: unknown) => {
      if (minha !== leitura.current) return
      const calada = deFundo && !aposMudar.current
      setLista(atual => (calada && atual.fase === 'ok' ? atual : { fase: 'erro', mensagem: mensagem(e) }))
    }
    const mostrar = (lida: Lida<ExtratoGuardado[]>) => {
      if (minha !== leitura.current) return
      if (!lida.daCopia) aposMudar.current = false
      setLista({ fase: 'ok', valor: lida.valor, daCopia: lida.daCopia, lidaEm: lida.lidaEm })
    }
    return lerGuardando(dono, COPIA.extratos, lerExtratos, undefined, mostrar).then(
      lida => {
        if (lida.daCopia && aposMudar.current) falhou(lida.erro)
        else mostrar(lida)
      },
      falhou,
    )
  }, [dono])
  // Ao abrir, e de novo, em segundo plano, quando a rede volta.
  const { semRede, voltas } = useRede()
  const voltasLidas = useRef(voltas)
  useEffect(() => {
    void carregar(false, voltasLidas.current !== voltas)
    voltasLidas.current = voltas
  }, [carregar, voltas])
  const soCopia = semRede || (lista.fase === 'ok' && lista.daCopia)
  const tentar = () => { setLista({ fase: 'carregando' }); void carregar(false) }

  const acompanhar = useCallback((seguindo: Promise<Fim> | null) => {
    if (!seguindo) return   // um job já está sendo seguido: o toque não pede outro
    setAviso(null)
    setJob({ fase: 'rodando', estado: 'pending' })
    seguindo
      .then(async fim => {
        if (fim.tipo === 'parada') return
        if (fim.tipo === 'naoComecou') { setJob(null); setAviso(`O job refazer não começou: ${mensagem(fim.erro)}`); return }
        if (fim.tipo === 'esquecida') { setJob(null); return }
        await carregar(true)
        aoTerminar()
      })
      .catch((e: unknown) => setAviso(`Erro na tela ao acompanhar o job: ${mensagem(e)}`))
  }, [carregar, aoTerminar])
  // A página aberta com um job guardado volta a segui-lo; ao sair, ninguém fica acompanhando por trás.
  useEffect(() => {
    acompanhar(aplicador.retomar())
    return () => aplicador.parar()
  }, [aplicador, acompanhar])

  const escolher = async (evento: ChangeEvent<HTMLInputElement>) => {
    const arquivo = evento.target.files?.[0]
    evento.target.value = ''   // escolher o mesmo arquivo de novo também dispara
    if (!arquivo || emEnvio.current) return
    emEnvio.current = true
    setEnvio({ fase: 'enviando' })
    setJob(null)
    setAviso(null)
    const resultado = await enviarExtrato(arquivo, arquivo.name, enviarPdf)
    emEnvio.current = false
    setEnvio(resultado)
    if (resultado.fase !== 'recusado' && resultado.fase !== 'erro') void carregar(true)   // aceito ou guardado: o PDF está na lista
    if (resultado.fase === 'aceito') acompanhar(aplicador.seguirPedida(resultado.execucao.run_id))
  }

  const enviando = envio?.fase === 'enviando'
  const rodando = job?.fase === 'rodando'
  const semJob = envio?.fase === 'guardado' && !rodando && job === null   // 502: o PDF ficou, o job não foi pedido
  const problema = envio?.fase === 'recusado' || envio?.fase === 'erro' || envio?.fase === 'guardado'

  return (
    <div className="contents">
      {soCopia && lista.fase === 'ok' && <AvisoDaCopia lidaEm={lista.lidaEm} aoTentar={() => carregar(false, true)} />}
      <section className="rounded-[20px] bg-cartao px-4 py-4 flex flex-col gap-3" aria-label="Enviar extrato">
        <input ref={seletor} type="file" accept="application/pdf" hidden tabIndex={-1} onChange={escolher} aria-label="Arquivo PDF do extrato" />
        <button type="button" className={`${botao} self-start`} disabled={enviando || soCopia} onClick={() => seletor.current?.click()}>
          {enviando ? 'Enviando…' : 'Escolher PDF'}
        </button>
      </section>

      {enviando && <output className="block rounded-[20px] bg-ativa px-4 py-3">{textoEnvio(envio)}</output>}
      {envio && !enviando && (problema
        ? <p role="alert" className="m-0 rounded-[20px] bg-alerta-fundo px-4 py-3 text-alerta break-words">{textoEnvio(envio)}</p>
        : (
          <output className="block rounded-[20px] bg-ativa px-4 py-3 break-words">
            <span className="font-medium">{textoEnvio(envio)}</span>
            {envio.fase === 'aceito' && <span className="block text-secundario">Guardado como {envio.arquivo}.</span>}
          </output>
        ))}
      {job && (job.fase === 'falhou'
        ? <p role="alert" className="m-0 rounded-[20px] bg-alerta-fundo px-4 py-3 text-alerta break-words">{textoJob(job)}</p>
        : <output className="block rounded-[20px] bg-ativa px-4 py-3 break-words">{semContato ?? textoJob(job)}</output>)}
      {(semJob || aviso) && (
        <div role={aviso ? 'alert' : undefined} className="rounded-[20px] bg-cartao px-4 py-3 flex items-center justify-end gap-3">
          {aviso && <p className="m-0 flex-1 min-w-0 break-words">{aviso}</p>}
          <button type="button" className={botao} disabled={soCopia} onClick={() => acompanhar(aplicador.iniciar())}>Pedir o job</button>
        </div>
      )}

      <section className="rounded-[20px] bg-cartao overflow-hidden" aria-label="Extratos enviados">
        {lista.fase === 'carregando' && <Esqueleto className="" />}
        {lista.fase === 'erro' && (
          <div className="px-4 py-6 flex flex-col gap-3 items-start">
            <p className="m-0 break-words">Não foi possível carregar os extratos: {lista.mensagem}</p>
            <button type="button" className={botao} onClick={tentar}>Tentar de novo</button>
          </div>
        )}
        {lista.fase === 'ok' && lista.valor.length === 0 && <p className="m-0 px-4 py-6 text-secundario">Nenhum extrato enviado ainda.</p>}
        {lista.fase === 'ok' && lista.valor.length > 0 && (
          <ul className="m-0 p-0 list-none">
            {lista.valor.map(g => {
              const { periodo, detalhe } = rotuloGuardado(g)
              return (
                <li key={g.arquivo} className="px-4 py-3 border-t border-linha first:border-t-0 flex flex-col gap-1 min-w-0">
                  <span className="font-semibold">{periodo}</span>
                  <span className="text-[14px] text-secundario break-words">{detalhe}</span>
                </li>
              )
            })}
          </ul>
        )}
      </section>
    </div>
  )
}
