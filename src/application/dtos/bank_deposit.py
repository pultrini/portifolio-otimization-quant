"""DTOs da renda fixa bancária (CDB, LCI, LCA...): rendimento, impostos e FGC."""

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field

from domain.entities.bank_deposit import DepositKind


class AddBankDepositRequest(BaseModel):
    user_id: str = Field(min_length=1)
    portfolio_id: str = Field(min_length=1)
    kind: DepositKind = DepositKind.CDB
    issuer: str = Field(min_length=1, max_length=80)
    cdi_pct: Decimal = Field(gt=0)
    principal: Decimal = Field(gt=0)
    applied_on: date
    maturity: date | None = None


class BankDepositRow(BaseModel):
    """Uma aplicação valorizada na data da posição, com o resgate simulado hoje."""

    id: str
    kind: DepositKind
    issuer: str
    cdi_pct: Decimal
    principal: Decimal
    applied_on: date
    maturity: date | None
    days: int
    gross_value: Decimal | None = None
    gross_income: Decimal | None = None
    gross_return: float | None = None  # rendimento bruto / aplicado
    cdi_return: float | None = None  # 100% do CDI no mesmo período, para comparar
    iof: Decimal | None = None
    iof_rate: Decimal | None = None
    income_tax: Decimal | None = None
    income_tax_rate: Decimal | None = None
    net_value: Decimal | None = None
    net_return: float | None = None
    next_tax_date: date | None = None
    next_tax_rate: Decimal | None = None
    message: str = ""


class FgcRow(BaseModel):
    issuer: str
    total: Decimal
    uncovered: Decimal


class BankDepositReport(BaseModel):
    rows: list[BankDepositRow]
    as_of: date | None  # último dia com CDI na camada Gold
    total_principal: Decimal
    total_gross: Decimal
    total_net: Decimal
    fgc: list[FgcRow]  # emissores acima de R$ 250 mil
    fgc_global_exceeded: bool  # soma de tudo acima de R$ 1 milhão
