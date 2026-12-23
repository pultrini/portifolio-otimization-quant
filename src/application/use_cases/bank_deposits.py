"""Use cases da renda fixa bancária: cadastrar, remover e valorizar com impostos."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, timedelta
from decimal import Decimal

from application.dtos.bank_deposit import (
    AddBankDepositRequest,
    BankDepositReport,
    BankDepositRow,
    FgcRow,
)
from domain.entities.bank_deposit import BankDeposit
from domain.exceptions import DomainError, MissingMarketDataError
from domain.repositories.bank_deposit_repository import BankDepositRepository
from domain.repositories.market_data_repository import MarketDataRepository
from domain.services.bank_deposit import (
    FGC_GLOBAL_LIMIT,
    accrued_value,
    fgc_exposure,
    next_income_tax_step,
    redemption,
)
from domain.value_objects.asset_class import CDI
from domain.value_objects.ticker import Ticker


class AddBankDeposit:
    def __init__(
        self, deposits: BankDepositRepository, today: Callable[[], date] = date.today
    ) -> None:
        self._deposits = deposits
        self._today = today

    def execute(self, request: AddBankDepositRequest) -> str:
        """Raises: DomainError com a regra violada (data no futuro, % fora da faixa...)."""
        if request.applied_on > self._today():
            raise DomainError("A data da aplicação não pode estar no futuro.")
        deposit = BankDeposit(
            kind=request.kind,
            issuer=request.issuer,
            cdi_pct=request.cdi_pct,
            principal=request.principal,
            applied_on=request.applied_on,
            maturity=request.maturity,
        )
        return self._deposits.add_deposit(request.user_id, request.portfolio_id, deposit)


class DeleteBankDeposit:
    def __init__(self, deposits: BankDepositRepository) -> None:
        self._deposits = deposits

    def execute(self, portfolio_id: str, deposit_id: str) -> None:
        self._deposits.delete_deposit(portfolio_id, deposit_id)


class ListBankDeposits:
    """Valor bruto pelo CDI diário, impostos de um resgate hoje e exposição ao FGC.

    A posição é a do último dia com CDI publicado na camada Gold (o Banco Central
    publica com um dia de atraso). Os impostos usam a data de hoje, que é quando o
    resgate aconteceria: é ela que define a faixa do IR e do IOF.
    """

    def __init__(
        self,
        deposits: BankDepositRepository,
        market_data: MarketDataRepository,
        today: Callable[[], date] = date.today,
    ) -> None:
        self._deposits = deposits
        self._market_data = market_data
        self._today = today

    def execute(self, portfolio_id: str) -> BankDepositReport:
        deposits = self._deposits.list_deposits(portfolio_id)
        today = self._today()
        daily, as_of = self._daily_cdi(min((d.applied_on for d in deposits), default=today))
        rows: list[BankDepositRow] = []
        valued: list[tuple[BankDeposit, Decimal]] = []
        for deposit in deposits:
            row = BankDepositRow(
                id=deposit.id or "",
                kind=deposit.kind,
                issuer=deposit.issuer,
                cdi_pct=deposit.cdi_pct,
                principal=deposit.principal,
                applied_on=deposit.applied_on,
                maturity=deposit.maturity,
                days=(today - deposit.applied_on).days,
            )
            if as_of is None:
                row.message = "Sem CDI na base: atualize os dados de mercado."
                valued.append((deposit, deposit.principal))
                rows.append(row)
                continue
            gross = accrued_value(
                deposit.principal, daily, deposit.cdi_pct, deposit.applied_on, as_of
            )
            full_cdi = accrued_value(
                deposit.principal, daily, Decimal(100), deposit.applied_on, as_of
            )
            result = redemption(deposit, gross, today)
            step = next_income_tax_step(deposit.applied_on, result.days)
            row.gross_value = gross
            row.gross_income = result.gross_income
            row.gross_return = float(result.gross_income / deposit.principal)
            row.cdi_return = float((full_cdi - deposit.principal) / deposit.principal)
            row.iof, row.iof_rate = result.iof, result.iof_rate
            row.income_tax, row.income_tax_rate = result.income_tax, result.income_tax_rate
            row.net_value = result.net_value
            row.net_return = float(result.net_income / deposit.principal)
            if step is not None and not deposit.kind.income_tax_exempt:
                row.next_tax_date, row.next_tax_rate = step
            valued.append((deposit, gross))
            rows.append(row)

        exposures = fgc_exposure(valued)
        total_gross = sum((v for _, v in valued), Decimal(0))
        return BankDepositReport(
            rows=rows,
            as_of=as_of,
            total_principal=sum((d.principal for d in deposits), Decimal(0)),
            total_gross=total_gross,
            total_net=sum((r.net_value or r.principal for r in rows), Decimal(0)),
            fgc=[
                FgcRow(issuer=e.issuer, total=e.total, uncovered=e.uncovered)
                for e in exposures
                if e.exceeds
            ],
            fgc_global_exceeded=total_gross > FGC_GLOBAL_LIMIT,
        )

    def total_by_class_value(self, portfolio_id: str) -> Decimal:
        """Valor bruto de todas as aplicações (entra na Renda Fixa Brasil da alocação)."""
        return self.execute(portfolio_id).total_gross

    def _daily_cdi(self, first: date) -> tuple[list[tuple[date, float]], date | None]:
        """Taxas diárias do CDI a partir do índice da Gold.

        O índice da data d acumula as taxas dos dias anteriores, então a razão entre dois
        pontos seguidos é a taxa do dia anterior: r_{d−1} = I_d / I_{d−1} − 1.
        """
        try:
            history = self._market_data.price_history([Ticker(CDI)], first - timedelta(days=10))
        except MissingMarketDataError:
            return [], None
        if len(history) < 2:
            return [], None
        index = history.column(CDI)
        dates = history.dates
        daily = [(dates[i - 1], float(index[i] / index[i - 1] - 1)) for i in range(1, len(dates))]
        return daily, dates[-1]
