import { pedir } from '../pedido'

// O último backup e o último deploy no painel do admin (df-fghwr), como os arquivos que o job backup e o
// deploy gravam dizem (GET /api/admin/saude, ninho/servidor/saude.py). Sem serviço de fora, o painel faz de
// "dead man's switch": uma falha fica como pendência até o próximo sucesso, e um sucesso velho demais também.
// A rota só repassa o que está gravado; quanto é velho demais se decide aqui.

export type Backup = { ultimo_sucesso: { em: string; bytes: number | null } | null; falha: { em: string } | null }
type Momento = { sha: string; em: string }
type Tentativa = Momento & { codigo: number | null }
/** `falha` é a última tentativa que falhou e não é tentada de novo; fica até um deploy passar. */
export type Deploy = { sucesso: Momento | null; tentativa: Tentativa | null; falha: Tentativa | null; pendente_desde: string | null }
export type Saude = { backup: Backup; deploy: Deploy | null }

/** Uma linha do painel: a frase e se é pendência (fica em destaque até um sucesso a limpar). */
export type Linha = { texto: string; pendencia: boolean }

export const lerSaude = () => pedir<Saude>('GET', 'api/admin/saude')

/** O backup roda todo domingo às 10:00; um dia de folga para o domingo em que o PC estava desligado e
 * rodou depois. Passou disso, o último sucesso é velho demais. */
export const DIAS_SEM_BACKUP = 8
/** A prod que não segue a main há mais que isso é pendência: o mesmo limite do aviso que a sessão recebe
 * (scripts/prod/deploy_status.py, LATE_SECONDS). */
export const HORAS_SEM_DEPLOY = 2

const HORA_EM_MS = 60 * 60 * 1000
const doisDigitos = (n: number) => String(n).padStart(2, '0')
const curto = (sha: string) => sha.slice(0, 7)

/** "há N dias (dd/mm)", em dias inteiros de 24 h até `agora`; o dia no fuso de quem olha. */
function haQuanto(instante: number, agora: Date): string {
  const dias = Math.floor(Math.max(0, agora.getTime() - instante) / (24 * HORA_EM_MS))
  const quando = new Date(instante)
  const dia = `${doisDigitos(quando.getDate())}/${doisDigitos(quando.getMonth() + 1)}`
  if (dias === 0) return `há menos de um dia (${dia})`
  return dias === 1 ? `há 1 dia (${dia})` : `há ${dias} dias (${dia})`
}

const megas = (bytes: number) => `${(bytes / 1_000_000).toLocaleString('pt-BR', { maximumFractionDigits: 1 })} MB`

/** O backup: a falha que ainda não foi limpa, nenhum sucesso registrado ou um sucesso de mais de
 * DIAS_SEM_BACKUP dias são pendência; senão, quando foi e o tamanho do zip. */
export function linhaBackup(backup: Backup, agora: Date): Linha {
  const sucesso = backup.ultimo_sucesso
  const em = sucesso ? Date.parse(sucesso.em) : Number.NaN
  const ultimo = Number.isNaN(em) ? 'nenhum backup com sucesso registrado' : `o último com sucesso foi ${haQuanto(em, agora)}`
  const falha = backup.falha ? Date.parse(backup.falha.em) : Number.NaN
  if (!Number.isNaN(falha)) return { texto: `O backup falhou ${haQuanto(falha, agora)}; ${ultimo}.`, pendencia: true }
  if (Number.isNaN(em)) return { texto: 'Nenhum backup com sucesso registrado.', pendencia: true }
  if (agora.getTime() - em > DIAS_SEM_BACKUP * 24 * HORA_EM_MS) {
    return { texto: `O último backup com sucesso foi ${haQuanto(em, agora)}: o semanal não rodou.`, pendencia: true }
  }
  const tamanho = sucesso?.bytes == null ? '' : `, ${megas(sucesso.bytes)}`
  return { texto: `Último backup ${haQuanto(em, agora)}${tamanho}.`, pendencia: false }
}

/** O deploy: um que falhou e não é tentado de novo, ou a prod parada atrás da main há mais de
 * HORAS_SEM_DEPLOY horas, são pendência; senão, quando foi o último que passou. Sem o arquivo (fora da
 * prod, ou antes do primeiro deploy que o grava), nada se sabe e nada se cobra. */
export function linhaDeploy(deploy: Deploy | null, agora: Date): Linha {
  if (deploy === null) return { texto: 'Sem registro de deploy.', pendencia: false }
  const em = deploy.sucesso ? Date.parse(deploy.sucesso.em) : Number.NaN
  const ultimo = Number.isNaN(em) || !deploy.sucesso
    ? 'nenhum deploy com sucesso registrado'
    : `o último que passou foi ${haQuanto(em, agora)}, ${curto(deploy.sucesso.sha)}`
  if (deploy.falha) {
    const codigo = deploy.falha.codigo === null ? '' : ` (código ${deploy.falha.codigo})`
    return { texto: `O deploy de ${curto(deploy.falha.sha)} falhou${codigo} e não é tentado de novo; ${ultimo}.`, pendencia: true }
  }
  const desde = deploy.pendente_desde ? Date.parse(deploy.pendente_desde) : Number.NaN
  if (agora.getTime() - desde > HORAS_SEM_DEPLOY * HORA_EM_MS) {
    const horas = Math.floor((agora.getTime() - desde) / HORA_EM_MS)
    return { texto: `A prod não segue a main há ${horas} h; ${ultimo}.`, pendencia: true }
  }
  if (Number.isNaN(em) || !deploy.sucesso) return { texto: 'Nenhum deploy com sucesso registrado.', pendencia: false }
  return { texto: `Último deploy ${haQuanto(em, agora)}, ${curto(deploy.sucesso.sha)}.`, pendencia: false }
}
