// Um instante em texto, no fuso do aparelho de quem olha: a mesma forma em todas as telas. Dia e hora dizem
// mais do que "há N dias" (df-xca50).

const dois = (n: number) => String(n).padStart(2, '0')

/** A hora, "14:32". */
export const horaLocal = (instante: Date) => `${dois(instante.getHours())}:${dois(instante.getMinutes())}`

/** O dia e a hora, "10/12 às 14:32". */
export const diaEHora = (instante: Date) =>
  `${dois(instante.getDate())}/${dois(instante.getMonth() + 1)} às ${horaLocal(instante)}`
