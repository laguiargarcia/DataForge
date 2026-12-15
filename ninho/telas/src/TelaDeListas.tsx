import { useEffect, useState, type ComponentType, type ReactNode } from 'react'
import { Listas as Desejos } from './desejos/Listas'
import type { Eu } from './eu'
import { Indice as Compras } from './lista/Indice'
import { LinhaDePartes, useTrocaDePartes } from './partes'
import { mudarEndereco } from './voltar'

// O módulo "Listas" da barra (df-75a62): as listas de Compras e as de Desejos, cada tipo uma parte, como em
// Finanças, com a troca pela linha das partes ou deslizando o dedo (src/partes.tsx). Cada parte é um módulo do
// servidor (`id`), e a pessoa vê só as dos módulos que tem; com uma só, não há linha. As duas ficam montadas e
// só a aberta aparece: trocar não perde o que a outra tinha. A parte fica no endereço (?tipo=), sem o da primeira.

type Tela = ComponentType<{ aberta: boolean; eu: Eu; partes?: ReactNode }>
const TIPOS: readonly { id: string; rotulo: string; Tela: Tela }[] = [
  { id: 'lista', rotulo: 'Compras', Tela: Compras },
  { id: 'desejos', rotulo: 'Desejos', Tela: Desejos },
]

export function TelaDeListas({ aberta, eu }: Readonly<{ aberta: boolean; eu: Eu }>) {
  const tipos = TIPOS.filter(t => eu.modulos.includes(t.id))
  const primeiro = tipos[0].id
  const [tipo, setTipo] = useState(() => {
    const pedido = new URLSearchParams(location.search).get('tipo')
    return tipos.find(t => t.id === pedido)?.id ?? primeiro
  })
  useEffect(() => mudarEndereco(endereco => {
    if (tipo === primeiro) endereco.delete('tipo')
    else endereco.set('tipo', tipo)
  }), [tipo, primeiro])
  const { conteudo, gesto } = useTrocaDePartes(tipos, tipo, setTipo)
  const linha = tipos.length > 1 && <LinhaDePartes rotulo="Tipos de lista" partes={tipos} atual={tipo} escolher={setTipo} />
  return (
    <section ref={conteudo} {...gesto}>
      {tipos.map(({ id, Tela }) => (
        <div key={id} hidden={id !== tipo}><Tela aberta={aberta && id === tipo} eu={eu} partes={linha} /></div>
      ))}
    </section>
  )
}
