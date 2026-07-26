"""
skills.py —— skills/*.md 按需加载的 playbook

---
description: 一句话描述什么时候用这个技能（常驻系统提示，很便宜）
---
正文只有模型调用 load_skill 时才会被注入上下文
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

_FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n(.*)$", re.DOTALL)


@dataclass
class Skill:
    name: str
    description: str
    content: str


def _parse(path: Path) -> Skill:
    text = path.read_text(encoding="utf-8")
    description = f"Skill: {path.stem}"
    body = text
    m = _FRONTMATTER_RE.match(text)
    if m:
        front, body = m.group(1), m.group(2)
        for line in front.splitlines():
            if line.strip().startswith("description:"):
                description = line.split(":", 1)[1].strip()
    return Skill(name=path.stem, description=description, content=body.strip())


def load_skills(skills_dir: Path) -> dict[str, Skill]:
    skills: dict[str, Skill] = {}
    if not skills_dir.exists():
        return skills
    for path in sorted(skills_dir.glob("*.md")):
        skill = _parse(path)
        skills[skill.name] = skill
    return skills
