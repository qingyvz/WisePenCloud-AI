import json
import uuid
from typing import Any, Dict

from beanie import PydanticObjectId

from chat.application.agents import (
    Agent,
    AgentMemoryPolicy,
    AgentModelPolicy,
    AgentSpec,
    AgentToolAndSkillPolicy,
)
from chat.application.tools.core import (
    ToolDefinition,
    ToolExecutionError,
    ToolLLMSpec,
    ToolParametersSchema,
    ToolPolicy,
    ToolRiskLevel,
)
from chat.core.config.app_settings import settings
from chat.core.persistence import RedisAgentKey, RedisAgentRepository
from chat.domain.repositories import ModelRepository


_CALL_SUBAGENT_TOOL_NAME = "call_subagent"


class CreateSubAgentTool:
    def __init__(
        self,
        agent_repo: RedisAgentRepository,
        model_repo: ModelRepository,
    ) -> None:
        self._agent_repo = agent_repo
        self._model_repo = model_repo
        parameters_schema: Dict[str, Any] = {
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "Short name for the subagent.",
                },
                "description": {
                    "type": "string",
                    "description": "What this subagent is responsible for.",
                },
                "system_prompt": {
                    "type": "string",
                    "description": "System prompt that defines the subagent role and behavior.",
                },
                "model_id": {
                    "type": "string",
                    "description": "Optional model id. Defaults to the parent agent's current model.",
                },
                "provider_id": {
                    "type": "string",
                    "description": "Optional provider id. Defaults to the parent agent's current provider.",
                },
                "allowed_tool_names": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional tool allow-list for the subagent.",
                },
                "denied_tool_names": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional tool deny-list. call_subagent is always denied.",
                },
                "ttl_seconds": {
                    "type": "integer",
                    "description": "How long to keep the subagent definition in Redis.",
                    "default": 3600,
                },
            },
            "required": ["name", "system_prompt"],
        }
        self._definition = ToolDefinition(
            llm_spec=ToolLLMSpec(
                name="create_subagent",
                description=(
                    "Create a temporary subagent for delegated work. "
                    "Use this before call_subagent when a specialized helper is needed."
                ),
                parameters_schema=ToolParametersSchema(parameters_schema),
            ),
            policy=ToolPolicy(
                expose_by_default=True,
                persist_output=True,
                risk_level=ToolRiskLevel.LOW,
                required_context_keys=("session_id", "user_id", "agent_id", "model_id"),
                timeout_seconds=5.0,
                max_output_chars=settings.TOOL_RESULT_MAX_CHARS,
                allow_parallel=True,
            ),
        )

    @property
    def definition(self) -> ToolDefinition:
        return self._definition

    async def execute(self, context: dict[str, Any], **kwargs: Any) -> str:
        name = str(kwargs.get("name") or "").strip()
        system_prompt = str(kwargs.get("system_prompt") or "").strip()
        if not name:
            raise ToolExecutionError(reason="missing_name", detail_reason="Missing required argument: name.")
        if not system_prompt:
            raise ToolExecutionError(
                reason="missing_system_prompt",
                detail_reason="Missing required argument: system_prompt.",
            )

        user_id = str(context["user_id"])
        owner_agent_id = str(context["agent_id"])
        parent_session_id = str(context["session_id"])
        model_id = str(kwargs.get("model_id") or context["model_id"])
        provider_id = kwargs.get("provider_id") or context.get("provider_id")
        provider_id = str(provider_id) if provider_id else None

        try:
            await self._model_repo.get_model(PydanticObjectId(model_id), user_id=user_id)
        except Exception as exc:
            raise ToolExecutionError(
                reason="model_unavailable",
                detail_reason=f"Model is unavailable for this user: {model_id}",
                retryable=False,
            ) from exc

        allowed_tool_names = kwargs.get("allowed_tool_names")
        allow_tool_names = set(allowed_tool_names) if isinstance(allowed_tool_names, list) else None

        denied_tool_names = kwargs.get("denied_tool_names")
        deny_tool_names = set(denied_tool_names) if isinstance(denied_tool_names, list) else set()
        deny_tool_names.add(_CALL_SUBAGENT_TOOL_NAME)

        subagent_id = f"subagent_{uuid.uuid4().hex}"
        agent = Agent(
            agent_id=subagent_id,
            name=name,
            description=str(kwargs.get("description") or ""),
            version=1,
            spec=AgentSpec(
                system_prompt=system_prompt,
                auto_generate_title=False,
                model_policy=AgentModelPolicy(
                    default_model_id=model_id,
                    default_provider_id=provider_id,
                    allow_request_override=True,
                ),
                tool_and_skill_policy=AgentToolAndSkillPolicy(
                    allow_tool_names=allow_tool_names,
                    deny_tool_names=deny_tool_names,
                    enable_use_skill=True,
                ),
                memory_policy=AgentMemoryPolicy(
                    enable_chat_memory=True,
                    enable_persistence_chat_memory=False,
                    enable_chat_memory_summary=False,
                    enable_long_term_memory=False,
                ),
            ),
        )

        ttl_seconds = int(kwargs.get("ttl_seconds") or 3600)
        key = RedisAgentKey(
            user_id=owner_agent_id,
            namespace=f"session:{parent_session_id}:subagents",
            agent_id=subagent_id,
        )
        await self._agent_repo.save_agent(key=key, agent=agent, ttl_seconds=ttl_seconds)

        return json.dumps(
            {
                "status": "created",
                "subagent_id": subagent_id,
                "name": agent.name,
                "description": agent.description,
            },
            ensure_ascii=False,
        )
