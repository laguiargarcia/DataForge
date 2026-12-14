import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  agruparPorDia, aviso, copiadoEm, marcas, CONJUNTO, DIA_INTEIRO, CONTINUA, diaLocal, diasDoEvento, filtrar, filtros, janela, lerEventos,
  quemE, semEventos, somarDias, TODOS, tituloDe, tituloDoDia, type Evento,
} from './api'

// Nada aqui depende do fuso da máquina nem do dia de hoje: as datas com hora saem de instantes feitos
// com o calendário do aparelho (new Date(ano, mês, dia, hora)) e chegam à tela escritas num offset que
// nunca é o do aparelho (cinco horas além), como faz uma agenda em outro fuso. Assim o dia e a hora do
// texto diferem dos do aparelho em qualquer máquina, também na de CI, que roda em UTC: uma tela que
// lesse o texto em vez do instante falha aqui.

const resposta = (status: number, corpo?: unknown) =>
  new Response(corpo === undefined ? null : JSON.stringify(corpo), { status })

function falso(...respostas: Response[]) {
  const f = vi.fn(async (_url: string, _opcoes?: RequestInit) => respostas.shift()!)
  vi.stubGlobal('fetch', f)
  return f
}

afterEach(() => vi.unstubAllGlobals())

const evento = (mudancas: Partial<Evento> = {}): Evento => ({
  fonte: 'agenda-falsa', id: 'e1', titulo: 'Dentista', inicio: '2026-12-10', fim: '2026-12-11', dia_inteiro: true,
  local: '', de_quem: CONJUNTO, ...mudancas,
})

type Quando = [ano: number, mes: number, dia: number, hora: number]
const DOIS = (n: number) => String(Math.trunc(Math.abs(n))).padStart(2, '0')

/** O instante local (mês de 1 a 12) escrito como o Google escreve, num offset a `desvio` minutos do do aparelho. */
function escrito([a, m, d, h]: Quando, desvio: number): string {
  const instante = new Date(a, m - 1, d, h)
  const doAparelho = -instante.getTimezoneOffset()
  // Offsets válidos vão até +14:00: perto desse teto o texto fica cinco horas aquém em vez de além.
  const offset = doAparelho + desvio > 14 * 60 ? doAparelho - desvio : doAparelho + desvio
  const relogio = new Date(instante.getTime() + offset * 60_000).toISOString().slice(0, 19)
  return `${relogio}${offset < 0 ? '-' : '+'}${DOIS(offset / 60)}:${DOIS(offset % 60)}`
}

/** Um evento com hora, do instante local até o outro, escrito a cinco horas do offset do aparelho. */
const comHora = (id: string, de: Quando, ate: Quando, desvio = 300): Evento =>
  evento({ id, titulo: id, inicio: escrito(de, desvio), fim: escrito(ate, desvio), dia_inteiro: false })

describe('api da agenda', () => {
  it('lê a faixa pedida, relativo à página', async () => {
    const corpo = { eventos: [evento()], copiado_em: null, desatualizada: false, reautorizar: [], sem_conta: false }
    const f = falso(resposta(200, corpo))
    expect(await lerEventos('2026-12-09', '2027-01-10')).toEqual(corpo)
    expect(f.mock.calls[0]).toEqual(['api/agenda/eventos?de=2026-12-09&ate=2027-01-10', { method: 'GET' }])
  })

  it('a recusa traz a mensagem do servidor', async () => {
    falso(resposta(422, { detail: 'a data deve ser AAAA-MM-DD' }))
    await expect(lerEventos('ontem', '2027-01-10')).rejects.toThrow('a data deve ser AAAA-MM-DD')
  })

  it('sem mensagem do servidor, diz o status', async () => {
    falso(new Response('<html>', { status: 503 }))
    await expect(lerEventos('2026-12-09', '2027-01-10')).rejects.toThrow('HTTP 503')
  })
})

describe('dias do calendário', () => {
  it('o dia local usa as partes locais, com zeros à esquerda', () => {
    expect(diaLocal(new Date(2026, 0, 5, 23, 59))).toBe('2026-01-05')
    expect(diaLocal(new Date(2026, 0, 5, 0, 1))).toBe('2026-01-05')
  })

  it('soma dias atravessando mês e ano, para a frente e para trás', () => {
    expect(somarDias('2026-12-31', 1)).toBe('2027-01-01')
    expect(somarDias('2026-03-01', -1)).toBe('2026-02-28')
    expect(somarDias('2028-02-28', 1)).toBe('2028-02-29')
  })

  it('a janela pedida tem um dia de margem em cada ponta dos 30 dias mostrados', () => {
    expect(janela(new Date(2026, 11, 10, 23, 30))).toEqual(
      { primeiro: '2026-12-10', ultimo: '2027-01-09', de: '2026-12-09', ate: '2027-01-10' })
  })

  it('à noite, hoje continua sendo o dia local e não o de UTC', () => {
    expect(janela(new Date(2026, 5, 15, 22, 30)).primeiro).toBe('2026-06-15')
    expect(janela(new Date(2026, 5, 15, 0, 30)).primeiro).toBe('2026-06-15')
  })
})

describe('diasDoEvento', () => {
  const todos = ['0000-01-01', '9999-12-31'] as const

  it('um dia inteiro é o dia escrito, não o anterior', () => {
    expect(diasDoEvento(evento(), ...todos)).toEqual(['2026-12-10'])
  })

  it('um dia inteiro de vários dias toca cada um, sem o dia do fim', () => {
    expect(diasDoEvento(evento({ inicio: '2026-12-30', fim: '2027-01-02' }), ...todos))
      .toEqual(['2026-12-30', '2026-12-31', '2027-01-01'])
  })

  it('um dia inteiro com fim ilegível ou antes do início fica no dia do início', () => {
    expect(diasDoEvento(evento({ fim: '' }), ...todos)).toEqual(['2026-12-10'])
    expect(diasDoEvento(evento({ fim: '2026-12-01' }), ...todos)).toEqual(['2026-12-10'])
  })

  it('um evento com hora cai no dia do instante no aparelho, mesmo escrito em outro fuso', () => {
    expect(diasDoEvento(comHora('a', [2026, 12, 10, 22], [2026, 12, 10, 23]), ...todos)).toEqual(['2026-12-10'])
    expect(diasDoEvento(comHora('b', [2026, 12, 10, 0], [2026, 12, 10, 1]), ...todos)).toEqual(['2026-12-10'])
  })

  it('um fim à meia-noite em ponto não toca o dia seguinte; passando dela, toca', () => {
    expect(diasDoEvento(comHora('a', [2026, 12, 10, 20], [2026, 12, 11, 0]), ...todos)).toEqual(['2026-12-10'])
    expect(diasDoEvento(comHora('b', [2026, 12, 10, 22], [2026, 12, 11, 2]), ...todos)).toEqual(['2026-12-10', '2026-12-11'])
  })

  it('sem fim legível, fica no dia do início; sem início legível, não toca dia nenhum', () => {
    expect(diasDoEvento(evento({ dia_inteiro: false, inicio: new Date(2026, 11, 10, 9).toISOString(), fim: 'xx' }), ...todos))
      .toEqual(['2026-12-10'])
    expect(diasDoEvento(evento({ dia_inteiro: false, inicio: 'xx' }), ...todos)).toEqual([])
    expect(diasDoEvento(evento({ inicio: 'xx' }), ...todos)).toEqual([])
  })

  it('só devolve os dias entre os limites, mesmo para um evento de anos', () => {
    const longo = evento({ inicio: '2020-01-01', fim: '9999-01-01' })
    expect(diasDoEvento(longo, '2026-12-10', '2026-12-12')).toEqual(['2026-12-10', '2026-12-11', '2026-12-12'])
  })
})

describe('agruparPorDia', () => {
  const [primeiro, ultimo] = ['2026-12-10', '2027-01-09']

  it('agrupa por dia, em ordem de dia, só com os dias que têm evento', () => {
    const dias = agruparPorDia([
      evento({ id: 'c', inicio: '2026-12-20', fim: '2026-12-21' }),
      evento({ id: 'a', inicio: '2026-12-11', fim: '2026-12-12' }),
    ], primeiro, ultimo)
    expect(dias.map(d => [d.dia, d.eventos.map(e => e.evento.id)])).toEqual([['2026-12-11', ['a']], ['2026-12-20', ['c']]])
  })

  it('dentro do dia: o dia inteiro primeiro, depois pelo instante, e a hora é a do aparelho', () => {
    const [dia] = agruparPorDia([
      comHora('tarde', [2026, 12, 10, 15], [2026, 12, 10, 16]),
      evento({ id: 'inteiro', titulo: 'Feriado' }),
      comHora('cedo', [2026, 12, 10, 8], [2026, 12, 10, 9]),
    ], primeiro, ultimo)
    expect(dia.eventos.map(e => [e.evento.id, e.quando])).toEqual([['inteiro', DIA_INTEIRO], ['cedo', '08:00'], ['tarde', '15:00']])
  })

  it('ordena pelo instante, não pela ordem em que vieram nem pelo texto de uma agenda em outro fuso', () => {
    // Pelo texto, 'depois' (escrito no offset do aparelho) viria antes de 'antes' (escrito cinco horas além).
    const [dia] = agruparPorDia([
      comHora('depois', [2026, 12, 10, 12], [2026, 12, 10, 13], 0),
      comHora('antes', [2026, 12, 10, 9], [2026, 12, 10, 10]),
    ], primeiro, ultimo)
    expect(dia.eventos.map(e => e.evento.id)).toEqual(['antes', 'depois'])
  })

  it('empatados, ordena pelo título', () => {
    const [dia] = agruparPorDia([evento({ id: '1', titulo: 'Zé' }), evento({ id: '2', titulo: 'Ana' })], primeiro, ultimo)
    expect(dia.eventos.map(e => e.evento.titulo)).toEqual(['Ana', 'Zé'])
  })

  it('um evento de vários dias aparece em cada dia que toca; nos seguintes, com hora, "continua"', () => {
    const dias = agruparPorDia([comHora('viagem', [2026, 12, 10, 22], [2026, 12, 12, 8])], primeiro, ultimo)
    expect(dias.map(d => [d.dia, d.eventos[0].quando])).toEqual(
      [['2026-12-10', '22:00'], ['2026-12-11', CONTINUA], ['2026-12-12', CONTINUA]])
  })

  it('deixa de fora o que a margem trouxe: o dia antes do primeiro e o depois do último', () => {
    const dias = agruparPorDia([
      evento({ id: 'ontem', inicio: '2026-12-09', fim: '2026-12-10' }),
      evento({ id: 'ultimo', inicio: '2027-01-09', fim: '2027-01-10' }),
      evento({ id: 'depois', inicio: '2027-01-10', fim: '2027-01-11' }),
    ], primeiro, ultimo)
    expect(dias.map(d => d.eventos[0].evento.id)).toEqual(['ultimo'])
  })

  it('um evento que entra pela margem e segue dentro dos dias aparece nos dias de dentro', () => {
    const dias = agruparPorDia([evento({ inicio: '2026-12-08', fim: '2026-12-12' })], primeiro, ultimo)
    expect(dias.map(d => d.dia)).toEqual(['2026-12-10', '2026-12-11'])
  })

  it('o evento de uma agenda em outro fuso às 22h locais fica no dia local, não no seguinte do texto', () => {
    const noite = comHora('noite', [2026, 12, 10, 22], [2026, 12, 10, 23])
    expect(agruparPorDia([noite], primeiro, ultimo).map(d => d.dia)).toEqual(['2026-12-10'])
  })

  it('o mesmo id em duas fontes são dois eventos', () => {
    const [dia] = agruparPorDia([evento({ fonte: 'x', titulo: 'A' }), evento({ fonte: 'y', titulo: 'B' })], primeiro, ultimo)
    expect(dia.eventos).toHaveLength(2)
  })

  it('sem eventos, nenhum dia', () => {
    expect(agruparPorDia([], primeiro, ultimo)).toEqual([])
  })
})

describe('filtro e marca de quem é', () => {
  const pessoas = [{ id: 'id-ana', nome: 'ana' }, { id: 'id-beto', nome: 'beto' }]
  const todos = [
    evento({ id: 'a', de_quem: 'id-ana' }), evento({ id: 'b', de_quem: 'id-beto' }),
    evento({ id: 'c', de_quem: CONJUNTO }), evento({ id: 'd', de_quem: 'id-sumiu' }),
  ]

  it('as escolhas: Todos, Em conjunto e uma por pessoa, na ordem do servidor', () => {
    expect(filtros(pessoas)).toEqual([
      { chave: TODOS, rotulo: 'Todos' }, { chave: CONJUNTO, rotulo: 'Em conjunto' },
      { chave: 'id-ana', rotulo: 'ana' }, { chave: 'id-beto', rotulo: 'beto' }])
    expect(filtros([]).map(f => f.rotulo)).toEqual(['Todos', 'Em conjunto'])
  })

  it('cada pessoa tem a sua cor, pela ordem da casa, sempre com a inicial; o conjunto leva as de todos', () => {
    const casa = [...pessoas, { id: 'id-cid', nome: ' Íris' }]
    expect(marcas('id-ana', casa)).toEqual([{ id: 'id-ana', inicial: 'A', cor: '#99b2d9' }])
    expect(marcas('id-cid', casa)).toEqual([{ id: 'id-cid', inicial: 'Í', cor: '#f2c6c2' }])
    expect(marcas(CONJUNTO, casa).map(m => [m.inicial, m.cor])).toEqual([['A', '#99b2d9'], ['B', '#addcaa'], ['Í', '#f2c6c2']])
    expect(marcas(TODOS, casa)).toEqual([])
    expect(marcas('id-sumiu', casa)).toEqual([])
  })

  it('Todos deixa passar tudo, também o de um id que não é de ninguém conhecido', () => {
    expect(filtrar(todos, TODOS).map(e => e.id)).toEqual(['a', 'b', 'c', 'd'])
  })

  it('uma pessoa ou o conjunto ficam só com o que é deles', () => {
    expect(filtrar(todos, 'id-ana').map(e => e.id)).toEqual(['a'])
    expect(filtrar(todos, CONJUNTO).map(e => e.id)).toEqual(['c'])
    expect(filtrar(todos, 'id-sumiu').map(e => e.id)).toEqual(['d'])
  })

  it('a marca é o nome da pessoa ou "Em conjunto"; de um id desconhecido, nenhuma', () => {
    expect(quemE('id-beto', pessoas)).toBe('beto')
    expect(quemE(CONJUNTO, pessoas)).toBe('Em conjunto')
    expect(quemE('id-sumiu', pessoas)).toBeNull()
  })

  it('o aviso de nenhum evento diz de quem é a escolha vazia', () => {
    expect(semEventos(TODOS, pessoas)).toBe('Nenhum evento nos próximos dias. Os eventos são marcados na agenda do Google.')
    expect(semEventos(CONJUNTO, pessoas)).toBe('Nenhum evento em conjunto nos próximos dias. Os eventos são marcados na agenda do Google.')
    expect(semEventos('id-beto', pessoas)).toBe('Nenhum evento de beto nos próximos dias. Os eventos são marcados na agenda do Google.')
  })
})

describe('textos', () => {
  it('um título vazio ou só de espaços é "Ocupado"', () => {
    expect(tituloDe(evento({ titulo: '' }))).toBe('Ocupado')
    expect(tituloDe(evento({ titulo: '  ' }))).toBe('Ocupado')
    expect(tituloDe(evento({ titulo: 'Dentista' }))).toBe('Dentista')
  })

  it('o cabeçalho do dia diz Hoje e Amanhã, e os outros dias só o dia da semana, o dia e o mês', () => {
    expect(tituloDoDia('2026-12-10', '2026-12-10')).toBe('Hoje, quinta-feira, 10 de dezembro')
    expect(tituloDoDia('2026-12-11', '2026-12-10')).toBe('Amanhã, sexta-feira, 11 de dezembro')
    expect(tituloDoDia('2026-12-12', '2026-12-10')).toBe('sábado, 12 de dezembro')
  })

  it('o aviso: a conta morta pede para autorizar de novo, antes de "desatualizada"; em dia, nenhum', () => {
    const pessoas = [{ id: 'id-ana', nome: 'ana' }]
    const agenda = { eventos: [], copiado_em: null, desatualizada: true, reautorizar: ['id-ana'], sem_conta: false }
    expect(aviso(agenda, pessoas, '10/12 às 14:32')).toBe('O Google não aceita mais a conta de ana: ela precisa ser ' +
      'autorizada de novo no servidor da casa. Até lá, a agenda mostra a última cópia, de 10/12 às 14:32.')
    expect(aviso({ ...agenda, reautorizar: ['id-ana', 'id-saiu'] }, pessoas, null)).toBe('O Google não aceita mais a ' +
      'conta de ana e quem saiu da casa: ela precisa ser autorizada de novo no servidor da casa. Até lá, a agenda ' +
      'mostra a última cópia.')
    expect(aviso({ ...agenda, reautorizar: [] }, pessoas, '10/12 às 14:32'))
      .toBe('A agenda pode estar desatualizada: a última cópia é de 10/12 às 14:32.')
    expect(aviso({ ...agenda, reautorizar: [] }, pessoas, null)).toBe('A agenda pode estar desatualizada.')
    expect(aviso({ ...agenda, desatualizada: false, reautorizar: [] }, pessoas, '10/12 às 14:32')).toBeNull()
  })

  it('quando a cópia foi feita sai no dia e hora do aparelho; sem data legível, nada', () => {
    expect(copiadoEm(new Date(2026, 11, 10, 14, 32).toISOString())).toBe('10/12 às 14:32')
    expect(copiadoEm(null)).toBeNull()
    expect(copiadoEm('ontem')).toBeNull()
  })
})
