import { defineConfig, devices } from '@playwright/test'
import { createServer } from 'node:net'
import { resolve } from 'node:path'

// O teste de navegador da tela, no tamanho de um iPhone. O alvo é o Safari do iPhone, então o motor
// certo é o WebKit (NAVEGADOR=webkit); nesta máquina ele não roda sem as bibliotecas do sistema
// (sudo), e o padrão é o Chromium com o mesmo tamanho, toque e user agent.
const raiz = resolve(import.meta.dirname, '../..')
const python = process.env.NINHO_PYTHON ?? resolve(raiz, '.venv/bin/python')
const navegador = (process.env.NAVEGADOR ?? 'chromium') as 'chromium' | 'webkit'
// Uma porta livre que o sistema escolhe na hora: duas sessões rodando o e2e ao mesmo tempo não cabem
// na mesma. Ela fica em NINHO_E2E_PORTA, de onde os processos que o Playwright abre (e que leem este
// arquivo de novo) pegam a mesma; quem quiser uma porta certa põe a variável no comando.
function portaLivre(): Promise<number> {
  return new Promise((achou, falhou) => {
    const sonda = createServer()
    sonda.once('error', falhou)
    sonda.listen(0, '127.0.0.1', () => {
      const { port } = sonda.address() as { port: number }
      sonda.close(() => achou(port))
    })
  })
}
process.env.NINHO_E2E_PORTA ??= String(await portaLivre())
const porta = Number(process.env.NINHO_E2E_PORTA)
// A pessoa que o esqueleto cria no banco do app da cópia: só do servidor de teste, sobre o dado sintético.
export const login = { nome: 'ana', senha: 'senha-falsa-do-teste-da-tela' }
// Uma segunda pessoa, só com a lista: o teste da barra entra como ela (e2e/tela.spec.ts).
export const soLista = { nome: 'beto', senha: 'outra-senha-falsa-da-tela' }
// Uma terceira, só com os desejos: quem marca o presente-surpresa num desejo da ana (e2e/tela.spec.ts).
export const soDesejos = { nome: 'caio', senha: 'mais-uma-senha-falsa-da-tela' }
// Uma quarta, só com a agenda: a tela dela lê os eventos por uma rota simulada (e2e/agenda.spec.ts).
export const soAgenda = { nome: 'dani', senha: 'e-mais-uma-senha-falsa-da-tela' }

export default defineConfig({
  testDir: './e2e',
  testMatch: /\.spec\.ts/,
  fullyParallel: false,
  workers: 1,
  reporter: 'list',
  timeout: 180_000,
  use: {
    ...devices['iPhone 15'],
    browserName: navegador,
    baseURL: `http://127.0.0.1:${porta}/`,
    timezoneId: 'America/Sao_Paulo',
    locale: 'pt-BR',
  },
  projects: [{ name: `iphone-${navegador}`, use: {} }],
  webServer: {
    // O comando único do esqueleto: copia o workspace, roda o finance_demo na cópia e sobe o
    // servidor do ninho sobre ela; a cópia some quando o teste encerra o servidor.
    command: `"${python}" "${resolve(raiz, 'scripts/dev/esqueleto.py')}" --porta ${porta}`,
    env: {
      NINHO_ESQUELETO_NOME: login.nome, NINHO_ESQUELETO_SENHA: login.senha,
      NINHO_ESQUELETO_NOME_LISTA: soLista.nome, NINHO_ESQUELETO_SENHA_LISTA: soLista.senha,
      NINHO_ESQUELETO_NOME_DESEJOS: soDesejos.nome, NINHO_ESQUELETO_SENHA_DESEJOS: soDesejos.senha,
      NINHO_ESQUELETO_NOME_AGENDA: soAgenda.nome, NINHO_ESQUELETO_SENHA_AGENDA: soAgenda.senha,
      // Seis itens na barra (os quatro módulos e o painel) não cabem num iPhone pequeno: o teste da barra
      // do admin fica com cinco até a casca resolver isso (df-8x0m.23.76).
      NINHO_ESQUELETO_MODULOS: 'financas,lista,desejos',
    },
    url: `http://127.0.0.1:${porta}/`,
    reuseExistingServer: false,
    timeout: 180_000,
    gracefulShutdown: { signal: 'SIGTERM', timeout: 10_000 },
  },
})
