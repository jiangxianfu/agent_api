"""
sessions.py —— 多用户会话管理

每个 user_id 对应一份独立的消息历史，内存存储 + 线程锁。
生产环境要持久化的话，把 SessionStore 换成 Redis / DB 实现即可，接口不用变。
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Session:
    messages: list[dict[str, Any]] = field(default_factory=list)
    last_active: float = field(default_factory=time.time)


class SessionStore:
    def __init__(self, max_history_messages: int = 40, idle_timeout_seconds: int = 3600):
        self._sessions: dict[str, Session] = {}
        self._lock = threading.Lock()
        self.max_history_messages = max_history_messages
        self.idle_timeout_seconds = idle_timeout_seconds

    def get(self, user_id: str) -> Session:
        with self._lock:
            session = self._sessions.setdefault(user_id, Session())
            session.last_active = time.time()
            return session

    def reset(self, user_id: str) -> None:
        with self._lock:
            self._sessions.pop(user_id, None)

    def append_and_trim(self, user_id: str, role: str, content: Any) -> Session:
        session = self.get(user_id)
        with self._lock:
            session.messages.append({"role": role, "content": content})
            # 简单截断策略：只保留最近 N 条消息，防止历史无限增长
            # （更好的做法是做摘要压缩，这里先用最简单的滑窗）
            if len(session.messages) > self.max_history_messages:
                session.messages = session.messages[-self.max_history_messages:]
            return session

    def trim(self, user_id: str) -> None:
        """跑完一轮之后再截断一次，避免工具调用产生的中间消息把历史撑爆。"""
        with self._lock:
            session = self._sessions.get(user_id)
            if session and len(session.messages) > self.max_history_messages:
                session.messages = session.messages[-self.max_history_messages:]

    def sweep_idle(self) -> int:
        """清理超时未活动的会话，返回清理数量。可以定期调用或加个后台任务。"""
        now = time.time()
        with self._lock:
            idle_ids = [
                uid for uid, s in self._sessions.items()
                if now - s.last_active > self.idle_timeout_seconds
            ]
            for uid in idle_ids:
                del self._sessions[uid]
            return len(idle_ids)

    def active_users(self) -> list[str]:
        with self._lock:
            return list(self._sessions.keys())
