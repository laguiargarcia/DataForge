"""The checks of the fields every module's lists share (a colour, a true-or-false mark, a place in the
order) and the error they raise. Each module takes ``Invalido`` as its own, so its routes catch it."""
import re

LIMITE_ORDEM = 1_000_000   # a place in the order, either way: SQLite keeps it an integer


class Invalido(ValueError):
    """A field that cannot be kept, or a change the rules of a module refuse."""


def cor(valor: object) -> str:
    if not isinstance(valor, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", valor.strip()):
        raise Invalido("a cor tem de ser #rrggbb")
    return valor.strip().lower()


def marca(valor: object, campo: str) -> int:
    if not isinstance(valor, bool):
        raise Invalido(f"{campo} tem de ser verdadeiro ou falso")
    return int(valor)


def ordem(valor: object) -> int:
    if not isinstance(valor, int) or isinstance(valor, bool) or abs(valor) > LIMITE_ORDEM:
        raise Invalido(f"ordem tem de ser um número inteiro entre -{LIMITE_ORDEM} e {LIMITE_ORDEM}")
    return valor
