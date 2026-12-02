"""The engine package knows no finance term: the product lives outside it."""
import re
from pathlib import Path

import dataforge


def test_core_has_no_finance_terms():
    pattern = re.compile(r"pluggy|getfinance|financ|fatura|fact_transaction", re.I)
    hits = [p for p in Path(dataforge.__file__).parent.rglob("*.py")
            if pattern.search(p.read_text(encoding="utf-8"))]
    assert hits == []
