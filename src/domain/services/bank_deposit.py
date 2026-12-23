"""Rendimento de CDB/LCI/LCA atrelados ao CDI, impostos no resgate e limite do FGC.

Rendimento (pós-fixado, % do CDI):
    V = P x Π_d (1 + CDI_d x pct / 100),  d = cada dia útil de [aplicação, posição)

Resgate (pessoa física):
    IOF = rendimento x alíquota_IOF(dias)        só nos 29 primeiros dias
    IR  = (rendimento − IOF) x alíquota_IR(dias)  tabela regressiva; LCI/LCA isentas
    líquido = V − IOF − IR

Tabela regressiva do IR (Lei 11.033/2004, art. 1º), por dias corridos da aplicação:
    até 180 dias: 22,5% · 181 a 360: 20% · 361 a 720: 17,5% · acima de 720: 15%

IOF regressivo (Decreto 6.306/2007, anexo): 96% do rendimento no 1º dia, caindo até 0%
no 30º dia. A tabela não é linear (cai 3 ou 4 pontos por dia).

FGC (Fundo Garantidor de Créditos): garante até R$ 250 mil por CPF e por instituição
(conglomerado financeiro), somando principal e rendimentos, e até R$ 1 milhão por CPF
a cada 4 anos no total das garantias pagas. CDB, RDB, LC, LCI e LCA são cobertos.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from domain.entities.bank_deposit import BankDeposit
from domain.exceptions import DomainError

_CENT = Decimal("0.01")
FGC_LIMIT_PER_INSTITUTION = Decimal("250000")
FGC_GLOBAL_LIMIT = Decimal("1000000")

# (último dia da faixa, alíquota): acima de 720 dias vale 15%.
_INCOME_TAX_BRACKETS: tuple[tuple[int, Decimal], ...] = (
    (180, Decimal("0.225")),
    (360, Decimal("0.20")),
    (720, Decimal("0.175")),
)
_INCOME_TAX_FLOOR = Decimal("0.15")

# Percentual do rendimento retido de IOF no resgate após N dias (índice N − 1).
_IOF_TABLE = (
    96, 93, 90, 86, 83, 80, 76, 73, 70, 66,
    63, 60, 56, 53, 50, 46, 43, 40, 36, 33,
    30, 26, 23, 20, 16, 13, 10, 6, 3,
)  # fmt: skip


def income_tax_rate(days: int) -> Decimal:
    """Alíquota de IR sobre o rendimento para um resgate após `days` dias corridos."""
    for last_day, rate in _INCOME_TAX_BRACKETS:
        if days <= last_day:
            return rate
    return _INCOME_TAX_FLOOR


def next_income_tax_step(applied_on: date, days: int) -> tuple[date, Decimal] | None:
    """Data em que a alíquota de IR cai para a próxima faixa, e a nova alíquota.

    None quando já está na alíquota mínima (15%).
    """
    for last_day, _ in _INCOME_TAX_BRACKETS:
        if days <= last_day:
            first_day = last_day + 1
            return applied_on + timedelta(days=first_day), income_tax_rate(first_day)
    return None


def iof_rate(days: int) -> Decimal:
    """Fração do rendimento retida de IOF; zero a partir do 30º dia."""
    if days <= 0:
        return Decimal("0")  # resgate no mesmo dia: ainda não há rendimento
    if days > len(_IOF_TABLE):
        return Decimal("0")
    return Decimal(_IOF_TABLE[days - 1]) / 100


def accrued_value(
    principal: Decimal,
    daily_cdi: Sequence[tuple[date, float]],
    cdi_pct: Decimal,
    applied_on: date,
    as_of: date,
) -> Decimal:
    """Valor bruto atualizado: P x Π (1 + CDI_d x pct / 100) nos dias de [applied_on, as_of).

    Args:
        daily_cdi: (data, taxa do dia em fração, ex.: 0,000551) do SGS 12; a taxa da data
            d remunera de d para o dia útil seguinte.

    Bancos truncam o fator diário em 8 casas; aqui o cálculo é contínuo, então pode
    haver diferença de centavos em relação ao extrato.
    """
    factor = 1.0
    multiplier = float(cdi_pct) / 100
    for day, rate in daily_cdi:
        if applied_on <= day < as_of:
            factor *= 1 + rate * multiplier
    return (principal * Decimal(str(factor))).quantize(_CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True, slots=True)
class Redemption:
    """Quanto o resgate rende e quanto fica de imposto, numa data."""

    gross_value: Decimal
    gross_income: Decimal
    days: int
    iof: Decimal
    iof_rate: Decimal
    income_tax: Decimal
    income_tax_rate: Decimal  # 0 quando isenta
    net_value: Decimal

    @property
    def net_income(self) -> Decimal:
        return self.net_value - (self.gross_value - self.gross_income)


def redemption(deposit: BankDeposit, gross_value: Decimal, redeem_on: date) -> Redemption:
    """Impostos de um resgate em `redeem_on` com o valor bruto informado.

    Fórmulas:
        rendimento = bruto − aplicado
        IOF = rendimento x alíquota_IOF(dias)
        IR  = (rendimento − IOF) x alíquota_IR(dias)   (0 para LCI/LCA)
        líquido = bruto − IOF − IR

    Rendimento negativo ou zero não gera imposto.
    """
    days = (redeem_on - deposit.applied_on).days
    if days < 0:
        raise DomainError("A data do resgate é anterior à aplicação.")
    income = gross_value - deposit.principal
    taxable = max(income, Decimal(0))
    iof_fraction = iof_rate(days) if taxable > 0 else Decimal(0)
    iof = (taxable * iof_fraction).quantize(_CENT, rounding=ROUND_HALF_UP)
    ir_fraction = Decimal(0) if deposit.kind.income_tax_exempt else income_tax_rate(days)
    income_tax = ((taxable - iof) * ir_fraction).quantize(_CENT, rounding=ROUND_HALF_UP)
    return Redemption(
        gross_value=gross_value,
        gross_income=income,
        days=days,
        iof=iof,
        iof_rate=iof_fraction,
        income_tax=income_tax,
        income_tax_rate=ir_fraction,
        net_value=gross_value - iof - income_tax,
    )


@dataclass(frozen=True, slots=True)
class FgcExposure:
    """Total aplicado (bruto) num emissor e quanto passa do limite do FGC."""

    issuer: str
    total: Decimal

    @property
    def uncovered(self) -> Decimal:
        return max(self.total - FGC_LIMIT_PER_INSTITUTION, Decimal(0))

    @property
    def exceeds(self) -> bool:
        return self.uncovered > 0


def fgc_exposure(values: Sequence[tuple[BankDeposit, Decimal]]) -> list[FgcExposure]:
    """Soma o valor bruto por emissor (nome normalizado) e compara com R$ 250 mil.

    O FGC conta por conglomerado: bancos do mesmo grupo com nomes diferentes somam
    juntos, e isso o app não sabe identificar sozinho.
    """
    totals: dict[str, Decimal] = {}
    names: dict[str, str] = {}
    for deposit, value in values:
        totals[deposit.issuer_key] = totals.get(deposit.issuer_key, Decimal(0)) + value
        names.setdefault(deposit.issuer_key, deposit.issuer.strip())
    return sorted(
        (FgcExposure(names[key], total) for key, total in totals.items()),
        key=lambda e: e.total,
        reverse=True,
    )
