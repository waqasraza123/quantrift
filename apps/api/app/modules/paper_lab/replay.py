from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.ai_research.service import fingerprint
from app.modules.candles.timeframes import timeframe_duration
from app.modules.paper_lab.accounting import amount, performance, simulate, value_account
from app.modules.paper_lab.data import candle_identity, window
from app.modules.paper_lab.models import (
    HistoricalValuation,
    HypotheticalDecision,
    PaperCandleReference,
    PaperSimulationRun,
    SimulatedTransaction,
    VirtualLedgerEntry,
)
from app.modules.paper_lab.schemas import Account, RunConfiguration, Valuation


async def prepare_batch(session: AsyncSession, run: PaperSimulationRun, batch_size: int) -> bool:
    config = RunConfiguration.model_validate(run.configuration_json)
    duration = timeframe_duration(config.timeframe)
    first = config.start_at - duration + duration * run.prepared_count
    last = min(config.end_at - duration, first + duration * (batch_size - 1))
    if run.prepared_count <= config.steps:
        rows = await window(session, run, config, first, last, pinned=False)
        hashes = []
        for (symbol, timestamp), row in sorted(
            rows.items(), key=lambda item: (item[0][1], str(item[0][0]))
        ):
            digest = candle_identity(row)
            session.add(
                PaperCandleReference(
                    id=uuid4(),
                    workspace_id=run.workspace_id,
                    run_id=run.id,
                    symbol_id=symbol,
                    candle_id=row.id,
                    timestamp=timestamp,
                    fingerprint=digest,
                )
            )
            hashes.append(digest)
        for digest in hashes:
            run.dataset_hash = fingerprint({"previous": run.dataset_hash, "candle": digest})
        run.prepared_count += (last - first) // duration + 1
    if run.prepared_count == config.steps + 1:
        account = Account.model_validate(run.account_json)
        existing = await session.scalar(
            select(VirtualLedgerEntry.id).where(VirtualLedgerEntry.run_id == run.id).limit(1)
        )
        if existing is None:
            session.add(
                VirtualLedgerEntry(
                    id=uuid4(),
                    workspace_id=run.workspace_id,
                    run_id=run.id,
                    identity_key="starting_funds",
                    ordinal=0,
                    accounting_at=config.start_at,
                    kind="starting_funds",
                    cash_delta=config.starting_balance,
                    quantity_delta=0,
                    balance=config.starting_balance,
                )
            )
            valuation = value_account(account, config.start_at, {})
            session.add(
                HistoricalValuation(
                    id=uuid4(),
                    workspace_id=run.workspace_id,
                    run_id=run.id,
                    at=config.start_at,
                    complete=True,
                    equity=valuation.equity,
                    input_hash=run.dataset_hash,
                    result_json=valuation.model_dump(mode="json"),
                )
            )
        await session.flush()
        run.status = "paused"
        return True
    return False


async def advance_batch(session: AsyncSession, run: PaperSimulationRun, batch_size: int) -> bool:
    config = RunConfiguration.model_validate(run.configuration_json)
    duration = timeframe_duration(config.timeframe)
    if run.target_at is None:
        raise AppError(
            409, "paper_target_missing", "Replay job requires an explicit user-selected target."
        )
    last_boundary = min(run.target_at, run.replay_at + duration * batch_size)
    rows = await window(
        session, run, config, run.replay_at - duration, last_boundary - duration, pinned=True
    )
    decisions = (
        await session.scalars(
            select(HypotheticalDecision)
            .where(
                HypotheticalDecision.run_id == run.id,
                HypotheticalDecision.workspace_id == run.workspace_id,
                HypotheticalDecision.status == "pending",
                HypotheticalDecision.eligible_at <= last_boundary,
            )
            .order_by(HypotheticalDecision.eligible_at, HypotheticalDecision.ordinal)
            .with_for_update()
        )
    ).all()
    ledger_order = (
        await session.scalar(
            select(func.max(VirtualLedgerEntry.ordinal)).where(VirtualLedgerEntry.run_id == run.id)
        )
        or 0
    )
    account = Account.model_validate(run.account_json)
    boundary = run.replay_at + duration
    while boundary <= last_boundary:
        prices = {
            str(series.symbol_id): rows[(series.symbol_id, boundary - duration)].close
            for series in config.series
        }
        for decision in decisions:
            if decision.eligible_at != boundary:
                continue
            candle = rows[(decision.symbol_id, boundary - duration)]
            if candle.volume is None or candle.volume <= 0:
                decision.status, decision.error_code = "rejected", "paper_unresolved_liquidity"
                continue
            try:
                fill = simulate(
                    account,
                    str(decision.symbol_id),
                    decision.side,
                    decision.quantity,
                    candle.close,
                    config.costs,
                )
            except AppError as error:
                if error.code not in {
                    "paper_insufficient_cash",
                    "paper_insufficient_holdings",
                    "paper_numeric_range",
                }:
                    raise
                decision.status, decision.error_code = "rejected", error.code
                continue
            transaction = SimulatedTransaction(
                id=uuid4(),
                workspace_id=run.workspace_id,
                run_id=run.id,
                decision_id=decision.id,
                accounting_at=boundary,
                candle_id=candle.id,
                quantity=fill.quantity,
                simulated_price=fill.simulated_price,
                gross_value=fill.gross_value,
                fee=fill.fee,
                fixed_cost=fill.fixed_cost,
                price_adjustment=fill.price_adjustment,
                total_cost=fill.total_cost,
                cash_delta=fill.cash_delta,
                realized=fill.realized,
                details_json={
                    "referencePrice": str(fill.reference_price),
                    "decisionAt": decision.decision_at.isoformat(),
                    "eligibleAt": decision.eligible_at.isoformat(),
                    "accountingAt": boundary.isoformat(),
                    "candleOpenAt": candle.timestamp.isoformat(),
                    "candleAvailableAt": boundary.isoformat(),
                    "basisRemoved": str(fill.basis_removed),
                    "costAssumptions": config.costs.model_dump(mode="json"),
                    "configurationHash": fingerprint(run.configuration_json),
                    "correctionOf": str(decision.correction_of) if decision.correction_of else None,
                },
            )
            session.add(transaction)
            await session.flush()
            balance = account.cash
            for kind, cash_delta, quantity_delta in (
                (
                    "acquisition" if decision.side == "acquire" else "disposal",
                    -fill.gross_value if decision.side == "acquire" else fill.gross_value,
                    fill.quantity if decision.side == "acquire" else -fill.quantity,
                ),
                ("transaction_fee", -fill.fee, 0),
                ("fixed_cost", -fill.fixed_cost, 0),
            ):
                ledger_order += 1
                balance = amount(balance + cash_delta)
                session.add(
                    VirtualLedgerEntry(
                        id=uuid4(),
                        workspace_id=run.workspace_id,
                        run_id=run.id,
                        transaction_id=transaction.id,
                        identity_key=f"{transaction.id}:{kind}",
                        ordinal=ledger_order,
                        accounting_at=boundary,
                        kind=kind,
                        cash_delta=cash_delta,
                        quantity_delta=quantity_delta,
                        balance=balance,
                    )
                )
            if balance != fill.account.cash:
                raise AppError(
                    409,
                    "paper_ledger_mismatch",
                    "Virtual ledger and deterministic balance disagree.",
                )
            account = fill.account
            decision.status = "applied"
        valuation = value_account(account, boundary, prices)
        session.add(
            HistoricalValuation(
                id=uuid4(),
                workspace_id=run.workspace_id,
                run_id=run.id,
                at=boundary,
                complete=valuation.complete,
                equity=valuation.equity,
                input_hash=fingerprint(
                    {
                        str(series.symbol_id): candle_identity(
                            rows[(series.symbol_id, boundary - duration)]
                        )
                        for series in config.series
                    }
                ),
                result_json=valuation.model_dump(mode="json"),
            )
        )
        run.replay_at = boundary
        boundary += duration
    run.cash, run.account_json = account.cash, account.model_dump(mode="json")
    await session.flush()
    if run.replay_at == config.end_at:
        points = (
            await session.scalars(
                select(HistoricalValuation)
                .where(HistoricalValuation.run_id == run.id)
                .order_by(HistoricalValuation.at, HistoricalValuation.complete)
            )
        ).all()
        run.performance_json = performance(
            account,
            config.starting_balance,
            [Valuation.model_validate(point.result_json) for point in points],
        )
        run.status = "completed"
        return True
    if run.replay_at == run.target_at:
        run.status = "paused"
        return True
    return False
