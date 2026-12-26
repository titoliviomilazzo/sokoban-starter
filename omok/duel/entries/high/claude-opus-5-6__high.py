import time
from array import array

perf = time.perf_counter

SZ = 11
NC = 121
M = (1 << NC) - 1
WIN = 1000000
WB = 900000
INF = 10000000

# 방향별 패킹 정수의 필드 위치: five, four, open-four, three (색별)
S5 = (0, 0, 484)
S4 = (0, 121, 605)
SO = (0, 242, 726)
S3 = (0, 363, 847)
SOFF = (0, 0, 1936)
SM = (1 << 1936) - 1

CW = (1, 4, 10, 16, 30, 0)
EW = (0, 1, 5, 14, 20, 0)


class Timeout(Exception):
    pass


# ---------- 라인 구성 ----------
LCELLS = []
LDIR = []


def _build_lines():
    for r in range(SZ):
        LCELLS.append([r * SZ + c for c in range(SZ)])
        LDIR.append(0)
    for c in range(SZ):
        LCELLS.append([r * SZ + c for r in range(SZ)])
        LDIR.append(1)
    for r0 in range(SZ):
        for c0 in range(SZ):
            if r0 == 0 or c0 == 0:
                cells = []
                r, c = r0, c0
                while r < SZ and c < SZ:
                    cells.append(r * SZ + c)
                    r += 1
                    c += 1
                if len(cells) >= 5:
                    LCELLS.append(cells)
                    LDIR.append(2)
            if r0 == 0 or c0 == SZ - 1:
                cells = []
                r, c = r0, c0
                while r < SZ and c >= 0:
                    cells.append(r * SZ + c)
                    r += 1
                    c -= 1
                if len(cells) >= 5:
                    LCELLS.append(cells)
                    LDIR.append(3)


_build_lines()
NL = len(LCELLS)
DUMMY = (0, 0, 0, {}, 0, NL)
DUMMY[3][0] = DUMMY

MV = [None, [], []]
PB = [None, [1 << c for c in range(NC)], [1 << (c + NC) for c in range(NC)]]


def _build_moves():
    b = [[NL, 0, NL, 0, NL, 0, NL, 0] for _ in range(NC)]
    w = [[NL, 0, NL, 0, NL, 0, NL, 0] for _ in range(NC)]
    for l in range(NL):
        d = LDIR[l]
        for i, c in enumerate(LCELLS[l]):
            b[c][2 * d] = l
            b[c][2 * d + 1] = 1 << i
            w[c][2 * d] = l
            w[c][2 * d + 1] = 1 << (i + 11)
    MV[1] = [tuple(x) for x in b]
    MV[2] = [tuple(x) for x in w]


_build_moves()

WINS = {n: [31 << i for i in range(n - 4)] for n in range(5, 12)}
BASIC = {}
COLOR = {}
CACHE = [{} for _ in range(NL)]
I = [DUMMY] * (NL + 1)


def basic(m, o, n):
    key = (m, o, n)
    r = BASIC.get(key)
    if r is not None:
        return r
    five = 0
    gain = {}
    for w in WINS[n]:
        if w & o:
            continue
        x = w & m
        c = x.bit_count()
        if c == 3:
            e = w ^ x
            lo = e & -e
            hi = e ^ lo
            gain[lo] = gain.get(lo, 0) | hi
            gain[hi] = gain.get(hi, 0) | lo
        elif c == 4:
            five |= w ^ x
    four = 0
    o4 = 0
    for k, g in gain.items():
        four |= k
        if g & (g - 1):
            o4 |= k
    r = (five, four, o4)
    BASIC[key] = r
    return r


def color_info(m, o, n):
    key = (m, o, n)
    r = COLOR.get(key)
    if r is not None:
        return r
    five, four, o4 = basic(m, o, n)
    three = 0
    emp = ((1 << n) - 1) & ~(m | o)
    if not five and not o4 and m.bit_count() >= 2:
        e = emp & ~four
        while e:
            b = e & -e
            e ^= b
            if basic(m | b, o, n)[2]:
                three |= b
    sc = [0] * n
    ev = 0
    for s, w in enumerate(WINS[n]):
        if w & o:
            continue
        c = (w & m).bit_count()
        ev += EW[c]
        v = CW[c]
        for i in range(s, s + 5):
            sc[i] += v
    if three:
        ev += 10
    for i in range(n):
        b = 1 << i
        if not (emp & b):
            sc[i] = 0
            continue
        if five & b:
            sc[i] += 200
        elif o4 & b:
            sc[i] += 100
        elif four & b:
            sc[i] += 18
        elif three & b:
            sc[i] += 40
    r = ((five, four, o4, three), sc, ev)
    COLOR[key] = r
    return r


def get_info(l, k):
    d = CACHE[l]
    t = d.get(k)
    if t is not None:
        return t
    cells = LCELLS[l]
    n = len(cells)
    m = k & 2047
    o = k >> 11
    cb = color_info(m, o, n)
    cw = color_info(o, m, n)
    pk = 0
    sh = 0
    for ci in (cb, cw):
        for mask in ci[0]:
            while mask:
                b = mask & -mask
                mask ^= b
                pk |= 1 << (sh + cells[b.bit_length() - 1])
            sh += NC
    S = 0
    sb = cb[1]
    sw = cw[1]
    for i in range(n):
        c = cells[i]
        if sb[i]:
            S |= sb[i] << (16 * c)
        if sw[i]:
            S |= sw[i] << (16 * c + 1936)
    t = (pk, cb[2] - cw[2], S, {}, k, l)
    d[k] = t
    return t


def make(t, i):
    n = get_info(t[5], t[4] + i)
    t[3][i] = n
    return n


def play(mv, D):
    l0, i0, l1, i1, l2, i2, l3, i3 = mv
    L = I
    t0 = L[l0]
    n0 = t0[3].get(i0) or make(t0, i0)
    L[l0] = n0
    t1 = L[l1]
    n1 = t1[3].get(i1) or make(t1, i1)
    L[l1] = n1
    t2 = L[l2]
    n2 = t2[3].get(i2) or make(t2, i2)
    L[l2] = n2
    t3 = L[l3]
    n3 = t3[3].get(i3) or make(t3, i3)
    L[l3] = n3
    return (D[0] ^ t0[0] ^ n0[0], D[1] ^ t1[0] ^ n1[0],
            D[2] ^ t2[0] ^ n2[0], D[3] ^ t3[0] ^ n3[0],
            D[4] + n0[1] - t0[1] + n1[1] - t1[1] + n2[1] - t2[1] + n3[1] - t3[1],
            t0, t1, t2, t3)


def undo(mv, D2):
    L = I
    L[mv[0]] = D2[5]
    L[mv[2]] = D2[6]
    L[mv[4]] = D2[7]
    L[mv[6]] = D2[8]


def bits(m):
    out = []
    while m:
        b = m & -m
        out.append(b.bit_length() - 1)
        m ^= b
    return out


DL = [0.0]
B = [0]
VM = [None, {}, {}]
TT = {}


# ---------- 위협 탐색 (VCF / VCT) ----------
def att(p, D, pos, d):
    """p가 둘 차례. 연속 위협으로 이기는 첫 수를 반환, 없으면 -1."""
    B[0] -= 1
    if B[0] < 0:
        return -1
    if perf() > DL[0]:
        raise Timeout
    a = D[0]
    b = D[1]
    g = D[2]
    h = D[3]
    ab = a | b
    gh = g | h
    one = ab | gh
    q = 3 - p
    X5 = (one >> S5[p]) & M
    if X5:
        return X5.bit_length() - 1
    Y5 = (one >> S5[q]) & M
    memo = VM[p]
    X4 = (one >> S4[p]) & M
    if Y5:
        if Y5 & (Y5 - 1):
            return -1
        moves = [Y5.bit_length() - 1]
    else:
        two = (a & b) | (g & h) | (ab & gh)
        if X4:
            W = ((one >> SO[p]) | (two >> S4[p])) & M
            if W:
                return W.bit_length() - 1
        r = memo.get(pos)
        if r is not None:
            if r >= 1000:
                return r - 1000
            if r >= d:
                return -1
        X3 = (one >> S3[p]) & M
        g1 = X4 & X3
        if d <= 0:
            if not X4:
                return -1
            moves = bits(g1) + bits(X4 & ~g1)
        else:
            Y4 = (one >> S4[q]) & M
            T3 = X3
            if Y4 and ((one >> SO[q]) | (two >> S4[q])) & M:
                T3 = X3 & Y4
            T3 &= ~X4
            g2 = (two >> S3[p]) & T3
            moves = bits(g1) + bits(g2) + bits(T3 & ~g2) + bits(X4 & ~g1)
    mvs = MV[p]
    pb = PB[p]
    for c in moves:
        mv = mvs[c]
        D2 = play(mv, D)
        nd = d if (Y5 or (X4 >> c) & 1) else d - 1
        ok = dfn(p, D2, pos | pb[c], nd)
        undo(mv, D2)
        if ok:
            if not Y5:
                memo[pos] = 1000 + c
            return c
        if B[0] < 0:
            return -1
    if not Y5 and B[0] >= 0:
        memo[pos] = d
    return -1


def dfn(p, D, pos, d):
    """공격자 p가 둔 직후. 수비측의 모든 응수에 대해 p가 이기면 True."""
    a = D[0]
    b = D[1]
    g = D[2]
    h = D[3]
    ab = a | b
    gh = g | h
    one = ab | gh
    q = 3 - p
    if (one >> S5[q]) & M:
        return False
    X5 = (one >> S5[p]) & M
    if X5:
        if X5 & (X5 - 1):
            return True
        c = X5.bit_length() - 1
        mv = MV[q][c]
        D2 = play(mv, D)
        r = att(p, D2, pos | PB[q][c], d)
        undo(mv, D2)
        return r >= 0
    X4 = (one >> S4[p]) & M
    if not X4:
        return False
    two = (a & b) | (g & h) | (ab & gh)
    W = ((one >> SO[p]) | (two >> S4[p])) & M
    if not W:
        return False
    Y4 = (one >> S4[q]) & M
    if Y4 and ((one >> SO[q]) | (two >> S4[q])) & M:
        return False
    for c in bits(W) + bits((X4 | Y4) & ~W):
        mv = MV[q][c]
        D2 = play(mv, D)
        r = att(p, D2, pos | PB[q][c], d)
        undo(mv, D2)
        if r < 0:
            return False
    return True


def run_vct(p, D, pos, maxd, dl):
    save = I[:]
    DL[0] = dl
    B[0] = 1 << 60
    try:
        for d in range(maxd + 1):
            r = att(p, D, pos, d)
            if r >= 0:
                return r
    except Timeout:
        I[:] = save
    return -1


# ---------- 알파베타 ----------
def cell_values(p):
    S = 0
    for t in I:
        S += t[2]
    x = (S >> SOFF[p]) & SM
    y = (S >> SOFF[3 - p]) & SM
    return array('H', (x * 3 + y * 2).to_bytes(242, 'little'))


def add_bonus(v, one, two, p, X4, Y4):
    q = 3 - p
    X3 = (one >> S3[p]) & M
    Y3 = (one >> S3[q]) & M
    m = X4 & X3
    if m:
        for c in bits(m):
            v[c] += 16000
    m = (two >> S3[p]) & M
    if m:
        for c in bits(m):
            v[c] += 8000
    m = Y4 & Y3
    if m:
        for c in bits(m):
            v[c] += 5000
    m = (two >> S3[q]) & M
    if m:
        for c in bits(m):
            v[c] += 2500


RNG = range(NC)
WIDTH = (8, 8, 10, 12, 12, 14)


def search(p, D, pos, ply, depth, alpha, beta):
    if perf() > DL[0]:
        raise Timeout
    a = D[0]
    b = D[1]
    g = D[2]
    h = D[3]
    ab = a | b
    gh = g | h
    one = ab | gh
    q = 3 - p
    if (one >> S5[p]) & M:
        return WIN - ply - 1
    Y5 = (one >> S5[q]) & M
    if Y5:
        if Y5 & (Y5 - 1):
            return ply + 2 - WIN
        c = Y5.bit_length() - 1
        mv = MV[p][c]
        D2 = play(mv, D)
        s = -search(q, D2, pos | PB[p][c], ply + 1, depth, -beta, -alpha)
        undo(mv, D2)
        return s
    two = (a & b) | (g & h) | (ab & gh)
    X4 = (one >> S4[p]) & M
    if X4 and ((one >> SO[p]) | (two >> S4[p])) & M:
        return WIN - ply - 3
    Y4 = (one >> S4[q]) & M
    YW = 0
    if Y4:
        YW = ((one >> SO[q]) | (two >> S4[q])) & M

    ttm = -1
    e = TT.get(pos)
    if e is not None:
        ttm = e[3]
        if e[0] >= depth:
            s = e[2]
            f = e[1]
            if f == 0 or (f == 1 and s >= beta) or (f == 2 and s <= alpha):
                return s

    if X4:
        memo = VM[p]
        r = memo.get(pos)
        if r is None:
            B[0] = 40
            if att(p, D, pos, 0) >= 0:
                return WIN - ply - 9
            if B[0] < 0 and pos not in memo:
                memo[pos] = -1
        elif r >= 1000:
            return WIN - ply - 9

    if depth <= 0 and (not YW or depth <= -6):
        X3 = (one >> S3[p]) & M
        Y3 = (one >> S3[q]) & M
        s = D[4] if p == 1 else -D[4]
        s += 15 + 2 * X3.bit_count() - Y3.bit_count()
        if (two >> S3[p]) & M:
            s += 90
        if (two >> S3[q]) & M:
            s -= 40
        if X4 & X3:
            s += 40
        if Y4 & Y3:
            s -= 50
        if YW:
            s -= 100
        return s

    v = cell_values(p)
    if YW:
        for c in bits(YW):
            v[c] += 3000
        moves = bits((X4 | Y4) if depth > 0 else Y4)
        moves.sort(key=v.__getitem__, reverse=True)
    else:
        add_bonus(v, one, two, p, X4, Y4)
        k = WIDTH[depth] if depth < 6 else 14
        moves = sorted(RNG, key=v.__getitem__, reverse=True)[:k]
        while moves and v[moves[-1]] == 0:
            moves.pop()
        if not moves:
            return 0
    if ttm >= 0 and moves[0] != ttm and ttm in moves:
        moves.remove(ttm)
        moves.insert(0, ttm)

    best = -INF
    bm = -1
    a0 = alpha
    nd = depth - 1
    mvs = MV[p]
    pb = PB[p]
    i = 0
    for c in moves:
        mv = mvs[c]
        D2 = play(mv, D)
        np = pos | pb[c]
        if i == 0:
            s = -search(q, D2, np, ply + 1, nd, -beta, -alpha)
        else:
            r = 1 if (i >= 4 and depth >= 3 and not YW) else 0
            s = -search(q, D2, np, ply + 1, nd - r, -alpha - 1, -alpha)
            if s > alpha and (r or s < beta):
                s = -search(q, D2, np, ply + 1, nd, -beta, -alpha)
        undo(mv, D2)
        i += 1
        if s > best:
            best = s
            bm = c
            if s > alpha:
                alpha = s
                if s >= beta:
                    break
    if best >= beta:
        f = 1
    elif best <= a0:
        f = 2
    else:
        f = 0
    TT[pos] = (depth, f, best, bm)
    return best


def root_search(p, D, pos, ply, order, dl):
    save = I[:]
    DL[0] = dl
    q = 3 - p
    try:
        for depth in range(2, 30):
            alpha = -INF
            i = 0
            for c in list(order):
                mv = MV[p][c]
                D2 = play(mv, D)
                np = pos | PB[p][c]
                if i == 0:
                    s = -search(q, D2, np, ply + 1, depth - 1, -INF, INF)
                else:
                    s = -search(q, D2, np, ply + 1, depth - 1, -alpha - 1, -alpha)
                    if s > alpha:
                        s = -search(q, D2, np, ply + 1, depth - 1, -INF, -alpha)
                undo(mv, D2)
                if s > alpha:
                    alpha = s
                    if i > 0:
                        order.remove(c)
                        order.insert(0, c)
                i += 1
            if alpha > WB or alpha < -WB or len(order) == 1:
                break
    except Timeout:
        I[:] = save


def refuted(p, D, pos, c, maxd, dl):
    """p가 c에 둔 뒤 상대가 위협 연속으로 이기면 True."""
    mv = MV[p][c]
    D2 = play(mv, D)
    q = 3 - p
    one = D2[0] | D2[1] | D2[2] | D2[3]
    np = pos | PB[p][c]
    X5 = (one >> S5[p]) & M
    res = False
    if X5:
        if not (X5 & (X5 - 1)):
            f = X5.bit_length() - 1
            # 상대의 강제 응수 이후 상대가 바로 이길 수 있는지만 확인
            mv2 = MV[q][f]
            D3 = play(mv2, D2)
            o2 = D3[0] | D3[1] | D3[2] | D3[3]
            y5 = (o2 >> S5[q]) & M
            if y5 & (y5 - 1):
                if not ((o2 >> S5[p]) & M):
                    res = True
            undo(mv2, D3)
    else:
        res = run_vct(q, D2, np, maxd, dl) >= 0
    undo(mv, D2)
    return res


def think(board, p, t0):
    q = 3 - p
    if len(TT) > 250000:
        TT.clear()
    for k in (1, 2):
        if len(VM[k]) > 250000:
            VM[k].clear()

    pos = 0
    ply = 0
    flat = []
    for r in range(SZ):
        for c in range(SZ):
            x = board[r][c]
            flat.append(x)
            if x:
                pos |= PB[x][r * SZ + c]
                ply += 1
    Ds = [0, 0, 0, 0]
    ev = 0
    for l in range(NL):
        k = 0
        for i, c in enumerate(LCELLS[l]):
            x = flat[c]
            if x == 1:
                k |= 1 << i
            elif x == 2:
                k |= 1 << (i + 11)
        t = get_info(l, k)
        I[l] = t
        Ds[LDIR[l]] ^= t[0]
        ev += t[1]
    I[NL] = DUMMY
    D = (Ds[0], Ds[1], Ds[2], Ds[3], ev)

    a, b, g, h = Ds
    ab = a | b
    gh = g | h
    one = ab | gh
    two = (a & b) | (g & h) | (ab & gh)
    X5 = (one >> S5[p]) & M
    if X5:
        return X5.bit_length() - 1
    Y5 = (one >> S5[q]) & M
    if Y5:
        return Y5.bit_length() - 1
    W = ((one >> SO[p]) | (two >> S4[p])) & M
    if W:
        return W.bit_length() - 1
    X4 = (one >> S4[p]) & M
    Y4 = (one >> S4[q]) & M
    YW = ((one >> SO[q]) | (two >> S4[q])) & M

    # 1) 내 필승 수순
    r = run_vct(p, D, pos, 12, t0 + 0.30)
    if r >= 0:
        return r

    # 2) 후보 수
    v = cell_values(p)
    add_bonus(v, one, two, p, X4, Y4)
    if YW:
        order = bits(X4 | Y4)
        order.sort(key=v.__getitem__, reverse=True)
    else:
        order = [c for c in sorted(RNG, key=v.__getitem__, reverse=True)
                 if v[c] > 0 and flat[c] == 0]
    if not order:
        for c in RNG:
            if flat[c] == 0:
                return c
        return 0
    if len(order) == 1:
        return order[0]

    # 3) 상대의 필승 수순이 있는지 확인하고 막는 수만 남김
    danger = bool(YW)
    if not danger:
        danger = run_vct(q, D, pos, 10, perf() + 0.12) >= 0
    bad = set()
    if danger:
        cand = order[:32]
        safe = []
        rest = []
        lim = t0 + 0.62
        for c in cand:
            now = perf()
            if now > lim:
                rest.append(c)
                continue
            if refuted(p, D, pos, c, 10, min(lim, now + 0.05)):
                bad.add(c)
            else:
                safe.append(c)
        if safe or rest:
            order = safe[:20] + rest[:max(0, 12 - len(safe))]
            if not order:
                order = cand
        else:
            order = cand
    else:
        order = order[:22]
    if len(order) == 1:
        return order[0]

    # 4) 알파베타 반복 심화
    root_search(p, D, pos, ply, order, t0 + 0.79)

    # 5) 최종 수 검증
    end = t0 + 0.91
    for c in order:
        if c in bad:
            continue
        now = perf()
        left = end - now
        if left < 0.004:
            return c
        if not refuted(p, D, pos, c, 10, now + max(0.004, left * 0.6)):
            return c
        bad.add(c)
    return order[0]


def choose_move(board, my_stone):
    t0 = perf()
    mv = -1
    try:
        mv = think(board, my_stone, t0)
    except Exception:
        mv = -1
    if 0 <= mv < NC and board[mv // SZ][mv % SZ] == 0:
        return (int(mv // SZ), int(mv % SZ))
    # 비상용: 돌이 많이 인접한 중앙 쪽 빈 칸
    best = None
    bs = -10 ** 9
    for r in range(SZ):
        for c in range(SZ):
            if board[r][c] != 0:
                continue
            s = -(abs(r - 5) + abs(c - 5))
            for dr in (-1, 0, 1):
                for dc in (-1, 0, 1):
                    rr = r + dr
                    cc = c + dc
                    if 0 <= rr < SZ and 0 <= cc < SZ and board[rr][cc] != 0:
                        s += 4
            if s > bs:
                bs = s
                best = (r, c)
    return best if best is not None else (0, 0)
