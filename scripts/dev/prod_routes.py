"""The routes a PR asks prod for, on the `prod-routes:` line of its body: what pr_open.py lets in, before the push,
and pr_watch.py asks, after the deploy (df-xc1rf)."""

from __future__ import annotations

import re

LINE = re.compile(r"^prod-routes:(.*)$", re.MULTILINE)
# The forms of scripts/prod/ninho-com-login.sh: [METODO[=STATUS]:]/rota, and #campo=valor&... after a method that has a body.
ROUTE = re.compile(r"(?:(?:GET|POST|PUT|PATCH|DELETE)(?:=[0-9]{3})?:)?/[\w/.?=&-]*"
                   r"|(?:POST|PUT|PATCH|DELETE)(?:=[0-9]{3})?:/[\w/.?=&-]*#[^&=#\s]+=[^&#\s]*(?:&[^&=#\s]+=[^&#\s]*)*")


def in_body(body: str) -> list[str]:
    """The words of every `prod-routes:` line of the body, each once: pr_open.py adds a line for the routes given later
    (df-dh77f)."""
    return list(dict.fromkeys(word for line in LINE.findall(body) for word in line.split()))


def refusal(routes: list[str]) -> str:
    """Which of these words are no route, and the form of one; empty when all are."""
    bad = [route for route in routes if not ROUTE.fullmatch(route)]
    if not bad:
        return ""
    return (f"Not a route: {' '.join(bad)} (a route is [METODO[=STATUS]:]/api/rota[#campo=valor&...], "
            "its path of letters, digits and /_.-?=&; only POST, PUT, PATCH and DELETE take the #).")
