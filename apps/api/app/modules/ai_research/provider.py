from dataclasses import dataclass
from typing import Protocol

from app.config import Settings
from app.modules.ai_research.prompts import PROMPTS
from app.modules.ai_research.schemas import AgentConfiguration, AgentRole, Contract
from app.modules.llm_adapters.structured_chat import OpenAIStructuredChat


@dataclass(frozen=True)
class ModelReply:
    parsed: Contract | None
    input_tokens: int | None
    output_tokens: int | None
    refused: bool = False
    model: str | None = None


class ResearchModel(Protocol):
    async def invoke(self, role: AgentRole, schema: type[Contract], payload: str) -> ModelReply: ...


class OpenAIResearchModel:
    def __init__(self, settings: Settings, configuration: AgentConfiguration) -> None:
        self.model = OpenAIStructuredChat(
            settings,
            model=configuration.model,
            temperature=configuration.temperature,
            timeout=configuration.call_timeout_seconds,
            max_output_tokens=configuration.max_output_tokens,
        )

    async def invoke(self, role: AgentRole, schema: type[Contract], payload: str) -> ModelReply:
        result = await self.model.invoke(schema, PROMPTS[role].instructions, payload)
        return ModelReply(
            parsed=result.parsed if isinstance(result.parsed, schema) else None,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            refused=result.refused,
            model=result.model,
        )
