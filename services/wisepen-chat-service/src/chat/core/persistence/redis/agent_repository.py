import json
from dataclasses import dataclass

import redis.asyncio as redis

from chat.application.agents.models import Agent
from chat.core.config.app_settings import settings


@dataclass(frozen=True)
class RedisAgentKey:
    user_id: str
    namespace: str
    agent_id: str


class RedisAgentRepository:
    def __init__(self) -> None:
        self.redis = redis.from_url(settings.REDIS_URL, decode_responses=True)

    def _get_key(self, key: RedisAgentKey) -> str:
        return f"wisepen:chat:agent:{key.user_id}:{key.namespace}:{key.agent_id}"

    def _get_pattern(self, key_prefix: RedisAgentKey) -> str:
        return f"wisepen:chat:agent:{key_prefix.user_id}:{key_prefix.namespace}:{key_prefix.agent_id}*"

    async def save_agent(
        self,
        key: RedisAgentKey,
        agent: Agent,
        ttl_seconds: int | None = None,
    ) -> Agent:
        redis_key = self._get_key(key)
        raw = agent.model_dump_json()
        if ttl_seconds is None:
            await self.redis.set(redis_key, raw)
        else:
            await self.redis.set(redis_key, raw, ex=ttl_seconds)
        return agent

    async def get_agent(self, key: RedisAgentKey) -> Agent | None:
        if "*" in (key.user_id, key.namespace, key.agent_id):
            async for redis_key in self.redis.scan_iter(match=self._get_key(key), count=10):
                raw = await self.redis.get(redis_key)
                if raw:
                    return Agent(**json.loads(raw))
            return None
        raw = await self.redis.get(self._get_key(key))
        if raw is None:
            return None
        return Agent(**json.loads(raw))

    async def list_agents(self, key_prefix: RedisAgentKey) -> list[Agent]:
        agents: list[Agent] = []
        async for redis_key in self.redis.scan_iter(match=self._get_pattern(key_prefix)):
            raw = await self.redis.get(redis_key)
            if raw:
                agents.append(Agent(**json.loads(raw)))
        return agents
