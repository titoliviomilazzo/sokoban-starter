"""오목 AI: 5칸 창(window) 증분 평가 + 연속 4 공격(VCF) + 반복 심화 알파베타."""

import random
import time

N = 11
SIZE = N * N
WIN = 10_000_000
VALUE = (0, 1, 14, 130, 900, 0)
SOFT_LIMIT = 0.85
VCF_ATTACK_LIMIT = 0.25
VCF_DEFENSE_LIMIT = 0.50

WINDOWS = []
for _r in range(N):
    for _c in range(N):
        for _dr, _dc in ((0, 1), (1, 0), (1, 1), (1, -1)):
            if 0 <= _r + 4 * _dr < N and 0 <= _c + 4 * _dc < N:
                WINDOWS.append(tuple((_r + i * _dr) * N + _c + i * _dc for i in range(5)))
CELL_WINDOWS = [[] for _ in range(SIZE)]
for _i, _w in enumerate(WINDOWS):
    for _cell in _w:
        CELL_WINDOWS[_cell].append(_i)
NEAR = []
for _i in range(SIZE):
    _r, _c = divmod(_i, N)
    NEAR.append([
        rr * N + cc
        for rr in range(max(0, _r - 2), min(N, _r + 3))
        for cc in range(max(0, _c - 2), min(N, _c + 3))
        if rr * N + cc != _i
    ])
CENTER = [10 - abs(i // N - N // 2) - abs(i % N - N // 2) for i in range(SIZE)]
_rng = random.Random(20260101)
ZOBRIST = [[_rng.getrandbits(64) for _ in range(SIZE)] for _ in range(2)]
SIDE_KEY = _rng.getrandbits(64)


class Timeout(Exception):
    pass


class Engine:
    def __init__(self, board):
        self.cells = [-1] * SIZE
        self.count = [[0] * len(WINDOWS), [0] * len(WINDOWS)]
        self.score = [0, 0]
        self.fours = [set(), set()]
        self.near = [0] * SIZE
        self.stones = 0
        self.key = 0
        self.deadline = 0.0
        self.table = {}
        for r in range(N):
            for c in range(N):
                if board[r][c]:
                    self.place(r * N + c, board[r][c] - 1)

    def place(self, cell, side):
        mine, theirs = self.count[side], self.count[1 - side]
        gain = loss = 0
        for w in CELL_WINDOWS[cell]:
            a, b = mine[w], theirs[w]
            mine[w] = a + 1
            if b == 0:
                gain += VALUE[a + 1] - VALUE[a]
                if a == 3:
                    self.fours[side].add(w)
                elif a == 4:
                    self.fours[side].discard(w)
            elif a == 0:
                loss += VALUE[b]
                if b == 4:
                    self.fours[1 - side].discard(w)
        self.score[side] += gain
        self.score[1 - side] -= loss
        self.cells[cell] = side
        self.key ^= ZOBRIST[side][cell]
        self.stones += 1
        for other in NEAR[cell]:
            self.near[other] += 1

    def undo(self, cell, side):
        mine, theirs = self.count[side], self.count[1 - side]
        gain = loss = 0
        for w in CELL_WINDOWS[cell]:
            a, b = mine[w] - 1, theirs[w]
            mine[w] = a
            if b == 0:
                gain += VALUE[a + 1] - VALUE[a]
                if a == 3:
                    self.fours[side].discard(w)
                elif a == 4:
                    self.fours[side].add(w)
            elif a == 0:
                loss += VALUE[b]
                if b == 4:
                    self.fours[1 - side].add(w)
        self.score[side] -= gain
        self.score[1 - side] += loss
        self.cells[cell] = -1
        self.key ^= ZOBRIST[side][cell]
        self.stones -= 1
        for other in NEAR[cell]:
            self.near[other] -= 1

    def winning_cells(self, side):
        cells = self.cells
        return {c for w in self.fours[side] for c in WINDOWS[w] if cells[c] < 0}

    def ordered_moves(self, side, width):
        mine, theirs = self.count[side], self.count[1 - side]
        cells, near = self.cells, self.near
        scored = []
        for cell in range(SIZE):
            if cells[cell] >= 0 or not near[cell]:
                continue
            total = CENTER[cell]
            for w in CELL_WINDOWS[cell]:
                a, b = mine[w], theirs[w]
                if b == 0:
                    total += 2 * (VALUE[a + 1] - VALUE[a]) if a < 4 else 100_000
                elif a == 0:
                    total += VALUE[b + 1] - VALUE[b] if b < 4 else 50_000
            scored.append((total, cell))
        scored.sort(reverse=True)
        return [cell for _, cell in scored[:width]]

    def vcf(self, side, depth, seen, deadline):
        """연속 4만으로 이기는 첫 수를 찾는다. 없으면 None."""
        if time.perf_counter() > deadline:
            raise Timeout
        wins = self.winning_cells(side)
        if wins:
            return next(iter(wins))
        if depth == 0 or self.key in seen:
            return None
        seen.add(self.key)
        other = 1 - side
        must = self.winning_cells(other)
        if len(must) > 1:
            return None
        mine, theirs, cells = self.count[side], self.count[other], self.cells
        moves = set()
        for w, n in enumerate(mine):
            if n == 3 and theirs[w] == 0:
                for cell in WINDOWS[w]:
                    if cells[cell] < 0:
                        moves.add(cell)
        if must:
            moves &= must
        for move in moves:
            self.place(move, side)
            try:
                replies = self.winning_cells(side)
                if len(replies) >= 2:
                    return move
                if len(replies) == 1:
                    reply = next(iter(replies))
                    self.place(reply, other)
                    try:
                        if self.vcf(side, depth - 1, seen, deadline) is not None:
                            return move
                    finally:
                        self.undo(reply, other)
            finally:
                self.undo(move, side)
        return None

    def search(self, side, depth, alpha, beta, ply):
        if time.perf_counter() > self.deadline:
            raise Timeout
        if self.fours[side]:
            return WIN - ply - 1
        if self.stones >= SIZE:
            return 0
        other = 1 - side
        forced = self.winning_cells(other) if self.fours[other] else None
        if forced and len(forced) > 1:
            return -(WIN - ply - 2)
        if depth <= 0 and not forced:
            return self.score[side] * 3 // 2 - self.score[other]

        key = self.key ^ (SIDE_KEY if side else 0)
        entry = self.table.get(key)
        first = None
        if entry:
            old_depth, flag, value, first = entry
            if old_depth >= depth and abs(value) < WIN - 1000:
                if flag == 0 or (flag == 1 and value >= beta) or (flag == 2 and value <= alpha):
                    return value
        if forced:
            moves = list(forced)
            next_depth = depth
        else:
            moves = self.ordered_moves(side, 12)
            if first in moves:
                moves.remove(first)
                moves.insert(0, first)
            next_depth = depth - 1
        if not moves:
            return 0

        start_alpha = alpha
        best, best_move = -WIN * 2, moves[0]
        for move in moves:
            self.place(move, side)
            try:
                value = -self.search(other, next_depth, -beta, -alpha, ply + 1)
            finally:
                self.undo(move, side)
            if value > best:
                best, best_move = value, move
            alpha = max(alpha, value)
            if alpha >= beta:
                break
        flag = 1 if best >= beta else (2 if best <= start_alpha else 0)
        self.table[key] = (depth, flag, best, best_move)
        return best


def _pick(engine, side, start):
    other = 1 - side
    if engine.stones == 0:
        return SIZE // 2
    wins = engine.winning_cells(side)
    if wins:
        return next(iter(wins))
    must = engine.winning_cells(other)
    if must:
        moves = list(must)
        if len(moves) > 1:
            return moves[0]
    else:
        moves = engine.ordered_moves(side, 20)
    if not moves:
        return engine.cells.index(-1)

    try:
        for depth in (2, 4, 8, 14):
            move = engine.vcf(side, depth, set(), start + VCF_ATTACK_LIMIT)
            if move is not None:
                return move
    except Timeout:
        pass
    if len(moves) == 1:
        return moves[0]

    # 상대에게 연속 4 승리를 허용하는 수는 제외한다.
    safe, unchecked = [], list(moves)
    try:
        while unchecked:
            move = unchecked[0]
            engine.place(move, side)
            try:
                losing = engine.vcf(other, 8, set(), start + VCF_DEFENSE_LIMIT) is not None
            finally:
                engine.undo(move, side)
            unchecked.pop(0)
            if not losing:
                safe.append(move)
    except Timeout:
        pass
    moves = (safe + unchecked) or moves

    engine.deadline = start + SOFT_LIMIT
    best_move = moves[0]
    try:
        for depth in range(1, 20):
            alpha, current = -WIN * 2, moves[0]
            for move in moves:
                engine.place(move, side)
                try:
                    value = -engine.search(other, depth - 1, -WIN * 2, -alpha, 1)
                finally:
                    engine.undo(move, side)
                if value > alpha:
                    alpha, current = value, move
                    if depth > 1:
                        best_move = move
            best_move = current
            moves.remove(current)
            moves.insert(0, current)
            if abs(alpha) > WIN - 1000:
                break
    except Timeout:
        pass
    return best_move


def choose_move(board, my_stone):
    start = time.perf_counter()
    return divmod(_pick(Engine(board), my_stone - 1, start), N)
