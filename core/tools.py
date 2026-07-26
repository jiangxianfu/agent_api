"""
tools.py —— tools/*.py 自动发现为可调用工具

约定：
  tools/xxx.py 里定义一个函数 `run(...)`
  - 文件名（去掉 .py）就是工具名
  - docstring 是给模型看的工具描述
  - 参数类型标注自动转成 JSON Schema
"""
from __future__ import annotations

import importlib.util
import inspect
import typing
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

_TYPE_MAP = {str: "string", int: "integer", float: "number", bool: "boolean",
             list: "array", dict: "object"}


@dataclass
class Tool:
    name: str
    description: str
    func: Callable
    schema: dict

    def to_openai_tool(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.schema,
            },
        }

    def call(self, **kwargs) -> Any:
        return self.func(**kwargs)


def _json_type(annotation) -> str:
    origin = typing.get_origin(annotation)
    if origin in (list,):
        return "array"
    if origin in (dict,):
        return "object"
    return _TYPE_MAP.get(annotation, "string")


def _build_schema(func: Callable) -> dict:
    sig = inspect.signature(func)
    props, required = {}, []
    for name, param in sig.parameters.items():
        if name == "self":
            continue
        ann = param.annotation if param.annotation is not inspect.Parameter.empty else str
        props[name] = {"type": _json_type(ann)}
        if param.default is inspect.Parameter.empty:
            required.append(name)
    return {"type": "object", "properties": props, "required": required}


def load_tools(tools_dir: Path) -> dict[str, Tool]:
    tools: dict[str, Tool] = {}
    if not tools_dir.exists():
        return tools
    for path in sorted(tools_dir.glob("*.py")):
        if path.name.startswith("_"):
            continue
        spec = importlib.util.spec_from_file_location(f"agent_tool_{path.stem}", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)  # type: ignore
        if not hasattr(module, "run"):
            raise ValueError(f"工具文件 {path} 必须定义 run(...) 函数")
        func = module.run
        name = path.stem
        tools[name] = Tool(
            name=name,
            description=(func.__doc__ or f"Tool: {name}").strip(),
            func=func,
            schema=_build_schema(func),
        )
    return tools
