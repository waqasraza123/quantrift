from dataclasses import dataclass
from typing import Protocol

from langchain_openai import ChatOpenAI
from pydantic import BaseModel

from app.config import Settings


@dataclass(frozen=True)
class StructuredReply:
    parsed: BaseModel | None
    input_tokens: int | None
    output_tokens: int | None
    refused: bool = False
    model: str | None = None


class StructuredChat(Protocol):
    async def invoke(
        self, schema: type[BaseModel], instructions: str, payload: str
    ) -> StructuredReply: ...


class OpenAIStructuredChat:
    def __init__(
        self,
        settings: Settings,
        *,
        model: str,
        temperature: float,
        timeout: int,
        max_output_tokens: int,
    ) -> None:
        self.model = ChatOpenAI(
            model=model,
            api_key=settings.openai_api_key,
            base_url=settings.openai_base_url,
            temperature=temperature,
            timeout=timeout,
            max_tokens=max_output_tokens,
            max_retries=0,
            store=False,
        )

    async def invoke(
        self, schema: type[BaseModel], instructions: str, payload: str
    ) -> StructuredReply:
        result = await self.model.with_structured_output(
            schema, method="json_schema", strict=True, include_raw=True
        ).ainvoke([("system", instructions), ("human", payload)])
        raw = result.get("raw")
        usage = getattr(raw, "usage_metadata", None) or {}
        metadata = getattr(raw, "additional_kwargs", None) or {}
        reported_model = (getattr(raw, "response_metadata", None) or {}).get("model_name")
        return StructuredReply(
            parsed=result.get("parsed") if isinstance(result.get("parsed"), schema) else None,
            input_tokens=usage.get("input_tokens")
            if type(usage.get("input_tokens")) is int and usage["input_tokens"] >= 0
            else None,
            output_tokens=usage.get("output_tokens")
            if type(usage.get("output_tokens")) is int and usage["output_tokens"] >= 0
            else None,
            refused=bool(metadata.get("refusal")),
            model=reported_model if isinstance(reported_model, str) else None,
        )
