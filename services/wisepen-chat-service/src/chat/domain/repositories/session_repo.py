from abc import ABC, abstractmethod
from typing import List, Tuple
from datetime import datetime
from chat.domain.entities import ChatSession, ResourceAttachmentRef, TemporaryAttachmentRef


class SessionRepository(ABC):
    """冷数据：会话仓储接口 (MongoDB)"""

    @abstractmethod
    async def create_session(self, session: ChatSession) -> ChatSession: pass

    @abstractmethod
    async def get_session(self, session_id: str) -> ChatSession: pass

    @abstractmethod
    async def get_session_for_user(self, session_id: str, user_id: str) -> ChatSession: pass

    @abstractmethod
    async def get_session_attachments(self, session_id: str, user_id: str) -> Tuple[List[TemporaryAttachmentRef], List[ResourceAttachmentRef]]: pass

    @abstractmethod
    async def update_session_summary(self, session_id: str, current_summary: str, summary_updated_at: datetime) -> None: pass

    @abstractmethod
    async def update_session_title(self, session_id: str, new_title: str) -> ChatSession: pass
