"""Renda fixa bancária na página Carteira: cadastro, rendimento, impostos e FGC."""

import datetime as dt
from decimal import Decimal

import streamlit as st

from application.dtos.bank_deposit import AddBankDepositRequest, BankDepositRow
from domain.entities.bank_deposit import DepositKind
from domain.exceptions import DomainError
from presentation.components import cache
from presentation.components.formatting import format_brl, format_number, format_ratio_as_pct
from presentation.components.glossary import help_text
from presentation.components.session import PageContext
from presentation.pages import guide

FLASH_KEY = "bank_deposit_flash"
_LIST_HEIGHT = 520


def _pct(value: Decimal | None) -> str:
    return "—" if value is None else format_ratio_as_pct(float(value))


def _add_form(ctx: PageContext) -> None:
    with (
        st.popover("Adicionar CDB, LCI ou LCA", icon=":material/add:"),
        st.form("add_bank_deposit", border=False),
    ):
        col1, col2 = st.columns(2)
        kind = col1.selectbox(
            "Tipo",
            list(DepositKind),
            format_func=lambda k: k.value + (" (isenta de IR)" if k.income_tax_exempt else ""),
        )
        issuer = col2.text_input(
            "Banco emissor",
            placeholder="Ex.: Banco Inter",
            help="O banco que emitiu o título (aparece na nota), não a corretora onde comprou. "
            "É ele que conta no limite do FGC.",
        )
        col3, col4 = st.columns(2)
        cdi_pct = col3.number_input(
            "% do CDI", min_value=50.0, max_value=300.0, value=100.0, step=1.0, format="%.2f"
        )
        principal = col4.number_input(
            "Valor aplicado (R$)", min_value=0.0, step=100.0, format="%.2f"
        )
        col5, col6 = st.columns(2)
        applied_on = col5.date_input(
            "Data da aplicação",
            value=dt.date.today(),
            max_value=dt.date.today(),
            format="DD/MM/YYYY",
        )
        maturity = col6.date_input("Vencimento (opcional)", value=None, format="DD/MM/YYYY")
        submitted = st.form_submit_button("Adicionar", type="primary")
    if not submitted:
        return
    if kind is None or principal <= 0 or not issuer.strip() or not isinstance(applied_on, dt.date):
        st.error("Informe banco, valor aplicado e data da aplicação.")
        return
    try:
        ctx.container.add_bank_deposit.execute(
            AddBankDepositRequest(
                user_id=ctx.user_id,
                portfolio_id=ctx.portfolio_id,
                kind=kind,
                issuer=issuer.strip(),
                cdi_pct=Decimal(str(cdi_pct)),
                principal=Decimal(str(principal)),
                applied_on=applied_on,
                maturity=maturity if isinstance(maturity, dt.date) else None,
            )
        )
    except DomainError as error:
        st.error(str(error))
        return
    cache.invalidate()
    st.session_state[FLASH_KEY] = f"{kind.value} {issuer.strip()} adicionado."
    st.rerun()


def _deposit(ctx: PageContext, row: BankDepositRow) -> None:
    with st.container(border=True):
        maturity = f" · vence {row.maturity:%d/%m/%Y}" if row.maturity else ""
        st.markdown(
            f"**{row.kind.value} {row.issuer}** · {format_number(float(row.cdi_pct))}% do CDI"
            f"{maturity}"
        )
        st.caption(
            f"Aplicado {format_brl(row.principal)} em {row.applied_on:%d/%m/%Y} ({row.days} dias)"
        )
        if row.gross_value is None:
            st.caption(row.message)
        else:
            exempt = row.kind.income_tax_exempt
            iof_note = f"{_pct(row.iof_rate)} do rendimento" if row.iof else "isento (30+ dias)"
            ir_note = "isento (LCI/LCA)" if exempt else f"alíquota {_pct(row.income_tax_rate)}"
            cells = [
                (
                    "Valor bruto",
                    format_brl(row.gross_value),
                    f"+{format_ratio_as_pct(row.gross_return)} · CDI "
                    f"{format_ratio_as_pct(row.cdi_return)} no período",
                ),
                ("IOF no resgate", f"− {format_brl(row.iof)}", iof_note),
                ("IR no resgate", f"− {format_brl(row.income_tax)}", ir_note),
                (
                    "Líquido se resgatar hoje",
                    format_brl(row.net_value),
                    f"+{format_ratio_as_pct(row.net_return)} líquido",
                ),
            ]
            # Texto em vez de st.metric: quatro métricas lado a lado cortam o valor.
            for column, (label, value, note) in zip(st.columns(4), cells, strict=True):
                column.caption(label)
                column.markdown(f"**{value}**  \n:gray[{note}]")
            if row.next_tax_date is not None:
                st.caption(
                    f"A alíquota de IR cai para {_pct(row.next_tax_rate)} em "
                    f"{row.next_tax_date:%d/%m/%Y}."
                )
        if st.button("Remover", key=f"del_deposit_{row.id}"):
            ctx.container.delete_bank_deposit.execute(ctx.portfolio_id, row.id)
            cache.invalidate()
            st.rerun()


def render(ctx: PageContext) -> None:
    st.subheader("Renda fixa bancária", help=help_text("bank_deposit_taxes"))
    guide.links(ctx.guide_page, ["bank_deposit_taxes"])
    st.caption(
        "CDB, RDB, LC, LCI e LCA pós-fixados (% do CDI). O valor é recalculado pelo CDI "
        "diário; os impostos são os de um resgate hoje. Entram na Alocação Alvo como "
        "Renda Fixa Brasil."
    )
    flash = st.session_state.pop(FLASH_KEY, None)
    if flash:
        st.success(flash)
    _add_form(ctx)
    report = ctx.container.list_bank_deposits.execute(ctx.portfolio_id)
    if not report.rows:
        st.caption("Nenhuma aplicação cadastrada.")
        return

    for fgc in report.fgc:
        st.warning(
            f"**FGC:** você tem {format_brl(fgc.total)} em **{fgc.issuer}**. O FGC garante até "
            f"R$ 250.000,00 por CPF e por instituição; **{format_brl(fgc.uncovered)} ficam "
            "sem cobertura** se o banco quebrar."
        )
    if report.fgc_global_exceeded:
        st.warning(
            "**FGC:** a soma das aplicações passa de R$ 1.000.000,00, o teto global de "
            "garantias por CPF a cada 4 anos."
        )
    st.caption(
        "O limite do FGC vale por conglomerado: bancos do mesmo grupo somam juntos, mesmo "
        "com nomes diferentes."
    )

    cols = st.columns(3)
    cols[0].metric("Aplicado", format_brl(report.total_principal))
    cols[1].metric("Valor bruto", format_brl(report.total_gross))
    cols[2].metric("Líquido se resgatar hoje", format_brl(report.total_net))
    if report.as_of is not None:
        st.caption(f"Posição com o CDI até {report.as_of:%d/%m/%Y}.")
    box = st.container(height=_LIST_HEIGHT if len(report.rows) > 3 else "content", border=False)
    with box:
        for row in report.rows:
            _deposit(ctx, row)
