// O lugar do dado que ainda vem (df-3it6m): blocos creme do tamanho das linhas da tela, para a espera
// parecer menor e o layout não pular quando o dado chega. O leitor de tela ouve "Carregando…" (output é role=status).
// `destaque`: a tela abre com um total grande (Resumo, Investimentos, Conferência), e o esqueleto também.
export function Esqueleto({ linhas = 3, destaque = false, className = 'rounded-[20px] bg-cartao' }: Readonly<{ linhas?: number; destaque?: boolean; className?: string }>) {
  const barra = 'rounded-[6px] bg-linha motion-safe:animate-pulse'
  return (
    <output className={`block ${className}`}>
      <span className="sr-only">Carregando…</span>
      {destaque && (
        <span aria-hidden="true" className="flex flex-col gap-2 px-4 py-5 border-b border-linha">
          <span className={`h-4 w-1/4 ${barra}`} />
          <span className={`h-10 w-1/2 ${barra}`} />
        </span>
      )}
      {Array.from({ length: linhas }, (_, i) => (
        <span key={i} aria-hidden="true" className="flex flex-col gap-2 px-4 py-3 border-b border-linha last:border-b-0">
          <span className={`h-4 w-3/4 ${barra}`} />
          <span className={`h-3 w-1/3 ${barra}`} />
        </span>
      ))}
    </output>
  )
}
