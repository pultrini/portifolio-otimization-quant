"""Aplicações de renda fixa bancária no Supabase (tabela `bank_deposits`, com RLS)."""

from datetime import date
from decimal import Decimal
from typing import Any, cast

from supabase import Client

from domain.entities.bank_deposit import BankDeposit, DepositKind
from domain.repositories.bank_deposit_repository import BankDepositRepository

_COLUMNS = "id, kind, issuer, cdi_pct::text, principal::text, applied_on, maturity"


class SupabaseBankDepositRepository(BankDepositRepository):
    def __init__(self, client: Client) -> None:
        self._client = client

    def list_deposits(self, portfolio_id: str) -> list[BankDeposit]:
        response = (
            self._client.table("bank_deposits")
            .select(_COLUMNS)
            .eq("portfolio_id", portfolio_id)
            .order("applied_on")
            .execute()
        )
        return [
            BankDeposit(
                kind=DepositKind(row["kind"]),
                issuer=str(row["issuer"]),
                # Numérico como texto: valor aplicado e % não passam por float.
                cdi_pct=Decimal(row["cdi_pct"]),
                principal=Decimal(row["principal"]),
                applied_on=date.fromisoformat(row["applied_on"]),
                maturity=date.fromisoformat(row["maturity"]) if row["maturity"] else None,
                id=str(row["id"]),
            )
            for row in cast(list[dict[str, Any]], response.data)
        ]

    def add_deposit(self, user_id: str, portfolio_id: str, deposit: BankDeposit) -> str:
        response = (
            self._client.table("bank_deposits")
            .insert(
                {
                    "user_id": user_id,
                    "portfolio_id": portfolio_id,
                    "kind": deposit.kind.value,
                    "issuer": deposit.issuer.strip(),
                    "cdi_pct": str(deposit.cdi_pct),
                    "principal": str(deposit.principal),
                    "applied_on": deposit.applied_on.isoformat(),
                    "maturity": deposit.maturity.isoformat() if deposit.maturity else None,
                }
            )
            .execute()
        )
        rows = cast(list[dict[str, Any]], response.data)
        return str(rows[0]["id"])

    def delete_deposit(self, portfolio_id: str, deposit_id: str) -> None:
        (
            self._client.table("bank_deposits")
            .delete()
            .eq("portfolio_id", portfolio_id)
            .eq("id", deposit_id)
            .execute()
        )
