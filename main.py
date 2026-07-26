"""
main.py —— API 服务入口

  POST /chat    { "user_id": "...", "message": "..." }  -> 多轮对话（自动带上该用户历史）
  POST /reset   { "user_id": "..." }                      -> 清空该用户的对话历史
  GET  /health                                            -> 健康检查
  GET  /users                                             -> 当前活跃的 user_id 列表（调试用）

启动:
  在项目根目录创建 .env 文件（可参考 .env）:
    OPENAI_API_KEY=sk-...
    OPENAI_BASE_URL=https://api.openai.com/v1   # 可选，自定义 OpenAI 兼容接口地址
    AGENT_DIR=./agents                          # 可选，默认就是这个
  uvicorn main:app --reload --port 8000

测试:
  curl -X POST http://localhost:8000/chat \\
    -H "Content-Type: application/json" \\
    -d '{"user_id": "alice", "message": "北京天气怎么样"}'
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from openai import APIError, OpenAI
from pydantic import BaseModel

from core import Agent, SessionStore

load_dotenv()  # 从项目根目录的 .env 加载 OPENAI_API_KEY / OPENAI_BASE_URL 等环境变量

AGENT_DIR = str(Path(__file__).parent / "agents")

app = FastAPI(title="Agent API", description="多用户多轮对话 agent 服务")

agent = Agent.from_dir(AGENT_DIR)
sessions = SessionStore(max_history_messages=40, idle_timeout_seconds=3600)
# api_key / base_url 从环境变量读取（OPENAI_API_KEY / OPENAI_BASE_URL，可在 .env 中配置）
client = OpenAI(
    api_key=os.environ.get("OPENAI_API_KEY"),
    base_url=os.environ.get("OPENAI_BASE_URL") or None,
)


class ChatRequest(BaseModel):
    user_id: str
    message: str


class ChatResponse(BaseModel):
    user_id: str
    reply: str
    history_length: int


class ResetRequest(BaseModel):
    user_id: str


@app.get("/health")
def health():
    return {
        "status": "ok",
        "agent": agent.name,
        "tools": list(agent.tools),
        "skills": list(agent.skills),
    }


@app.get("/users")
def users():
    return {"active_users": sessions.active_users()}


@app.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest):
    if not req.message.strip():
        raise HTTPException(status_code=400, detail="message 不能为空")

    # 1. 把用户消息追加进这个 user_id 专属的历史里
    session = sessions.append_and_trim(req.user_id, "user", req.message)

    # 2. 带着完整历史跑一轮（内部会在 session.messages 上原地追加 assistant/tool 消息）
    try:
        reply = agent.run_turn(client, session.messages)
    except APIError as e:
        raise HTTPException(status_code=502, detail=f"模型调用失败: {e}")

    # 3. 跑完之后再做一次截断，防止工具调用产生的中间消息把历史撑爆
    sessions.trim(req.user_id)

    return ChatResponse(user_id=req.user_id, reply=reply, history_length=len(session.messages))


@app.post("/reset")
def reset(req: ResetRequest):
    sessions.reset(req.user_id)
    return {"status": "ok", "user_id": req.user_id}
