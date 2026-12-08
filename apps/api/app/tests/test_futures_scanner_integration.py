from datetime import timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.candles.models import Candle
from app.modules.futures_scanner.models import FuturesScanRun
from app.modules.futures_scanner.persistence import read_input_bars, read_scan, save_scan
from app.modules.futures_scanner.schemas import (
    Horizon,
    HorizonResult,
    RankingPolicy,
    ScanRequest,
    ScanResult,
)
from app.modules.workspaces.models import Workspace
from app.tests.unit.test_futures_scanner import OBSERVED, bars

pytestmark = pytest.mark.integration


async def test_futures_evidence_uses_shared_candles_and_is_scoped_immutable_and_fingerprinted(
    db_session: AsyncSession,
    workspace: Workspace,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.modules.futures_scanner.persistence.utc_now", lambda: OBSERVED)
    result = ScanResult(
        scan_id=str(uuid4()),
        started_at=OBSERVED,
        completed_at=OBSERVED,
        candle_cutoff_at=OBSERVED,
        expires_at=OBSERVED + timedelta(minutes=1),
        request=ScanRequest(horizon=Horizon.INTRADAY),
        policy=RankingPolicy(),
        eligible_contract_count=1,
        liquid_contract_count=1,
        selected_symbols=["BTCUSDT"],
        universe_exclusions=[],
        warnings=[],
        results=[
            HorizonResult(
                horizon=Horizon.INTRADAY,
                context_timeframe="1h",
                setup_timeframe="5m",
                evaluated_count=1,
                qualified_long_count=0,
                qualified_short_count=0,
                longs=[],
                shorts=[],
                exclusions=[],
            )
        ],
    )
    async with db_session.begin_nested():
        stored = await save_scan(
            db_session, workspace.id, result, {"BTCUSDT": {"5m": bars(), "1h": bars("1h")}}
        )
    fetched = await read_scan(db_session, workspace.id, UUID(stored.scan_id))
    assert fetched.source_id == stored.source_id and len(fetched.input_series) == 2
    assert (
        await read_input_bars(db_session, workspace.id, UUID(stored.scan_id), "BTCUSDT", "5m")
        == bars()
    )
    with pytest.raises(AppError, match="not found"):
        await read_scan(db_session, uuid4(), UUID(stored.scan_id))
    with pytest.raises(DBAPIError):
        async with db_session.begin_nested():
            await db_session.execute(
                update(FuturesScanRun)
                .where(FuturesScanRun.id == UUID(stored.scan_id))
                .values(result_json={})
            )
    row = await db_session.scalar(
        select(Candle).where(Candle.source_id == stored.source_id).limit(1)
    )
    assert row is not None
    row.volume = row.volume + 1 if row.volume is not None else Decimal(1)
    await db_session.flush()
    with pytest.raises(AppError, match="missing or changed"):
        await read_input_bars(
            db_session, workspace.id, UUID(stored.scan_id), "BTCUSDT", row.timeframe
        )
