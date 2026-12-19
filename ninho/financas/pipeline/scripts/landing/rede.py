import sys
from pathlib import Path

import requests

exec((Path(__file__).parent.parent / "functions" / "functions.py").read_text(encoding="utf-8"))

# Whether the Pluggy can be reached at all (df-7p0bm.2): the first task of finance_daily, the one that waits for
# the network. At the 06:00 trigger the machine may be waking up with no DNS yet: on 2026-11-12 the engine default
# (3 attempts 30 s apart) was spent in about a minute, all three on getaddrinfo (DataForge df-muzy). So this task
# has the long retry (7 attempts 300 s apart, up to 30 min), and fetch, after it, a short one: the job coleta,
# which the ninho asks for while a person looks at the screen, runs finance_daily too, and there this task passes
# at once (its novidade has just reached the Pluggy) and a failing fetch gives up in about a minute instead of
# holding the workspace for half an hour.
#
# Any HTTP answer is the network up, whatever its status: a refused credential or a Pluggy error is the fetch's
# to report, at once, not a reason to wait. No credential is sent.
try:
    response = requests.get("https://api.pluggy.ai/", timeout=PLUGGY_TIMEOUT_SECONDS)
except requests.RequestException as error:
    print(f"Pluggy fora de alcance ({type(error).__name__}): a rede ainda não subiu?")
    sys.exit(1)
print(f"Pluggy ao alcance (HTTP {response.status_code})")
