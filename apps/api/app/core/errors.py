from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import DBAPIError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError


class ErrorDetail(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    code: str
    message: str
    request_id: str = Field(serialization_alias="requestId")
    details: list[dict[str, Any]] | None = None


class ErrorResponse(BaseModel):
    error: ErrorDetail


class AppError(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        super().__init__(message)


def get_request_id(request: Request) -> str:
    return str(getattr(request.state, "request_id", "unknown"))


def create_error_response(
    request: Request,
    status_code: int,
    code: str,
    message: str,
    details: list[dict[str, Any]] | None = None,
) -> JSONResponse:
    request.state.error_code = code
    error_response = ErrorResponse(
        error=ErrorDetail(
            code=code,
            message=message,
            request_id=get_request_id(request),
            details=details,
        )
    )
    return JSONResponse(
        status_code=status_code,
        content=error_response.model_dump(exclude_none=True, by_alias=True),
    )


async def handle_http_exception(request: Request, exception: Exception) -> JSONResponse:
    if not isinstance(exception, HTTPException):
        return await handle_unexpected_exception(request, exception)
    message = (
        str(exception.detail) if exception.detail else HTTPStatus(exception.status_code).phrase
    )
    return create_error_response(
        request=request,
        status_code=exception.status_code,
        code="http_error",
        message=message,
    )


async def handle_app_error(request: Request, exception: Exception) -> JSONResponse:
    if not isinstance(exception, AppError):
        return await handle_unexpected_exception(request, exception)
    return create_error_response(
        request=request,
        status_code=exception.status_code,
        code=exception.code,
        message=exception.message,
    )


async def handle_validation_exception(
    request: Request,
    exception: Exception,
) -> JSONResponse:
    if not isinstance(exception, RequestValidationError):
        return await handle_unexpected_exception(request, exception)
    validation_details = [
        {
            "location": [str(location_part) for location_part in error["loc"]],
            "message": str(error["msg"]),
            "type": str(error["type"]),
        }
        for error in exception.errors()
    ]
    return create_error_response(
        request=request,
        status_code=422,
        code="validation_error",
        message="Request validation failed",
        details=validation_details,
    )


async def handle_unexpected_exception(request: Request, exception: Exception) -> JSONResponse:
    request.app.state.logger.exception(
        "unexpected_error",
        extra={"request_id": get_request_id(request)},
    )
    return create_error_response(
        request=request,
        status_code=500,
        code="internal_error",
        message="Unexpected server error",
    )


async def handle_database_exception(request: Request, exception: Exception) -> JSONResponse:
    sqlstate = (
        getattr(exception.orig, "sqlstate", None) if isinstance(exception, DBAPIError) else None
    )
    if sqlstate in {"42703", "42P01"}:
        status_code, code = 503, "database_schema_incompatible"
    elif isinstance(exception, PoolTimeoutError) or sqlstate in {"55P03", "57014"}:
        status_code, code = 503, "database_timeout"
    elif isinstance(exception, DBAPIError) and (
        exception.connection_invalidated
        or (sqlstate and (sqlstate.startswith("08") or sqlstate in {"57P01", "57P03"}))
    ):
        status_code, code = 503, "database_unavailable"
    else:
        status_code, code = 500, "database_request_failed"
    request.app.state.logger.warning(
        "database_request_failed",
        extra={"request_id": get_request_id(request), "error_code": code, "sqlstate": sqlstate},
    )
    return create_error_response(
        request, status_code, code, "The database could not complete the request"
    )


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, handle_app_error)
    app.add_exception_handler(HTTPException, handle_http_exception)
    app.add_exception_handler(RequestValidationError, handle_validation_exception)
    app.add_exception_handler(DBAPIError, handle_database_exception)
    app.add_exception_handler(PoolTimeoutError, handle_database_exception)
    app.add_exception_handler(Exception, handle_unexpected_exception)
