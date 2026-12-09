from datetime import datetime
from uuid import UUID

from sqlalchemy import and_, exists, or_, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.candles.models import Candle
from app.modules.data_sources.models import DataSource
from app.modules.market_scans.models import MarketWatchlist, MarketWatchlistItem
from app.modules.research_scanner.contracts import DiscoveryConfiguration
from app.modules.symbols.models import Symbol


def public_spot(source: DataSource, symbol: Symbol) -> bool:
    if (
        source.credential_ref_id is not None
        or symbol.market_type != "crypto"
        or symbol.symbol.endswith(".P")
    ):
        return False
    market = source.config_json.get("market")
    if market not in {None, "spot"}:
        return False
    return (
        source.provider in {"binance_public_rest", "binance"}
        and source.source_type in {"api_polling", "websocket_live"}
    ) or (market == "spot" and source.config_json.get("public_dataset") is True)


async def select_universe(
    session: AsyncSession,
    workspace_id: UUID,
    configuration: DiscoveryConfiguration,
    cutoff: datetime,
) -> tuple[list[dict[str, str]], bool]:
    query = (
        select(DataSource, Symbol)
        .join(Candle, and_(Candle.source_id == DataSource.id, Candle.workspace_id == workspace_id))
        .join(Symbol, Symbol.id == Candle.symbol_id)
        .where(
            DataSource.workspace_id == workspace_id,
            Candle.timestamp < cutoff,
            Candle.is_final.is_(True),
            Candle.timeframe.in_([item.value for item in configuration.timeframes]),
            Symbol.market_type == "crypto",
            DataSource.credential_ref_id.is_(None),
        )
        .distinct()
        .order_by(Symbol.symbol, DataSource.id)
    )
    if configuration.universe == "watchlist":
        watchlist = await session.scalar(
            select(MarketWatchlist).where(
                MarketWatchlist.id == configuration.watchlist_id,
                MarketWatchlist.workspace_id == workspace_id,
                MarketWatchlist.status != "archived",
            )
        )
        if watchlist is None:
            raise AppError(
                404,
                "research_watchlist_missing",
                "Research watchlist is unavailable in this workspace.",
            )
        if watchlist.status != "active":
            raise AppError(
                409,
                "research_watchlist_paused",
                "The selected historical research watchlist is paused.",
            )
        query = query.where(
            exists(
                select(MarketWatchlistItem.id).where(
                    MarketWatchlistItem.watchlist_id == watchlist.id,
                    MarketWatchlistItem.workspace_id == workspace_id,
                    MarketWatchlistItem.symbol_id == Symbol.id,
                    MarketWatchlistItem.source_id == DataSource.id,
                    MarketWatchlistItem.is_active.is_(True),
                )
            )
        )
    if configuration.universe == "collection":
        query = query.where(
            tuple_(DataSource.id, Symbol.id).in_(
                [(item.source_id, item.symbol_id) for item in configuration.datasets]
            )
        )
    query = query.where(
        DataSource.config_json["market"].astext.is_(None)
        | (DataSource.config_json["market"].astext == "spot")
    )
    known = and_(
        DataSource.provider.in_(["binance_public_rest", "binance"]),
        DataSource.source_type.in_(["api_polling", "websocket_live"]),
    )
    explicit = and_(
        DataSource.config_json["market"].astext == "spot",
        DataSource.config_json["public_dataset"].as_boolean().is_(True),
    )
    query = query.where(or_(known, explicit), ~Symbol.symbol.endswith(".P"))
    rows = (await session.execute(query.limit(configuration.max_datasets + 1))).all()
    accepted = [
        {
            "source_id": str(source.id),
            "symbol_id": str(symbol.id),
            "symbol": symbol.symbol,
            "exchange": source.provider,
            "market": "spot",
        }
        for source, symbol in rows
        if public_spot(source, symbol)
    ]
    truncated = (
        len(accepted) > configuration.max_datasets or len(rows) == configuration.max_datasets + 1
    )
    return accepted[: configuration.max_datasets], truncated
