"""Use cases da renda fixa bancária com CDI sintético e repositórios em memória."""

from datetime import date, timedelta
from decimal import Decimal

import pytest

from application.dtos.bank_deposit import AddBankDepositRequest
from application.dtos.optimization import ContributionRequest
from application.use_cases.bank_deposits import AddBankDeposit, DeleteBankDeposit, ListBankDeposits
from application.use_cases.optimization import SuggestContribution
from domain.exceptions import DomainError
from domain.value_objects.asset_class import AssetClass
from tests.fakes.in_memory_portfolio_repository import InMemoryPortfolioRepository
from tests.fakes.in_memory_repositories import (
    FakeMarketDataRepository,
    InMemoryBankDepositRepository,
    InMemoryPositionRepository,
)

TODAY = date(2026, 12, 22)
N = 400
DATES = [TODAY - timedelta(days=N - i) for i in range(N)]  # até ontem (CDI sai com atraso)
# Índice do CDI: 0,05% por dia de calendário, só para o teste.
MARKET = FakeMarketDataRepository(DATES, {"CDI": [1.0005**i for i in range(N)]})


def _add(repo: InMemoryBankDepositRepository, **fields: object) -> str:
    base: dict[str, object] = {
        "user_id": "u",
        "portfolio_id": "p",
        "kind": "CDB",
        "issuer": "Banco X",
        "cdi_pct": Decimal("100"),
        "principal": Decimal("10000"),
        "applied_on": TODAY - timedelta(days=100),
    }
    base.update(fields)
    return AddBankDeposit(repo, lambda: TODAY).execute(AddBankDepositRequest(**base))  # type: ignore[arg-type]


def test_valoriza_com_cdi_e_simula_resgate_hoje() -> None:
    repo = InMemoryBankDepositRepository()
    _add(repo, cdi_pct=Decimal("120"))
    report = ListBankDeposits(repo, MARKET, lambda: TODAY).execute("p")
    row = report.rows[0]
    assert report.as_of == DATES[-1]
    # 99 taxas entre a aplicação e a posição (a do último dia ainda não rendeu).
    expected = Decimal(str(round(10000 * (1 + 0.0005 * 1.2) ** 99, 2)))
    assert row.gross_value == expected
    assert row.cdi_return is not None and row.gross_return is not None
    assert row.gross_return > row.cdi_return  # 120% do CDI rende mais que 100%
    assert row.days == 100 and row.income_tax_rate == Decimal("0.225") and row.iof == 0
    assert row.next_tax_date == TODAY - timedelta(days=100) + timedelta(days=181)
    assert row.net_value == row.gross_value - row.income_tax


def test_fgc_avisa_por_banco_e_no_total() -> None:
    repo = InMemoryBankDepositRepository()
    _add(repo, issuer="Banco Inter", principal=Decimal("240000"))
    _add(repo, issuer="banco inter", kind="LCI", principal=Decimal("20000"))
    _add(repo, issuer="XP", principal=Decimal("900000"))
    report = ListBankDeposits(repo, MARKET, lambda: TODAY).execute("p")
    issuers = {f.issuer: f for f in report.fgc}
    assert set(issuers) == {"XP", "Banco Inter"}
    assert issuers["Banco Inter"].uncovered > Decimal("10000")
    assert report.fgc_global_exceeded


def test_sem_cdi_mostra_aviso_e_validacoes() -> None:
    repo = InMemoryBankDepositRepository()
    deposit_id = _add(repo)
    report = ListBankDeposits(repo, FakeMarketDataRepository(), lambda: TODAY).execute("p")
    assert report.rows[0].gross_value is None and "CDI" in report.rows[0].message
    assert report.total_gross == Decimal("10000")
    with pytest.raises(DomainError, match="futuro"):
        _add(repo, applied_on=TODAY + timedelta(days=1))
    DeleteBankDeposit(repo).execute("p", deposit_id)
    assert repo.list_deposits("p") == []


def test_aplicacoes_entram_na_renda_fixa_da_alocacao() -> None:
    portfolios = InMemoryPortfolioRepository()
    pid = portfolios.create_portfolio("u", "Principal").id
    portfolios.save_allocation_targets("u", pid, {"BR_FIXED_INCOME": 100.0})
    repo = InMemoryBankDepositRepository()
    _add(repo, portfolio_id=pid, applied_on=TODAY)  # aplicado hoje: vale o principal
    plan = SuggestContribution(
        portfolios,
        InMemoryPositionRepository(),
        MARKET,
        ListBankDeposits(repo, MARKET, lambda: TODAY),
    ).execute(ContributionRequest(portfolio_id=pid, amount=Decimal("0")))
    fixed = next(r for r in plan.rows if r.asset_class is AssetClass.BR_FIXED_INCOME)
    assert fixed.current_value == Decimal("10000.00")
