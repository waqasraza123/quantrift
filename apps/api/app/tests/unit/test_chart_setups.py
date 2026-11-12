from datetime import UTC, datetime, timedelta
from decimal import Decimal
from io import BytesIO

import httpx
import pytest
from PIL import Image, ImageDraw
from pydantic import ValidationError

from app.config import Settings
from app.core.errors import AppError
from app.modules.chart_screenshots.ocr import ChartOcrResult, OcrPoint, OcrTextBox
from app.modules.chart_screenshots.schemas import ChartScreenshotCandle
from app.modules.chart_screenshots.types import ChartOcrStatus
from app.modules.chart_setups.calibration import infer_price_calibration, price_at
from app.modules.chart_setups.engine import build_paper_setup
from app.modules.chart_setups.remote import bounded_download, validate_chart_url
from app.modules.chart_setups.schemas import PaperSetup, PriceAnchor, PriceCalibration
from app.modules.chart_setups.service import analyze_chart_image


def trending_candles(*, bearish: bool = False) -> list[ChartScreenshotCandle]:
    closes = [
        Decimal("100")
        + Decimal(index) * Decimal("0.12")
        + (Decimal("0.8") if index % 2 == 0 else Decimal("-0.8"))
        for index in range(62)
    ]
    if bearish:
        closes = [Decimal("300") - close for close in closes]
    return [
        ChartScreenshotCandle(
            timestamp=datetime(2026, 1, 1, tzinfo=UTC) + timedelta(hours=index),
            open=close + (Decimal("0.1") if bearish else Decimal("-0.1")),
            close=close,
            high=close + (Decimal("0.3") if bearish else Decimal("0.2")),
            low=close - (Decimal("0.2") if bearish else Decimal("0.3")),
        )
        for index, close in enumerate(closes)
    ]


@pytest.mark.parametrize("bearish, decision", [(False, "BUY"), (True, "SELL")])
def test_setup_uses_worst_entry_for_reward_risk(bearish: bool, decision: str) -> None:
    setup = build_paper_setup(trending_candles(bearish=bearish))
    assert setup.decision == decision
    assert setup.entry_lower is not None
    assert setup.entry_upper is not None
    assert setup.stop_loss is not None
    worst = setup.entry_lower if bearish else setup.entry_upper
    risk = abs(worst - setup.stop_loss)
    assert (abs(setup.targets[0] - worst) / risk).quantize(Decimal("0.000001")) >= 2
    assert setup.entry_condition
    assert setup.invalidation


def test_rightmost_candle_does_not_change_setup() -> None:
    rows = trending_candles()
    original = build_paper_setup(rows)
    rows[-1] = rows[-1].model_copy(
        update={
            "open": Decimal("1"),
            "low": Decimal("1"),
            "high": Decimal("1000000"),
            "close": Decimal("1000000"),
        }
    )
    assert build_paper_setup(rows) == original


def test_insufficient_candles_never_include_trade_levels() -> None:
    setup = build_paper_setup(trending_candles()[:30])
    assert setup.decision == "WAIT"
    assert setup.entry_lower is None
    assert setup.stop_loss is None
    assert setup.targets == []


def test_wait_and_invalid_directional_levels_are_rejected() -> None:
    with pytest.raises(ValidationError):
        PaperSetup(summary="wait", targets=[Decimal("2")])
    with pytest.raises(ValidationError):
        PaperSetup(
            decision="BUY",
            summary="bad stop",
            entry_lower=Decimal("100"),
            entry_upper=Decimal("101"),
            stop_loss=Decimal("102"),
            targets=[Decimal("110")],
            reward_risk=Decimal("2"),
            entry_condition="confirm",
            invalidation="cancel",
        )


def test_calibration_maps_tick_positions_instead_of_chart_extremes() -> None:
    calibration = PriceCalibration(
        upper=PriceAnchor(position=Decimal("0.2"), price=Decimal("120")),
        lower=PriceAnchor(position=Decimal("0.8"), price=Decimal("60")),
    )
    assert price_at(Decimal("0.5"), calibration) == Decimal("90")
    assert price_at(Decimal("0"), calibration) == Decimal("140")
    with pytest.raises(ValidationError):
        PriceCalibration(upper=calibration.lower, lower=calibration.upper)


def ocr_labels(prices: list[str]) -> ChartOcrResult:
    return ChartOcrResult(
        status=ChartOcrStatus.SUCCEEDED,
        provider="test",
        confidence=Decimal("0.9"),
        text_boxes=[
            OcrTextBox(
                text=price,
                confidence=Decimal("0.9"),
                vertices=[OcrPoint(x=900, y=100 + index * 150)],
            )
            for index, price in enumerate(prices)
        ],
    )


def test_ocr_requires_consistent_linear_price_labels() -> None:
    calibration = infer_price_calibration(ocr_labels(["120", "100", "80"]), 1000, 600)
    assert calibration is not None
    assert calibration.upper.price == Decimal("120")
    assert infer_price_calibration(ocr_labels(["120", "90", "80"]), 1000, 600) is None
    assert infer_price_calibration(ocr_labels(["120", "100"]), 1000, 600) is None


@pytest.mark.parametrize(
    "url",
    [
        "http://www.tradingview.com/x/abcd/",
        "https://127.0.0.1/chart.png",
        "https://s3.tradingview.com.evil.example/chart.png",
        "https://s3.tradingview.com@127.0.0.1/chart.png",
        "https://s3.tradingview.com:8443/chart.png",
        "https://www.tradingview.com/chart/private/",
        "file:///private/chart.png",
    ],
)
def test_untrusted_or_private_chart_links_are_rejected(url: str) -> None:
    with pytest.raises(AppError):
        validate_chart_url(url)


@pytest.mark.asyncio
async def test_remote_redirect_cannot_escape_image_allowlist() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "http://127.0.0.1/secret.png"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(AppError):
            await bounded_download(client, "https://i.imgur.com/chart.png", 1000, "image/")


@pytest.mark.asyncio
async def test_remote_image_download_is_bounded() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"content-type": "image/png"}, content=b"x" * 20)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(AppError) as raised:
            await bounded_download(client, "https://i.imgur.com/chart.png", 10, "image/")
    assert raised.value.status_code == 413


def test_image_extraction_requests_scale_without_inventing_prices() -> None:
    image = Image.new("RGB", (800, 400), "white")
    drawing = ImageDraw.Draw(image)
    for index in range(60):
        x = 20 + index * 11
        y = 210 - index
        color = "#14a35c" if index % 2 == 0 else "#d64b4b"
        drawing.line((x + 2, y - 8, x + 2, y + 24), fill=color)
        drawing.rectangle((x, y, x + 5, y + 15), fill=color)
    output = BytesIO()
    image.save(output, format="PNG")
    preview = analyze_chart_image(output.getvalue(), None, Settings(chart_ocr_enabled=False))
    assert preview.status == "needs_calibration"
    assert preview.detected_candle_count >= 52
    assert preview.candles == []
    assert preview.setup.decision == "WAIT"
    assert preview.setup.targets == []
    with pytest.raises(AppError):
        analyze_chart_image(output.getvalue(), None, Settings(), "0" * 64)
