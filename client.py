"""
client.py —— 命令行交互客户端，用于测试服务的多用户多轮对话

用法:
  python client.py                  # 默认 user_id = local
  python client.py alice            # 指定 user_id，方便模拟不同用户

命令:
  /switch <user_id>   切换到另一个用户身份（用来验证多用户历史隔离）
  /reset              清空当前用户的对话历史
  /exit               退出
"""
from __future__ import annotations

import sys

import requests

BASE_URL = "http://localhost:8000"


def chat(user_id: str, message: str) -> str:
    resp = requests.post(f"{BASE_URL}/chat", json={"user_id": user_id, "message": message}, timeout=60)
    resp.raise_for_status()
    data = resp.json()
    return f"{data['reply']}  [history_length={data['history_length']}]"


def reset(user_id: str) -> None:
    requests.post(f"{BASE_URL}/reset", json={"user_id": user_id}, timeout=10)


def main() -> None:
    user_id = sys.argv[1] if len(sys.argv) > 1 else "local"

    try:
        health = requests.get(f"{BASE_URL}/health", timeout=5).json()
        print(f"已连接到 agent「{health['agent']}」  tools={health['tools']}  skills={health['skills']}")
    except requests.RequestException as e:
        print(f"连不上服务，先确认 uvicorn main:app 是否已启动: {e}")
        return

    print(f"当前身份: {user_id}  （输入 /switch <id> 切换用户，/reset 清空历史，/exit 退出）\n")

    while True:
        try:
            line = input(f"[{user_id}] > ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\n再见！")
            break

        if not line:
            continue
        if line == "/exit":
            print("再见！")
            break
        if line.startswith("/switch "):
            user_id = line.split(" ", 1)[1].strip()
            print(f"（已切换到用户: {user_id}）")
            continue
        if line == "/reset":
            reset(user_id)
            print("（已清空当前用户历史）")
            continue

        try:
            reply = chat(user_id, line)
        except requests.RequestException as e:
            print(f"请求失败: {e}")
            continue
        print(f"\nAgent: {reply}\n")


if __name__ == "__main__":
    main()
