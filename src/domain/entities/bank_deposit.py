"""Aplicação de renda fixa bancária pós-fixada (CDB, LCI, LCA...) atrelada ao CDI."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum

from domain.exceptions import DomainError

# Faixa aceita de % do CDI: abaixo de 50% ou acima de 300% é quase certamente erro.
MIN_CDI_PCT, MAX_CDI_PCT = Decimal("50"), Decimal("300")


class DepositKind(StrEnum):
    CDB = "CDB"  # Certificado de Depósito Bancário
    RDB = "RDB"  # Recibo de Depósito Bancário
    LC = "LC"  # Letra de Câmbio
    LCI = "LCI"  # Letra de Crédito Imobiliário (isenta de IR para pessoa física)
    LCA = "LCA"  # Letra de Crédito do Agronegócio (isenta de IR para pessoa física)

    @property
    def income_tax_exempt(self) -> bool:
        """LCI e LCA são isentas de IR para pessoa física (Lei 11.033/2004, art. 3º)."""
        return self in (DepositKind.LCI, DepositKind.LCA)


@dataclass(frozen=True, slots=True)
class BankDeposit:
    """Uma aplicação: emissor, % do CDI, valor aplicado e data da aplicação.

    Attributes:
        issuer: Banco ou instituição emissora, como o usuário escreveu.
        cdi_pct: Percentual do CDI contratado (110 = 110% do CDI).
        principal: Valor aplicado, em reais.
        maturity: Vencimento, quando informado (só para exibição).
        id: Identificador no banco de dados; None antes de gravar.
    """

    kind: DepositKind
    issuer: str
    cdi_pct: Decimal
    principal: Decimal
    applied_on: date
    maturity: date | None = None
    id: str | None = None

    def __post_init__(self) -> None:
        if not self.issuer.strip():
            raise DomainError("Informe o banco emissor.")
        if not MIN_CDI_PCT <= self.cdi_pct <= MAX_CDI_PCT:
            raise DomainError(
                f"Percentual do CDI deve estar entre {MIN_CDI_PCT}% e {MAX_CDI_PCT}%."
            )
        if self.principal <= 0:
            raise DomainError("O valor aplicado precisa ser positivo.")
        if self.maturity is not None and self.maturity <= self.applied_on:
            raise DomainError("O vencimento precisa ser depois da data da aplicação.")

    @property
    def issuer_key(self) -> str:
        """Nome normalizado para somar aplicações no mesmo emissor (limite do FGC)."""
        return " ".join(self.issuer.casefold().split())
