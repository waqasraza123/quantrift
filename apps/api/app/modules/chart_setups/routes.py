import asyncio
from typing import Annotated

from fastapi import APIRouter, File, Form, Request, Response, UploadFile
from pydantic import ValidationError

from app.core.errors import AppError
from app.core.rate_limit import RateLimitBackendUnavailable
from app.modules.chart_setups.remote import read_remote_chart
from app.modules.chart_setups.schemas import ChartSetupPreview, PriceCalibration
from app.modules.chart_setups.service import analyze_chart_image

router = APIRouter(prefix="/chart-setups", tags=["chart-setups"])


@router.post("/preview", response_model=ChartSetupPreview)
async def preview_chart_setup(
    request: Request,
    response: Response,
    file: Annotated[UploadFile | None, File()] = None,
    chart_url: Annotated[str | None, Form(max_length=2048)] = None,
    calibration_json: Annotated[str | None, Form(max_length=1024)] = None,
    image_digest: Annotated[str | None, Form(pattern=r"^[a-f0-9]{64}$")] = None,
) -> ChartSetupPreview:
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    settings = request.app.state.settings
    try:
        allowed = await request.app.state.rate_limiter.allow(
            f"chart-setup:{request.client.host if request.client else 'unknown'}",
            settings.chart_setup_requests_per_minute,
        )
        globally_allowed = await request.app.state.rate_limiter.allow(
            "chart-setup:global",
            settings.chart_setup_global_requests_per_minute,
        )
    except RateLimitBackendUnavailable as exc:
        raise AppError(
            503, "chart_setup_unavailable", "Chart analysis is temporarily busy. Try again shortly."
        ) from exc
    if not allowed or not globally_allowed:
        raise AppError(
            429, "chart_setup_rate_limit", "Please wait a minute before analyzing another chart."
        )
    if (file is None) == (not chart_url):
        raise AppError(422, "chart_input_required", "Upload a screenshot or paste one chart link.")
    calibration = None
    if calibration_json is not None:
        try:
            calibration = PriceCalibration.model_validate_json(calibration_json)
        except ValidationError as exc:
            raise AppError(
                422,
                "invalid_chart_calibration",
                "Choose two axis ticks at least 10% of the image apart. "
                "The upper price must be greater than the lower price.",
            ) from exc
    limit = min(settings.max_upload_file_bytes, settings.chart_setup_max_image_bytes)
    try:
        async with asyncio.timeout(30):
            if file is not None:
                image_bytes = await file.read(limit + 1)
                if len(image_bytes) > limit:
                    raise AppError(
                        413, "chart_image_too_large", "Choose a chart screenshot smaller than 3 MB."
                    )
            else:
                assert chart_url is not None
                image_bytes = await read_remote_chart(chart_url, limit)
            async with request.app.state.chart_setup_semaphore:
                return await asyncio.to_thread(
                    analyze_chart_image,
                    image_bytes,
                    calibration,
                    settings,
                    image_digest,
                )
    except TimeoutError as exc:
        raise AppError(
            504, "chart_setup_timeout", "This chart took too long to read. Try a closer crop."
        ) from exc
