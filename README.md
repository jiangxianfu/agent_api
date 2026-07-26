# agent_api —— 多用户多轮对话 Agent 服务

在之前单文件版本的基础上做了两个改动：

1. **API 化**：用 FastAPI 起一个服务，`/chat` 接口支持多用户、多轮对话
2. **文件系统结构恢复**：`tools/` `skills/` 目录 + 自动发现，工具/技能不用手动注册

```
agent_api/
  main.py                  FastAPI 入口：/chat /reset /health /users
  client.py                 命令行交互客户端（测试用）
  .env / .env.example      环境变量配置（OPENAI_API_KEY / OPENAI_BASE_URL / AGENT_MODEL 等）
  core/
    agent.py                 Agent 类：加载 instructions/tools/skills，跑一轮对话；
                              AgentConfig 从环境变量读取（AGENT_MODEL / AGENT_MAX_TURNS / AGENT_TEMPERATURE）
    sessions.py               多用户会话存储（内存，按 user_id 隔离历史）
    tools.py                   tools/*.py 自动发现
    skills.py                   skills/*.md 自动发现
  agents/                  <- 这是"这个 agent 是谁"，改这里就是改 agent 行为
    instructions.md
    tools/
      calculate.py
      get_weather.py
    skills/
      citation_style.md
```

## 运行

```bash
pip install -r requirements.txt
cp .env.example .env   # 编辑 .env，填入 OPENAI_API_KEY（可选 OPENAI_BASE_URL / AGENT_MODEL 等）

uvicorn main:app --reload --port 8000
```

另开一个终端，用交互式客户端测试（可以切换身份验证多用户隔离）：

```bash
python client.py alice
```

```
[alice] > 我叫小明
Agent: 你好小明！...

[alice] > /switch bob
（已切换到用户: bob）
[bob] > 我叫什么名字？
Agent: 我不知道，你还没告诉过我...   <- bob 看不到 alice 的历史，验证隔离生效

[bob] > /switch alice
[alice] > 我叫什么名字？
Agent: 你叫小明   <- alice 的历史还在
```

或者直接 curl：

```bash
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"user_id": "alice", "message": "帮我算一下 (28-15)*2"}'

curl -X POST http://localhost:8000/reset \
  -H "Content-Type: application/json" \
  -d '{"user_id": "alice"}'
```

## 怎么改成你自己的 agent

- **改人设/规则** → 编辑 `agents/instructions.md`
- **换模型/温度** → 编辑 `.env` 中的 `AGENT_MODEL` / `AGENT_MAX_TURNS` / `AGENT_TEMPERATURE`
- **加工具** → 在 `agents/tools/` 下新建一个 `.py` 文件，定义 `run(...)` 函数，
  文件名就是工具名，函数签名自动转 JSON Schema，不用手动注册
- **加技能（大段说明/规范）** → 在 `agents/skills/` 下新建 `.md`，
  加个 `description:` frontmatter，模型需要时会自己 `load_skill` 展开，
  平时只占系统提示里一行，省 token

## 多用户实现说明

`SessionStore`（`core/sessions.py`）用 `user_id -> 消息历史` 的字典 + 线程锁实现，
是最简单的内存方案：

- 优点：零依赖，改改就能跑
- 限制：**进程重启历史就没了**，多进程部署时各进程之间历史不共享

要上生产环境，把 `SessionStore` 换成 Redis（`user_id` 做 key，历史序列化成 JSON）
或数据库实现即可，`Agent` 和 `main.py` 的接口不用改，只需要保证 `get(user_id)` 返回
一个带 `.messages` 列表的对象。

历史默认只保留最近 40 条消息（`max_history_messages`），防止无限增长把上下文撑爆；
真要支持很长的对话，建议加一层摘要压缩，而不是简单截断。

## 已知限制（和之前一样）

- 工具在当前进程内同步执行，没有沙箱隔离
- 没有 durable execution，服务崩了当前正在处理的这一轮请求就丢了（但已落盘的历史消息不受影响，因为是在每次请求处理完后才 trim，历史本身在内存里）
- 没有鉴权，`user_id` 是客户端自己传的，生产环境要在这一层接真实的用户认证
