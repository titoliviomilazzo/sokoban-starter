"""선택한 모델과 노력으로 prompt.md의 오목 AI를 한 번 작성하게 합니다.

    python generate.py claude-opus-5-6 high
    python generate.py gemini-4-neon medium --force

- Claude: 로그인된 Claude Code CLI(`claude`)를 도구 없이 실행합니다.
- Gemini: GEMINI_API_KEY를 사용합니다. 변수가 없으면 인증 헤더 없이 보내므로,
  키를 대신 넣어 주는 프록시(Claude Code 클라우드 환경 등)에서만 동작합니다.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "entries" / "generated"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
TIMEOUT = 1800
# Gemini의 기본 한도(65,536)는 생각까지 포함해 코드가 잘릴 수 있다. Claude Code의 한도와 맞춘다.
GEMINI_MAX_TOKENS = 128_000

CLAUDE_EFFORTS = ["low", "medium", "high", "xhigh", "max"]
GEMINI_EFFORTS = ["low", "medium", "high", "xhigh"]
MODELS = {
    "claude-fable-5-2": ("Claude Fable 5.2", CLAUDE_EFFORTS),
    "claude-opus-5-6": ("Claude Opus 5.6", CLAUDE_EFFORTS),
    "claude-sonnet-5-6": ("Claude Sonnet 5.6", CLAUDE_EFFORTS),
    "claude-haiku-5-5": ("Claude Haiku 5.5", CLAUDE_EFFORTS),
    "gemini-4-neon": ("Gemini 4 Neon", GEMINI_EFFORTS),
}


class GenerationError(Exception):
    pass


def entry_path(model: str, effort: str) -> Path:
    return OUT / f"{model}__{effort}.py"


def ask_claude(model: str, effort: str, prompt: str) -> tuple[str, dict]:
    cli = shutil.which("claude")
    if not cli:
        raise GenerationError("Claude Code CLI(claude)를 찾을 수 없습니다. 설치하고 로그인하세요.")
    command = [
        cli, "-p", "--model", model, "--effort", effort, "--output-format", "json",
        "--tools", "", "--strict-mcp-config", "--setting-sources", "", "--disable-slash-commands",
        "--no-session-persistence", "--system-prompt", "You are a helpful assistant.",
    ]
    with tempfile.TemporaryDirectory() as cwd:  # 저장소 파일이나 CLAUDE.md가 섞이지 않게 한다.
        try:
            done = subprocess.run(command, input=prompt, capture_output=True, encoding="utf-8",
                                  errors="replace", cwd=cwd, timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            raise GenerationError("Claude 응답 시간 초과") from None
    try:
        data = json.loads(done.stdout)
    except ValueError:
        raise GenerationError(f"Claude CLI 오류: {(done.stderr or done.stdout)[-500:]}") from None
    if data.get("is_error") or done.returncode:
        raise GenerationError(f"Claude CLI 오류: {str(data.get('result'))[:500]}")
    return data.get("result") or "", {
        "served_model": sorted(data.get("modelUsage") or {}),
        "finish_reason": data.get("stop_reason"),
        "usage": {k: v for k, v in (data.get("usage") or {}).items() if k.endswith("_tokens")},
    }


def ask_gemini(model: str, effort: str, prompt: str) -> tuple[str, dict]:
    body = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": GEMINI_MAX_TOKENS,
        "stream": True,
        "stream_options": {"include_usage": True},
        # 오래 생각하는 동안 연결이 유휴 상태로 끊기지 않도록 사고 요약도 받는다.
        # reasoning_effort와 함께 쓸 수 없어 노력은 thinking_level로 지정한다.
        "extra_body": {"google": {"thinking_config": {"include_thoughts": True, "thinking_level": effort}}},
    }
    headers = {"Content-Type": "application/json"}
    if os.environ.get("GEMINI_API_KEY"):
        headers["Authorization"] = "Bearer " + os.environ["GEMINI_API_KEY"]
    parts, meta = [], {"served_model": None, "finish_reason": None, "usage": None}
    try:
        request = urllib.request.Request(GEMINI_URL, json.dumps(body).encode(), headers)
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            for raw in response:
                line = raw.decode("utf-8").strip()
                if not line.startswith("data:") or line == "data: [DONE]":
                    continue
                event = json.loads(line[5:])
                if "error" in event:
                    raise GenerationError(f"Gemini API 오류: {event['error']}")
                meta["served_model"] = event.get("model") or meta["served_model"]
                meta["usage"] = event.get("usage") or meta["usage"]
                for choice in event.get("choices", []):
                    delta = choice.get("delta", {})
                    if not delta.get("extra_content", {}).get("google", {}).get("thought"):
                        parts.append(delta.get("content") or "")
                    meta["finish_reason"] = choice.get("finish_reason") or meta["finish_reason"]
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode(errors="replace")[:500]
        raise GenerationError(f"Gemini API 오류 {exc.code}: {detail}") from None
    except OSError as exc:
        raise GenerationError(f"Gemini 연결 오류: {exc}") from None
    return re.sub(r"\A\s*</thought>|<thought>.*?</thought>", "", "".join(parts), flags=re.S), meta


def generate(model: str, effort: str) -> Path:
    """모델에 한 번 요청해 코드를 저장하고 그 경로를 반환합니다."""
    if model not in MODELS or effort not in MODELS[model][1]:
        raise GenerationError(f"지원하지 않는 선택: {model} / {effort}")
    prompt = (HERE / "prompt.md").read_text(encoding="utf-8")
    started = time.time()
    ask = ask_claude if model.startswith("claude-") else ask_gemini
    text, meta = ask(model, effort, prompt)

    OUT.mkdir(parents=True, exist_ok=True)
    target = entry_path(model, effort)
    # 원문을 먼저 남겨, 코드 추출에 실패해도 응답을 확인할 수 있게 한다.
    target.with_suffix(".md").write_text(text, encoding="utf-8")
    if meta["finish_reason"] in ("length", "max_tokens"):
        raise GenerationError("출력 한도에 걸려 코드가 중간에 잘렸습니다. 다시 시도하거나 노력을 낮추세요.")
    blocks = re.findall(r"```(?:python|py)?[ \t]*\r?\n(.*?)```", text, re.S)
    if not blocks:
        raise GenerationError(f"응답에 코드 블록이 없습니다 (종료 이유: {meta['finish_reason']}).")
    code = max(blocks, key=len)
    meta = {"requested_model": model, "effort": effort, **meta,
            "seconds": round(time.time() - started, 1),
            "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
            "code_sha256": hashlib.sha256(code.encode()).hexdigest()}
    target.with_suffix(".json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    target.write_text(code, encoding="utf-8")
    return target


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("model", choices=MODELS)
    parser.add_argument("effort", choices=CLAUDE_EFFORTS)
    parser.add_argument("--force", action="store_true", help="저장된 코드를 덮어씀")
    args = parser.parse_args()
    if entry_path(args.model, args.effort).exists() and not args.force:
        sys.exit("이미 저장된 코드가 있습니다. 다시 작성하려면 --force를 붙이세요.")
    try:
        print("저장:", generate(args.model, args.effort))
    except GenerationError as exc:
        sys.exit(str(exc))


if __name__ == "__main__":
    main()
