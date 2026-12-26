"""Gemini에게 prompt.md를 한 번 보내 entries/gemini_ai.py를 만듭니다.

    python generate_gemini.py [--model gemini-4-neon] [--force]

GEMINI_API_KEY 환경 변수를 사용합니다. 변수가 없으면 인증 헤더 없이 보내므로,
키를 대신 넣어 주는 프록시(Claude Code 클라우드 환경 등)에서만 동작합니다.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from check import violations

HERE = Path(__file__).resolve().parent
URL = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"


def read_stream(response) -> tuple[str, str | None, str | None, dict | None]:
    """긴 응답이 중간에 끊기지 않도록 SSE로 조금씩 받습니다."""
    parts, finish, served, usage = [], None, None, None
    for raw in response:
        line = raw.decode("utf-8").strip()
        if not line.startswith("data:") or line == "data: [DONE]":
            continue
        event = json.loads(line[5:])
        if "error" in event:
            sys.exit(f"Gemini API 오류: {event['error']}")
        served = event.get("model") or served
        usage = event.get("usage") or usage
        for choice in event.get("choices", []):
            delta = choice.get("delta", {})
            if not delta.get("extra_content", {}).get("google", {}).get("thought"):
                parts.append(delta.get("content") or "")
            finish = choice.get("finish_reason") or finish
    text = re.sub(r"<thought>.*?</thought>", "", "".join(parts), flags=re.S)
    return text, finish, served, usage


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="gemini-4-neon")
    parser.add_argument("--force", action="store_true", help="기존 제출본을 덮어씀")
    args = parser.parse_args()

    target = HERE / "entries" / "gemini_ai.py"
    if target.exists() and not args.force:
        sys.exit("이미 제출본이 있습니다. 기회는 한 번이므로 다시 만들려면 --force를 붙이세요.")

    prompt = (HERE / "prompt.md").read_text(encoding="utf-8")
    body = {"model": args.model, "messages": [{"role": "user", "content": prompt}],
            "stream": True, "stream_options": {"include_usage": True},
            # 오래 생각하는 동안 연결이 유휴 상태로 끊기지 않도록 사고 요약도 받는다.
            "extra_body": {"google": {"thinking_config": {"include_thoughts": True}}}}
    headers = {"Content-Type": "application/json"}
    if os.environ.get("GEMINI_API_KEY"):
        headers["Authorization"] = "Bearer " + os.environ["GEMINI_API_KEY"]
    request = urllib.request.Request(URL, json.dumps(body).encode(), headers)

    started = time.time()
    try:
        with urllib.request.urlopen(request, timeout=900) as response:
            text, finish, served, usage = read_stream(response)
    except urllib.error.HTTPError as exc:
        sys.exit(f"Gemini API 오류 {exc.code}: {exc.read().decode(errors='replace')[:1000]}")

    # 답변 원문을 먼저 남겨, 추출에 실패해도 한 번뿐인 응답을 잃지 않는다.
    (HERE / "entries" / "gemini_response.md").write_text(text, encoding="utf-8")
    blocks = re.findall(r"```(?:python|py)?[ \t]*\n(.*?)```", text, re.S)
    if not blocks:
        sys.exit(f"코드 블록이 없습니다 (finish_reason={finish}).")
    code = max(blocks, key=len)
    target.write_text(code, encoding="utf-8")
    meta = {
        "requested_model": args.model,
        "served_model": served,
        "finish_reason": finish,
        "usage": usage,
        "seconds": round(time.time() - started, 1),
        "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
        "code_sha256": hashlib.sha256(code.encode()).hexdigest(),
    }
    (HERE / "entries" / "gemini_meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(meta, ensure_ascii=False, indent=2))
    print("규칙 검사:", violations(code) or "통과")


if __name__ == "__main__":
    main()
