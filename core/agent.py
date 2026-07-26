"""
agent.py —— Agent 定义（从目录加载 instructions / tools / skills）

与之前单文件版本的关键区别：run_turn() 不再自己维护历史，而是接收外部传入的
messages 列表并原地追加，这样上层（session store）可以按 user_id 分别保存历史，
实现多用户多轮对话。
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from openai import OpenAI

from .skills import Skill, load_skills
from .tools import Tool, load_tools

DEFAULT_MODEL = "gpt-4.1-mini"
DEFAULT_MAX_TURNS = 15


@dataclass
class AgentConfig:
    model: str = DEFAULT_MODEL
    max_turns: int = DEFAULT_MAX_TURNS
    temperature: float = 1.0

    @classmethod
    def from_env(cls) -> AgentConfig:
        """从环境变量读取配置（可在 .env 中设置）：
        AGENT_MODEL / AGENT_MAX_TURNS / AGENT_TEMPERATURE
        """
        return cls(
            model=os.environ.get("AGENT_MODEL", DEFAULT_MODEL),
            max_turns=int(os.environ.get("AGENT_MAX_TURNS", DEFAULT_MAX_TURNS)),
            temperature=float(os.environ.get("AGENT_TEMPERATURE", "1.0")),
        )


@dataclass
class Agent:
    name: str
    instructions: str
    config: AgentConfig
    tools: dict[str, Tool] = field(default_factory=dict)
    skills: dict[str, Skill] = field(default_factory=dict)

    @classmethod
    def from_dir(cls, path: str | Path) -> Agent:
        agent_dir = Path(path).resolve()
        instructions_path = agent_dir / "instructions.md"
        if not instructions_path.exists():
            raise FileNotFoundError(f"{agent_dir} 缺少 instructions.md")

        return cls(
            name=agent_dir.name,
            instructions=instructions_path.read_text(encoding="utf-8"),
            config=AgentConfig.from_env(),
            tools=load_tools(agent_dir / "tools"),
            skills=load_skills(agent_dir / "skills"),
        )

    # ---------- 系统提示 ----------

    def system_prompt(self) -> str:
        parts = [self.instructions.strip()]
        if self.skills:
            parts.append("\n## 可用技能 (skills)")
            parts.append("默认不展开，需要时先调用 `load_skill(name)` 读取完整内容：")
            for skill in self.skills.values():
                parts.append(f"- **{skill.name}**: {skill.description}")
        return "\n".join(parts)

    def openai_tools(self) -> list[dict]:
        specs = [t.to_openai_tool() for t in self.tools.values()]
        if self.skills:
            specs.append({
                "type": "function",
                "function": {
                    "name": "load_skill",
                    "description": "加载某个技能的完整内容",
                    "parameters": {
                        "type": "object",
                        "properties": {"name": {"type": "string", "enum": list(self.skills.keys())}},
                        "required": ["name"],
                    },
                },
            })
        return specs

    def execute_tool(self, name: str, inputs: dict) -> str:
        if name == "load_skill":
            return self.skills[inputs["name"]].content
        if name in self.tools:
            try:
                return str(self.tools[name].call(**inputs))
            except Exception as e:
                return f"[error] 工具执行失败: {e}"
        return f"[error] 未知工具: {name}"

    # ---------- 运行一轮多轮对话中的一次交互 ----------

    def run_turn(self, client: OpenAI, messages: list[dict[str, Any]]) -> str:
        """
        messages: 完整历史（含刚追加的最新一条 user 消息），会被原地追加 assistant/tool 消息。
        返回最终的文本回复。
        """
        tools = self.openai_tools()
        system = self.system_prompt()

        for _ in range(self.config.max_turns):
            request_messages = [{"role": "system", "content": system}, *messages]
            request: dict[str, Any] = {
                "model": self.config.model,
                "messages": request_messages,
                "temperature": self.config.temperature,
                "max_tokens": 4096,
            }
            if tools:
                request["tools"] = tools

            response = client.chat.completions.create(**request)
            # print('response:', response)
            assistant = response.choices[0].message
            tool_calls = assistant.tool_calls or []

            assistant_message: dict[str, Any] = {
                "role": "assistant",
                "content": assistant.content or "",
            }
            if tool_calls:
                assistant_message["tool_calls"] = [
                    {
                        "id": tool_call.id,
                        "type": "function",
                        "function": {
                            "name": tool_call.function.name,
                            "arguments": tool_call.function.arguments,
                        },
                    }
                    for tool_call in tool_calls
                ]
            messages.append(assistant_message)

            if not tool_calls:
                return assistant.content or ""

            for tool_call in tool_calls:
                try:
                    inputs = json.loads(tool_call.function.arguments or "{}")
                except json.JSONDecodeError as e:
                    output = f"[error] 工具参数解析失败: {e}"
                else:
                    output = self.execute_tool(tool_call.function.name, inputs)
                messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": output,
                })

        return "[error] 达到最大轮数，未能得出最终结果"
