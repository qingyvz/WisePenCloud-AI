import uuid
from typing import Any, Callable, Dict

from beanie import PydanticObjectId

from chat.application.events import ErrorEvent, StepFinishEvent
from chat.application.tools.core import (
    ToolDefinition,
    ToolExecutionError,
    ToolLLMSpec,
    ToolParametersSchema,
    ToolPolicy,
    ToolRiskLevel,
)
from chat.core.config.app_settings import settings
from chat.core.persistence import RedisAgentKey, RedisAgentRepository, RedisSubAgentSessionRepository
from chat.domain.entities import ChatSession


class CallSubAgentTool:
    def __init__(
        self,
        agent_repo: RedisAgentRepository,
        subagent_session_repo: RedisSubAgentSessionRepository,
        subagent_coordinator_factory: Callable[[], Any],
    ) -> None:
        self._agent_repo = agent_repo
        self._subagent_session_repo = subagent_session_repo
        self._subagent_coordinator_factory = subagent_coordinator_factory
        parameters_schema: Dict[str, Any] = {
            "type": "object",
            "properties": {
                "subagent_id": {
                    "type": "string",
                    "description": "The subagent id returned by create_subagent.",
                },
                "task": {
                    "type": "string",
                    "description": "The concrete task for the subagent to complete.",
                },
                "runtime_options": {
                    "type": "object",
                    "description": "Optional model runtime overrides for this subagent call.",
                },
            },
            "required": ["subagent_id", "task"],
        }
        self._definition = ToolDefinition(
            llm_spec=ToolLLMSpec(
                name="call_subagent",
                description=(
                    "Call an existing subagent and return its final answer as tool output. "
                    "Use this after create_subagent."
                ),
                parameters_schema=ToolParametersSchema(parameters_schema),
            ),
            policy=ToolPolicy(
                expose_by_default=True,
                persist_output=True,
                risk_level=ToolRiskLevel.LOW,
                required_context_keys=("session_id", "user_id", "agent_id", "model_id"),
                timeout_seconds=120.0,
                max_output_chars=settings.TOOL_RESULT_MAX_CHARS,
                allow_parallel=True,
            ),
        )

    @property
    def definition(self) -> ToolDefinition:
        return self._definition

    async def execute(self, context: dict[str, Any], **kwargs: Any) -> str:
        subagent_id = str(kwargs.get("subagent_id") or "").strip()
        task = str(kwargs.get("task") or "").strip()
        if not subagent_id:
            raise ToolExecutionError(
                reason="missing_subagent_id",
                detail_reason="Missing required argument: subagent_id.",
            )
        if not task:
            raise ToolExecutionError(reason="missing_task", detail_reason="Missing required argument: task.")

        parent_session_id = str(context["session_id"])
        owner_agent_id = str(context["agent_id"])
        key = RedisAgentKey(
            user_id=owner_agent_id,
            namespace=f"session:{parent_session_id}:subagents",
            agent_id=subagent_id,
        )
        subagent = await self._agent_repo.get_agent(key)
        if subagent is None:
            raise ToolExecutionError(
                reason="subagent_not_found",
                detail_reason=f"Subagent not found: {subagent_id}",
                retryable=False,
            )

        session = await self._subagent_session_repo.create_session(
            ChatSession(
                user_id=owner_agent_id,
                agent_id=subagent.agent_id,
                agent_version=subagent.version,
                title=subagent.name,
            )
        )

        model_id = (
            subagent.spec.model_policy.default_model_id
            or context.get("model_id")
            or settings.DEFAULT_MODEL_ID
        )
        provider_id = subagent.spec.model_policy.default_provider_id or context.get("provider_id")
        runtime_options = kwargs.get("runtime_options")
        if runtime_options is not None and not isinstance(runtime_options, dict):
            runtime_options = None

        coordinator = self._subagent_coordinator_factory()
        final_output: str | None = None
        error_output: str | None = None

        async for event in coordinator.handle_chat(
            user_id=owner_agent_id,
            session_id=str(session.id),
            user_query=task,
            background_tasks=None,
            model_id=PydanticObjectId(model_id),
            provider_id=PydanticObjectId(provider_id) if provider_id else None,
            runtime_options=runtime_options,
            frontend_states=None,
            user_defined_attachment_ids=None,
            user_defined_allow_tool_names=None,
            user_defined_deny_tool_names=None,
            user_defined_on_demand_skill_ids=None,
            user_defined_force_enabled_skill_ids=None,
        ):
            if isinstance(event, ErrorEvent):
                error_output = event.error_text
            elif isinstance(event, StepFinishEvent) and event.is_finished:
                final_output = event.final_assistant_message.content or ""

        if error_output is not None:
            raise ToolExecutionError(
                reason="subagent_call_failed",
                detail_reason=error_output,
                retryable=True,
            )

        return final_output or f"[Subagent {subagent_id} returned no final output. trace={uuid.uuid4().hex}]"
