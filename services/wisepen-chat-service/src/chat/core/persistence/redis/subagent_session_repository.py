import json
from datetime import datetime
from typing import List, Tuple

import redis.asyncio as redis
from beanie import PydanticObjectId

from chat.core.config.app_settings import settings
from chat.domain.entities import ChatSession, ResourceAttachmentRef, TemporaryAttachmentRef
from chat.domain.error_codes import ChatErrorCode
from chat.domain.repositories import SessionRepository
from common.core.exceptions import ServiceException


class RedisSubAgentSessionRepository(SessionRepository):
    def __init__(self) -> None:
        self.redis = redis.from_url(settings.REDIS_URL, decode_responses=True)
        self.ttl = 3600

    def _get_key(self, user_id: str, session_id: str) -> str:
        return f"wisepen:chat:subagent:session:{user_id}:{session_id}"

    async def create_session(self, session: ChatSession) -> ChatSession:
        if session.id is None:
            session.id = PydanticObjectId()
        redis_key = self._get_key(session.user_id, str(session.id))
        raw = session.model_dump_json()
        await self.redis.set(redis_key, raw, ex=self.ttl)
        return session

    async def get_session(self, session_id: str) -> ChatSession:
        pattern = f"wisepen:chat:subagent:session:*:{session_id}"
        async for redis_key in self.redis.scan_iter(match=pattern, count=10):
            raw = await self.redis.get(redis_key)
            if raw:
                return ChatSession(**json.loads(raw))
        raise ServiceException(ChatErrorCode.SESSION_NOT_FOUND)

    async def get_session_for_user(self, session_id: str, user_id: str) -> ChatSession:
        raw = await self.redis.get(self._get_key(user_id, session_id))
        if raw is None:
            raise ServiceException(ChatErrorCode.SESSION_NOT_FOUND)
        return ChatSession(**json.loads(raw))

    async def get_session_attachments(
        self,
        session_id: str,
        user_id: str,
    ) -> Tuple[List[TemporaryAttachmentRef], List[ResourceAttachmentRef]]:
        await self.get_session_for_user(session_id, user_id)
        return [], []

    async def update_session_summary(
        self,
        session_id: str,
        current_summary: str,
        summary_updated_at: datetime,
    ) -> None:
        session = await self.get_session(session_id)
        session.current_summary = current_summary
        session.summary_updated_at = summary_updated_at
        await self.create_session(session)

    async def update_session_title(self, session_id: str, new_title: str) -> ChatSession:
        session = await self.get_session(session_id)
        session.title = new_title
        await self.create_session(session)
        return session
