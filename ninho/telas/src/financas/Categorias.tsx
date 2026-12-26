import { useCallback, useState } from 'react'
import { apagarCategoria, apagarRegra, COPIA, lerEdicoes, salvarCategoria, salvarRegra, type Categoria, type DeQuem, type Regra } from './api'
import { Esqueleto } from '../Esqueleto'
import { AvisoDaCopia } from './AvisoDaCopia'
import { mensagem } from './aplicar'
import { SEM_DONO } from './deQuem'
import { textoEfeito } from './efeito'
import { useLeitura } from './leitura'
import { useVoltar } from '../voltar'
import { useDesfazer } from '../desfazer'

// A parte Categorias do módulo finanças (df-8x0m.23.19.5): o dicionário (subcategoria → categoria → tipo)
// e as regras (padrão na descrição → subcategoria) da pessoa, uma lista por vez, atrás de duas abas no alto
// (df-hncv6: as categorias primeiro, sem descer pelas regras; trocar de aba fecha o formulário aberto na outra),
// cada uma com o seu Adicionar acima da lista,
// para criar, mudar e apagar (apagar não pergunta: a linha some e o aviso oferece Desfazer; o pedido
// só vai ao servidor quando o aviso termina, df-d0b9v). Cada gravação vale na hora no servidor; os
// números só mudam no próximo aplicar, e o aviso "Há edições não aplicadas" (em Transações.tsx)
// aparece por `aoGravar`. Lista vazia é o estado normal da pessoa nova. Com os dados de outra pessoa as listas
// só mostram: nenhuma linha abre e nada se adiciona; as contas sem dono não têm categorias nem regras. Sem resposta
// do servidor também só mostram, com o aviso de quando é a cópia (df-4x4ht.16).

type Campo<T> = { campo: keyof T & string; rotulo: string; opcoes?: string[] }
type Aviso = { resumo: string; aviso: string | null }

const NOVO = '\0novo'
const botao = 'h-11 px-5 rounded-[999px] bg-marca text-texto font-semibold disabled:opacity-40'
const botaoLeve = 'h-11 px-4 rounded-[999px] text-acento font-medium disabled:opacity-40'
const classeLinha = 'w-full min-h-14 px-4 py-2.5 flex flex-col justify-center items-start text-left'

type SecaoProps<T extends Record<string, string>> = Readonly<{
  titulo: string
  adicionar: string
  vazio: string
  itens: T[]
  chave: (item: T) => string
  campos: Campo<T>[]
  novo: T
  /** O texto da linha: o primeiro é o destaque, o segundo a linha de baixo. */
  linha: (item: T) => [string, string]
  salvar: (antiga: string | null, item: T) => Promise<Aviso | null>
  apagando: Apagando
  /** Os dados de outra pessoa, ou a cópia do aparelho: só a lista, e nenhum formulário abre (o que já estava aberto
   * fica, e a gravação que não chega diz ali por quê). */
  soLeitura: boolean
}>

function Secao<T extends Record<string, string>>(p: SecaoProps<T>) {
  const [aberta, setAberta] = useState<string | null>(null)   // a chave da linha aberta, ou NOVO
  useVoltar(aberta !== null, () => setAberta(null))
  const [rascunho, setRascunho] = useState<T>(p.novo)
  const [gravando, setGravando] = useState(false)
  const [erro, setErro] = useState<string | null>(null)
  const [aviso, setAviso] = useState<Aviso | null>(null)
  const apagarLinha = (chave: string) => {
    setAberta(null)
    p.apagando.apagarDepois(chave)
  }
  const itens = p.itens.filter(i => !p.apagando.escondidas.has(p.chave(i)))

  const abrir = (chave: string, item: T) => {
    setAberta(aberta === chave ? null : chave)
    setRascunho(item)
    setErro(null)
    setAviso(null)
    p.apagando.limparRecusa()
  }
  const executar = (pedido: Promise<Aviso | null | void>) => {
    setGravando(true)
    setErro(null)
    pedido.then(
      resultado => { setGravando(false); setAberta(null); setAviso(resultado ?? null) },
      e => { setGravando(false); setErro(mensagem(e)) },
    )
  }
  const completo = p.campos.every(c => rascunho[c.campo].trim() !== '')

  const formulario = (antiga: string | null) => (
    <form className="px-4 pb-4 flex flex-col gap-3"
      onSubmit={e => { e.preventDefault(); if (completo && !gravando) executar(p.salvar(antiga, rascunho)) }}>
      {p.campos.map(c => (
        <label key={c.campo} className="flex flex-col gap-1 text-[14px] text-secundario">
          <span>{c.rotulo}</span>
          {c.opcoes ? (
            <select value={rascunho[c.campo]} disabled={gravando} onChange={e => setRascunho({ ...rascunho, [c.campo]: e.target.value })}
              className="w-full h-11 rounded-[10px] bg-faixa px-3 text-texto">
              {!c.opcoes.includes(rascunho[c.campo]) && <option value={rascunho[c.campo]} disabled>Escolha</option>}
              {c.opcoes.map(o => <option key={o} value={o}>{o}</option>)}
            </select>
          ) : (
            <input value={rascunho[c.campo]} disabled={gravando} onChange={e => setRascunho({ ...rascunho, [c.campo]: e.target.value })}
              className="w-full h-11 rounded-[10px] bg-faixa px-3 text-texto" />
          )}
        </label>
      ))}
      {erro && <p role="alert" className="m-0 text-[14px] text-alerta break-words">{erro}</p>}
      <div className="flex gap-3 flex-wrap">
        <button type="submit" disabled={gravando || !completo} className={botao}>Salvar</button>
        <button type="button" disabled={gravando} onClick={() => setAberta(null)} className={botaoLeve}>Cancelar</button>
        {antiga !== null && (
          <button type="button" disabled={gravando} onClick={() => apagarLinha(antiga)} className="h-11 px-4 rounded-[999px] text-alerta font-medium disabled:opacity-40">Apagar</button>
        )}
      </div>
    </form>
  )

  return (
    <section className="rounded-[20px] bg-cartao py-3 flex flex-col" aria-label={p.titulo}>
      {(!p.soLeitura || aberta === NOVO) && (
        <div className="px-4 pb-3">
          <button type="button" aria-expanded={aberta === NOVO} onClick={() => abrir(NOVO, p.novo)} className={botao}>{p.adicionar}</button>
        </div>
      )}
      {aberta === NOVO && formulario(null)}
      {aviso && (
        <output className="block mx-4 mb-2 rounded-[16px] bg-ativa px-3 py-2">
          {aviso.resumo}
          {aviso.aviso && <span className="block mt-1 text-alerta">{aviso.aviso}</span>}
        </output>
      )}
      {p.apagando.recusa && <p role="alert" className="m-0 mx-4 mb-2 text-[14px] text-alerta break-words">Não foi possível apagar: {p.apagando.recusa}</p>}
      {itens.length === 0 && <p className="m-0 px-4 py-3 text-secundario">{p.vazio}</p>}
      <ul className="m-0 p-0 list-none">
        {itens.map(item => {
          const chave = p.chave(item)
          const [destaque, detalhe] = p.linha(item)
          const texto = (
            <>
              <span className="font-medium break-words max-w-full">{destaque}</span>
              <span className="text-[14px] text-secundario break-words max-w-full">{detalhe}</span>
            </>
          )
          return (
            <li key={chave} className="border-t border-linha">
              {p.soLeitura && aberta !== chave ? <div className={classeLinha}>{texto}</div> : (
                <button type="button" aria-expanded={aberta === chave} onClick={() => abrir(chave, item)} className={classeLinha}>
                  {texto}
                </button>
              )}
              {aberta === chave && formulario(chave)}
            </li>
          )
        })}
      </ul>
    </section>
  )
}

/** O apagar de uma seção com Desfazer (df-d0b9v): a linha some, o aviso oferece Desfazer, e o pedido só vai
 * ao servidor quando o aviso termina; uma recusa devolve a linha. Fica em DaPessoa, acima das seções, porque
 * uma releitura que as remonta (o fim de um Aplicar dentro dos 8 s) não pode trazer a linha de volta. */
function useApagarDepois(oferecer: ReturnType<typeof useDesfazer>['oferecer'], apagado: string,
  apagar: (chave: string) => Promise<unknown>) {
  const [escondidas, setEscondidas] = useState<ReadonlySet<string>>(new Set())
  const [recusa, setRecusa] = useState<string | null>(null)
  const mostrar = (chave: string) => setEscondidas(s => new Set([...s].filter(x => x !== chave)))
  const apagarDepois = (chave: string) => {
    setRecusa(null)
    setEscondidas(s => new Set(s).add(chave))
    oferecer(`${apagado}: ${chave}`, () => mostrar(chave),
      () => apagar(chave).then(() => mostrar(chave), (e: unknown) => { mostrar(chave); setRecusa(mensagem(e)) }))
  }
  return { escondidas, recusa, apagarDepois, limparRecusa: () => setRecusa(null) }
}
type Apagando = ReturnType<typeof useApagarDepois>

type Props = Readonly<{
  /** De quem são as categorias (null: de quem entrou, a única que grava). */
  pessoa: DeQuem
  /** Quantos aplicar terminaram: o dicionário publicado pode ter mudado, relê. */
  aplicados: number
  /** Uma gravação mudou a versão das edições: quem mostra a faixa de pendência relê. */
  aoGravar: () => void
}>

export function Categorias(props: Props) {
  if (props.pessoa === SEM_DONO) {
    return <p className="m-0 rounded-[20px] bg-cartao px-4 py-6 text-secundario">As contas sem dono não têm categorias nem regras: elas usam as de quem for marcado dono no Painel.</p>
  }
  return <DaPessoa {...props} />
}

const ABAS = [{ id: 'categorias', rotulo: 'Categorias' }, { id: 'regras', rotulo: 'Regras' }] as const
type Aba = (typeof ABAS)[number]['id']

function DaPessoa({ pessoa, aplicados, aoGravar }: Props) {
  const [aba, setAba] = useState<Aba>('categorias')
  const { aviso, oferecer } = useDesfazer()
  const ler = useCallback(() => lerEdicoes(pessoa), [pessoa])
  const { carga, carregar, soCopia, lidaEm } = useLeitura(ler, aplicados, COPIA.edicoes(pessoa))
  const soLeitura = pessoa !== null || soCopia
  // Gravou: a faixa de pendência relê e a lista também, sem voltar ao esqueleto.
  const gravou = async <R,>(pedido: Promise<R>) => {
    const resultado = await pedido
    aoGravar()
    await carregar(true)
    return resultado
  }
  const regrasApagando = useApagarDepois(oferecer, 'Regra apagada', chave => gravou(apagarRegra(chave)))
  const categoriasApagando = useApagarDepois(oferecer, 'Categoria apagada', chave => gravou(apagarCategoria(chave)))

  if (carga.fase === 'carregando') return <Esqueleto />
  if (carga.fase === 'erro') {
    return (
      <div role="alert" className="rounded-[20px] bg-cartao px-4 py-6 flex flex-col gap-3 items-start">
        <p className="m-0">Não foi possível carregar as categorias: {carga.mensagem}</p>
        <button type="button" className={botao} onClick={() => carregar(false)}>Tentar de novo</button>
      </div>
    )
  }

  const { categorias, regras, tipos } = carga.valor
  // O número de cada aba é o das linhas à vista: a que espera o fim do aviso de Desfazer não conta.
  const aVista: Record<Aba, number> = {
    categorias: categorias.filter(c => !categoriasApagando.escondidas.has(c.subcategoria)).length,
    regras: regras.filter(r => !regrasApagando.escondidas.has(r.padrao)).length,
  }

  return (
    <div className="flex flex-col gap-3">
      {soCopia && <AvisoDaCopia lidaEm={lidaEm} aoTentar={() => carregar(false)} />}
      <fieldset aria-label="Listas das categorias" className="m-0 p-0 border-0 min-w-0 flex gap-1">
        {ABAS.map(({ id, rotulo }) => (
          <button key={id} type="button" aria-pressed={id === aba} onClick={() => setAba(id)}
            className={`h-11 px-4 rounded-[999px] font-semibold ${id === aba ? 'bg-marca text-texto' : 'text-secundario'}`}>
            {rotulo} <span className="font-medium">{aVista[id]}</span>
          </button>
        ))}
      </fieldset>
      {aba === 'regras' && <Secao<Regra>
        titulo="Regras" adicionar="Adicionar regra" vazio="Nenhuma regra ainda."
        itens={regras} chave={r => r.padrao} novo={{ padrao: '', subcategoria: '' }}
        campos={[
          { campo: 'padrao', rotulo: 'Padrão na descrição' },
          { campo: 'subcategoria', rotulo: 'Subcategoria', opcoes: categorias.map(c => c.subcategoria) },
        ]}
        linha={r => [r.padrao, r.subcategoria]}
        salvar={(antigo, r) => gravou(salvarRegra(antigo, r)).then(({ efeito }) => (efeito ? textoEfeito(efeito, r.subcategoria) : null))}
        apagando={regrasApagando} soLeitura={soLeitura}
      />}
      {aba === 'categorias' && <Secao<Categoria>
        titulo="Dicionário de categorias" adicionar="Adicionar categoria" vazio="Nenhuma categoria ainda."
        itens={categorias} chave={c => c.subcategoria} novo={{ subcategoria: '', categoria: '', tipo: '' }}
        campos={[
          { campo: 'subcategoria', rotulo: 'Subcategoria' },
          { campo: 'categoria', rotulo: 'Categoria' },
          { campo: 'tipo', rotulo: 'Tipo', opcoes: tipos },
        ]}
        linha={c => [c.subcategoria, `${c.categoria} · ${c.tipo}`]}
        salvar={(antiga, c) => gravou(salvarCategoria(antiga, c)).then(() => null)}
        apagando={categoriasApagando} soLeitura={soLeitura}
      />}
      {aviso}
    </div>
  )
}
