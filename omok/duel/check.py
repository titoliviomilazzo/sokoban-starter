"""제출 코드가 prompt.md의 import·내장 함수 제한을 지키는지 검사합니다.

실수와 단순한 우회를 막는 검사이며, 완전한 보안 샌드박스는 아닙니다.
"""

from __future__ import annotations

import ast

ALLOWED = {
    "__future__", "array", "bisect", "collections", "copy", "dataclasses", "enum", "functools",
    "heapq", "itertools", "math", "operator", "random", "time", "typing",
}
BANNED = {
    "open", "exec", "eval", "compile", "__import__", "input", "globals", "getattr", "setattr",
    "vars", "breakpoint", "__builtins__", "__loader__", "__spec__",
}


def violations(source: str) -> list[str]:
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError) as exc:
        return [f"문법 오류: {exc}"]
    found = []
    for node in ast.walk(tree):
        names = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = ["." * node.level + (node.module or "")]
            # random._os 같은 내부 모듈을 꺼내는 import도 막는다.
            found += [f"금지된 이름: {a.name}" for a in node.names if a.name.startswith("_")]
        found += [f"허용되지 않은 import: {n}" for n in names if n.split(".")[0] not in ALLOWED]
        if isinstance(node, ast.Name) and node.id in BANNED:
            found.append(f"금지된 이름: {node.id}")
        if isinstance(node, ast.Attribute):
            dunder = node.attr.startswith("__") and node.attr not in {"__init__", "__getitem__"}
            private_module = node.attr in {"_os", "_sys", "sys", "_collections_abc"}
            if dunder or private_module:
                found.append(f"금지된 속성: {node.attr}")
    if not any(isinstance(n, ast.FunctionDef) and n.name == "choose_move" for n in tree.body):
        found.append("choose_move 함수가 없음")
    return found
