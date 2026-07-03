from collections.abc import Callable

from chat.application.agents.models import Agent
from chat.core.persistence.redis.agent_repository import RedisAgentKey, RedisAgentRepository


class RedisAgentResolver:
    def __init__(
        self,
        repository: RedisAgentRepository,
        key_factory: Callable[[str | None], RedisAgentKey],
    ) -> None:
        self._repository = repository
        self._key_factory = key_factory

    async def resolve(self, agent_id: str | None) -> Agent | None:
        if agent_id is None:
            return None
        return await self._repository.get_agent(self._key_factory(agent_id))
