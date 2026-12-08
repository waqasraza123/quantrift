from datetime import UTC, datetime
from decimal import Decimal, localcontext
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import AfterValidator, BeforeValidator, Field, field_validator, model_validator

from app.core.time import utc_now
from app.modules.ai_research.schemas import Contract
from app.modules.candles.timeframes import (
    Timeframe,
    timeframe_duration,
    timestamp_aligns_with_timeframe,
)

ENGINE_VERSION = "historical_paper_v1"
QUEUE = "paper_simulations"
TERMINAL = {"completed", "cancelled", "failed"}


def exact_input(value: object) -> object:
    if isinstance(value, float):
        raise ValueError(
            "Authoritative quantities and costs require exact decimal strings, not binary floating-point inputs"
        )
    return value


def canonical_money(value: Decimal) -> Decimal:
    with localcontext() as context:
        context.prec = 80
        return value.quantize(Decimal("0.00000001"))


Money = Annotated[
    Decimal,
    BeforeValidator(exact_input),
    Field(ge=0, le=Decimal("10000000000000000"), max_digits=38, decimal_places=8),
    AfterValidator(canonical_money),
]
Quantity = Annotated[
    Decimal,
    BeforeValidator(exact_input),
    Field(gt=0, le=Decimal("1000000000000"), max_digits=24, decimal_places=12),
]


class Costs(Contract):
    version: Literal["paper_costs_v1"] = "paper_costs_v1"
    fee_percent: Decimal = Field(default=Decimal("0.100000"), ge=0, le=10, decimal_places=6)
    fixed_cost: Money = Decimal("0.00000000")
    adjustment_bps: Decimal = Field(default=Decimal("5.000000"), ge=0, le=1000, decimal_places=6)

    @field_validator("fee_percent", "adjustment_bps")
    @classmethod
    def canonical_rate(cls, value: Decimal) -> Decimal:
        with localcontext() as context:
            context.prec = 80
            return value.quantize(Decimal("0.000001"))

    @field_validator("fee_percent", "adjustment_bps", mode="before")
    @classmethod
    def exact_cost(cls, value: object) -> object:
        return exact_input(value)


class Series(Contract):
    symbol_id: UUID
    source_id: UUID


class PortfolioCreate(Contract):
    request_id: UUID
    name: str = Field(min_length=1, max_length=120)
    starting_balance: Money = Field(gt=0, le=Decimal("1000000000000"))
    currency: Literal["USDT"] = "USDT"


class RunCreate(Contract):
    request_id: UUID
    start_at: datetime
    end_at: datetime
    timeframe: Timeframe = Timeframe.FIVE_MINUTES
    series: tuple[Series, ...] = Field(min_length=1, max_length=10)
    costs: Costs = Field(default_factory=Costs)
    previous_run_id: UUID | None = None

    @field_validator("start_at", "end_at")
    @classmethod
    def utc(cls, value: datetime) -> datetime:
        if value.utcoffset() is None:
            raise ValueError("Historical boundaries require a UTC offset")
        return value.astimezone(UTC)

    @model_validator(mode="after")
    def period(self) -> Self:
        if self.start_at >= self.end_at or self.end_at > utc_now():
            raise ValueError("Select an ordered completed historical period")
        if not all(
            timestamp_aligns_with_timeframe(value, self.timeframe)
            for value in (self.start_at, self.end_at)
        ):
            raise ValueError("Replay boundaries must align with native candle closes")
        if len({item.symbol_id for item in self.series}) != len(self.series):
            raise ValueError("Select one explicit source per symbol")
        return self


class RunConfiguration(Contract):
    engine_version: Literal["historical_paper_v1"] = ENGINE_VERSION
    timeframe: Timeframe
    start_at: datetime
    end_at: datetime
    series: tuple[Series, ...]
    costs: Costs
    starting_balance: Money
    currency: Literal["USDT"]
    money_places: Literal[8] = 8
    quantity_places: Literal[12] = 12
    price_places: Literal[12] = 12
    fill_convention: Literal["next_finalized_close"] = "next_finalized_close"
    cost_basis: Literal["weighted_average_including_costs"] = "weighted_average_including_costs"

    @property
    def steps(self) -> int:
        return (self.end_at - self.start_at) // timeframe_duration(self.timeframe)


class Command(Contract):
    request_id: UUID
    action: Literal["advance", "pause", "resume", "cancel", "prepare"]
    steps: int = Field(default=1, ge=1, le=10000)
    expected_clock: datetime

    @field_validator("expected_clock")
    @classmethod
    def utc_clock(cls, value: datetime) -> datetime:
        if value.utcoffset() is None:
            raise ValueError("Replay clock requires an explicit UTC offset")
        return value.astimezone(UTC)


class DecisionCreate(Contract):
    request_id: UUID
    expected_clock: datetime
    symbol_id: UUID
    side: Literal["acquire", "dispose"]
    quantity: Quantity
    reasoning: str = Field(min_length=1, max_length=4000)
    snapshot_id: UUID | None = None
    assessment_id: UUID | None = None
    experiment_id: UUID | None = None
    paper_plan_id: UUID | None = None
    journal_entry_id: UUID | None = None
    correction_of: UUID | None = None
    supporting_evidence: tuple[str, ...] = Field(default=(), max_length=20)
    contradictory_evidence: tuple[str, ...] = Field(default=(), max_length=20)

    @field_validator("expected_clock")
    @classmethod
    def utc_clock(cls, value: datetime) -> datetime:
        return Command.utc_clock(value)


class Position(Contract):
    quantity: Decimal = Field(default=Decimal(0), ge=0)
    basis: Decimal = Field(default=Decimal(0), ge=0)
    realized: Decimal = Decimal(0)


class Account(Contract):
    cash: Decimal = Field(ge=0)
    positions: dict[str, Position] = Field(default_factory=dict)
    costs: Decimal = Decimal(0)
    fees: Decimal = Decimal(0)
    adjustments: Decimal = Decimal(0)
    realized: Decimal = Decimal(0)
    transactions: int = 0
    positive: int = 0
    negative: int = 0
    neutral: int = 0


class Fill(Contract):
    quantity: Decimal
    reference_price: Decimal
    simulated_price: Decimal
    gross_value: Decimal
    fee: Decimal
    fixed_cost: Decimal
    price_adjustment: Decimal
    total_cost: Decimal
    cash_delta: Decimal
    basis_removed: Decimal
    realized: Decimal | None
    account: Account


class Valuation(Contract):
    at: datetime
    complete: bool
    cash: Decimal
    holdings_value: Decimal | None
    equity: Decimal | None
    unrealized: Decimal | None
    holdings: dict[str, dict[str, str | None]]
    warnings: tuple[str, ...]


class ReviewCreate(Contract):
    request_id: UUID
    reflection: str = Field(min_length=1, max_length=4000)
    hypothesis_status: Literal["consistent", "inconsistent", "inconclusive"] = "inconclusive"
    observation_status: Literal["supported", "disputed", "not_evaluated"] = "not_evaluated"
    lessons: tuple[str, ...] = Field(default=(), max_length=10)
    outcome_id: UUID | None = None
    later_snapshot_id: UUID | None = None

    @field_validator("lessons")
    @classmethod
    def bounded_lessons(cls, values: tuple[str, ...]) -> tuple[str, ...]:
        if any(not item.strip() or len(item) > 800 for item in values):
            raise ValueError("Lessons must be nonempty bounded text")
        return values
