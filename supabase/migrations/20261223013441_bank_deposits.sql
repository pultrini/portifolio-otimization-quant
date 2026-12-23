-- Renda fixa bancária pós-fixada (CDB, RDB, LC, LCI, LCA) atrelada ao CDI.
--
-- O valor atual não é gravado: é calculado com o CDI diário da camada Gold a partir
-- do valor aplicado, da data e do % do CDI. A FK composta (portfolio_id, user_id)
-- garante que a aplicação só aponta para carteira do próprio usuário.

create table public.bank_deposits (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users (id) on delete cascade,
    portfolio_id uuid not null,
    kind text not null check (kind in ('CDB', 'RDB', 'LC', 'LCI', 'LCA')),
    issuer text not null check (char_length(btrim(issuer)) between 1 and 80),
    cdi_pct numeric(6, 2) not null check (cdi_pct between 50 and 300),
    principal numeric(20, 2) not null check (principal > 0),
    applied_on date not null,
    maturity date,
    created_at timestamptz not null default now(),
    check (maturity is null or maturity > applied_on),
    foreign key (portfolio_id, user_id)
        references public.portfolios (id, user_id) on delete cascade
);

create index bank_deposits_portfolio_idx on public.bank_deposits (portfolio_id, applied_on);
create index bank_deposits_user_idx on public.bank_deposits (user_id);

alter table public.bank_deposits enable row level security;

create policy "bank_deposits_own_rows" on public.bank_deposits
    for all
    to authenticated
    using ((select auth.uid()) = user_id)
    with check ((select auth.uid()) = user_id);
