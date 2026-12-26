// Um recado que ocupa a tela, no lugar das telas: quem entrou não tem o módulo, não deu para saber quem entrou, ou
// não há rede nem alguém lembrado neste aparelho.

export function Aviso({ texto, botao }: Readonly<{ texto: string; botao?: { rotulo: string; aoTocar: () => void } }>) {
  return (
    <main className="min-h-dvh bg-fundo font-sans text-[16px] text-texto px-4 pt-[max(24px,env(safe-area-inset-top))]">
      <div className="max-w-[480px] mx-auto rounded-[14px] bg-cartao px-4 py-6 flex flex-col gap-3 items-start">
        <p className="m-0 break-words">{texto}</p>
        {botao && (
          <button type="button" onClick={botao.aoTocar} className="h-11 px-5 rounded-[999px] bg-marca text-texto font-semibold">
            {botao.rotulo}
          </button>
        )}
      </div>
    </main>
  )
}
