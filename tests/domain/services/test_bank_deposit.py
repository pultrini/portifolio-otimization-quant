"""CDB/LCI/LCA: rendimento pelo CDI, IR regressivo, IOF e FGC (valores feitos à mão)."""

from datetime import date, timedelta
from decimal import Decimal

import pytest

from domain.entities.bank_deposit import BankDeposit, DepositKind
from domain.exceptions import DomainError
from domain.services.bank_deposit import (
    accrued_value,
    fgc_exposure,
    income_tax_rate,
    iof_rate,
    next_income_tax_step,
    redemption,
)

D = Decimal
START = date(2025, 1, 2)


def _cdb(
    kind: DepositKind = DepositKind.CDB,
    issuer: str = "Banco X",
    pct: str = "110",
    principal: str = "10000",
) -> BankDeposit:
    return BankDeposit(kind, issuer, D(pct), D(principal), START)


@pytest.mark.parametrize(
    ("days", "rate"),
    [
        (1, "0.225"),
        (180, "0.225"),
        (181, "0.20"),
        (360, "0.20"),
        (361, "0.175"),
        (720, "0.175"),
        (721, "0.15"),
        (5000, "0.15"),
    ],
)
def test_tabela_regressiva_do_ir(days: int, rate: str) -> None:
    assert income_tax_rate(days) == D(rate)


def test_iof_regressivo() -> None:
    assert iof_rate(1) == D("0.96")
    assert iof_rate(12) == D("0.60")
    assert iof_rate(15) == D("0.50")
    assert iof_rate(29) == D("0.03")
    assert iof_rate(30) == D("0") and iof_rate(400) == D("0")


def test_proxima_faixa_de_ir() -> None:
    assert next_income_tax_step(START, 100) == (START + timedelta(days=181), D("0.20"))
    assert next_income_tax_step(START, 700) == (START + timedelta(days=721), D("0.15"))
    assert next_income_tax_step(START, 800) is None


def test_rendimento_por_percentual_do_cdi() -> None:
    # 3 dias úteis a 0,05% ao dia; 110% do CDI = 0,055% ao dia.
    daily = [(date(2025, 1, d), 0.0005) for d in (2, 3, 6, 7)]
    value = accrued_value(D("10000"), daily, D("110"), START, date(2025, 1, 7))
    assert value == D(str(round(10000 * 1.00055**3, 2)))
    # A taxa do dia da posição ainda não rendeu; antes da aplicação também não conta.
    assert accrued_value(D("10000"), daily, D("100"), date(2025, 1, 6), date(2025, 1, 7)) == D(
        "10005.00"
    )


def test_resgate_com_ir_e_iof() -> None:
    late = redemption(_cdb(), D("11500"), START + timedelta(days=365))
    # 1.500 de rendimento x 17,5% = 262,50.
    assert (late.iof, late.income_tax, late.net_value) == (D("0"), D("262.50"), D("11237.50"))
    early = redemption(_cdb(), D("10040"), START + timedelta(days=12))
    # IOF 60% de 40 = 24; IR 22,5% de (40 − 24) = 3,60; líquido 10.040 − 27,60.
    assert (early.iof, early.income_tax, early.net_value) == (D("24.00"), D("3.60"), D("10012.40"))
    assert early.net_income == D("12.40")


def test_lci_e_lca_isentas_de_ir() -> None:
    lci = redemption(_cdb(DepositKind.LCI), D("11500"), START + timedelta(days=100))
    assert lci.income_tax == 0 and lci.income_tax_rate == 0 and lci.net_value == D("11500")
    # O IOF continua valendo para LCI/LCA nos primeiros dias.
    lca = redemption(_cdb(DepositKind.LCA), D("10010"), START + timedelta(days=1))
    assert lca.iof == D("9.60")


def test_sem_rendimento_nao_tem_imposto_e_datas_invalidas() -> None:
    flat = redemption(_cdb(), D("10000"), START)
    assert flat.iof == 0 and flat.income_tax == 0
    with pytest.raises(DomainError):
        redemption(_cdb(), D("10000"), START - timedelta(days=1))
    with pytest.raises(DomainError):
        BankDeposit(DepositKind.CDB, "X", D("20"), D("100"), START)  # 20% do CDI
    with pytest.raises(DomainError):
        BankDeposit(DepositKind.CDB, " ", D("100"), D("100"), START)
    with pytest.raises(DomainError):
        BankDeposit(DepositKind.CDB, "X", D("100"), D("100"), START, maturity=START)


def test_fgc_soma_por_emissor_com_nome_normalizado() -> None:
    a = _cdb(issuer="Banco Inter")
    b = _cdb(issuer="  banco   INTER ")
    c = _cdb(issuer="XP")
    exposures = fgc_exposure([(a, D("200000")), (b, D("80000")), (c, D("100000"))])
    inter = exposures[0]
    assert inter.issuer == "Banco Inter" and inter.total == D("280000")
    assert inter.exceeds and inter.uncovered == D("30000")
    assert not exposures[1].exceeds
