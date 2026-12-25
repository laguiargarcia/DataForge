"""The rule of an item that repeats (docs/architecture-v2/calendar.md, "Repetition"): an RRULE text (RFC 5545) that, with
the first day of the series, gives the days it starts on. Pure: ``itens`` saves the rule and says what each occurrence is.

Of the RFC only what the screen offers: every N days, weeks (on chosen days), months or years, until a day or for ever.
What follows from the first day is written here, whatever comes: a month without the day takes its last one, so the 31st is
the last of 28, 29, 30 and 31 that the month has."""
import re
from calendar import monthrange
from collections.abc import Callable, Collection, Mapping, Set as AbstractSet
from datetime import date, datetime, time, timedelta

from dateutil.rrule import rrule, rrulestr

from ninho.servidor.campos import Invalido

ANOS = range(1900, 2200)   # a series starts in one of them: it is read from its first day on, and an older one would only make that slow
_SEM_FIM = "29991231"      # where one with no end stops: past it only the calendar of Python ends
_UMA_SEMANA = timedelta(days=7)
_SEMANA = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")   # in the order of date.weekday
_SEMPRE_NO_MES = 28   # the last day every month has
_DO_MES = {"BYMONTHDAY", "BYSETPOS"}
_PARTES = {"DAILY": set(), "WEEKLY": {"BYDAY"}, "MONTHLY": _DO_MES, "YEARLY": _DO_MES | {"BYMONTH"}}
_FORMAS = {"FREQ": "|".join(_PARTES), "INTERVAL": r"[1-9]\d?", "UNTIL": r"\d{8}", "WKST": "SU",
           "BYDAY": rf"(?:{'|'.join(_SEMANA)})(?:,(?:{'|'.join(_SEMANA)}))*", "BYMONTH": r"[1-9]|1[0-2]",
           "BYMONTHDAY": r"(?:\d\d,)*(?:[1-9]|[12]\d|3[01])", "BYSETPOS": "-1"}


def _partes(regra: str) -> dict[str, str]:
    return {nome: valor for nome, _, valor in (parte.partition("=") for parte in regra.split(";"))}


def _texto(partes: Mapping[str, str]) -> str:
    return ";".join(f"{nome}={valor}" for nome, valor in partes.items())


def _lidas(regra: str) -> dict[str, str]:
    """The parts of a rule that came from outside, each one known, of its shape and there once."""
    pares = [parte.partition("=")[::2] for parte in regra.split(";")]
    partes = dict(pares)
    aceitas = {"FREQ", "INTERVAL", "UNTIL", "WKST"} | _PARTES.get(partes.get("FREQ", ""), set())
    if "FREQ" not in partes or len(partes) != len(pares) or partes.keys() - aceitas or not all(
            re.fullmatch(_FORMAS[nome], valor, re.ASCII) for nome, valor in pares):
        raise Invalido("repete tem de ser uma regra como FREQ=WEEKLY;INTERVAL=2;BYDAY=MO,WE;UNTIL=20271231")
    return partes


def _dia_do_mes(partes: Mapping[str, str], de: date) -> dict[str, str]:
    """The day of the month: the one of <de>, or the one the rule already has when <de> is what it becomes in a shorter month."""
    dia = int(partes.get("BYMONTHDAY", str(de.day)).rpartition(",")[2])
    if de.day != min(dia, monthrange(de.year, de.month)[1]):
        dia = de.day
    if dia <= _SEMPRE_NO_MES:
        return {"BYMONTHDAY": str(dia)}
    return {"BYMONTHDAY": ",".join(map(str, range(_SEMPRE_NO_MES, dia + 1))), "BYSETPOS": "-1"}


def conferir_ano(de: date) -> None:
    if de.year not in ANOS:
        raise Invalido(f"o que se repete fica de {ANOS[0]} a {ANOS[-1]}")


def valida(regra: str, de: date) -> tuple[str, date]:
    """<regra> as it is saved, and the first day of the series: <de>, or the next chosen day of the week."""
    conferir_ano(de)
    lidas = _lidas(regra)
    partes = {nome: lidas[nome] for nome in ("FREQ", "INTERVAL") if nome in lidas}
    if lidas["FREQ"] == "WEEKLY":
        dias_da_semana = sorted(set(lidas.get("BYDAY", _SEMANA[de.weekday()]).split(",")), key=_SEMANA.index)
        while _SEMANA[de.weekday()] not in dias_da_semana:
            de += timedelta(days=1)
        partes["BYDAY"] = ",".join(dias_da_semana)
    if lidas["FREQ"] == "YEARLY":
        partes["BYMONTH"] = str(de.month)
    if "BYMONTHDAY" in _PARTES[lidas["FREQ"]]:
        partes |= _dia_do_mes(lidas, de)
    partes["WKST"] = "SU"
    if "UNTIL" in lidas:
        try:
            fim = date.fromisoformat(lidas["UNTIL"])
        except ValueError:
            raise Invalido("a repetição tem de acabar (UNTIL) num dia que existe") from None
        conferir_ano(fim)
        if fim < de:
            raise Invalido("a repetição acaba (UNTIL) antes de começar")
        partes["UNTIL"] = lidas["UNTIL"]
    return _texto(partes), de


def ate(regra: str, ultimo: date) -> str:
    """<regra> ending on <ultimo>."""
    return _texto(_partes(regra) | {"UNTIL": f"{ultimo:%Y%m%d}"})


def fim(regra: str) -> date:
    """The day <regra> ends on, far away for one with no end."""
    return date.fromisoformat(_partes(regra).get("UNTIL", _SEM_FIM))


def _serie(regra: str, de: date) -> rrule:
    return rrulestr(_texto(_partes(regra) | {"UNTIL": f"{fim(regra):%Y%m%d}"}), dtstart=datetime.combine(de, time()))


def tem_outro_dia(regra: str, de: date, fora: Collection[str]) -> bool:
    """Whether the series that starts on <de> has a day that is not one of <fora>."""
    return any(dia.date().isoformat() not in fora for dia in _serie(regra, de))


def dias(regra: str, de: date, primeiro: date, ultimo: date) -> list[date]:
    """The days from <primeiro> to <ultimo> on which the series that starts on <de> has an occurrence."""
    entre = _serie(regra, de).between(datetime.combine(primeiro, time()), datetime.combine(ultimo, time()), inc=True)
    return [dia.date() for dia in entre]


def ultima(regra: str, de: date, limite: date) -> date | None:
    """The last day up to <limite> on which the series that starts on <de> has an occurrence."""
    dia = _serie(regra, de).before(datetime.combine(limite, time()), inc=True)
    return dia and dia.date()


def _passo(regra: str, do_dia: date, ao_dia: date) -> Callable[[date], date]:
    """Where each day of a series goes when its occurrence of <do_dia> goes to <ao_dia>: as many days on; by weeks, only
    that day of the week changes, and the others go along when the week is another; by months or years, all go to the new day of the month."""
    frequencia = _partes(regra)["FREQ"]
    if frequencia in ("DAILY", "WEEKLY"):
        semanas = timedelta(days=(ao_dia - do_dia).days + do_dia.isoweekday() % 7 - ao_dia.isoweekday() % 7)   # from Sunday to Sunday
        return lambda dia: dia + (ao_dia - do_dia if frequencia == "DAILY" or dia.weekday() == do_dia.weekday() else semanas)
    meses = (ao_dia.year - do_dia.year) * 12 + ao_dia.month - do_dia.month

    def no_mes(dia: date) -> date:
        ano, mes = divmod(dia.year * 12 + dia.month - 1 + meses, 12)
        return date(ano, mes + 1, min(ao_dia.day, monthrange(ano, mes + 1)[1]))
    return no_mes


def movida(regra: str, de: date, para: tuple[date, date], fora: AbstractSet[date]) -> tuple[str, date, set[date]]:
    """The series that starts on <de>, without the days <fora>, once an occurrence goes from the first to the second day of <para>,
    taking the others along: its rule, its first day and the days that are not in it. Its last occurrence stays the last. The rule may
    give, beside the start and the end, days that no occurrence went to: they are among the ones not in it."""
    do_dia, ao_dia = para
    partes, passo = _partes(regra), _passo(regra, do_dia, ao_dia)
    acaba = "UNTIL" in partes
    # With no end, up to where what left the series and the occurrences around it still matter; three weeks are more than any of them moves.
    ate_onde = fim(regra) if acaba else max({de, do_dia, *fora}) + 3 * _UMA_SEMANA
    eram = dias(regra, de, de, ate_onde)
    if acaba:
        partes["UNTIL"] = f"{max(map(passo, eram)):%Y%m%d}"
    if "BYDAY" in partes:
        partes["BYDAY"] = ",".join({*partes["BYDAY"].split(","), _SEMANA[ao_dia.weekday()]} - ({_SEMANA[do_dia.weekday()]} - {_SEMANA[ao_dia.weekday()]}))
    if "BYMONTHDAY" in partes:
        partes["BYMONTHDAY"] = str(ao_dia.day)
    nova, primeiro = _texto(partes), min(map(passo, eram))
    vivos = {passo(dia) for dia in eram if dia not in fora}
    certos_ate = fim(nova) if acaba else passo(ate_onde) - _UMA_SEMANA   # past it, an occurrence later than <ate_onde> may have come
    return nova, primeiro, (set(dias(nova, primeiro, primeiro, certos_ate)) | set(map(passo, fora))) - vivos
