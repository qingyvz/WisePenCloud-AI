import json
from datetime import datetime
from typing import List

import redis.asyncio as redis

from chat.core.config.app_settings import settings
from chat.domain.entities import ChatMessage
from chat.domain.repositories import MessageRepository


class RedisSubAgentMessageRepository(MessageRepository):
    def __init__(self) -> None:
        self.redis = redis.from_url(settings.REDIS_URL, decode_responses=True)
        self.ttl = 3600

    def _get_key(self, session_id: str) -> str:
        return f"wisepen:chat:subagent:messages:{session_id}"

    def _serialize(self, messages: List[ChatMessage]) -> List[str]:
        return [
            json.dumps(
                msg.model_dump(mode="json", exclude={"id", "persisted_output_placeholder"}),
                ensure_ascii=False,
            )
            for msg in messages
        ]

    async def save_messages(self, messages: List[ChatMessage]) -> None:
        if not messages:
            return
        session_id = messages[0].session_id
        serialized = self._serialize(messages)
        key = self._get_key(session_id)
        async with self.redis.pipeline(transaction=True) as pipe:
            await pipe.rpush(key, *serialized)
            await pipe.expire(key, self.ttl)
            await pipe.execute()

    async def list_session_messages(
        self,
        session_id: str,
        after: datetime = None,
        limit: int = 50,
    ) -> List[ChatMessage]:
        raw_messages = await self.redis.lrange(self._get_key(session_id), -limit, -1)
        messages = [ChatMessage(**json.loads(raw)) for raw in raw_messages]
        if after is not None:
            messages = [message for message in messages if message.created_at > after]
        return messages
