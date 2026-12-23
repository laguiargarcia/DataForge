import { useLayoutEffect, useRef, type FocusEvent, type RefObject } from 'react'

// A linha que tem o foco sai do lugar quando se marca ou desmarca (df-8j22x.20), e o foco se perderia com ela: passa ao círculo
// que ficou no lugar dela, ou ao título dos Feitos quando a lista acabou. Um toque que não deixou foco na linha não move nada.

type Lugar = { alvo: Element; lista: string | null; indice: number; dia: string | null }

function lugarDe(alvo: Element, dia: string | null): Lugar | null {
  const linha = alvo.closest('li')
  const lista = linha?.parentElement
  return linha && lista ? { alvo, lista: lista.getAttribute('aria-label'), indice: [...lista.children].indexOf(linha), dia } : null
}

const circulos = (de: Element | undefined) => [...(de?.querySelectorAll<HTMLElement>('input[type=checkbox]') ?? [])]

function proximo(tela: HTMLElement, { lista, indice }: Lugar): HTMLElement {
  const naLista = circulos([...tela.querySelectorAll('ul')].find(l => l.getAttribute('aria-label') === lista))
  const destino = naLista[indice] ?? naLista.at(-1) ?? [...tela.querySelectorAll('summary')].at(-1) ?? circulos(tela)[0]
  if (destino) return destino
  tela.tabIndex = -1   // só agora: com ele sempre, qualquer toque na tela lhe daria o foco
  return tela
}

/** Para o elemento que tem as listas do `dia`: os dois eventos vão nele. */
export function useFocoQueFica(tela: RefObject<HTMLElement | null>, dia: string | null) {
  const lugar = useRef<Lugar | null>(null)
  useLayoutEffect(() => {
    const antes = lugar.current
    if (!antes) return
    lugar.current = antes.alvo.isConnected ? lugarDe(antes.alvo, dia) : null
    if (lugar.current || antes.dia !== dia || document.activeElement !== document.body || !tela.current) return
    proximo(tela.current, antes).focus({ preventScroll: true })
  })
  return {
    onFocus: (e: FocusEvent) => { lugar.current = lugarDe(e.target, dia) },
    // O React não conta o blur de quem ele tirou da tela: este é o de quem foi para outro lugar.
    onBlur: () => { lugar.current = null },
  }
}
