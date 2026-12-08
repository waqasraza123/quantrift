import asyncio
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.rate_limit import RateLimitBackendUnavailable
from app.dependencies import database_session
from app.modules.futures_scanner.intent import resolve_request
from app.modules.futures_scanner.models import FuturesScanRun
from app.modules.futures_scanner.persistence import read_input_bars, read_scan
from app.modules.futures_scanner.schemas import FuturesBar, RankingPolicy, ScanRequest, ScanResult
from app.modules.futures_scanner.service import FuturesScanner
from app.modules.permissions.dependencies import require_permission
from app.modules.permissions.registry import Permission

router = APIRouter(prefix="/workspaces/{workspace_id}/futures-scanner", tags=["futures-scanner"])


@router.get("/configuration")
async def configuration(
    workspace_id: UUID, request: Request, response: Response
) -> dict[str, object]:
    response.headers["Cache-Control"] = "no-store"
    settings = request.app.state.settings
    return {
        "enabled": settings.futures_scanner_enabled,
        "market": "binance_usdt_perpetual_futures",
        "defaults": ScanRequest().model_dump(mode="json"),
        "policy": RankingPolicy.model_validate_json(
            settings.futures_scanner_policy_json
        ).model_dump(mode="json"),
        "horizons": {
            "intraday": {"context": "1h", "setup": "5m"},
            "swing": {"context": "4h", "setup": "1h"},
        },
    }


@router.post(
    "/scan",
    response_model=ScanResult,
    dependencies=[Depends(require_permission(Permission.SCANS_WRITE))],
)
async def scan_futures(
    workspace_id: UUID,
    payload: ScanRequest,
    request: Request,
    response: Response,
    session: Annotated[AsyncSession, Depends(database_session)],
) -> ScanResult:
    response.headers["Cache-Control"] = "no-store"
    settings = request.app.state.settings
    if not settings.futures_scanner_enabled:
        raise AppError(503, "futures_scanner_disabled", "The Binance Futures screener is disabled.")
    resolved = resolve_request(payload)
    try:
        allowed = await request.app.state.rate_limiter.allow(f"futures-scanner:{workspace_id}", 1)
        globally_allowed = (
            await request.app.state.rate_limiter.allow("futures-scanner:global", 2)
            if allowed
            else False
        )
    except RateLimitBackendUnavailable as exc:
        raise AppError(
            503,
            "futures_scanner_unavailable",
            "Scan rate limiting is unavailable. Try again shortly.",
        ) from exc
    if not allowed or not globally_allowed:
        raise AppError(
            429,
            "futures_scan_rate_limit",
            "Please wait a minute before requesting another Futures scan.",
        )
    scanner: FuturesScanner = request.app.state.futures_scanner
    scan = asyncio.create_task(scanner.scan(resolved, session, workspace_id))

    async def disconnect() -> None:
        while not await request.is_disconnected():
            await asyncio.sleep(0.25)

    disconnected = asyncio.create_task(disconnect())
    try:
        done, _ = await asyncio.wait({scan, disconnected}, return_when=asyncio.FIRST_COMPLETED)
        if scan in done:
            return await scan
        raise AppError(499, "futures_scan_cancelled", "The Futures scan was cancelled.")
    finally:
        for task in (scan, disconnected):
            if not task.done():
                task.cancel()
        await asyncio.gather(scan, disconnected, return_exceptions=True)


@router.get("/runs")
async def list_runs(
    workspace_id: UUID,
    response: Response,
    session: Annotated[AsyncSession, Depends(database_session)],
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[dict[str, object]]:
    response.headers["Cache-Control"] = "no-store"
    rows = await session.scalars(
        select(FuturesScanRun)
        .where(
            FuturesScanRun.workspace_id == workspace_id,
        )
        .order_by(FuturesScanRun.created_at.desc(), FuturesScanRun.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return [
        {
            "scan_id": str(row.id),
            "created_at": row.created_at.isoformat(),
            "horizon": row.result_json["request"]["horizon"],
            "completed_at": row.result_json["completed_at"],
            "expires_at": row.result_json["expires_at"],
        }
        for row in rows
    ]


@router.get("/runs/{run_id}", response_model=ScanResult)
async def get_run(
    workspace_id: UUID,
    run_id: UUID,
    response: Response,
    session: Annotated[AsyncSession, Depends(database_session)],
) -> ScanResult:
    response.headers["Cache-Control"] = "no-store"
    return await read_scan(session, workspace_id, run_id)


@router.get("/runs/{run_id}/candles", response_model=list[FuturesBar])
async def get_input_candles(
    workspace_id: UUID,
    run_id: UUID,
    symbol: str,
    response: Response,
    session: Annotated[AsyncSession, Depends(database_session)],
    timeframe: Annotated[str, Query(pattern="^(5m|1h|4h)$")],
) -> list[FuturesBar]:
    response.headers["Cache-Control"] = "no-store"
    return await read_input_bars(session, workspace_id, run_id, symbol, timeframe)
