import base64
import hashlib
from datetime import UTC, datetime
from decimal import Decimal
from io import BytesIO

from PIL import Image, UnidentifiedImageError
from pydantic import ValidationError

from app.config import Settings
from app.core.errors import AppError
from app.modules.candles.timeframes import Timeframe
from app.modules.chart_screenshots.ocr import get_chart_ocr_provider
from app.modules.chart_screenshots.parser import (
    ChartImageBounds,
    ChartImageExtractionConfig,
    ChartImageExtractionTuning,
    extract_candles_from_png,
)
from app.modules.chart_setups.calibration import infer_price_calibration, price_at
from app.modules.chart_setups.engine import MINIMUM_CANDLES, build_paper_setup
from app.modules.chart_setups.schemas import (
    ChartSetupPreview,
    PaperSetup,
    PreviewCandle,
    PriceCalibration,
)


def prepare_image(image_bytes: bytes, max_pixels: int) -> tuple[bytes, int, int]:
    try:
        with Image.open(BytesIO(image_bytes)) as image:
            if image.format not in {"PNG", "JPEG"} or getattr(image, "n_frames", 1) != 1:
                raise AppError(
                    422, "unsupported_chart_image", "Choose a PNG or JPEG chart screenshot."
                )
            if image.width * image.height > max_pixels:
                raise AppError(
                    413,
                    "chart_dimensions_too_large",
                    "Crop the screenshot to the price chart and try again.",
                )
            image.thumbnail((1000, 750))
            prepared = image.convert("RGB")
            prepared.info.clear()
            output = BytesIO()
            prepared.save(output, format="PNG")
            return output.getvalue(), prepared.width, prepared.height
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise AppError(
            422, "unsupported_chart_image", "Choose a readable PNG or JPEG chart screenshot."
        ) from exc


def analyze_chart_image(
    image_bytes: bytes,
    calibration: PriceCalibration | None,
    settings: Settings,
    expected_image_digest: str | None = None,
) -> ChartSetupPreview:
    prepared, width, height = prepare_image(image_bytes, settings.chart_setup_max_pixels)
    digest = hashlib.sha256(prepared).hexdigest()
    if expected_image_digest is not None and digest != expected_image_digest:
        raise AppError(
            409,
            "chart_image_changed",
            "This chart image changed. Analyze it again before confirming the scale.",
        )
    extraction = extract_candles_from_png(
        prepared,
        ChartImageExtractionConfig(
            timeframe=Timeframe.ONE_HOUR,
            window_start=datetime(2000, 1, 1, tzinfo=UTC),
            price_min=Decimal("1"),
            price_max=Decimal("2"),
            bounds=None,
            tuning=ChartImageExtractionTuning(candle_colors_only=True, column_gap_tolerance=0),
        ),
    )
    preview = ChartSetupPreview(
        status="needs_calibration",
        setup=PaperSetup(summary="Confirm two price labels so we can calculate accurate levels."),
        image_preview="data:image/png;base64," + base64.b64encode(prepared).decode("ascii"),
        image_width=width,
        image_height=height,
        image_digest=digest,
        detected_candle_count=len(extraction.candles),
        extraction_confidence=extraction.confidence,
        warnings=list(extraction.warnings),
    )
    if not extraction.supported_for_analysis:
        preview.status = "unsupported"
        preview.setup = PaperSetup(
            summary="Use red/green candles or OHLC bars with the price axis visible."
        )
        return preview
    if extraction.confidence < settings.chart_image_min_extraction_confidence:
        preview.status = "review_required"
        preview.setup = PaperSetup(
            summary="The candles are unclear. Crop to the main price chart with distinct colors."
        )
        return preview
    if len(extraction.candles) <= MINIMUM_CANDLES:
        preview.status = "review_required"
        preview.setup = PaperSetup(
            summary=f"Zoom out to show at least {MINIMUM_CANDLES + 1} candles, then try again."
        )
        return preview
    preview.calibration_source = "manual" if calibration is not None else None
    if calibration is None and settings.chart_ocr_enabled:
        try:
            ocr = get_chart_ocr_provider(settings.chart_ocr_provider).extract_text(
                prepared,
                settings.chart_ocr_timeout_seconds,
            )
            if ocr.confidence is None or ocr.confidence >= settings.chart_ocr_min_confidence:
                calibration = infer_price_calibration(ocr, width, height)
            if calibration is not None:
                preview.calibration_source = "ocr"
        except Exception:
            preview.warnings.append(
                "Automatic price reading is unavailable. Confirm two price labels below."
            )
    if calibration is None:
        return preview
    bounds = extraction.parser_metadata_json.get("chartBounds")
    if not isinstance(bounds, dict):
        raise AppError(
            422, "chart_bounds_missing", "Crop the screenshot to the chart and try again."
        )
    chart_bounds = ChartImageBounds(**bounds)
    maximum = price_at(Decimal(chart_bounds.top) / height, calibration)
    minimum = price_at(Decimal(chart_bounds.bottom) / height, calibration)
    if minimum <= 0 or maximum <= minimum:
        if preview.calibration_source == "ocr":
            preview.calibration_source = None
            preview.warnings.append("Automatic labels did not fit the chart. Confirm two ticks.")
            return preview
        raise AppError(
            422,
            "invalid_chart_calibration",
            "The price labels do not match this chart. Choose two visible axis ticks.",
        )
    try:
        candles = [
            row.model_copy(
                update={
                    key: minimum + (getattr(row, key) - 1) * (maximum - minimum)
                    for key in ("open", "high", "low", "close")
                }
            )
            for row in extraction.candles
        ]
        preview.candles = [PreviewCandle.model_validate(row.model_dump()) for row in candles]
    except ValidationError as exc:
        raise AppError(
            422, "invalid_chart_calibration", "Check the two price labels and try again."
        ) from exc
    preview.calibration = calibration
    preview.status = "completed"
    preview.setup = build_paper_setup(candles)
    return preview
