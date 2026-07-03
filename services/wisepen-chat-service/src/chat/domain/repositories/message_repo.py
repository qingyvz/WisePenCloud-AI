from abc import ABC, abstractmethod
from typing import List
from datetime import datetime
from chat.domain.entities import ChatMessage


class MessageRepository(ABC):
    """冷数据：历史消息仓储接口 (MongoDB)"""

    @abstractmethod
    async def save_messages(self, messages: List[ChatMessage]) -> None: pass

    @abstractmethod
    async def list_session_messages(
        self,
        session_id: str,
        after: datetime = None,
        limit: int = 50,
    ) -> List[ChatMessage]:
        pass

