// O lugar do dado que ainda vem (df-3it6m): blocos creme do tamanho das linhas da tela, para a espera
// parecer menor e o layout não pular quando o dado chega. O leitor de tela ouve "Carregando…" (output é role=status).
export function Esqueleto({ linhas = 3, className = 'rounded-[20px] bg-cartao' }: Readonly<{ linhas?: number; className?: string }>) {
  return (
    <output className={`block ${className}`}>
      <span className="sr-only">Carregando…</span>
      {Array.from({ length: linhas }, (_, i) => (
        <span key={i} aria-hidden="true" className="flex flex-col gap-2 px-4 py-3 border-b border-linha last:border-b-0">
          <span className="h-4 w-3/4 rounded-[6px] bg-linha motion-safe:animate-pulse" />
          <span className="h-3 w-1/3 rounded-[6px] bg-linha motion-safe:animate-pulse" />
        </span>
      ))}
    </output>
  )
}
