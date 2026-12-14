# df-dnc + E2b: structural etl_tag — investment ops and both bill-payment legs.

import json
import tempfile
from datetime import date
from pathlib import Path

import polars as pl
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from tests import _delta_util
from tests.test_fact_v3_carries import _seed_cleansed, _run_c2c, _fact

F = _delta_util.exec_functions({"__file__": str(_delta_util.FUNCTIONS)})


def _tags(tmp_path):
    return {r["id"]: r["etl_tag"] for r in _fact(tmp_path).iter_rows(named=True)}


def test_investment_tag_by_category_prefix_and_resgate_op(tmp_path):
    _seed_cleansed(tmp_path, [
        {"id": "apl", "amount": -250.0, "category": "Fixed income", "categoryId": "03020000",
         "txn_type": "DEBIT", "operation_type": "OUTROS"},                     # aplicação (op is useless)
        {"id": "res", "amount": 250.0, "category": "Fixed income", "categoryId": "03020000",
         "txn_type": "CREDIT", "operation_type": "RESGATE_APLIC_FINANCEIRA"},  # resgate
        {"id": "res-badcat", "amount": 100.0, "category": "Other", "categoryId": "99000000",
         "txn_type": "CREDIT", "operation_type": "RESGATE_APLIC_FINANCEIRA"},  # op rescues miscategorization
        {"id": "food", "amount": -20.0, "category": "Groceries", "categoryId": "19000000"},
    ])
    _run_c2c(tmp_path)
    t = _tags(tmp_path)
    assert t["apl"] == "investment"
    assert t["res"] == "investment"
    assert t["res-badcat"] == "investment"
    assert t["food"] is None


def test_a_pension_credit_is_income_and_a_pension_debit_an_investment(tmp_path):
    # df-g9yre: Pluggy files a pension benefit received (INSS) under 0307 Pension, inside Investments.
    _seed_cleansed(tmp_path, [
        {"id": "beneficio", "amount": 1500.0, "category": "Pension", "categoryId": "03070000",
         "txn_type": "CREDIT", "operation_type": "OUTROS"},
        {"id": "aporte", "amount": -300.0, "category": "Pension", "categoryId": "03070000",
         "txn_type": "DEBIT", "operation_type": "OUTROS"},
        {"id": "resgate-prev", "amount": 800.0, "category": "Pension", "categoryId": "03070000",
         "txn_type": "CREDIT", "operation_type": "RESGATE_APLIC_FINANCEIRA"},  # a stated redemption stays one
    ])
    _run_c2c(tmp_path)
    t = _tags(tmp_path)
    assert t["beneficio"] is None
    assert t["aporte"] == "investment"
    assert t["resgate-prev"] == "investment"


def test_bill_payment_both_legs_category_shape(tmp_path):
    # Shape 1: both legs carry categoryId 05100000; card leg amount is NEGATIVE with type CREDIT.
    _seed_cleansed(tmp_path, [
        {"id": "bank-leg", "amount": -187.90, "category": "Credit card payment",
         "categoryId": "05100000", "account_type": "BANK", "txn_type": "DEBIT",
         "operation_type": "OUTROS"},
        {"id": "card-leg", "accountId": "acc-card", "account_type": "CREDIT",
         "amount": -187.90, "category": "Credit card payment", "categoryId": "05100000",
         "description_normalized": "Pagamento recebido", "txn_type": "CREDIT"},
    ])
    _run_c2c(tmp_path)
    t = _tags(tmp_path)
    assert t["bank-leg"] == "card_payment_bank"
    assert t["card-leg"] == "card_payment_card"


@pytest.mark.parametrize("operation_type", ["OUTROS", "PIX"])
def test_bill_payment_card_leg_mislabeled_shape_mirror_match(tmp_path, operation_type):
    # Shape 2 (Finding B): card leg is mislabeled Shopping/08000000 — only the BANK mirror
    # (equal |amount|, 05100000, within 3 days) identifies it. A bill paid by Pix too (df-zpme).
    _seed_cleansed(tmp_path, [
        {"id": "bank-leg", "date": "2026-06-10", "amount": -246.17,
         "category": "Credit card payment", "categoryId": "05100000",
         "account_type": "BANK", "txn_type": "DEBIT", "operation_type": operation_type},
        {"id": "card-leg", "date": "2026-06-11", "accountId": "acc-card",
         "account_type": "CREDIT", "amount": 246.17, "category": "Shopping",
         "categoryId": "08000000", "description_normalized": "PAGAMENTO ON LINE",
         "txn_type": "CREDIT"},
    ])
    _run_c2c(tmp_path)
    t = _tags(tmp_path)
    assert t["bank-leg"] == "card_payment_bank"
    assert t["card-leg"] == "card_payment_card"


def test_genuine_card_refund_not_tagged_as_payment(tmp_path):
    # A CREDIT-account inflow with NO bank mirror and non-payment category stays untagged
    # (it is estorno material for df-0fc netting, not a payment leg).
    _seed_cleansed(tmp_path, [
        {"id": "refund", "date": "2026-06-12", "accountId": "acc-card",
         "account_type": "CREDIT", "amount": 108.40, "category": "Shopping",
         "categoryId": "08000000", "txn_type": "CREDIT"},
    ])
    _run_c2c(tmp_path)
    assert _tags(tmp_path)["refund"] is None


def test_bill_payment_by_automatic_debit_shape(tmp_path):
    # Shape 3 (df-sf61): since 07/2026 the card leg of the automatic debit is "Transfer - Internal"
    # (05060000) and its BANK leg has no stable category (Investments, none, Transfer - Internal).
    card_leg = {"accountId": "acc-card", "account_type": "CREDIT", "category": "Transfer - Internal",
                "categoryId": "05060000", "description_normalized": "PGTO FATURA AUTOM",
                "txn_type": "CREDIT", "operation_type": "OUTROS"}
    bank_leg = {"account_type": "BANK", "txn_type": "DEBIT", "operation_type": "OUTROS"}
    _seed_cleansed(tmp_path, [
        {**card_leg, "id": "card-jul", "date": "2026-07-17", "amount": -321.09},
        {**bank_leg, "id": "bank-jul", "date": "2026-07-17", "amount": -321.09,
         "category": "Investments", "categoryId": "03000000"},
        {**card_leg, "id": "card-sep", "date": "2026-09-17", "amount": -98.76},
        {**bank_leg, "id": "bank-sep", "date": "2026-09-18", "amount": -98.76,
         "category": None, "categoryId": None},
        {**card_leg, "id": "card-oct", "date": "2026-10-19", "amount": -45.67},
        {**bank_leg, "id": "bank-oct", "date": "2026-10-16", "amount": -45.67,
         "category": "Transfer - Internal", "categoryId": "05060000"},
    ])
    _run_c2c(tmp_path)
    t = _tags(tmp_path)
    for month in ("jul", "sep", "oct"):
        assert t[f"card-{month}"] == "card_payment_card"
        assert t[f"bank-{month}"] == "card_payment_bank"


def test_bank_debit_off_the_payment_stays_as_it_was(tmp_path):
    # The bank mirror needs the same |amount| within 3 days of a card payment leg: an investment
    # a day too far, a debit of another amount and an internal-transfer inflow keep their tag.
    _seed_cleansed(tmp_path, [
        {"id": "card-leg", "date": "2026-08-17", "accountId": "acc-card", "account_type": "CREDIT",
         "amount": -500.0, "category": "Transfer - Internal", "categoryId": "05060000",
         "txn_type": "CREDIT"},
        {"id": "apl-far", "date": "2026-08-21", "account_type": "BANK", "amount": -500.0,
         "category": "Investments", "categoryId": "03000000", "txn_type": "DEBIT"},
        {"id": "other-amount", "date": "2026-08-17", "account_type": "BANK", "amount": -500.01,
         "category": "Transfer - Internal", "categoryId": "05060000", "txn_type": "DEBIT"},
        {"id": "inflow", "date": "2026-08-17", "account_type": "BANK", "amount": 500.0,
         "category": "Transfer - Internal", "categoryId": "05060000", "txn_type": "CREDIT"},
    ])
    _run_c2c(tmp_path)
    t = _tags(tmp_path)
    assert t["card-leg"] == "card_payment_card"
    assert t["apl-far"] == "investment"
    assert t["other-amount"] is None
    assert t["inflow"] is None


def test_pix_debit_filed_as_card_payment_is_a_payment_only_with_its_card_leg(tmp_path):
    # df-t6h2: Pluggy files a Pix QR Code paid to a merchant as 05100000 on the bank. Without a card
    # leg it is a purchase; with one (a bill paid by Pix) the mirror still finds the payment. A
    # 05100000 debit of another operation type is a payment by its category alone.
    pix = {"account_type": "BANK", "txn_type": "DEBIT", "operation_type": "PIX",
           "category": "Credit card payment", "categoryId": "05100000"}
    _seed_cleansed(tmp_path, [
        {**pix, "id": "pix-shop", "date": "2026-09-04", "amount": -61.30},
        {**pix, "id": "pix-bill", "date": "2026-10-10", "amount": -400.0},
        {"id": "card-leg", "date": "2026-10-11", "accountId": "acc-card", "account_type": "CREDIT",
         "amount": -400.0, "category": "Credit card payment", "categoryId": "05100000",
         "txn_type": "CREDIT"},
        {**pix, "id": "pix-no-op", "date": "2026-05-02", "amount": -70.0, "operation_type": None},
        {**pix, "id": "pix-far", "date": "2026-08-01", "amount": -55.0},
        {"id": "refund-far", "date": "2026-08-05", "accountId": "acc-card", "account_type": "CREDIT",
         "amount": 55.0, "category": "Shopping", "categoryId": "08000000", "txn_type": "CREDIT"},
    ])
    _run_c2c(tmp_path)
    t = _tags(tmp_path)
    assert t["pix-shop"] is None
    assert t["pix-bill"] == "card_payment_bank"
    assert t["card-leg"] == "card_payment_card"
    assert t["pix-no-op"] == "card_payment_bank"
    assert t["pix-far"] is None
    assert t["refund-far"] is None


def _fact_findings(tmp_path):
    path = tmp_path / "validation" / "curated.fact_transaction.json"
    return json.loads(path.read_text(encoding="utf-8"))["findings"]


def test_a_bill_payment_leg_alone_is_a_data_warning(tmp_path):
    # df-7lp0: a bank leg whose card leg Pluggy filed under a category the rules do not know (the
    # df-sf61 failure, here an Entertainment inflow of another amount) warns in finance_daily; a
    # paired payment does not.
    _seed_cleansed(tmp_path, [
        {"id": "bank-pair", "date": "2026-03-18", "amount": -250.0, "account_type": "BANK",
         "categoryId": "05100000", "operation_type": "OUTROS"},
        {"id": "card-pair", "date": "2026-03-19", "accountId": "acc-card", "account_type": "CREDIT",
         "amount": -250.0, "categoryId": "05100000", "txn_type": "CREDIT"},
        {"id": "bank-alone", "date": "2026-04-18", "amount": -300.0, "account_type": "BANK",
         "categoryId": "05100000", "operation_type": "OUTROS"},
    ])
    _run_c2c(tmp_path)
    (finding,) = [f for f in _fact_findings(tmp_path)
                  if f["rule"] == "a bill payment leg has no leg on the other side"]
    assert finding["keys"] == ["bank-alone"]


def _leg(id_, tag, day, amount):
    return {"id": id_, "etl_tag": tag, "date": day, "amount": amount}


def _alone(legs, today=date(2026, 6, 30)):
    fact = pl.DataFrame(legs, schema={"id": pl.Utf8, "etl_tag": pl.Utf8, "date": pl.Date,
                                      "amount": pl.Float64})
    return sorted(fact.filter(F["bill_payment_leg_without_pair_rule"](fact, today=today)[2])["id"])


@pytest.mark.parametrize("days_apart, warns", [(3, False), (4, True)])
def test_the_pair_is_within_the_mirror_window(days_apart, warns):
    legs = [_leg("bank", "card_payment_bank", date(2026, 6, 1), -80.0),
            _leg("card", "card_payment_card", date(2026, 6, 1 + days_apart), 80.0)]
    assert _alone(legs) == (["bank", "card"] if warns else [])


def test_the_pair_has_the_same_amount_on_the_other_side():
    legs = [_leg("bank", "card_payment_bank", date(2026, 6, 1), -80.0),
            _leg("bank-2", "card_payment_bank", date(2026, 6, 1), -80.0),
            _leg("card", "card_payment_card", date(2026, 6, 2), -80.01),
            _leg("shop", None, date(2026, 6, 2), -80.0)]
    assert _alone(legs) == ["bank", "bank-2", "card"]


def test_a_leg_of_the_last_days_waits_for_its_pair():
    legs = [_leg("old", "card_payment_card", date(2026, 6, 26), 80.0),
            _leg("new", "card_payment_card", date(2026, 6, 27), 90.0)]
    assert _alone(legs, today=date(2026, 6, 30)) == ["old"]


# df-7twv.2: an automatic investment or redemption line of a BANK account ("APL APLIC AUT", "RES APLIC AUT",
# with the prefixes Pluggy puts before them) is internal movement: its own tag, before the investment rule.
@pytest.mark.parametrize("description", ["APL APLIC AUT FICT", "RES APLIC AUT FICT",
                                         "Aplicação APL APLIC AUT FICT", "Resgate RES APLIC AUT FICT",
                                         "Entrada RES APLIC AUT FICT"])
def test_automatic_investment_line_gets_its_own_tag(tmp_path, description):
    _seed_cleansed(tmp_path, [
        {"id": "aut", "amount": -300.0, "categoryId": "03010000", "description": description,
         "txn_type": "DEBIT", "operation_type": "OUTROS"},
        {"id": "aut-res", "amount": 300.0, "categoryId": "03010000", "description": description,
         "txn_type": "CREDIT", "operation_type": "RESGATE_APLIC_FINANCEIRA"},
    ])
    _run_c2c(tmp_path)
    assert _tags(tmp_path) == {"aut": "aplicacao_automatica", "aut-res": "aplicacao_automatica"}


def test_paid_yield_cofrinho_redemption_and_card_lines_keep_their_tags(tmp_path):
    _seed_cleansed(tmp_path, [
        # the paid yield of the automatic investment is real money
        {"id": "rend", "amount": 0.47, "categoryId": "03010000", "description": "REND PAGO APLIC AUT FICT",
         "txn_type": "CREDIT", "operation_type": "OUTROS"},
        # a piggy-bank redemption without APLIC AUT is still an investment flow
        {"id": "cofre", "amount": 80.0, "categoryId": "99000000", "description": "RESGATE COFRINHO FICTICIO",
         "txn_type": "CREDIT", "operation_type": "RESGATE_APLIC_FINANCEIRA"},
        # the pattern only marks a BANK account's lines, and only as a whole word
        {"id": "card", "amount": 30.0, "categoryId": "19000000", "description": "APL APLIC AUT FICT",
         "accountId": "acc-card", "account_type": "CREDIT", "txn_type": "DEBIT"},
        {"id": "word", "amount": -30.0, "categoryId": "19000000", "description": "XAPL APLIC AUTOMOVEL"},
    ])
    _run_c2c(tmp_path)
    assert _tags(tmp_path) == {"rend": "investment", "cofre": "investment", "card": None, "word": None}


# ---- the card payment legs of a paid bill add up to its paid amount (df-ghcuc) ----
_PAID = date(2026, 6, 17)
_TODAY = date(2026, 6, 30)
_PAYMENT = "card_payment_card"


def _bill(id_, paid_amount, paid_date, card="u1"):
    return {"statement_id": id_, "account_uuid": card, "paid_amount": paid_amount, "paid_date": paid_date}


def _accused(legs, bills=None, today=_TODAY):
    """The bills the rule accuses. `legs`: (card, tag, day, amount) rows of the fact, after one
    purchase of each card on 2026-01-05 (the start of its history). Default: one bill of 80.00 of
    card u1 paid on _PAID, and an unpaid one."""
    bills = [_bill("b6", 80.0, _PAID), _bill("b0", None, None)] if bills is None else bills
    stmts = pl.DataFrame(bills, schema={"statement_id": pl.Utf8, "account_uuid": pl.Utf8,
                                        "paid_amount": pl.Float64, "paid_date": pl.Date})
    history = [(card, None, date(2026, 1, 5), 10.0) for card in ("u1", "u2")]
    fact = pl.DataFrame([{"account_uuid": u, "etl_tag": tag, "date": day, "amount": amount}
                         for u, tag, day, amount in history + legs],
                        schema={"account_uuid": pl.Utf8, "etl_tag": pl.Utf8, "date": pl.Date, "amount": pl.Float64})
    return sorted(stmts.filter(F["paid_bill_without_payment_leg_rule"](stmts, fact, today=today)[2])["statement_id"])


def test_a_paid_bill_with_its_tagged_leg_is_quiet():
    assert _accused([("u1", _PAYMENT, _PAID, -80.0)]) == []


def test_a_paid_bill_whose_payment_lost_its_tag_warns():
    assert _accused([("u1", None, _PAID, -80.0)]) == ["b6"]
    assert _accused([]) == ["b6"]


def test_the_leg_is_of_the_same_card():
    assert _accused([("u2", _PAYMENT, _PAID, -80.0)]) == ["b6"]


@pytest.mark.parametrize("amount, warns", [(-80.0, False), (-80.01, False), (-79.99, False),
                                           (-80.02, True), (-79.98, True)])
def test_the_legs_add_up_to_the_paid_amount_to_the_cent(amount, warns):
    assert _accused([("u1", _PAYMENT, _PAID, amount)]) == (["b6"] if warns else [])


def test_a_bill_paid_in_parts_adds_its_legs():
    partes = [("u1", _PAYMENT, date(2026, 6, 10), -30.0), ("u1", _PAYMENT, _PAID, -50.0)]
    assert _accused(partes) == []
    assert _accused(partes[:1]) == ["b6"]


@pytest.mark.parametrize("day, warns", [(date(2026, 5, 28), False), (date(2026, 5, 27), True),
                                        (date(2026, 6, 20), False), (date(2026, 6, 21), True)])
def test_the_leg_is_within_the_days_around_the_payment(day, warns):
    assert _accused([("u1", _PAYMENT, day, -80.0)]) == (["b6"] if warns else [])


def test_a_leg_counts_for_the_bill_paid_nearest_to_it():
    # One bill paid late and the next paid early, 15 days apart: each has its own leg.
    bills = [_bill("b5", 500.0, date(2026, 6, 5)), _bill("b6", 300.0, date(2026, 6, 20))]
    legs = [("u1", _PAYMENT, date(2026, 6, 5), -500.0), ("u1", _PAYMENT, date(2026, 6, 20), -300.0)]
    assert _accused(legs, bills) == []
    # The leg of the bill before does not stand in for a missing one of the same amount.
    same = [_bill("b5", 300.0, date(2026, 6, 5)), _bill("b6", 300.0, date(2026, 6, 20))]
    assert _accused([("u1", _PAYMENT, date(2026, 6, 5), -300.0)], same) == ["b6"]


@pytest.mark.parametrize("today, warns", [(date(2026, 6, 20), False), (date(2026, 6, 21), True),
                                          (date(2026, 8, 1), True), (date(2026, 8, 2), False)])
def test_only_a_bill_paid_lately_and_not_just_now_warns(today, warns):
    assert _accused([], today=today) == (["b6"] if warns else [])


def test_a_bill_paid_before_the_cards_first_transaction_is_quiet():
    assert _accused([], [_bill("b1", 80.0, date(2026, 1, 4))], today=date(2026, 1, 20)) == []
    assert _accused([], [_bill("b1", 80.0, date(2026, 1, 5))], today=date(2026, 1, 20)) == ["b1"]


def test_an_unpaid_or_zero_paid_bill_is_quiet():
    assert _accused([], [_bill("b6", 0.0, _PAID)]) == []
    assert _accused([], [_bill("b6", None, None)]) == []


# df-8x0m.23.6.8.7: a mirror pairs the two legs of one person only. When one person pays the other's
# card, each sees only their own side; an account nobody owns pairs only with another nobody owns.
_BY_PERSON = {f"acc-{kind}-{who}": (None if who == "sem" else f"pessoa-{who}")
              for kind in ("bank", "card") for who in ("ana", "bia", "sem")}


def _seed_owned(tmp_path, txns, owner_of=_BY_PERSON):
    _seed_cleansed(tmp_path, txns)
    _delta_util.seed(tmp_path, "curated", "dim_account", pl.DataFrame(
        {"account_uuid": [f"u-{a}" for a in owner_of], "pluggy_account_id": list(owner_of),
         "pessoa": list(owner_of.values())}, schema_overrides={"pessoa": pl.Utf8}))


# The bank leg and the card leg of each mirror, and the leg whose tag only the mirror gives.
_SHAPES = {
    "automatic debit": ({"categoryId": "05060000", "operation_type": "OUTROS", "amount": -321.09},
                        {"categoryId": "05060000", "amount": -321.09}, "bank"),
    "card leg mislabeled": ({"categoryId": "05100000", "operation_type": "OUTROS", "amount": -246.17},
                            {"categoryId": "08000000", "amount": 246.17}, "card"),
    "pix": ({"categoryId": "05100000", "operation_type": "PIX", "amount": -400.0},
            {"categoryId": "08000000", "amount": 400.0}, "both"),
}


@pytest.mark.parametrize("shape", list(_SHAPES))
@pytest.mark.parametrize("bank, card, pairs", [
    ("acc-bank-ana", "acc-card-ana", True),    # one person's own payment
    ("acc-bank-ana", "acc-card-bia", False),   # ana pays bia's card: each sees only their own side
    ("acc-bank-sem", "acc-card-sem", True),    # two accounts nobody owns
    ("acc-bank-ana", "acc-card-sem", False),
    ("acc-bank-sem", "acc-card-bia", False),
])
def test_a_mirror_pairs_the_legs_of_one_person_only(tmp_path, shape, bank, card, pairs):
    bank_leg, card_leg, mirrored = _SHAPES[shape]
    _seed_owned(tmp_path, [
        {**bank_leg, "id": "bank-leg", "date": "2026-10-10", "accountId": bank, "account_type": "BANK",
         "txn_type": "DEBIT"},
        {**card_leg, "id": "card-leg", "date": "2026-10-11", "accountId": card, "account_type": "CREDIT",
         "txn_type": "CREDIT"},
    ])
    _run_c2c(tmp_path)
    t = _tags(tmp_path)
    if mirrored in ("bank", "both"):
        assert t["bank-leg"] == ("card_payment_bank" if pairs else None)
    if mirrored in ("card", "both"):
        assert t["card-leg"] == ("card_payment_card" if pairs else None)


# Rows that the three mirrors can pair: bank debits and card inflows of two amounts on nearby days.
_MIRROR_ROW = st.fixed_dictionaries({
    "bank": st.booleans(),
    "categoryId": st.sampled_from(["05100000", "05060000", "08000000", "03000000", None]),
    "operation_type": st.sampled_from(["PIX", "OUTROS"]),
    "amount": st.sampled_from([80.0, 125.5]),
    "day": st.integers(1, 6),
    "owner": st.sampled_from(["ana", "bia", "sem"]),
    "sign": st.sampled_from([-1, 1]),
})


def _mirror_txns(rows):
    return [{"id": f"t{i}", "date": f"2026-10-{r['day']:02d}", "categoryId": r["categoryId"],
             "operation_type": r["operation_type"], "amount": r["sign"] * r["amount"],
             "accountId": f"acc-{'bank' if r['bank'] else 'card'}-{r['owner']}",
             "account_type": "BANK" if r["bank"] else "CREDIT",
             "txn_type": "DEBIT" if r["bank"] else "CREDIT"} for i, r in enumerate(rows)]


def _tags_of(txns, owner_of):
    with tempfile.TemporaryDirectory() as tmp:
        _seed_owned(Path(tmp), txns, owner_of)
        _run_c2c(Path(tmp))
        return _tags(Path(tmp))



@settings(max_examples=25, deadline=None)
@given(rows=st.lists(_MIRROR_ROW, min_size=1, max_size=8))
def test_pairing_never_crosses_people(rows):
    # Each person's tags are the ones that person's rows get alone: no row of another person, owned
    # or not, changes them.
    # The one tag that looks at another person's row says so: the debit that paid her card
    # (df-8x0m.23.6.8.19), which alone is the payment leg its category made it.
    txns = _mirror_txns(rows)
    together = {i: "card_payment_bank" if tag == "paid_anothers_card" else tag
                for i, tag in _tags_of(txns, _BY_PERSON).items()}
    for owner in set(_BY_PERSON.values()):
        own = [t for t in txns if _BY_PERSON[t["accountId"]] == owner]
        if own:
            assert _tags_of(own, _BY_PERSON) == {t["id"]: together[t["id"]] for t in own}


@settings(max_examples=25, deadline=None)
@given(rows=st.lists(_MIRROR_ROW, min_size=1, max_size=8))
def test_one_owner_for_every_account_pairs_as_no_owner_did(rows):
    # Prod today has one owner for every account: its tags are the ones of the pairing before owners.
    txns = _mirror_txns(rows)
    assert (_tags_of(txns, dict.fromkeys(_BY_PERSON, "pessoa-ana"))
            == _tags_of(txns, dict.fromkeys(_BY_PERSON)))


# df-8x0m.23.6.8.19 (decided by Lucas, 2026-12-03): the bank debit that pays another person's card is an
# expense of the payer. Both legs here are tagged by their category, so no mirror is involved.
def _category_legs(bank, card, extra=()):
    return [
        {"id": "bank-leg", "date": "2026-10-10", "accountId": bank, "account_type": "BANK", "txn_type": "DEBIT",
         "categoryId": "05100000", "operation_type": "OUTROS", "amount": -512.34},
        {"id": "card-leg", "date": "2026-10-11", "accountId": card, "account_type": "CREDIT",
         "txn_type": "CREDIT", "categoryId": "05100000", "amount": -512.34},
        *extra,
    ]


@pytest.mark.parametrize("bank, card, bank_tag", [
    ("acc-bank-ana", "acc-card-ana", "card_payment_bank"),     # her own card
    ("acc-bank-ana", "acc-card-bia", "paid_anothers_card"),    # ana pays bia's card: ana's expense
    ("acc-bank-ana", "acc-card-sem", "card_payment_bank"),     # a card nobody was given yet: still a payment
    ("acc-bank-sem", "acc-card-bia", "card_payment_bank"),
    ("acc-bank-sem", "acc-card-sem", "card_payment_bank"),
])
def test_the_debit_that_pays_another_persons_card_is_the_payers_expense(tmp_path, bank, card, bank_tag):
    _seed_owned(tmp_path, _category_legs(bank, card))
    _run_c2c(tmp_path)
    t = _tags(tmp_path)
    assert t["bank-leg"] == bank_tag
    assert t["card-leg"] == "card_payment_card"     # the bill was paid, whoever paid it
    # The pair between two people is whole: no leg-without-pair warning.
    assert [f for f in _fact_findings(tmp_path)
            if f["rule"] == "a bill payment leg has no leg on the other side"] == []


def test_a_debit_with_a_card_leg_of_its_owner_stays_a_payment_whatever_others_have(tmp_path):
    _seed_owned(tmp_path, _category_legs("acc-bank-ana", "acc-card-bia", extra=[
        {"id": "own-card-leg", "date": "2026-10-09", "accountId": "acc-card-ana", "account_type": "CREDIT",
         "txn_type": "CREDIT", "categoryId": "05100000", "amount": -512.34}]))
    _run_c2c(tmp_path)
    assert _tags(tmp_path)["bank-leg"] == "card_payment_bank"


@pytest.mark.parametrize("days_apart, bank_tag", [(3, "paid_anothers_card"), (4, "card_payment_bank")])
def test_anothers_card_leg_counts_only_within_the_mirror_window(tmp_path, days_apart, bank_tag):
    legs = _category_legs("acc-bank-ana", "acc-card-bia")
    legs[1]["date"] = f"2026-10-{10 + days_apart:02d}"
    _seed_owned(tmp_path, legs)
    _run_c2c(tmp_path)
    assert _tags(tmp_path)["bank-leg"] == bank_tag


def test_the_debit_that_paid_anothers_card_is_the_bank_side_of_the_pair_for_the_warning():
    day = date(2026, 6, 10)
    assert _alone([_leg("b", "paid_anothers_card", day, -90.0), _leg("c", "card_payment_card", day, -90.0)]) == []
    assert _alone([_leg("b", "paid_anothers_card", day, -90.0)]) == ["b"]
    assert _alone([_leg("b", "paid_anothers_card", day, -90.0), _leg("b2", "card_payment_bank", day, -90.0)]) == [
        "b", "b2"]


# df-83m8o (decision of 2026-12-14): a transfer between two accounts of the house is neutral, so both legs
# get the tag transferencia: an untagged BANK debit and an untagged BANK credit on another account, equal |amount|
# within the mirror window, each the other's only candidate. The owner does not matter.
_HOUSE = {"acc-bank-ana": "pessoa-ana", "acc-bank-ana2": "pessoa-ana", "acc-bank-bia": "pessoa-bia",
          "acc-bank-sem": None, "acc-card-ana": "pessoa-ana", "acc-card-bia": "pessoa-bia"}


def _move(id_, account, txn_type, amount=-137.42, day=10, **extra):
    account_type = "CREDIT" if "card" in account else "BANK"
    return {"id": id_, "date": f"2026-10-{day:02d}", "accountId": account, "account_type": account_type,
            "txn_type": txn_type, "categoryId": "04000000", "operation_type": "PIX",
            "amount": amount if txn_type == "DEBIT" else -amount, **extra}


@pytest.mark.parametrize("to_account", ["acc-bank-ana2", "acc-bank-bia", "acc-bank-sem"])
def test_a_transfer_between_two_accounts_of_the_house_tags_both_legs(tmp_path, to_account):
    # One person's own accounts, two people of the house, or an account nobody was given yet.
    _seed_owned(tmp_path, [_move("out", "acc-bank-ana", "DEBIT"), _move("in", to_account, "CREDIT")], _HOUSE)
    _run_c2c(tmp_path)
    assert _tags(tmp_path) == {"out": "transferencia", "in": "transferencia"}


@pytest.mark.parametrize("days_apart, paired", [(0, True), (3, True), (4, False)])
def test_the_legs_of_a_transfer_are_within_the_mirror_window(tmp_path, days_apart, paired):
    _seed_owned(tmp_path, [_move("out", "acc-bank-ana", "DEBIT"),
                           _move("in", "acc-bank-ana2", "CREDIT", day=10 + days_apart)], _HOUSE)
    _run_c2c(tmp_path)
    assert set(_tags(tmp_path).values()) == ({"transferencia"} if paired else {None})


@pytest.mark.parametrize("legs", [
    [_move("out", "acc-bank-ana", "DEBIT"), _move("in", "acc-bank-ana", "CREDIT")],              # same account
    [_move("out", "acc-bank-ana", "DEBIT"), _move("in", "acc-bank-ana2", "CREDIT", -137.43)],    # one cent off
    [_move("out", "acc-bank-ana", "DEBIT"), _move("in", "acc-card-ana", "CREDIT")],              # a card is no bank
    [_move("out", "acc-bank-ana", "DEBIT"), _move("in", "acc-bank-ana2", "CREDIT"),              # two candidates
     _move("in2", "acc-bank-bia", "CREDIT")],
    [_move("out", "acc-bank-ana", "DEBIT"), _move("out2", "acc-bank-bia", "DEBIT"),              # two the other way
     _move("in", "acc-bank-ana2", "CREDIT")],
])
def test_no_leg_is_tagged_without_one_sure_pair(tmp_path, legs):
    _seed_owned(tmp_path, legs, _HOUSE)
    _run_c2c(tmp_path)
    assert "transferencia" not in _tags(tmp_path).values()


_PAYMENT_CATEGORY = {"categoryId": "05100000", "operation_type": "OUTROS"}
# Each tag a rule above gives a BANK debit, with what makes it: a credit of the same amount on another BANK
# account in the window finds no pair, and the debit keeps its tag.
_TAGGED_DEBITS = {
    "card_payment_bank": [_move("tagged", "acc-bank-ana", "DEBIT", **_PAYMENT_CATEGORY),
                          _move("card-leg", "acc-card-ana", "CREDIT", **_PAYMENT_CATEGORY)],
    "paid_anothers_card": [_move("tagged", "acc-bank-ana", "DEBIT", **_PAYMENT_CATEGORY),
                           _move("card-leg", "acc-card-bia", "CREDIT", **_PAYMENT_CATEGORY)],
    "investment": [_move("tagged", "acc-bank-ana", "DEBIT", categoryId="03020000", operation_type="OUTROS")],
    "aplicacao_automatica": [_move("tagged", "acc-bank-ana", "DEBIT", categoryId="03010000",
                                   operation_type="OUTROS", description="APL APLIC AUT FICT")],
}


@pytest.mark.parametrize("tag", list(_TAGGED_DEBITS))
def test_a_leg_already_tagged_is_not_a_transfer_leg(tmp_path, tag):
    _seed_owned(tmp_path, [*_TAGGED_DEBITS[tag], _move("in", "acc-bank-ana2", "CREDIT")], _HOUSE)
    _run_c2c(tmp_path)
    tags = _tags(tmp_path)
    assert tags["tagged"] == tag
    assert tags["in"] is None


_TRANSFER_ROW = st.fixed_dictionaries({
    "account": st.sampled_from(list(_HOUSE)),
    "txn_type": st.sampled_from(["DEBIT", "CREDIT"]),
    "amount": st.sampled_from([-80.0, -125.5]),
    "day": st.integers(1, 6),
})


@settings(max_examples=25, deadline=None)
@given(rows=st.lists(_TRANSFER_ROW, min_size=1, max_size=8))
def test_transfer_legs_come_in_whole_pairs_whoever_owns_the_accounts(rows):
    # The model: every BANK debit x BANK credit on another account, same |amount|, within the window; a pair is
    # an edge whose two legs have no other edge. Exactly the legs of those pairs get the tag.
    txns = [_move(f"t{i}", r["account"], r["txn_type"], r["amount"], r["day"]) for i, r in enumerate(rows)]
    bank = [t for t in txns if t["account_type"] == "BANK"]
    edges = [(d["id"], c["id"]) for d in bank if d["txn_type"] == "DEBIT" for c in bank if c["txn_type"] == "CREDIT"
             if abs(d["amount"]) == abs(c["amount"]) and d["accountId"] != c["accountId"]
             and abs(int(d["date"][-2:]) - int(c["date"][-2:])) <= F["MIRROR_WINDOW_DAYS"]]
    legs = [leg for edge in edges for leg in edge]
    expected = {leg for d, c in edges if legs.count(d) == 1 and legs.count(c) == 1 for leg in (d, c)}
    tags = _tags_of(txns, _HOUSE)
    assert {i for i, tag in tags.items() if tag == "transferencia"} == expected
    # The owner does not matter: with nobody owning anything the tags are the same.
    assert _tags_of(txns, dict.fromkeys(_HOUSE)) == tags
