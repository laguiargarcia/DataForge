import { useState } from 'react'
import { RUI } from './servidorFalso'
import { TelasComData, type Vista } from './TelasComData'

/** Uma das telas com data nos testes: guarda o dia escolhido, como a casca. `de` é a escolha do filtro. */
export function TelaDeTeste({ vista, de }: Readonly<{ vista: Vista; de: string | null }>) {
  const [escolhido, setEscolhido] = useState<string | null>(null)
  return (
    <TelasComData aberta vista={vista} eu={RUI.id} de={de} conta={null} filtro={null} aoLerPessoas={() => {}}
      escolhido={escolhido} setEscolhido={setEscolhido} />
  )
}
