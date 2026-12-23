"""Contrato de persistência das aplicações de renda fixa bancária."""

from typing import Protocol

from domain.entities.bank_deposit import BankDeposit


class BankDepositRepository(Protocol):
    def list_deposits(self, portfolio_id: str) -> list[BankDeposit]: ...

    def add_deposit(self, user_id: str, portfolio_id: str, deposit: BankDeposit) -> str:
        """Grava a aplicação e devolve o id."""
        ...

    def delete_deposit(self, portfolio_id: str, deposit_id: str) -> None: ...
