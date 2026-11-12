from decimal import Decimal
from typing import Annotated, Literal

from pydantic import Field, model_validator

from app.core.schemas import ApiSchema

PositivePrice = Annotated[Decimal, Field(gt=0, allow_inf_nan=False)]


class PriceAnchor(ApiSchema):
    position: Decimal = Field(ge=0, le=1)
    price: Decimal = Field(gt=0, max_digits=24, decimal_places=12)


class PriceCalibration(ApiSchema):
    upper: PriceAnchor
    lower: PriceAnchor

    @model_validator(mode="after")
    def validate_scale(self) -> "PriceCalibration":
        if self.lower.position - self.upper.position < Decimal("0.1"):
            raise ValueError("Choose two price ticks at least 10% of the image height apart")
        if self.upper.price <= self.lower.price:
            raise ValueError("The upper tick price must be greater than the lower tick price")
        return self


class PaperSetup(ApiSchema):
    decision: Literal["BUY", "SELL", "WAIT"] = "WAIT"
    summary: str
    entry_lower: PositivePrice | None = None
    entry_upper: PositivePrice | None = None
    stop_loss: PositivePrice | None = None
    targets: list[PositivePrice] = Field(default_factory=list, max_length=2)
    reward_risk: Decimal | None = None
    entry_condition: str | None = None
    invalidation: str | None = None
    evidence: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_levels(self) -> "PaperSetup":
        lower, upper, stop = self.entry_lower, self.entry_upper, self.stop_loss
        if self.decision == "WAIT":
            if any(value is not None for value in (lower, upper, stop, self.reward_risk)):
                raise ValueError("WAIT cannot include entry, stop, or reward/risk levels")
            if self.targets:
                raise ValueError("WAIT cannot include targets")
            return self
        if lower is None or upper is None or stop is None or not self.targets or lower > upper:
            raise ValueError("Directional setups require an ordered entry zone, stop, and targets")
        sign = Decimal("1") if self.decision == "BUY" else Decimal("-1")
        worst_entry = upper if self.decision == "BUY" else lower
        if (lower - stop) * sign <= 0 or (upper - stop) * sign <= 0:
            raise ValueError("Stop must be beyond the entry zone in the loss direction")
        distances = [(target - worst_entry) * sign for target in self.targets]
        if any(distance <= 0 for distance in distances) or distances != sorted(set(distances)):
            raise ValueError("Targets must be distinct and ordered in the profit direction")
        actual_ratio = distances[0] / ((worst_entry - stop) * sign)
        if actual_ratio.quantize(Decimal("0.000001")) < 2 or self.reward_risk != Decimal("2"):
            raise ValueError("First target must provide at least 2:1 reward/risk")
        if not self.entry_condition or not self.invalidation:
            raise ValueError("Directional setups require confirmation and cancellation conditions")
        return self


class PreviewCandle(ApiSchema):
    open: PositivePrice
    high: PositivePrice
    low: PositivePrice
    close: PositivePrice


class ChartSetupPreview(ApiSchema):
    status: Literal["needs_calibration", "review_required", "completed", "unsupported"]
    setup: PaperSetup
    image_preview: str
    image_width: int
    image_height: int
    image_digest: str
    detected_candle_count: int = Field(ge=0, le=240)
    candles: list[PreviewCandle] = Field(default_factory=list)
    extraction_confidence: Decimal = Decimal("0")
    calibration: PriceCalibration | None = None
    calibration_source: Literal["manual", "ocr"] | None = None
    warnings: list[str] = Field(default_factory=list)
    engine_version: str = "chart-paper-setup-v1"
    limitations: list[str] = Field(
        default_factory=lambda: [
            "Conditional paper setup from this image only; verify current market prices.",
            "The rightmost candle is excluded because it may still be forming.",
            "Targets are rule-based projections, not predictions or observed liquidity levels.",
        ]
    )
