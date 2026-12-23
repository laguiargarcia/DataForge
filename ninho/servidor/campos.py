"""The checks of the fields the modules share (a text of one line, a colour, a true-or-false mark, a place in
the order) and the error they raise. Each module takes ``Invalido`` as its own, so its routes catch it."""
import re
import unicodedata

LIMITE_ORDEM = 1_000_000   # a place in the order, either way: SQLite keeps it an integer
_PROIBIDAS = ("Cc", "Cs", "Zl", "Zp")   # control, half a character (SQLite cannot store it), line and paragraph separators
_SEM_DESENHO = ("Cf", "Mn", "Me", "Zs")   # nothing to see on their own: joiners, zero-width spaces, marks, spaces
_EM_BRANCO = ("\N{HANGUL CHOSEONG FILLER}\N{HANGUL JUNGSEONG FILLER}\N{HANGUL FILLER}\N{HALFWIDTH HANGUL FILLER}"
              "\N{BRAILLE PATTERN BLANK}")   # letters and a symbol to Unicode, drawn as nothing


class Invalido(ValueError):
    """A field that cannot be kept, or a change the rules of a module refuse."""


def _aparece(caractere: str) -> bool:
    return unicodedata.category(caractere) not in _SEM_DESENHO and caractere not in _EM_BRANCO


def texto(valor: object, limite: int, o_que: str) -> str:
    """<valor> without the spaces at its ends; Invalido when nothing of it can be seen, when longer than <limite>
    or with a character of ``_PROIBIDAS``. Format, private and unassigned characters pass beside a visible one: an
    emoji joined by U+200D, a soft hyphen or an emoji newer than Python's table are what a phone keyboard types."""
    if not isinstance(valor, str):
        raise Invalido(f"{o_que} tem de ser um texto")
    limpo = valor.strip()
    if len(limpo) > limite:
        raise Invalido(f"{o_que} passa de {limite} caracteres")
    if any(unicodedata.category(c) in _PROIBIDAS for c in limpo):
        raise Invalido(f"{o_que} não pode ter tab, quebra de linha nem outro caractere de controle")
    if not any(_aparece(c) for c in limpo):
        raise Invalido(f"{o_que} não pode ser vazio")
    return limpo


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
