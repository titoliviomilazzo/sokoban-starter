import random
import time

N = 11
NN = 121
FULL_BB = (1 << NN) - 1
LINE_MASK_11 = 0x7FF

WIN = 1000000
MATE_THRESH = 900000
INF = 2000000
MAX_PLY = 36

TT_EXACT = 0
TT_LOWER = 1
TT_UPPER = 2

WINDOWS = (0x1F, 0x3E, 0x7C, 0xF8, 0x1F0, 0x3E0, 0x7C0)
ZERO_ENTRY = (0, 0, 0, 0, 0, 0, 0)

# Precompute 48 lines of length >= 5 on 11x11 board
LINE_CELLS = []
LINE_WALL = []
_cell_lines_tmp = [[] for _ in range(NN)]


def _add_line(cells):
    lid = len(LINE_CELLS)
    LINE_CELLS.append(tuple(cells))
    length = len(cells)
    LINE_WALL.append(LINE_MASK_11 ^ ((1 << length) - 1))
    for idx, pos in enumerate(cells):
        _cell_lines_tmp[pos].append((lid, 1 << idx))


for _r in range(N):
    _add_line([_r * N + _c for _c in range(N)])
for _c in range(N):
    _add_line([_r * N + _c for _r in range(N)])
for _r in range(N - 4):
    _add_line([(_r + _k) * N + _k for _k in range(N - _r)])
for _c in range(1, N - 4):
    _add_line([_k * N + (_c + _k) for _k in range(N - _c)])
for _c in range(4, N):
    _add_line([_k * N + (_c - _k) for _k in range(_c + 1)])
for _r in range(1, N - 4):
    _add_line([(_r + _k) * N + (N - 1 - _k) for _k in range(N - _r)])

CELL_LINES = tuple(tuple(x) for x in _cell_lines_tmp)

# Fast O(1) conversion from 11-bit line mask to 121-bit board bitboard
LINE_BB_LO = []
LINE_BB_HI = []
for _lid, _cells in enumerate(LINE_CELLS):
    _length = len(_cells)
    _lo = [0] * 64
    for _m in range(1, 64):
        _bb = 0
        for _i in range(6):
            if (_m & (1 << _i)) and _i < _length:
                _bb |= 1 << _cells[_i]
        _lo[_m] = _bb
    _hi = [0] * 32
    for _m in range(1, 32):
        _bb = 0
        for _i in range(5):
            _idx = _i + 6
            if (_m & (1 << _i)) and _idx < _length:
                _bb |= 1 << _cells[_idx]
        _hi[_m] = _bb
    LINE_BB_LO.append(tuple(_lo))
    LINE_BB_HI.append(tuple(_hi))

LINE_BB_LO = tuple(LINE_BB_LO)
LINE_BB_HI = tuple(LINE_BB_HI)
LINE_WALL = tuple(LINE_WALL)

# Neighbor bitboards and center bonus
NEIGH1_BB = [0] * NN
NEIGH2_BB = [0] * NN
CENTER_BONUS = [0] * NN
for _r in range(N):
    for _c in range(N):
        _p = _r * N + _c
        _b1 = 0
        _b2 = 0
        for _dr in range(-2, 3):
            _nr = _r + _dr
            if 0 <= _nr < N:
                for _dc in range(-2, 3):
                    if _dr == 0 and _dc == 0:
                        continue
                    _nc = _c + _dc
                    if 0 <= _nc < N:
                        _bit = 1 << (_nr * N + _nc)
                        _b2 |= _bit
                        if -1 <= _dr <= 1 and -1 <= _dc <= 1:
                            _b1 |= _bit
        NEIGH1_BB[_p] = _b1
        NEIGH2_BB[_p] = _b2
        _dr5 = abs(_r - 5)
        _dc5 = abs(_c - 5)
        _cheb = _dr5 if _dr5 > _dc5 else _dc5
        CENTER_BONUS[_p] = (5 - _cheb) * 3 + (10 - _dr5 - _dc5)

NEIGH1_BB = tuple(NEIGH1_BB)
NEIGH2_BB = tuple(NEIGH2_BB)
CENTER_BONUS = tuple(CENTER_BONUS)

# Zobrist hashing
_rng = random.Random(20250517)
ZOBRIST_B = tuple(_rng.getrandbits(64) for _ in range(NN))
ZOBRIST_W = tuple(_rng.getrandbits(64) for _ in range(NN))
ZOBRIST_SIDE = _rng.getrandbits(64)

# Persistent game state
G_BOARD = [0] * NN
G_LINE_B = [0] * 48
G_LINE_W = [0] * 48
G_ENTRY = [None, [ZERO_ENTRY] * 48, [ZERO_ENTRY] * 48]
G_SCORE = [0, 0, 0]
G_FIVE = [0, 0, 0]
G_FOUR = [0, 0, 0]
G_OPEN3 = [0, 0, 0]
G_MAKE4 = [0, 0, 0]
G_MAKE3 = [0, 0, 0]
G_OCC = [0, 0, 0]
# G_ST: [zhash, empty_bb, nodes, deadline, aborted]
G_ST = [0, FULL_BB, 0, 0.0, 0]

LINE_CACHE = {}
TT = {}
KILLER1 = [-1] * 64
KILLER2 = [-1] * 64
HISTORY = [None, [0] * NN, [0] * NN]


def _win_count(my, opp):
    wm = 0
    for w in WINDOWS:
        if (opp & w) == 0:
            mw = my & w
            if mw.bit_count() == 4:
                wm |= w ^ mw
    return wm.bit_count()


def _has_open3(my, opp):
    c3 = 0
    for w in WINDOWS:
        if (opp & w) == 0:
            mw = my & w
            if mw.bit_count() == 3:
                c3 |= w ^ mw
    if c3 == 0:
        return False
    while c3:
        b = c3 & -c3
        c3 ^= b
        if _win_count(my | b, opp) >= 2:
            return True
    return False


def _analyze_line(key):
    my = key >> 11
    if my == 0:
        return ZERO_ENTRY
    opp = key & LINE_MASK_11

    m2 = my & (my >> 1)
    m4 = m2 & (m2 >> 2)
    if m4 & (my >> 4):
        return (1000000, 1, 0, 0, 0, 0, 0)

    score = 0
    win_mask = 0
    cand3 = 0
    cand2 = 0
    for w in WINDOWS:
        if (opp & w) == 0:
            mw = my & w
            cnt = mw.bit_count()
            if cnt == 1:
                score += 6
            elif cnt == 2:
                score += 40
                cand2 |= w ^ mw
            elif cnt == 3:
                score += 240
                em = w ^ mw
                cand3 |= em
                cand2 |= em
            elif cnt == 4:
                score += 1800
                win_mask |= w ^ mw

    if win_mask:
        if win_mask.bit_count() >= 2:
            score += 20000
        else:
            score += 2500
        return (score, 2, win_mask, 0, 0, 0, 0)

    make4_mask = cand3
    open3_mask = 0
    block3_mask = 0
    make3_mask = 0
    flags = 0

    if cand3:
        flags |= 8
        tmp = cand3
        while tmp:
            b = tmp & -tmp
            tmp ^= b
            if _win_count(my | b, opp) >= 2:
                open3_mask |= b
        if open3_mask:
            flags |= 4
            tmp = cand3
            while tmp:
                b = tmp & -tmp
                tmp ^= b
                if not _has_open3(my, opp | b):
                    block3_mask |= b
            score += 2400 if open3_mask.bit_count() >= 2 else 1900
        else:
            score += 320

    if open3_mask == 0:
        rem2 = cand2 & ~cand3
        if rem2:
            tmp = rem2
            while tmp:
                b = tmp & -tmp
                tmp ^= b
                if _has_open3(my | b, opp):
                    make3_mask |= b
            if make3_mask:
                flags |= 16
                mc = make3_mask.bit_count()
                score += 180 * (mc if mc < 3 else 3)

    return (score, flags, 0, open3_mask, block3_mask, make4_mask, make3_mask)


def _update_lines(pos, color):
    line_b = G_LINE_B
    line_w = G_LINE_W
    entry_b_arr = G_ENTRY[1]
    entry_w_arr = G_ENTRY[2]
    cache = LINE_CACHE
    wall_arr = LINE_WALL
    scores = G_SCORE
    fives = G_FIVE
    fours = G_FOUR
    open3s = G_OPEN3
    make4s = G_MAKE4
    make3s = G_MAKE3

    if color == 1:
        for lid, lmask in CELL_LINES[pos]:
            lb = line_b[lid] ^ lmask
            line_b[lid] = lb
            lw = line_w[lid]
            wall = wall_arr[lid]
            lbit = 1 << lid

            # Black perspective
            if lb == 0:
                nb = ZERO_ENTRY
            else:
                kb = (lb << 11) | lw | wall
                nb = cache.get(kb)
                if nb is None:
                    nb = _analyze_line(kb)
                    cache[kb] = nb
            ob = entry_b_arr[lid]
            if nb is not ob:
                scores[1] += nb[0] - ob[0]
                diff = nb[1] ^ ob[1]
                if diff:
                    if diff & 1:
                        fives[1] ^= lbit
                    if diff & 2:
                        fours[1] ^= lbit
                    if diff & 4:
                        open3s[1] ^= lbit
                    if diff & 8:
                        make4s[1] ^= lbit
                    if diff & 16:
                        make3s[1] ^= lbit
                entry_b_arr[lid] = nb

            # White perspective (skip if no white stones on this line)
            if lw:
                kw = (lw << 11) | lb | wall
                nw = cache.get(kw)
                if nw is None:
                    nw = _analyze_line(kw)
                    cache[kw] = nw
                ow = entry_w_arr[lid]
                if nw is not ow:
                    scores[2] += nw[0] - ow[0]
                    diff = nw[1] ^ ow[1]
                    if diff:
                        if diff & 1:
                            fives[2] ^= lbit
                        if diff & 2:
                            fours[2] ^= lbit
                        if diff & 4:
                            open3s[2] ^= lbit
                        if diff & 8:
                            make4s[2] ^= lbit
                        if diff & 16:
                            make3s[2] ^= lbit
                    entry_w_arr[lid] = nw
    else:
        for lid, lmask in CELL_LINES[pos]:
            lw = line_w[lid] ^ lmask
            line_w[lid] = lw
            lb = line_b[lid]
            wall = wall_arr[lid]
            lbit = 1 << lid

            # White perspective
            if lw == 0:
                nw = ZERO_ENTRY
            else:
                kw = (lw << 11) | lb | wall
                nw = cache.get(kw)
                if nw is None:
                    nw = _analyze_line(kw)
                    cache[kw] = nw
            ow = entry_w_arr[lid]
            if nw is not ow:
                scores[2] += nw[0] - ow[0]
                diff = nw[1] ^ ow[1]
                if diff:
                    if diff & 1:
                        fives[2] ^= lbit
                    if diff & 2:
                        fours[2] ^= lbit
                    if diff & 4:
                        open3s[2] ^= lbit
                    if diff & 8:
                        make4s[2] ^= lbit
                    if diff & 16:
                        make3s[2] ^= lbit
                entry_w_arr[lid] = nw

            # Black perspective (skip if no black stones on this line)
            if lb:
                kb = (lb << 11) | lw | wall
                nb = cache.get(kb)
                if nb is None:
                    nb = _analyze_line(kb)
                    cache[kb] = nb
                ob = entry_b_arr[lid]
                if nb is not ob:
                    scores[1] += nb[0] - ob[0]
                    diff = nb[1] ^ ob[1]
                    if diff:
                        if diff & 1:
                            fives[1] ^= lbit
                        if diff & 2:
                            fours[1] ^= lbit
                        if diff & 4:
                            open3s[1] ^= lbit
                        if diff & 8:
                            make4s[1] ^= lbit
                        if diff & 16:
                            make3s[1] ^= lbit
                    entry_b_arr[lid] = nb


def _make_move(pos, color):
    bit = 1 << pos
    G_BOARD[pos] = color
    G_OCC[color] ^= bit
    G_ST[1] ^= bit
    G_ST[0] ^= ZOBRIST_B[pos] if color == 1 else ZOBRIST_W[pos]
    _update_lines(pos, color)


def _undo_move(pos, color):
    bit = 1 << pos
    G_BOARD[pos] = 0
    G_OCC[color] ^= bit
    G_ST[1] ^= bit
    G_ST[0] ^= ZOBRIST_B[pos] if color == 1 else ZOBRIST_W[pos]
    _update_lines(pos, color)


def _sync_board(board):
    for r in range(N):
        row = board[r]
        base = r * N
        for c in range(N):
            pos = base + c
            want = row[c]
            cur = G_BOARD[pos]
            if cur != want:
                if cur:
                    _undo_move(pos, cur)
                if want:
                    _make_move(pos, want)


def _get_win_bb(color):
    lm = G_FOUR[color]
    bb = 0
    entries = G_ENTRY[color]
    lo = LINE_BB_LO
    hi = LINE_BB_HI
    while lm:
        lsb = lm & -lm
        lid = lsb.bit_length() - 1
        lm ^= lsb
        m = entries[lid][2]
        bb |= lo[lid][m & 63] | hi[lid][m >> 6]
    return bb


def _get_open3_bb(color):
    lm = G_OPEN3[color]
    bb = 0
    entries = G_ENTRY[color]
    lo = LINE_BB_LO
    hi = LINE_BB_HI
    while lm:
        lsb = lm & -lm
        lid = lsb.bit_length() - 1
        lm ^= lsb
        m = entries[lid][3]
        bb |= lo[lid][m & 63] | hi[lid][m >> 6]
    return bb


def _get_block3_bb(color):
    lm = G_OPEN3[color]
    bb = FULL_BB
    entries = G_ENTRY[color]
    lo = LINE_BB_LO
    hi = LINE_BB_HI
    while lm:
        lsb = lm & -lm
        lid = lsb.bit_length() - 1
        lm ^= lsb
        m = entries[lid][4]
        bb &= lo[lid][m & 63] | hi[lid][m >> 6]
        if bb == 0:
            return 0
    return bb


def _get_make4_bbs(color):
    lm = G_MAKE4[color]
    if lm == 0:
        return 0, 0
    once = 0
    twice = 0
    entries = G_ENTRY[color]
    lo = LINE_BB_LO
    hi = LINE_BB_HI
    while lm:
        lsb = lm & -lm
        lid = lsb.bit_length() - 1
        lm ^= lsb
        m = entries[lid][5]
        bb = lo[lid][m & 63] | hi[lid][m >> 6]
        twice |= once & bb
        once |= bb
    return once, twice


def _get_make3_bbs(color):
    lm = G_MAKE3[color]
    if lm == 0:
        return 0, 0
    once = 0
    twice = 0
    entries = G_ENTRY[color]
    lo = LINE_BB_LO
    hi = LINE_BB_HI
    while lm:
        lsb = lm & -lm
        lid = lsb.bit_length() - 1
        lm ^= lsb
        m = entries[lid][6]
        bb = lo[lid][m & 63] | hi[lid][m >> 6]
        twice |= once & bb
        once |= bb
    return once, twice


def _vcf_dfs(attacker, depth, vst, vtt):
    nodes = vst[0] + 1
    vst[0] = nodes
    if nodes >= vst[2] or ((nodes & 63) == 0 and time.perf_counter() >= vst[1]):
        vst[3] = 1
        return None

    defender = 3 - attacker
    if G_FIVE[defender]:
        return 0
    if G_FIVE[attacker]:
        return 1
    if G_FOUR[attacker]:
        return 1

    if G_FOUR[defender]:
        dwb = _get_win_bb(defender)
        if dwb.bit_count() >= 2:
            return 0
        d = dwb.bit_length() - 1
        _make_move(d, attacker)
        if G_FOUR[attacker] == 0:
            _undo_move(d, attacker)
            return 0
        awb = _get_win_bb(attacker)
        if awb.bit_count() >= 2:
            _undo_move(d, attacker)
            return 3
        if depth <= 1:
            _undo_move(d, attacker)
            return 0
        b = awb.bit_length() - 1
        _make_move(b, defender)
        res = _vcf_dfs(attacker, depth - 2, vst, vtt)
        _undo_move(b, defender)
        _undo_move(d, attacker)
        if res is None:
            return None
        return res + 2 if res > 0 else 0

    if G_OPEN3[attacker]:
        return 3
    if depth <= 0:
        return 0

    key = G_ST[0] if attacker == 1 else (G_ST[0] ^ ZOBRIST_SIDE)
    if vtt.get(key, -1) >= depth:
        return 0

    m4_1, m4_2 = _get_make4_bbs(attacker)
    if m4_2:
        return 3
    if m4_1 == 0:
        vtt[key] = depth
        return 0

    m3_1, _ = _get_make3_bbs(attacker)
    prio = m4_1 & m3_1
    rest = m4_1 ^ prio

    for bb in (prio, rest):
        while bb:
            lsb = bb & -bb
            m = lsb.bit_length() - 1
            bb ^= lsb
            _make_move(m, attacker)
            awb = _get_win_bb(attacker)
            if awb.bit_count() >= 2:
                _undo_move(m, attacker)
                return 3
            b = awb.bit_length() - 1
            _make_move(b, defender)
            res = _vcf_dfs(attacker, depth - 2, vst, vtt)
            _undo_move(b, defender)
            _undo_move(m, attacker)
            if res is None:
                return None
            if res > 0:
                return res + 2

    vtt[key] = depth
    return 0


def _find_vcf(attacker, max_depth, deadline, max_nodes):
    defender = 3 - attacker
    if G_FIVE[defender]:
        return -1, 0
    if G_FOUR[attacker]:
        return _get_win_bb(attacker).bit_length() - 1, 1

    vst = [0, deadline, max_nodes, 0]
    vtt = {}

    if G_FOUR[defender]:
        dwb = _get_win_bb(defender)
        if dwb.bit_count() >= 2:
            return -1, 0
        d = dwb.bit_length() - 1
        _make_move(d, attacker)
        if G_FOUR[attacker] == 0:
            _undo_move(d, attacker)
            return -1, 0
        awb = _get_win_bb(attacker)
        if awb.bit_count() >= 2:
            _undo_move(d, attacker)
            return d, 3
        b = awb.bit_length() - 1
        _make_move(b, defender)
        found = 0
        for lim in range(2, max_depth + 1, 2):
            res = _vcf_dfs(attacker, lim - 2, vst, vtt)
            if res is None:
                break
            if res > 0:
                found = res + 2
                break
        _undo_move(b, defender)
        _undo_move(d, attacker)
        return (d, found) if found > 0 else (-1, 0)

    if G_OPEN3[attacker]:
        return _get_open3_bb(attacker).bit_length() - 1, 3

    m4_1, m4_2 = _get_make4_bbs(attacker)
    if m4_2:
        return m4_2.bit_length() - 1, 3
    if m4_1 == 0:
        return -1, 0

    m3_1, _ = _get_make3_bbs(attacker)
    prio = m4_1 & m3_1
    rest = m4_1 ^ prio
    moves = []
    for bb in (prio, rest):
        while bb:
            lsb = bb & -bb
            moves.append(lsb.bit_length() - 1)
            bb ^= lsb

    for lim in range(2, max_depth + 1, 2):
        for m in moves:
            _make_move(m, attacker)
            awb = _get_win_bb(attacker)
            if awb.bit_count() >= 2:
                _undo_move(m, attacker)
                return m, 3
            b = awb.bit_length() - 1
            _make_move(b, defender)
            res = _vcf_dfs(attacker, lim - 2, vst, vtt)
            _undo_move(b, defender)
            _undo_move(m, attacker)
            if res is None:
                return -1, 0
            if res > 0:
                return m, res + 2

    return -1, 0


def _evaluate(player, ply):
    opp = 3 - player
    if G_OPEN3[opp]:
        return (G_SCORE[player] - G_SCORE[opp]) - 8000

    m4_1, m4_2 = _get_make4_bbs(player)
    if m4_2:
        return WIN - ply - 3

    m3_1, m3_2 = _get_make3_bbs(player)
    if m3_2 and G_MAKE4[opp] == 0:
        return WIN - ply - 5

    o4_1, o4_2 = _get_make4_bbs(opp)
    o3_1, o3_2 = _get_make3_bbs(opp)

    score = G_SCORE[player] - G_SCORE[opp] + 180

    if m4_1 & m3_1:
        score += 11000
    if m3_2:
        score += 4500

    if o4_2:
        score -= 7500 if o4_2.bit_count() >= 2 else 2800
    opp_43 = o4_1 & o3_1
    if opp_43:
        score -= 5000 if opp_43.bit_count() >= 2 else 1800
    if o3_2:
        score -= 3500 if o3_2.bit_count() >= 2 else 1200

    opp_forks = o4_2 | opp_43 | o3_2
    if opp_forks.bit_count() >= 2:
        score -= 3500

    p_m4c = G_MAKE4[player].bit_count()
    o_m4c = G_MAKE4[opp].bit_count()
    p_m3c = G_MAKE3[player].bit_count()
    o_m3c = G_MAKE3[opp].bit_count()

    score += p_m4c * 260 - o_m4c * 170
    score += p_m3c * 220 - o_m3c * 140
    if p_m4c >= 3:
        score += 450
    if o_m4c >= 3:
        score -= 300

    return score


def _order_forced_open3(block_bb, make4_bb, tt_move, player):
    opp = 3 - player
    forced_bb = block_bb | make4_bb
    both_bb = block_bb & make4_bb
    occ_all = G_OCC[1] | G_OCC[2]
    e_p = G_ENTRY[player]
    e_o = G_ENTRY[opp]
    hist = HISTORY[player]

    scored = []
    bb = forced_bb
    while bb:
        lsb = bb & -bb
        p = lsb.bit_length() - 1
        bb ^= lsb
        s = CENTER_BONUS[p] * 20
        if p == tt_move:
            s += 10000000
        elif both_bb & lsb:
            s += 900000
        elif make4_bb & lsb:
            s += 500000
        else:
            s += 400000
        if NEIGH1_BB[p] & occ_all:
            s += 600
        for lid, _ in CELL_LINES[p]:
            s += e_p[lid][0] + e_o[lid][0]
        h = hist[p]
        s += h if h < 30000 else 30000
        scored.append((s, p))

    scored.sort(reverse=True)
    return scored


def _generate_moves(player, cand_bb, tt_move, ply, limit, m4_1, m3_1, m3_2, o4_1, o4_2, o3_1, o3_2):
    opp = 3 - player
    all_bb = (cand_bb | m4_1 | m3_1 | o4_1 | o3_1) & G_ST[1]
    if all_bb == 0:
        all_bb = G_ST[1]

    my_43 = m4_1 & m3_1
    opp_43 = o4_1 & o3_1
    k1 = KILLER1[ply]
    k2 = KILLER2[ply]
    occ_p = G_OCC[player]
    occ_all = occ_p | G_OCC[opp]
    e_p = G_ENTRY[player]
    e_o = G_ENTRY[opp]
    hist = HISTORY[player]

    scored = []
    bb = all_bb
    while bb:
        lsb = bb & -bb
        p = lsb.bit_length() - 1
        bb ^= lsb

        s = CENTER_BONUS[p] * 25
        if p == tt_move:
            s += 10000000
        if my_43 & lsb:
            s += 2000000
        if m3_2 & lsb:
            s += 1500000
        if o4_2 & lsb:
            s += 1200000
        if opp_43 & lsb:
            s += 900000
        if o3_2 & lsb:
            s += 700000
        if m4_1 & lsb:
            s += 400000
        if m3_1 & lsb:
            s += 350000
        if o4_1 & lsb:
            s += 250000
        if o3_1 & lsb:
            s += 220000

        if s < 200000:
            if p == k1:
                s += 150000
            elif p == k2:
                s += 120000

        if NEIGH1_BB[p] & occ_all:
            s += 800
            if NEIGH1_BB[p] & occ_p:
                s += 400

        for lid, _ in CELL_LINES[p]:
            s += e_p[lid][0] + e_o[lid][0]

        h = hist[p]
        s += h if h < 50000 else 50000
        scored.append((s, p))

    scored.sort(reverse=True)
    if len(scored) > limit:
        # Never prune critical tactical moves (score >= 220000)
        cut = limit
        n_sc = len(scored)
        while cut < n_sc and scored[cut][0] >= 220000:
            cut += 1
        del scored[cut:]
    return scored


def _alphabeta(depth, alpha, beta, player, cand_bb, ply, max_q_ply):
    st = G_ST
    nodes = st[2] + 1
    st[2] = nodes
    if (nodes & 255) == 0 and time.perf_counter() >= st[3]:
        st[4] = 1
        return 0

    opp = 3 - player

    # Exact terminal & forcing tactical checks
    if G_FIVE[opp]:
        return -WIN + ply
    if G_FIVE[player]:
        return WIN - ply
    if G_ST[1] == 0:
        return 0
    if G_FOUR[player]:
        return WIN - ply - 1

    if G_FOUR[opp]:
        owb = _get_win_bb(opp)
        if owb.bit_count() >= 2:
            return -WIN + ply + 2
        b = owb.bit_length() - 1
        if ply >= MAX_PLY:
            return _evaluate(player, ply)
        _make_move(b, player)
        nc = (cand_bb | NEIGH2_BB[b]) & st[1]
        val = -_alphabeta(depth, -beta, -alpha, opp, nc, ply + 1, max_q_ply)
        _undo_move(b, player)
        return 0 if st[4] else val

    if G_OPEN3[player]:
        return WIN - ply - 3

    opp_has_o3 = G_OPEN3[opp] != 0
    if opp_has_o3:
        block_bb = _get_block3_bb(opp)
        make4_bb, _ = _get_make4_bbs(player)
        if (block_bb | make4_bb) == 0:
            return -WIN + ply + 4
        if depth <= 0:
            if ply >= max_q_ply or ply >= MAX_PLY:
                return _evaluate(player, ply)
            f_moves = _order_forced_open3(block_bb, make4_bb, -1, player)
            best = -INF
            for _, m in f_moves:
                _make_move(m, player)
                nc = (cand_bb | NEIGH2_BB[m]) & st[1]
                val = -_alphabeta(0, -beta, -alpha, opp, nc, ply + 1, max_q_ply)
                _undo_move(m, player)
                if st[4]:
                    return 0
                if val > best:
                    best = val
                    if val > alpha:
                        alpha = val
                        if alpha >= beta:
                            break
            return best

    if depth <= 0:
        return _evaluate(player, ply)

    orig_alpha = alpha
    tt_key = st[0] if player == 1 else (st[0] ^ ZOBRIST_SIDE)
    tt_entry = TT.get(tt_key)
    tt_move = -1
    if tt_entry is not None:
        td, tf, tv, tm = tt_entry
        tt_move = tm
        if td >= depth:
            if tv > MATE_THRESH:
                tv -= ply
            elif tv < -MATE_THRESH:
                tv += ply
            if tf == TT_EXACT:
                return tv
            if tf == TT_LOWER:
                if tv > alpha:
                    alpha = tv
            elif tf == TT_UPPER:
                if tv < beta:
                    beta = tv
            if alpha >= beta:
                return tv

    # Mid-tree fast VCF detection at ply 2 to catch deep VCTs
    if (
        ply == 2
        and depth >= 2
        and not opp_has_o3
        and G_MAKE4[player].bit_count() >= 2
    ):
        vcf_dl = st[3]
        now = time.perf_counter()
        if now + 0.008 < vcf_dl:
            vcf_dl = now + 0.008
        vm, vplies = _find_vcf(player, 10, vcf_dl, 90)
        if vm != -1:
            val = WIN - ply - vplies
            TT[tt_key] = (depth + 4, TT_EXACT, val + ply, vm)
            return val

    if opp_has_o3:
        moves = _order_forced_open3(block_bb, make4_bb, tt_move, player)
        # Extend if very narrow forced Open-3 defense
        next_depth = depth if (len(moves) <= 2 and ply < max_q_ply) else (depth - 1)
    else:
        m4_1, m4_2 = _get_make4_bbs(player)
        if m4_2:
            val = WIN - ply - 3
            TT[tt_key] = (depth + 2, TT_EXACT, val + ply, m4_2.bit_length() - 1)
            return val
        m3_1, m3_2 = _get_make3_bbs(player)
        if m3_2 and G_MAKE4[opp] == 0:
            val = WIN - ply - 5
            TT[tt_key] = (depth + 2, TT_EXACT, val + ply, m3_2.bit_length() - 1)
            return val

        o4_1, o4_2 = _get_make4_bbs(opp)
        o3_1, o3_2 = _get_make3_bbs(opp)

        if depth >= 4:
            limit = 20
        elif depth == 3:
            limit = 16
        elif depth == 2:
            limit = 14
        else:
            limit = 12

        moves = _generate_moves(
            player, cand_bb, tt_move, ply, limit,
            m4_1, m3_1, m3_2, o4_1, o4_2, o3_1, o3_2
        )
        next_depth = depth - 1

    best_val = -INF
    best_move = moves[0][1]

    for idx, (m_score, m) in enumerate(moves):
        _make_move(m, player)
        nc = (cand_bb | NEIGH2_BB[m]) & st[1]

        if idx == 0:
            val = -_alphabeta(next_depth, -beta, -alpha, opp, nc, ply + 1, max_q_ply)
        else:
            if not opp_has_o3 and idx >= 5 and next_depth >= 2 and m_score < 200000:
                red = 2 if (idx >= 10 and next_depth >= 3) else 1
                val = -_alphabeta(next_depth - red, -alpha - 1, -alpha, opp, nc, ply + 1, max_q_ply)
                if not st[4] and val > alpha:
                    val = -_alphabeta(next_depth, -beta, -alpha, opp, nc, ply + 1, max_q_ply)
            else:
                val = -_alphabeta(next_depth, -alpha - 1, -alpha, opp, nc, ply + 1, max_q_ply)
                if not st[4] and alpha < val < beta:
                    val = -_alphabeta(next_depth, -beta, -alpha, opp, nc, ply + 1, max_q_ply)

        _undo_move(m, player)
        if st[4]:
            return 0

        if val > best_val:
            best_val = val
            best_move = m
            if val > alpha:
                alpha = val
                if alpha >= beta:
                    if m_score < 200000:
                        if KILLER1[ply] != m:
                            KILLER2[ply] = KILLER1[ply]
                            KILLER1[ply] = m
                        HISTORY[player][m] += depth * depth
                    break

    if best_val <= orig_alpha:
        flag = TT_UPPER
    elif best_val >= beta:
        flag = TT_LOWER
    else:
        flag = TT_EXACT

    store_val = best_val
    if store_val > MATE_THRESH:
        store_val += ply
    elif store_val < -MATE_THRESH:
        store_val -= ply

    TT[tt_key] = (depth, flag, store_val, best_move)
    return best_val


def _build_root_cand_bb():
    occ = G_OCC[1] | G_OCC[2]
    if occ == 0:
        return 1 << (5 * N + 5)
    cand = 0
    while occ:
        lsb = occ & -occ
        p = lsb.bit_length() - 1
        occ ^= lsb
        cand |= NEIGH2_BB[p]
    cand &= G_ST[1]
    return cand if cand else G_ST[1]


def _pick_best_from_bb(bb, player):
    opp = 3 - player
    best_p = -1
    best_s = -INF
    e_p = G_ENTRY[player]
    e_o = G_ENTRY[opp]
    while bb:
        lsb = bb & -bb
        p = lsb.bit_length() - 1
        bb ^= lsb
        s = CENTER_BONUS[p] * 25
        for lid, _ in CELL_LINES[p]:
            s += e_p[lid][0] + e_o[lid][0]
        if s > best_s:
            best_s = s
            best_p = p
    return best_p


def choose_move(board, my_stone):
    t0 = time.perf_counter()
    deadline = t0 + 0.78
    soft_deadline = t0 + 0.58

    _sync_board(board)
    me = my_stone
    opp = 3 - me

    # Empty board safety
    if G_ST[1] == FULL_BB:
        return (5, 5)

    # 1. Immediate win in 1 ply
    if G_FOUR[me]:
        pos = _get_win_bb(me).bit_length() - 1
        return (pos // N, pos % N)

    # 2. Forced block of opponent's immediate 5
    if G_FOUR[opp]:
        owb = _get_win_bb(opp)
        pos = _pick_best_from_bb(owb, me)
        return (pos // N, pos % N)

    # 3. Immediate win in 3 plies via Open Three -> Open Four
    if G_OPEN3[me]:
        pos = _pick_best_from_bb(_get_open3_bb(me), me)
        return (pos // N, pos % N)

    # 4. Immediate win in 3 plies via Double Four
    m4_1, m4_2 = _get_make4_bbs(me)
    if m4_2:
        pos = _pick_best_from_bb(m4_2, me)
        return (pos // N, pos % N)

    # 5. Immediate win in 5 plies via Double Open Three when opp has no counter-four
    m3_1, m3_2 = _get_make3_bbs(me)
    opp_has_o3 = G_OPEN3[opp] != 0
    if not opp_has_o3 and m3_2 and G_MAKE4[opp] == 0:
        pos = _pick_best_from_bb(m3_2, me)
        return (pos // N, pos % N)

    # 6. Dedicated Attacking VCF search
    if G_MAKE4[me]:
        vcf_move, _ = _find_vcf(me, 16, t0 + 0.14, 4000)
        if vcf_move != -1:
            return (vcf_move // N, vcf_move % N)

    # Prepare search structures
    if len(TT) > 180000:
        TT.clear()
    for i in range(64):
        KILLER1[i] = -1
        KILLER2[i] = -1
    h1 = HISTORY[1]
    h2 = HISTORY[2]
    for i in range(NN):
        h1[i] >>= 1
        h2[i] >>= 1

    root_cand_bb = _build_root_cand_bb()

    # Build root candidate move list
    tt_key = G_ST[0] if me == 1 else (G_ST[0] ^ ZOBRIST_SIDE)
    tt_entry = TT.get(tt_key)
    tt_move = tt_entry[3] if tt_entry is not None else -1

    if opp_has_o3:
        block_bb = _get_block3_bb(opp)
        forced_bb = block_bb | m4_1
        if forced_bb == 0:
            # Forced loss in 4 plies; still pick the best legal move
            o4_1, o4_2 = _get_make4_bbs(opp)
            o3_1, o3_2 = _get_make3_bbs(opp)
            scored_root = _generate_moves(
                me, root_cand_bb, tt_move, 0, 20,
                m4_1, m3_1, m3_2, o4_1, o4_2, o3_1, o3_2
            )
        else:
            scored_root = _order_forced_open3(block_bb, m4_1, tt_move, me)
    else:
        o4_1, o4_2 = _get_make4_bbs(opp)
        o3_1, o3_2 = _get_make3_bbs(opp)
        scored_root = _generate_moves(
            me, root_cand_bb, tt_move, 0, 28,
            m4_1, m3_1, m3_2, o4_1, o4_2, o3_1, o3_2
        )

    root_moves = [m for _, m in scored_root]
    if not root_moves:
        pos = G_ST[1].bit_length() - 1
        return (pos // N, pos % N)

    if len(root_moves) == 1:
        pos = root_moves[0]
        return (pos // N, pos % N)

    # 7. Defensive VCF check: detect if opponent threatens a VCF right now
    if not opp_has_o3 and G_MAKE4[opp]:
        opp_vcf_move, _ = _find_vcf(opp, 12, t0 + 0.21, 2000)
        if opp_vcf_move != -1:
            if opp_vcf_move not in root_moves:
                root_moves.insert(0, opp_vcf_move)
            surviving = []
            screen_deadline = t0 + 0.34
            for m in root_moves:
                now = time.perf_counter()
                if now >= screen_deadline:
                    surviving.append(m)
                    continue
                _make_move(m, me)
                if G_FOUR[me] or G_OPEN3[me]:
                    still_move, _ = _find_vcf(opp, 10, min(screen_deadline, now + 0.012), 500)
                else:
                    still_move, _ = _find_vcf(opp, 12, min(screen_deadline, now + 0.015), 700)
                _undo_move(m, me)
                if still_move == -1:
                    surviving.append(m)
            if surviving:
                root_moves = surviving
                if len(root_moves) == 1:
                    pos = root_moves[0]
                    return (pos // N, pos % N)

    # 8. Iterative Deepening Alpha-Beta (PVS + Aspiration Windows)
    G_ST[2] = 0
    G_ST[3] = deadline
    G_ST[4] = 0

    best_move = root_moves[0]
    best_score = 0
    prev_score = 0

    for depth in range(1, 18):
        if depth > 1 and time.perf_counter() >= soft_deadline:
            break

        max_q_ply = depth + 4
        if max_q_ply > MAX_PLY - 4:
            max_q_ply = MAX_PLY - 4

        # Ensure current best_move is searched first
        if root_moves[0] != best_move and best_move in root_moves:
            root_moves.remove(best_move)
            root_moves.insert(0, best_move)

        use_asp = depth >= 4 and -50000 < prev_score < 50000
        alpha = prev_score - 350 if use_asp else -INF
        beta = prev_score + 350 if use_asp else INF

        while True:
            G_ST[4] = 0
            iter_alpha = alpha
            iter_best_move = root_moves[0]
            iter_best_val = -INF
            first_done = False
            move_vals = []

            for idx, m in enumerate(root_moves):
                _make_move(m, me)
                nc = (root_cand_bb | NEIGH2_BB[m]) & G_ST[1]
                if idx == 0:
                    val = -_alphabeta(depth - 1, -beta, -iter_alpha, opp, nc, 1, max_q_ply)
                else:
                    val = -_alphabeta(depth - 1, -iter_alpha - 1, -iter_alpha, opp, nc, 1, max_q_ply)
                    if not G_ST[4] and iter_alpha < val < beta:
                        val = -_alphabeta(depth - 1, -beta, -iter_alpha, opp, nc, 1, max_q_ply)
                _undo_move(m, me)

                if G_ST[4]:
                    break

                if idx == 0:
                    first_done = True

                move_vals.append((val, m))
                if val > iter_best_val:
                    iter_best_val = val
                    iter_best_move = m
                    if val > iter_alpha:
                        iter_alpha = val
                        if iter_alpha >= beta:
                            break

            if G_ST[4]:
                # Keep partial improvement if first move finished and another beat it cleanly
                if first_done and iter_best_move != root_moves[0] and iter_best_val > alpha:
                    best_move = iter_best_move
                break

            if use_asp and (iter_best_val <= alpha or iter_best_val >= beta):
                use_asp = False
                alpha = -INF
                beta = INF
                continue

            best_move = iter_best_move
            best_score = iter_best_val
            prev_score = iter_best_val

            # Re-order root moves by completed iteration scores
            if len(move_vals) == len(root_moves):
                move_vals.sort(reverse=True)
                root_moves = [m for _, m in move_vals]
            break

        if G_ST[4] or best_score >= MATE_THRESH or best_score <= -MATE_THRESH:
            break

    r, c = divmod(best_move, N)
    if board[r][c] == 0:
        return (r, c)

    # Ultimate legality fallback
    for rr in range(N):
        for cc in range(N):
            if board[rr][cc] == 0:
                return (rr, cc)
    return (0, 0)
