import { useDados } from '../dados'
import { lerSaude, linhaBackup, linhaDeploy, type Linha } from './saudeLogica'

// O último backup e o último deploy no topo do painel do admin (df-fghwr). Uma pendência (falha, ou sucesso
// velho demais) fica em destaque até o próximo sucesso a limpar; o painel não limpa nada, só mostra o que
// o job backup e o deploy gravaram (src/admin/saudeLogica.ts). Relê quando a página volta a aparecer.

function Item({ nome, linha }: Readonly<{ nome: string; linha: Linha }>) {
  return (
    <li className={`px-4 py-3 border-b border-linha last:border-b-0 ${linha.pendencia ? 'bg-alerta-fundo' : ''}`}>
      <span className={`block text-[13px] font-semibold ${linha.pendencia ? 'text-alerta' : 'text-secundario'}`}>{nome}</span>
      <span className={`block break-words ${linha.pendencia ? 'text-alerta' : ''}`}>{linha.texto}</span>
    </li>
  )
}

export function Saude({ aberta }: Readonly<{ aberta: boolean }>) {
  const { carga } = useDados(aberta, lerSaude, 'o backup e o deploy')
  if (carga.fase === 'carregando') return null
  if (carga.fase === 'erro') {
    return <p role="alert" className="m-0 text-[14px] text-alerta break-words">Não foi possível ler o backup e o deploy: {carga.mensagem}</p>
  }
  const agora = new Date()
  const backup = linhaBackup(carga.valor.backup, agora)
  const deploy = linhaDeploy(carga.valor.deploy, agora)
  return (
    <section className="flex flex-col gap-3" aria-label="Backup e deploy">
      <h2 className="m-0 text-[16px] font-semibold text-secundario">Backup e deploy</h2>
      <ul aria-label="Último backup e último deploy" className="m-0 p-0 list-none rounded-[20px] bg-cartao overflow-hidden">
        <Item nome="Backup" linha={backup} />
        <Item nome="Deploy" linha={deploy} />
      </ul>
    </section>
  )
}
