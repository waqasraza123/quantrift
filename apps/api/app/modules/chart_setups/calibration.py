import re
from decimal import Decimal

from app.modules.chart_screenshots.ocr import ChartOcrResult, OcrTextBox
from app.modules.chart_setups.schemas import PriceAnchor, PriceCalibration

PRICE_LABEL = re.compile(r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?")


def infer_price_calibration(
    result: ChartOcrResult,
    width: int,
    height: int,
) -> PriceCalibration | None:
    anchors: list[tuple[Decimal, PriceAnchor]] = []
    for box in result.text_boxes:
        anchor = price_anchor(box, width, height)
        if anchor is not None:
            anchors.append(anchor)
    best: list[PriceAnchor] = []
    for x, _ in anchors:
        aligned = sorted(
            {
                point.position: point
                for column, point in anchors
                if abs(column - x) < Decimal("0.04")
            }.values(),
            key=lambda point: point.position,
        )
        if len(aligned) < 3:
            continue
        first, last = aligned[0], aligned[-1]
        if last.position - first.position < Decimal("0.25") or first.price <= last.price:
            continue
        slope = (last.price - first.price) / (last.position - first.position)
        tolerance = (first.price - last.price) * Decimal("0.005")
        if any(
            abs(first.price + slope * (point.position - first.position) - point.price) > tolerance
            for point in aligned
        ):
            continue
        if len(aligned) > len(best):
            best = aligned
    if not best:
        return None
    return PriceCalibration(upper=best[0], lower=best[-1])


def price_anchor(box: OcrTextBox, width: int, height: int) -> tuple[Decimal, PriceAnchor] | None:
    text = box.text.strip()
    if not box.vertices or PRICE_LABEL.fullmatch(text) is None:
        return None
    x = Decimal(sum(point.x for point in box.vertices)) / len(box.vertices) / width
    y = Decimal(sum(point.y for point in box.vertices)) / len(box.vertices) / height
    if x < Decimal("0.78") or not Decimal("0.03") < y < Decimal("0.97"):
        return None
    value = Decimal(text.replace(",", ""))
    exponent = value.as_tuple().exponent
    if value <= 0 or value.adjusted() > 11 or not isinstance(exponent, int) or exponent < -12:
        return None
    return x, PriceAnchor(position=y, price=value)


def price_at(position: Decimal, calibration: PriceCalibration) -> Decimal:
    slope = (calibration.lower.price - calibration.upper.price) / (
        calibration.lower.position - calibration.upper.position
    )
    return calibration.upper.price + (position - calibration.upper.position) * slope
