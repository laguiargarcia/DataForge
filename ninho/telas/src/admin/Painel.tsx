import { useContext } from 'react'
import { AjustesDaCasca, Canto, CLASSE_TITULO, TituloDosAjustes } from '../Canto'
import { Saude } from './Saude'
import { useVoltar } from '../voltar'

// O painel de controle do admin (df-8x0m.23.6.8.9): o último backup e o último deploy, com a falha em destaque até um
// sucesso a limpar (src/admin/Saude.tsx, df-fghwr). Abre pelos Ajustes, e o voltar volta a eles (df-kzeez). Só quem tem
// a marca de admin o vê (src/eu.ts::permitidos). De quem é cada conta fica nos Bancos das Finanças (df-qrc49.11).

type Props = Readonly<{ aberta: boolean }>

export function Painel({ aberta }: Props) {
  // Aberto pelos Ajustes, volta a eles; sendo a tela inicial (um admin sem módulos), não tem para onde.
  const ajustes = useContext(AjustesDaCasca)
  const pelosAjustes = ajustes !== null && ajustes.inicial !== 'admin'
  const voltar = () => ajustes?.voltarAosAjustes()
  useVoltar(aberta && pelosAjustes, voltar)

  return (
    <div className="min-h-dvh bg-fundo font-sans text-[16px] text-texto">
      <header className="sticky top-0 z-10 bg-fundo pt-[max(12px,env(safe-area-inset-top))] pb-3 px-4">
        <div className="max-w-[480px] mx-auto">
          {pelosAjustes ? <TituloDosAjustes titulo="Painel" aoVoltar={voltar} /> : (
            <div className="flex items-center justify-between gap-3">
              <h1 className={CLASSE_TITULO}>Painel</h1>
              <Canto />
            </div>
          )}
        </div>
      </header>

      <main className="max-w-[480px] mx-auto px-4 pb-[max(24px,env(safe-area-inset-bottom))] flex flex-col gap-3">
        <Saude aberta={aberta} />
      </main>
    </div>
  )
}
