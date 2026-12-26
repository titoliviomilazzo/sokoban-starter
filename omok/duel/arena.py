"""Claude와 Gemini가 작성한 오목 AI를 대국시킵니다.

    python arena.py                     # 시작 배치 10개 x 흑백 교대 = 20판
    python arena.py --duel high         # Opus high 대 Neon high
    python arena.py --openings 5 --no-visual

결과(result.json)와 리플레이(replay.html)는 results/에, high 대결은 results/high/에 저장됩니다.
"""

from __future__ import annotations

import argparse
import json
import os
import queue
import random
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import bots  # noqa: E402
from check import violations  # noqa: E402

ENTRIES = {
    "claude": ("Claude Opus", HERE / "entries" / "claude_ai.py"),
    "gemini": ("Gemini Neon", HERE / "entries" / "gemini_ai.py"),
}
HIGH = {
    "claude": ("Claude Opus 5.6 · high", HERE / "entries" / "high" / "claude-opus-5-6__high.py"),
    "gemini": ("Gemini 4 Neon · high", HERE / "entries" / "high" / "gemini-4-neon__high.py"),
}
# 이름: (출전 코드, 결과 폴더)
DUELS = {"first": (ENTRIES, HERE / "results"), "high": (HIGH, HERE / "results" / "high")}
MOVE_LIMIT = 1.5
LOAD_LIMIT = 10.0


class Forfeit(Exception):
    pass


class Stopped(Exception):
    pass


class Player:
    def __init__(self, path: Path, cwd: str):
        self.process = subprocess.Popen(
            [sys.executable, "-I", str(HERE / "worker.py"), str(path)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, cwd=cwd,
            # 키 같은 환경 변수를 넘기지 않는다. SYSTEMROOT는 Windows에서 Python 실행에 필요하다.
            env={k: v for k, v in os.environ.items() if k.upper() == "SYSTEMROOT"},
        )
        self.replies: queue.Queue = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        for line in self.process.stdout:
            self.replies.put(line)
        self.replies.put(None)

    def _receive(self, limit: float) -> dict:
        try:
            line = self.replies.get(timeout=limit)
        except queue.Empty:
            raise Forfeit(f"시간 초과 ({limit}초)") from None
        if line is None:
            raise Forfeit("프로세스 종료")
        reply = json.loads(line)
        if "error" in reply:
            raise Forfeit("예외 " + reply["error"])
        return reply

    def wait_ready(self) -> None:
        self._receive(LOAD_LIMIT)

    def move(self, board: list[list[int]], stone: int) -> tuple[int, int]:
        try:
            self.process.stdin.write(json.dumps({"board": board, "stone": stone}) + "\n")
            self.process.stdin.flush()
        except OSError:
            raise Forfeit("프로세스 종료") from None
        r, c = self._receive(MOVE_LIMIT)["move"]
        size = bots.BOARD_SIZE
        if not (0 <= r < size and 0 <= c < size) or board[r][c] != bots.EMPTY:
            raise Forfeit(f"잘못된 착수 ({r}, {c})")
        return r, c

    def close(self) -> None:
        self.process.kill()
        self.process.wait()


def make_openings(count: int, seed: int) -> list[list[tuple[int, int]]]:
    """중앙 5x5 안에 흑 1개, 백 1개를 놓은 서로 다른 시작 배치."""
    center = bots.BOARD_SIZE // 2
    cells = [(r, c) for r in range(center - 2, center + 3) for c in range(center - 2, center + 3)]
    pairs = [[a, b] for a in cells for b in cells if a != b]
    return random.Random(seed).sample(pairs, count)


def play_game(black: str, white: str, opening: list[tuple[int, int]],
              entries: dict = ENTRIES, on_move=None) -> dict:
    """한 판을 둡니다. on_move(moves)는 착수마다 호출되며 Stopped를 던져 중단할 수 있습니다."""
    board = bots.create_board()
    moves = []
    for stone, (r, c) in zip((bots.BLACK, bots.WHITE), opening):
        board[r][c] = stone
        moves.append({"r": r, "c": c, "stone": stone, "seconds": 0, "opening": True})

    if on_move:
        on_move(moves)

    names = {bots.BLACK: black, bots.WHITE: white}
    result = {"black": black, "white": white, "moves": moves, "winner": None, "reason": "무승부", "win_line": []}
    players: dict[int, Player] = {}
    stone = bots.BLACK
    with tempfile.TemporaryDirectory() as cwd:
        try:
            for stone in names:
                players[stone] = Player(entries[names[stone]][1], cwd)
                players[stone].wait_ready()
            stone = bots.BLACK
            while not bots.is_full(board):
                started = time.perf_counter()
                r, c = players[stone].move(board, stone)
                seconds = round(time.perf_counter() - started, 3)
                board[r][c] = stone
                moves.append({"r": r, "c": c, "stone": stone, "seconds": seconds})
                if on_move:
                    on_move(moves)
                winner, line = bots.check_winner(board)
                if winner:
                    result.update(winner=names[winner], reason="5목", win_line=line)
                    break
                stone = 3 - stone
        except Forfeit as exc:
            result.update(winner=names[3 - stone], reason=f"{entries[names[stone]][0]} 실격: {exc}")
        finally:
            for player in players.values():
                player.close()
    return result


def summarize(games: list[dict], entries: dict = ENTRIES) -> dict:
    summary = {}
    for key, (label, _) in entries.items():
        times = [m["seconds"] for g in games for m in g["moves"]
                 if not m.get("opening") and g["black" if m["stone"] == bots.BLACK else "white"] == key]
        summary[key] = {
            "label": label,
            "wins": sum(g["winner"] == key for g in games),
            "wins_black": sum(g["winner"] == key == g["black"] for g in games),
            "wins_white": sum(g["winner"] == key == g["white"] for g in games),
            "forfeits": sum(g["reason"].startswith(label + " 실격") for g in games),
            "avg_seconds": round(sum(times) / len(times), 3) if times else 0,
            "max_seconds": max(times, default=0),
        }
    summary["draws"] = sum(g["winner"] is None for g in games)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--duel", choices=DUELS, default="first", help="출전 코드 묶음")
    parser.add_argument("--openings", type=int, default=10, help="시작 배치 수 (판 수는 2배)")
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--jobs", type=int, default=1, help="동시 대국 수 (CPU 코어 수보다 작게)")
    parser.add_argument("--no-visual", action="store_true")
    args = parser.parse_args()
    if not 1 <= args.openings <= 600:
        parser.error("--openings는 1~600이어야 합니다.")
    if args.jobs < 1:
        parser.error("--jobs는 1 이상이어야 합니다.")

    entries, out = DUELS[args.duel]
    for label, path in entries.values():
        if not path.exists():
            sys.exit(f"{label} 제출본이 없습니다: {path}")
        problems = violations(path.read_text(encoding="utf-8"))
        if problems:
            sys.exit(f"{label} 규칙 위반: {', '.join(problems)}")

    schedule = [(black, white, opening)
                for opening in make_openings(args.openings, args.seed)
                for black, white in (("claude", "gemini"), ("gemini", "claude"))]
    games = []
    with ThreadPoolExecutor(args.jobs) as pool:
        for game in pool.map(lambda job: play_game(*job, entries), schedule):
            games.append(game)
            winner = entries[game["winner"]][0] if game["winner"] else "무승부"
            print(f"{len(games):>3}국 | 흑 {entries[game['black']][0]} vs 백 {entries[game['white']][0]} | "
                  f"{winner} | {game['reason']} | {len(game['moves'])}수", flush=True)

    summary = summarize(games, entries)
    data = {"seed": args.seed, "board_size": bots.BOARD_SIZE, "summary": summary, "games": games}
    out.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, ensure_ascii=False)
    (out / "result.json").write_text(text + "\n", encoding="utf-8")
    template = (HERE / "replay_template.html").read_text(encoding="utf-8")
    replay = out / "replay.html"
    replay.write_text(template.replace("__DATA__", text.replace("<", "\\u003c")), encoding="utf-8")

    print("-" * 60)
    for key in entries:
        s = summary[key]
        print(f"{s['label']}: {s['wins']}승 (흑 {s['wins_black']}, 백 {s['wins_white']}) | "
              f"실격 {s['forfeits']} | 평균 {s['avg_seconds']}초, 최대 {s['max_seconds']}초")
    print(f"무승부: {summary['draws']}")
    print(f"리플레이: {replay}")
    if not args.no_visual:
        webbrowser.open(replay.as_uri())


if __name__ == "__main__":
    main()
