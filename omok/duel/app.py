"""모델과 노력을 골라 오목 코드 대결을 실시간으로 보는 로컬 앱입니다.

    python app.py            # http://127.0.0.1:8765
    python app.py --port 9000 --no-open
"""

from __future__ import annotations

import argparse
import json
import random
import threading
import time
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import arena
from check import violations
from generate import MODELS, GenerationError, entry_path, generate

HERE = Path(__file__).resolve().parent
SAVED = {
    "saved-claude": ("Claude Opus (첫 대결 코드)", HERE / "entries" / "claude_ai.py"),
    "saved-gemini": ("Gemini Neon (첫 대결 코드)", HERE / "entries" / "gemini_ai.py"),
}


class Match:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.run = 0
        self.running = False
        self.reset()

    def reset(self) -> None:
        self.phase, self.message = "idle", "모델과 노력을 고르고 대결을 시작하세요."
        self.sides, self.games, self.current, self.total = {}, [], None, 0

    def start(self, choices: dict, openings: int, regenerate: bool) -> None:
        with self.lock:
            if self.running:
                raise ValueError("이미 대결이 진행 중입니다.")
            self.reset()
            self.stop.clear()
            self.run += 1
            self.running = True
            self.total = openings * 2
            self.sides = {key: {"label": label_of(c), "status": "대기"} for key, c in choices.items()}
        threading.Thread(target=self._work, args=(choices, openings, regenerate), daemon=True).start()

    def _set(self, phase: str, message: str) -> None:
        with self.lock:
            self.phase, self.message = phase, message

    def _prepare(self, key: str, choice: dict, regenerate: bool) -> Path:
        side = self.sides[key]
        if choice["model"] in SAVED:
            path = SAVED[choice["model"]][1]
            side["status"] = "저장된 코드 사용"
        else:
            path = entry_path(choice["model"], choice["effort"])
            if regenerate or not path.exists():
                side.update(status="코드 작성 중", since=time.time())
                try:
                    path = generate(choice["model"], choice["effort"])
                except GenerationError as exc:
                    side.update(status="작성 실패", since=None)
                    raise GenerationError(f"{side['label']}: {exc}") from None
                side.update(status=f"작성 완료 ({time.time() - side['since']:.0f}초)", since=None)
            else:
                side["status"] = "저장된 코드 사용"
        problems = violations(path.read_text(encoding="utf-8"))
        if problems:
            side["status"] = "규칙 위반"
            raise GenerationError(f"{side['label']} 규칙 위반: {', '.join(problems[:3])}")
        return path

    def _on_move(self, moves: list[dict]) -> None:
        if self.stop.is_set():
            raise arena.Stopped
        with self.lock:
            self.current["moves"] = list(moves)

    def _work(self, choices: dict, openings: int, regenerate: bool) -> None:
        try:
            self._set("writing", "두 모델의 코드를 준비하고 있습니다.")
            same = choices["a"] == choices["b"]
            with ThreadPoolExecutor(2) as pool:
                first = pool.submit(self._prepare, "a", choices["a"], regenerate)
                if same:  # 같은 선택이면 한 번만 작성해 같은 코드끼리 둔다.
                    first.result()
                second = pool.submit(self._prepare, "b", choices["b"], regenerate and not same)
                paths = {"a": first.result(), "b": second.result()}
            entries = {key: (self.sides[key]["label"], paths[key]) for key in paths}

            schedule = [(black, white, opening)
                        for opening in arena.make_openings(openings, random.randrange(1 << 30))
                        for black, white in (("a", "b"), ("b", "a"))]
            for number, (black, white, opening) in enumerate(schedule, 1):
                if self.stop.is_set():
                    raise arena.Stopped
                with self.lock:
                    self.phase, self.message = "playing", f"{number}국 진행 중"
                    self.current = {"black": black, "white": white, "moves": []}
                game = arena.play_game(black, white, opening, entries, self._on_move)
                with self.lock:
                    self.games.append(game)
                    self.current = None
            self._set("done", "대결이 끝났습니다.")
        except arena.Stopped:
            self._set("stopped", "대결을 중단했습니다.")
        except GenerationError as exc:
            self._set("error", str(exc))
        except Exception as exc:
            self._set("error", f"예상하지 못한 오류: {type(exc).__name__}: {exc}")
        finally:
            with self.lock:
                self.current = None
                self.running = False

    def state(self, run: int, known: int) -> dict:
        """이미 받은 판(known)은 빼고 현재 상태를 반환합니다."""
        with self.lock:
            offset = known if run == self.run else 0
            now = time.time()
            sides = {k: {"label": v["label"], "status": v["status"],
                         "elapsed": round(now - v["since"]) if v.get("since") else None}
                     for k, v in self.sides.items()}
            return {"run": self.run, "running": self.running, "phase": self.phase, "message": self.message,
                    "sides": sides, "total": self.total, "offset": offset,
                    "games": self.games[offset:], "current": self.current}


def label_of(choice: dict) -> str:
    if choice["model"] in SAVED:
        return SAVED[choice["model"]][0]
    return f"{MODELS[choice['model']][0]} · {choice['effort']}"


def parse_choice(value) -> dict:
    model, effort = value["model"], value.get("effort")
    if model in SAVED:
        return {"model": model}
    if model not in MODELS or effort not in MODELS[model][1]:
        raise ValueError("지원하지 않는 모델 또는 노력입니다.")
    return {"model": model, "effort": effort}


MATCH = Match()


class Handler(BaseHTTPRequestHandler):
    def _send(self, status: int, body, kind: str = "application/json") -> None:
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _trusted(self) -> bool:
        """다른 웹사이트가 이 앱을 통해 유료 요청을 보내지 못하게 막습니다."""
        port = self.server.server_address[1]
        hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        origin = self.headers.get("Origin")
        return self.headers.get("Host") in hosts and (
            origin is None or origin in {"http://" + h for h in hosts})

    def do_GET(self) -> None:
        if not self._trusted():
            return self._send(403, {"error": "허용되지 않은 접근입니다."})
        path, _, query = self.path.partition("?")
        if path == "/":
            return self._send(200, (HERE / "app.html").read_bytes(), "text/html")
        if path == "/options":
            models = [{"id": k, "label": v[0], "efforts": []} for k, v in SAVED.items()]
            models += [{"id": k, "label": v[0], "efforts": v[1],
                        "ready": [e for e in v[1] if entry_path(k, e).exists()]} for k, v in MODELS.items()]
            return self._send(200, models)
        if path == "/state":
            try:
                run, known = (max(0, int(x)) for x in query.split(","))
            except ValueError:
                run, known = 0, 0
            return self._send(200, MATCH.state(run, known))
        self._send(404, {"error": "없는 주소입니다."})

    def do_POST(self) -> None:
        if not self._trusted() or self.headers.get("Content-Type") != "application/json":
            return self._send(403, {"error": "허용되지 않은 접근입니다."})
        try:
            body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 10_000)) or b"{}")
            if self.path == "/start":
                openings = body.get("openings")
                if type(openings) is not int or not 1 <= openings <= 10:
                    raise ValueError("판 수가 올바르지 않습니다.")
                MATCH.start({k: parse_choice(body[k]) for k in ("a", "b")}, openings,
                            body.get("regenerate") is True)
            elif self.path == "/stop":
                MATCH.stop.set()
            else:
                return self._send(404, {"error": "없는 주소입니다."})
        except (ValueError, KeyError, TypeError) as exc:
            return self._send(400, {"error": str(exc)})
        self._send(200, {"ok": True})

    def log_message(self, *args) -> None:
        pass


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-open", action="store_true")
    args = parser.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    url = f"http://127.0.0.1:{args.port}"
    print(f"오목 코드 대결: {url}  (종료: Ctrl+C)", flush=True)
    if not args.no_open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        MATCH.stop.set()


if __name__ == "__main__":
    main()
