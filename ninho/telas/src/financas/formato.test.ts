import { describe, expect, it } from 'vitest'
import { brl, brlComSinal, brlOuTraco, deslocar, diaMes, larguraDaBarra, mesDe, percentual, rotuloDia, rotuloMes, rotuloMesCurto, rotuloPeriodo, tipoConta } from './formato'

// Intl separa "R$" do número com NBSP.
const semNbsp = (texto: string) => texto.replaceAll(' ', ' ')

describe('brl', () => {
  it('mostra os centavos, com sinal e milhar', () => {
    expect(semNbsp(brl(-1234.5))).toBe('-R$ 1.234,50')
    expect(semNbsp(brl(0.1 + 0.2))).toBe('R$ 0,30')
    expect(semNbsp(brl(6500))).toBe('R$ 6.500,00')
  })

  it('não põe sinal num zero, nem no que arredonda para zero (df-8x0m.23.71)', () => {
    for (const valor of [-0, -0.004, 0.004, 0]) {
      expect(semNbsp(brl(valor))).toBe('R$ 0,00')
      expect(semNbsp(brlComSinal(valor))).toBe('R$ 0,00')
    }
    expect(semNbsp(brl(-0.005))).toBe('-R$ 0,01')
  })
})

describe('brlComSinal', () => {
  it('diz o sinal de uma diferença, e "—" sem valor', () => {
    expect(semNbsp(brlComSinal(12.5))).toBe('+R$ 12,50')
    expect(semNbsp(brlComSinal(-12.5))).toBe('-R$ 12,50')
    expect(brlComSinal(null)).toBe('—')
    expect(brlOuTraco(null)).toBe('—')
  })
})

describe('meses', () => {
  it('desloca através da virada do ano', () => {
    expect(deslocar('2026-01', -1)).toBe('2025-12')
    expect(deslocar('2025-12', 1)).toBe('2026-01')
    expect(deslocar('2026-06', -18)).toBe('2024-12')
    expect(deslocar('2026-06', 0)).toBe('2026-06')
  })

  it('dá o nome do mês e o mês de uma data', () => {
    expect(rotuloMes('2026-06')).toBe('junho de 2026')
    expect(rotuloMes('2025-12')).toBe('dezembro de 2025')
    expect(mesDe(new Date(2026, 10, 24))).toBe('2026-11')
  })

  it('dá o nome de um período: um mês por extenso, vários abreviados, com o ano de cada ponta quando muda', () => {
    expect(rotuloMesCurto('2026-06')).toBe('jun')
    expect(rotuloPeriodo('2026-06', '2026-06')).toBe('junho de 2026')
    expect(rotuloPeriodo('2026-03', '2026-06')).toBe('mar – jun 2026')
    expect(rotuloPeriodo('2025-11', '2026-01')).toBe('nov 2025 – jan 2026')
  })

  it('mostra dia e mês de uma data da tabela', () => {
    expect(diaMes('2026-06-30')).toBe('30/06')
    // O dia da semana é o da data escrita, em qualquer fuso do aparelho.
    expect(rotuloDia('2026-06-30')).toBe('ter., 30/06')
    expect(rotuloDia('2026-06-01')).toBe('seg., 01/06')
    expect(rotuloDia('2026-06-30', true)).toBe('ter., 30/06/2026')
  })
})

describe('tipoConta', () => {
  it('traduz os tipos da tabela e deixa um desconhecido como veio', () => {
    expect([tipoConta('BANK'), tipoConta('CREDIT'), tipoConta('OUTRO')]).toEqual(['Conta', 'Cartão', 'OUTRO'])
  })
})

describe('percentual', () => {
  it('arredonda a fração ao inteiro', () => {
    expect([percentual(0.32), percentual(0.005), percentual(1)]).toEqual(['32%', '1%', '100%'])
  })
})

describe('larguraDaBarra', () => {
  it('dá uma fatia visível mínima a quem tem largura 0 e mantém o resto', () => {
    expect([larguraDaBarra(0), larguraDaBarra(0.5), larguraDaBarra(1)]).toEqual(['3%', '50%', '100%'])
  })
})
