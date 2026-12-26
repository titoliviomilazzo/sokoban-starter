</thought>```python
import random
import time

N = 11
CELLS = 121
ALL_CELLS_MASK = (1 << CELLS) - 1

WIN_SCORE = 1000000
WIN_THRESH = 900000
INF = 2000000

FLAG_EXACT = 0
FLAG_LOWER = 1
FLAG_UPPER = 2

EMPTY_INFO = (0, 0, 0, 0, 0, 0, 0)

# --- Precompute board geometry (48 lines of length >= 5) ---
LINE_CELLS = []
LINE_CELL_BITS = []
LINE_LEN = []
LINE_KEY_PREFIX = []

def _add_line(coords):
    cells = tuple(r * N + c for r, c in coords)
    LINE_CELLS.append(cells)
    LINE_CELL_BITS.append(tuple(1 << idx for idx in cells))
    L = len(cells)
    LINE_LEN.append(L)
    LINE_KEY_PREFIX.append(L << 22)

# Rows (11)
for _r in range(N):
    _add_line([(_r, _c) for _c in range(N)])
# Columns (11)
for _c in range(N):
    _add_line([(_r, _c) for _r in range(N)])
# Main diagonals dr=+1, dc=+1 (13)
for _r0 in range(N - 4):
    _add_line([(_r0 + _k, _k) for _k in range(N - _r0)])
for _c0 in range(1, N - 4):
    _add_line([(_k, _c0 + _k) for _k in range(N - _c0)])
# Anti-diagonals dr=+1, dc=-1 (13)
for _c0 in range(4, N):
    _add_line([(_k, _c0 - _k) for _k in range(_c0 + 1)])
for _r0 in range(1, N - 4):
    _add_line([(_r0 + _k, N - 1 - _k) for _k in range(N - _r0)])

NUM_LINES = len(LINE_CELLS)

_cell_lines_tmp = [[] for _ in range(CELLS)]
for _lid in range(NUM_LINES):
    _lbit = 1 << _lid
    _nlbit = ~_lbit
    _cells = LINE_CELLS[_lid]
    for _pos in range(len(_cells)):
        _cell_lines_tmp[_cells[_pos]].append((_lid, 1 << _pos, _lbit, _nlbit))

CELL_LINES = tuple(tuple(x) for x in _cell_lines_tmp)

# Distance-1, Distance-2 masks and positional center bonus
D1_MASK = [0] * CELLS
D2_MASK = [0] * CELLS
CENTER_BONUS = [0] * CELLS

for _r in range(N):
    for _c in range(N):
        _idx = _r * N + _c
        _m1 = 0
        _m2 = 0
        for _dr in range(-2, 3):
            _nr = _r + _dr
            if 0 <= _nr < N:
                for _dc in range(-2, 3):
                    if _dr == 0 and _dc == 0:
                        continue
                    _nc = _c + _dc
                    if 0 <= _nc < N:
                        _nb = 1 << (_nr * N + _nc)
                        _m2 |= _nb
                        if -1 <= _dr <= 1 and -1 <= _dc <= 1:
                            _m1 |= _nb
        D1_MASK[_idx] = _m1
        D2_MASK[_idx] = _m2
        _cheb = max(abs(_r - 5), abs(_c - 5))
        _manh = abs(_r - 5) + abs(_c - 5)
        CENTER_BONUS[_idx] = (5 - _cheb) * 6 + (10 - _manh) * 2

# Deterministic Zobrist keys
_rng = random.Random(20250501)
ZOBRIST = [
    None,
    [_rng.getrandbits(64) for _ in range(CELLS)],
    [_rng.getrandbits(64) for _ in range(CELLS)],
]
ZOBRIST_SIDE = _rng.getrandbits(64)

# --- Memoized Exact Line Pattern & Threat Evaluator ---
ONE_SIDE_CACHE = {}
PAIR_CACHE = {}

def _has_live4_maker(L, own, opp):
    win1 = 0
    gains = [0] * L
    mask5 = 31
    for _ in range(L - 4):
        if (opp & mask5) == 0:
            w_own = own & mask5
            cnt = w_own.bit_count()
            if cnt == 4:
                win1 |= mask5 ^ w_own
            elif cnt == 3:
                e2 = mask5 ^ w_own
                b1 = e2 & -e2
                b2 = e2 ^ b1
                gains[b1.bit_length() - 1] |= b2
                gains[b2.bit_length() - 1] |= b1
        mask5 <<= 1
    for p in range(L):
        g = gains[p]
        if g and not (win1 & (1 << p)):
            if g.bit_count() >= 2:
                return True
    return False

def eval_one_side(L, own, opp):
    if own == 0:
        return EMPTY_INFO
    key = (L << 22) | (own << 11) | opp
    cached = ONE_SIDE_CACHE.get(key)
    if cached is not None:
        return cached

    full_mask = (1 << L) - 1
    empty = full_mask ^ (own | opp)
    has_five = 0
    win1_mask = 0
    score = 0
    gains = [0] * L

    mask5 = 31
    for _ in range(L - 4):
        if (opp & mask5) == 0:
            w_own = own & mask5
            cnt = w_own.bit_count()
            if cnt == 5:
                has_five = 1
            elif cnt == 4:
                win1_mask |= mask5 ^ w_own
                score += 600
            elif cnt == 3:
                e2 = mask5 ^ w_own
                b1 = e2 & -e2
                b2 = e2 ^ b1
                gains[b1.bit_length() - 1] |= b2
                gains[b2.bit_length() - 1] |= b1
                score += 140
            elif cnt == 2:
                score += 24
            elif cnt == 1:
                score += 3
        mask5 <<= 1

    four_maker = 0
    live4_maker = 0
    for p in range(L):
        g = gains[p]
        if g:
            bit = 1 << p
            if not (win1_mask & bit):
                four_maker |= bit
                if g.bit_count() >= 2:
                    live4_maker |= bit

    three_maker = 0
    if L >= 6:
        mask6 = 63
        ends6 = 33
        inner6 = 30
        for _ in range(L - 5):
            if (opp & mask6) == 0 and (own & ends6) == 0:
                in_own = own & inner6
                if in_own.bit_count() == 2:
                    three_maker |= inner6 ^ in_own
            mask6 <<= 1
            ends6 <<= 1
            inner6 <<= 1
        three_maker &= ~(win1_mask | live4_maker | four_maker)

    block_live3 = 0
    if live4_maker:
        rem = empty
        while rem:
            eb = rem & -rem
            rem ^= eb
            if not _has_live4_maker(L, own, opp | eb):
                block_live3 |= eb

    if has_five:
        score += 100000
    if win1_mask:
        if win1_mask.bit_count() >= 2:
            score += 20000
        else:
            score += 500
    if live4_maker:
        score += 750
        if live4_maker.bit_count() >= 2:
            score += 150
    elif four_maker:
        fc = four_maker.bit_count()
        score += 220 + (35 * (fc if fc < 3 else 3))
    if three_maker:
        tc = three_maker.bit_count()
        score += 180 + (30 * (tc if tc < 3 else 3))

    res = (has_five, score, win1_mask, live4_maker, four_maker, three_maker, block_live3)
    ONE_SIDE_CACHE[key] = res
    return res

def compute_pair(L, b1, b2):
    i1 = EMPTY_INFO if b1 == 0 else eval_one_side(L, b1, b2)
    i2 = EMPTY_INFO if b2 == 0 else eval_one_side(L, b2, b1)
    return (i1, i2)

# --- Persistent Board State ---
board = [0] * CELLS
line_b = [None, [0] * NUM_LINES, [0] * NUM_LINES]
line_info = [None, [EMPTY_INFO] * NUM_LINES, [EMPTY_INFO] * NUM_LINES]
occ_p = [0, 0, 0]
scores = [0, 0, 0]
five_l = [0, 0, 0]
win1_l = [0, 0, 0]
live4_l = [0, 0, 0]
four_l = [0, 0, 0]
three_l = [0, 0, 0]
# state: [occ_mask, d1_mask, d2_mask, zhash, stone_count]
state = [0, 0, 0, 0, 0]

# Search tables persisted across moves in a game
TT = {}
history = [None, [0] * CELLS, [0] * CELLS]
killers = [[-1, -1] for _ in range(64)]

# Search control: [nodes, aborted, hard_deadline]
search_ctrl = [0, 0, 0.0]

# VCF control: [nodes, max_nodes, aborted, deadline]
vcf_ctrl = [0, 0, 0, 0.0]
vcf_fail_tt = {}

def sync_board(board_in):
    lb1 = line_b[1]
    lb2 = line_b[2]
    li1 = line_info[1]
    li2 = line_info[2]

    for lid in range(NUM_LINES):
        lb1[lid] = 0
        lb2[lid] = 0

    occ = 0
    o1 = 0
    o2 = 0
    d1 = 0
    d2 = 0
    zh = 0
    sc1 = 0
    sc2 = 0
    cnt = 0
    z1 = ZOBRIST[1]
    z2 = ZOBRIST[2]

    for r in range(N):
        row = board_in[r]
        base = r * N
        for c in range(N):
            v = row[c]
            idx = base + c
            board[idx] = v
            if v:
                cnt += 1
                cbit = 1 << idx
                occ |= cbit
                d1 |= D1_MASK[idx]
                d2 |= D2_MASK[idx]
                if v == 1:
                    o1 |= cbit
                    zh ^= z1[idx]
                    sc1 += CENTER_BONUS[idx]
                    for lid, pbit, _, _ in CELL_LINES[idx]:
                        lb1[lid] |= pbit
                else:
                    o2 |= cbit
                    zh ^= z2[idx]
                    sc2 += CENTER_BONUS[idx]
                    for lid, pbit, _, _ in CELL_LINES[idx]:
                        lb2[lid] |= pbit

    f5_1 = f5_2 = 0
    w1_1 = w1_2 = 0
    l4_1 = l4_2 = 0
    f4_1 = f4_2 = 0
    t3_1 = t3_2 = 0

    for lid in range(NUM_LINES):
        b1 = lb1[lid]
        b2 = lb2[lid]
        if b1 == 0 and b2 == 0:
            i1 = EMPTY_INFO
            i2 = EMPTY_INFO
        else:
            key = LINE_KEY_PREFIX[lid] | (b1 << 11) | b2
            pair = PAIR_CACHE.get(key)
            if pair is None:
                pair = compute_pair(LINE_LEN[lid], b1, b2)
                PAIR_CACHE[key] = pair
            i1, i2 = pair
        li1[lid] = i1
        li2[lid] = i2
        lbit = 1 << lid
        sc1 += i1[1]
        sc2 += i2[1]
        if i1[0]: f5_1 |= lbit
        if i1[2]: w1_1 |= lbit
        if i1[3]: l4_1 |= lbit
        if i1[4]: f4_1 |= lbit
        if i1[5]: t3_1 |= lbit
        if i2[0]: f5_2 |= lbit
        if i2[2]: w1_2 |= lbit
        if i2[3]: l4_2 |= lbit
        if i2[4]: f4_2 |= lbit
        if i2[5]: t3_2 |= lbit

    state[0] = occ
    state[1] = d1
    state[2] = d2
    state[3] = zh
    state[4] = cnt
    occ_p[1] = o1
    occ_p[2] = o2
    scores[1] = sc1
    scores[2] = sc2
    five_l[1] = f5_1
    five_l[2] = f5_2
    win1_l[1] = w1_1
    win1_l[2] = w1_2
    live4_l[1] = l4_1
    live4_l[2] = l4_2
    four_l[1] = f4_1
    four_l[2] = f4_2
    three_l[1] = t3_1
    three_l[2] = t3_2

def make_move(cell, p):
    undo_scalars = (
        state[0], state[1], state[2], state[3], state[4],
        occ_p[1], occ_p[2],
        scores[1], scores[2],
        five_l[1], five_l[2],
        win1_l[1], win1_l[2],
        live4_l[1], live4_l[2],
        four_l[1], four_l[2],
        three_l[1], three_l[2],
    )
    board[cell] = p
    cbit = 1 << cell
    state[0] |= cbit
    state[1] |= D1_MASK[cell]
    state[2] |= D2_MASK[cell]
    state[3] ^= ZOBRIST[p][cell]
    state[4] += 1
    occ_p[p] |= cbit
    scores[p] += CENTER_BONUS[cell]

    lb_p = line_b[p]
    lb1 = line_b[1]
    lb2 = line_b[2]
    li1 = line_info[1]
    li2 = line_info[2]
    pair_cache = PAIR_CACHE
    lkp = LINE_KEY_PREFIX
    llen = LINE_LEN
    undo_lines = []

    sc1 = scores[1]
    sc2 = scores[2]
    f5_1 = five_l[1]
    f5_2 = five_l[2]
    w1_1 = win1_l[1]
    w1_2 = win1_l[2]
    l4_1 = live4_l[1]
    l4_2 = live4_l[2]
    f4_1 = four_l[1]
    f4_2 = four_l[2]
    t3_1 = three_l[1]
    t3_2 = three_l[2]

    for lid, pbit, lbit, nlbit in CELL_LINES[cell]:
        old1 = li1[lid]
        old2 = li2[lid]
        undo_lines.append((lid, pbit, old1, old2))
        lb_p[lid] ^= pbit
        b1 = lb1[lid]
        b2 = lb2[lid]
        key = lkp[lid] | (b1 << 11) | b2
        pair = pair_cache.get(key)
        if pair is None:
            pair = compute_pair(llen[lid], b1, b2)
            pair_cache[key] = pair
        new1, new2 = pair

        if new1 is not old1:
            li1[lid] = new1
            sc1 += new1[1] - old1[1]
            if new1[0]: f5_1 |= lbit
            else: f5_1 &= nlbit
            if new1[2]: w1_1 |= lbit
            else: w1_1 &= nlbit
            if new1[3]: l4_1 |= lbit
            else: l4_1 &= nlbit
            if new1[4]: f4_1 |= lbit
            else: f4_1 &= nlbit
            if new1[5]: t3_1 |= lbit
            else: t3_1 &= nlbit

        if new2 is not old2:
            li2[lid] = new2
            sc2 += new2[1] - old2[1]
            if new2[0]: f5_2 |= lbit
            else: f5_2 &= nlbit
            if new2[2]: w1_2 |= lbit
            else: w1_2 &= nlbit
            if new2[3]: l4_2 |= lbit
            else: l4_2 &= nlbit
            if new2[4]: f4_2 |= lbit
            else: f4_2 &= nlbit
            if new2[5]: t3_2 |= lbit
            else: t3_2 &= nlbit

    scores[1] = sc1
    scores[2] = sc2
    five_l[1] = f5_1
    five_l[2] = f5_2
    win1_l[1] = w1_1
    win1_l[2] = w1_2
    live4_l[1] = l4_1
    live4_l[2] = l4_2
    four_l[1] = f4_1
    four_l[2] = f4_2
    three_l[1] = t3_1
    three_l[2] = t3_2

    return (undo_scalars, undo_lines)

def unmake_move(cell, p, undo):
    undo_scalars, undo_lines = undo
    board[cell] = 0
    lb_p = line_b[p]
    li1 = line_info[1]
    li2 = line_info[2]
    for lid, pbit, old1, old2 in undo_lines:
        lb_p[lid] ^= pbit
        li1[lid] = old1
        li2[lid] = old2
    (
        state[0], state[1], state[2], state[3], state[4],
        occ_p[1], occ_p[2],
        scores[1], scores[2],
        five_l[1], five_l[2],
        win1_l[1], win1_l[2],
        live4_l[1], live4_l[2],
        four_l[1], four_l[2],
        three_l[1], three_l[2],
    ) = undo_scalars

# --- Threat Mask Extraction Helpers ---
def get_first_cell(lines_mask, p, info_idx):
    lb = lines_mask & -lines_mask
    lid = lb.bit_length() - 1
    m = line_info[p][lid][info_idx]
    b = m & -m
    return LINE_CELLS[lid][b.bit_length() - 1]

def get_mask_bmask(lines_mask, p, info_idx):
    bm = 0
    li = line_info[p]
    lcb = LINE_CELL_BITS
    while lines_mask:
        lb = lines_mask & -lines_mask
        lines_mask ^= lb
        lid = lb.bit_length() - 1
        m = li[lid][info_idx]
        cbits = lcb[lid]
        while m:
            b = m & -m
            m ^= b
            bm |= cbits[b.bit_length() - 1]
    return bm

def get_single_multi_bmask(lines_mask, p, info_idx):
    once = 0
    multi = 0
    li = line_info[p]
    lcb = LINE_CELL_BITS
    while lines_mask:
        lb = lines_mask & -lines_mask
        lines_mask ^= lb
        lid = lb.bit_length() - 1
        m = li[lid][info_idx]
        cbits = lcb[lid]
        lm = 0
        while m:
            b = m & -m
            m ^= b
            lm |= cbits[b.bit_length() - 1]
        multi |= once & lm
        once |= lm
    return once, multi

def get_block_live3_bmask(opp):
    ll = live4_l[opp]
    if not ll:
        return 0
    li = line_info[opp]
    lcb = LINE_CELL_BITS
    block_bm = ALL_CELLS_MASK
    while ll:
        lb = ll & -ll
        ll ^= lb
        lid = lb.bit_length() - 1
        m = li[lid][6]
        cbits = lcb[lid]
        bm = 0
        while m:
            b = m & -m
            m ^= b
            bm |= cbits[b.bit_length() - 1]
        block_bm &= bm
        if block_bm == 0:
            return 0
    return block_bm

def find_44_fork(p):
    fl = four_l[p]
    if fl & (fl - 1):
        _, multi = get_single_multi_bmask(fl, p, 4)
        if multi:
            return (multi & -multi).bit_length() - 1
    return -1

# --- Dedicated VCF (Victory by Continuous Fours) Solver ---
def _vcf_dfs(att, dfd, depth, trace_out):
    vcf_ctrl[0] += 1
    nodes = vcf_ctrl[0]
    if nodes > vcf_ctrl[1] or ((nodes & 127) == 0 and time.perf_counter() >= vcf_ctrl[3]):
        vcf_ctrl[2] = 1
        return -1

    if state[4] >= CELLS:
        return -1

    # Immediate 5-in-a-row win
    if win1_l[att]:
        c = get_first_cell(win1_l[att], att, 2)
        if trace_out is not None:
            trace_out.add(c)
        return c

    # Defender has immediate 5 threat
    if win1_l[dfd]:
        dfd_w1 = get_mask_bmask(win1_l[dfd], dfd, 2)
        if dfd_w1 & (dfd_w1 - 1):
            return -1  # Defender has >= 2 winning squares
        if depth <= 0 or not four_l[att]:
            return -1
        f = dfd_w1.bit_length() - 1
        att_f4 = get_mask_bmask(four_l[att], att, 4)
        if not (att_f4 & dfd_w1):
            return -1  # Forced block does not create a four
        cand_moves = (f,)
    else:
        # Defender has no immediate 5; live4_maker is instant win
        if live4_l[att]:
            c = get_first_cell(live4_l[att], att, 3)
            if trace_out is not None:
                bm = get_mask_bmask(live4_l[att], att, 6) | (1 << c)
                while bm:
                    b = bm & -bm
                    bm ^= b
                    trace_out.add(b.bit_length() - 1)
            return c
        if depth <= 0 or not four_l[att]:
            return -1

        att_f4_once, att_f4_multi = get_single_multi_bmask(four_l[att], att, 4)
        if att_f4_multi:
            c = (att_f4_multi & -att_f4_multi).bit_length() - 1
            if trace_out is not None:
                trace_out.add(c)
            return c

        # Order four-makers: prefer 4-3 forks and central cells
        att_t3 = get_mask_bmask(three_l[att], att, 5) if three_l[att] else 0
        pri = att_f4_once & att_t3
        rest = att_f4_once ^ pri
        cand_list = []
        while pri:
            b = pri & -pri
            pri ^= b
            cand_list.append(b.bit_length() - 1)
        while rest:
            b = rest & -rest
            rest ^= b
            cand_list.append(b.bit_length() - 1)
        if len(cand_list) > 1:
            cand_list.sort(key=CENTER_BONUS.__getitem__, reverse=True) if False else cand_list.sort(key=lambda x: (1000 if (att_t3 & (1 << x)) else 0) + CENTER_BONUS[x], reverse=True)
        cand_moves = cand_list

    key = (state[3] << 1) | (att - 1)
    if vcf_fail_tt.get(key, -1) >= depth:
        return -1

    for m in cand_moves:
        undo1 = make_move(m, att)
        att_w1 = get_mask_bmask(win1_l[att], att, 2)
        if att_w1 & (att_w1 - 1):
            unmake_move(m, att, undo1)
            if trace_out is not None:
                trace_out.add(m)
                bm = att_w1
                while bm:
                    b = bm & -bm
                    bm ^= b
                    trace_out.add(b.bit_length() - 1)
            return m
        if att_w1 == 0:
            unmake_move(m, att, undo1)
            continue

        reply = att_w1.bit_length() - 1
        undo2 = make_move(reply, dfd)
        if five_l[dfd]:
            unmake_move(reply, dfd, undo2)
            unmake_move(m, att, undo1)
            continue

        res = _vcf_dfs(att, dfd, depth - 2, trace_out)
        unmake_move(reply, dfd, undo2)
        unmake_move(m, att, undo1)

        if res != -1:
            if trace_out is not None:
                trace_out.add(m)
                trace_out.add(reply)
            return m
        if vcf_ctrl[2]:
            return -1

    if not vcf_ctrl[2]:
        vcf_fail_tt[key] = depth
    return -1

def run_vcf(att, max_depth, max_nodes, deadline, trace_out=None):
    dfd = 3 - att
    if not (win1_l[att] or live4_l[att] or four_l[att]):
        return -1
    vcf_ctrl[0] = 0
    vcf_ctrl[1] = max_nodes
    vcf_ctrl[2] = 0
    vcf_ctrl[3] = deadline
    if len(vcf_fail_tt) > 60000:
        vcf_fail_tt.clear()
    return _vcf_dfs(att, dfd, max_depth, trace_out)

# --- Static Evaluation (from side-to-move `me` perspective) ---
def evaluate(me, opp, ply):
    sc_me = scores[me]
    sc_op = scores[opp]
    # 12.5% initiative bonus for side to move
    val = sc_me - sc_op + (sc_me >> 3)

    opp_has_l4 = live4_l[opp] != 0
    if opp_has_l4:
        # Check if opponent has an unblockable double live-3 and we have no counter-four
        if (live4_l[opp] & (live4_l[opp] - 1)) and not four_l[me]:
            if get_block_live3_bmask(opp) == 0:
                return -WIN_SCORE + ply + 3

    # Tactical fork bonuses for `me` (only if not facing immediate live-3)
    if not opp_has_l4:
        f_me = four_l[me]
        t_me = three_l[me]
        if f_me and t_me:
            f_bm = get_mask_bmask(f_me, me, 4)
            t_once, t_multi = get_single_multi_bmask(t_me, me, 5)
            if f_bm & t_once:
                val += 3500
            if t_multi:
                val += 12000 if not four_l[opp] else 2200
        elif t_me & (t_me - 1):
            _, t_multi = get_single_multi_bmask(t_me, me, 5)
            if t_multi:
                val += 12000 if not four_l[opp] else 2200

    # Tactical fork warnings for `opp`
    f_op = four_l[opp]
    t_op = three_l[opp]
    if f_op:
        if (f_op & (f_op - 1)) or t_op:
            fo_once, fo_multi = get_single_multi_bmask(f_op, opp, 4)
            if fo_multi:
                val -= 900
            if t_op:
                to_once, to_multi = get_single_multi_bmask(t_op, opp, 5)
                if fo_once & to_once:
                    val -= 550
                if to_multi:
                    val -= 300
    elif t_op & (t_op - 1):
        _, to_multi = get_single_multi_bmask(t_op, opp, 5)
        if to_multi:
            val -= 300

    return val

# --- Move Generation & Ordering ---
def generate_moves(me, opp, depth, ply, tt_move, extra_bmask=0):
    occ = state[0]
    d1_mask = state[1]
    occ_my = occ_p[me]
    occ_op = occ_p[opp]
    hist_me = history[me]
    cb_tbl = CENTER_BONUS
    d1_tbl = D1_MASK
    d2_tbl = D2_MASK

    # Case 5: Opponent has Live Three(s) -> MUST block or counter-four!
    if live4_l[opp]:
        block_bm = get_block_live3_bmask(opp)
        me_f4_bm = get_mask_bmask(four_l[me], me, 4) if four_l[me] else 0
        cand_bm = (block_bm | me_f4_bm) & ~occ
        if cand_bm == 0:
            return [], 0
        scored = []
        while cand_bm:
            b = cand_bm & -cand_bm
            cand_bm ^= b
            c = b.bit_length() - 1
            s = cb_tbl[c]
            if c == tt_move:
                s += 1000000
            if b & me_f4_bm:
                s += 20000
            if b & block_bm:
                s += 15000
            s += (d1_tbl[c] & occ_my).bit_count() * 40 + (d1_tbl[c] & occ_op).bit_count() * 30
            scored.append((s, c))
        scored.sort(reverse=True)
        moves = [c for _, c in scored]
        return moves, len(moves)

    # Case 6: Normal position
    me_f4_once, _ = get_single_multi_bmask(four_l[me], me, 4) if four_l[me] else (0, 0)
    me_t3_once, me_t3_multi = get_single_multi_bmask(three_l[me], me, 5) if three_l[me] else (0, 0)
    opp_f4_once, opp_f4_multi = get_single_multi_bmask(four_l[opp], opp, 4) if four_l[opp] else (0, 0)
    opp_t3_once, opp_t3_multi = get_single_multi_bmask(three_l[opp], opp, 5) if three_l[opp] else (0, 0)

    threat_bm = (me_f4_once | me_t3_once | opp_f4_once | opp_t3_once | extra_bmask) & ~occ
    if tt_move >= 0 and board[tt_move] == 0:
        threat_bm |= 1 << tt_move

    k1, k2 = killers[ply] if ply < 64 else (-1, -1)

    threat_scored = []
    bm = threat_bm
    while bm:
        b = bm & -bm
        bm ^= b
        c = b.bit_length() - 1
        s = cb_tbl[c]
        if c == tt_move:
            s += 1000000
        if b & me_f4_once:
            s += 14000
            if b & me_t3_once:
                s += 45000
        if b & me_t3_multi:
            s += 38000
        elif b & me_t3_once:
            s += 8000
        if b & opp_f4_multi:
            s += 35000
        elif b & opp_f4_once:
            s += 6000
            if b & opp_t3_once:
                s += 24000
        if b & opp_t3_multi:
            s += 20000
        elif b & opp_t3_once:
            s += 4000
        if b & extra_bmask:
            s += 12000
        s += (d1_tbl[c] & occ_my).bit_count() * 40 + (d1_tbl[c] & occ_op).bit_count() * 30
        h = hist_me[c] >> 4
        s += h if h < 1200 else 1200
        threat_scored.append((s, c))

    threat_scored.sort(reverse=True)
    num_threats = len(threat_scored)

    quiet_bm = (state[2] & ~occ) & ~threat_bm
    if quiet_bm == 0 and num_threats == 0:
        quiet_bm = ALL_CELLS_MASK ^ occ

    quiet_scored = []
    bm = quiet_bm
    while bm:
        b = bm & -bm
        bm ^= b
        c = b.bit_length() - 1
        s = cb_tbl[c]
        if b & d1_mask:
            s += 220
        s += (d1_tbl[c] & occ_my).bit_count() * 90 + (d1_tbl[c] & occ_op).bit_count() * 65
        s += (d2_tbl[c] & occ_my).bit_count() * 25 + (d2_tbl[c] & occ_op).bit_count() * 18
        if c == k1:
            s += 1500
        elif c == k2:
            s += 1200
        h = hist_me[c] >> 3
        s += h if h < 1200 else 1200
        quiet_scored.append((s, c))

    quiet_scored.sort(reverse=True)

    if ply == 0:
        q_cap = 26 - num_threats
        if q_cap < 8:
            q_cap = 8
    elif depth >= 4:
        q_cap = 15 - num_threats
        if q_cap < 5:
            q_cap = 5
    elif depth == 3:
        q_cap = 13 - num_threats
        if q_cap < 4:
            q_cap = 4
    else:
        q_cap = 10 - num_threats
        if q_cap < 4:
            q_cap = 4

    moves = [c for _, c in threat_scored]
    if len(quiet_scored) > q_cap:
        for i in range(q_cap):
            moves.append(quiet_scored[i][1])
    else:
        for _, c in quiet_scored:
            moves.append(c)

    return moves, num_threats

# --- Negamax Alpha-Beta (PVS + LMR + TT + Forced Extensions) ---
def negamax(depth, alpha, beta, ply, me, ext_left):
    search_ctrl[0] += 1
    if (search_ctrl[0] & 255) == 0:
        if time.perf_counter() >= search_ctrl[2]:
            search_ctrl[1] = 1
            return 0

    opp = 3 - me

    if five_l[me]:
        return WIN_SCORE - ply
    if five_l[opp]:
        return -WIN_SCORE + ply
    if state[4] >= CELLS:
        return 0

    # Immediate tactical checks
    if win1_l[me]:
        return WIN_SCORE - ply - 1

    opp_w1_bm = 0
    if win1_l[opp]:
        opp_w1_bm = get_mask_bmask(win1_l[opp], opp, 2)
        if opp_w1_bm & (opp_w1_bm - 1):
            return -WIN_SCORE + ply + 2
    else:
        if live4_l[me]:
            return WIN_SCORE - ply - 3
        if four_l[me] & (four_l[me] - 1):
            if find_44_fork(me) != -1:
                return WIN_SCORE - ply - 3

    # Leaf node handling (extend single forced blocks!)
    if depth <= 0:
        if opp_w1_bm and ext_left > 0 and ply < 24:
            forced = opp_w1_bm.bit_length() - 1
            undo = make_move(forced, me)
            val = -negamax(0, -beta, -alpha, ply + 1, opp, ext_left - 1)
            unmake_move(forced, me, undo)
            return val
        return evaluate(me, opp, ply)

    # Transposition Table probe
    tt_key = state[3] if me == 1 else (state[3] ^ ZOBRIST_SIDE)
    tt_entry = TT.get(tt_key)
    tt_move = -1
    if tt_entry is not None:
        tt_depth, tt_flag, tt_val, tt_move = tt_entry
        if tt_depth >= depth:
            if tt_val > WIN_THRESH:
                tt_val -= ply
            elif tt_val < -WIN_THRESH:
                tt_val += ply
            if tt_flag == FLAG_EXACT:
                return tt_val
            elif tt_flag == FLAG_LOWER:
                if tt_val > alpha:
                    alpha = tt_val
            else:
                if tt_val < beta:
                    beta = tt_val
            if alpha >= beta:
                return tt_val

    orig_alpha = alpha

    # Single forced reply to opponent's four (free extension!)
    if opp_w1_bm:
        forced = opp_w1_bm.bit_length() - 1
        undo = make_move(forced, me)
        if ext_left > 0 and ply < 24:
            val = -negamax(depth, -beta, -alpha, ply + 1, opp, ext_left - 1)
        else:
            val = -negamax(depth - 1, -beta, -alpha, ply + 1, opp, ext_left)
        unmake_move(forced, me, undo)
        if search_ctrl[1]:
            return 0
        store_val = val
        if store_val > WIN_THRESH:
            store_val += ply
        elif store_val < -WIN_THRESH:
            store_val -= ply
        flag = FLAG_EXACT
        if val <= orig_alpha:
            flag = FLAG_UPPER
        elif val >= beta:
            flag = FLAG_LOWER
        TT[tt_key] = (depth, flag, store_val, forced)
        return val

    opp_has_live3 = live4_l[opp] != 0
    moves, num_threats = generate_moves(me, opp, depth, ply, tt_move)
    if not moves:
        if opp_has_live3:
            return -WIN_SCORE + ply + 3
        return 0

    best_val = -INF
    best_move = moves[0]

    for idx in range(len(moves)):
        m = moves[idx]
        undo = make_move(m, me)

        if idx == 0:
            val = -negamax(depth - 1, -beta, -alpha, ply + 1, opp, ext_left)
        else:
            # Late Move Reduction for quiet non-threat moves
            if depth >= 3 and idx >= 4 and idx >= num_threats and not opp_has_live3:
                val = -negamax(depth - 2, -alpha - 1, -alpha, ply + 1, opp, ext_left)
                if val > alpha and not search_ctrl[1]:
                    val = -negamax(depth - 1, -beta, -alpha, ply + 1, opp, ext_left)
            else:
                # Principal Variation Search (null window)
                val = -negamax(depth - 1, -alpha - 1, -alpha, ply + 1, opp, ext_left)
                if alpha < val < beta and not search_ctrl[1]:
                    val = -negamax(depth - 1, -beta, -alpha, ply + 1, opp, ext_left)

        unmake_move(m, me, undo)

        if search_ctrl[1]:
            return 0

        if val > best_val:
            best_val = val
            best_move = m
            if val > alpha:
                alpha = val
                if alpha >= beta:
                    # Update killer & history heuristics
                    if ply < 64 and killers[ply][0] != m:
                        killers[ply][1] = killers[ply][0]
                        killers[ply][0] = m
                    hm = history[me]
                    nh = hm[m] + depth * depth
                    hm[m] = nh if nh < 60000 else 60000
                    break

    store_val = best_val
    if store_val > WIN_THRESH:
        store_val += ply
    elif store_val < -WIN_THRESH:
        store_val -= ply

    if best_val <= orig_alpha:
        flag = FLAG_UPPER
    elif best_val >= beta:
        flag = FLAG_LOWER
    else:
        flag = FLAG_EXACT

    TT[tt_key] = (depth, flag, store_val, best_move)
    return best_val

# --- Main Public Entry Point ---
def choose_move(board_in, my_stone):
    start_time = time.perf_counter()
    soft_deadline = start_time + 0.72
    hard_deadline = start_time + 0.82

    me = 1 if my_stone == 1 else 2
    opp = 3 - me

    # Keep cache sizes bounded for consistent speed and memory
    if len(TT) > 160000:
        TT.clear()
    if len(PAIR_CACHE) > 220000:
        PAIR_CACHE.clear()
    if len(ONE_SIDE_CACHE) > 220000:
        ONE_SIDE_CACHE.clear()

    sync_board(board_in)

    def _safe_return(cell):
        r = cell // N
        c = cell % N
        if 0 <= r < N and 0 <= c < N and board_in[r][c] == 0:
            return (r, c)
        for rr in range(N):
            row = board_in[rr]
            for cc in range(N):
                if row[cc] == 0:
                    return (rr, cc)
        return (0, 0)

    # 1. Immediate winning 5-in-a-row
    if win1_l[me]:
        return _safe_return(get_first_cell(win1_l[me], me, 2))

    # 2. Immediate forced block of opponent's 4
    if win1_l[opp]:
        opp_w1 = get_mask_bmask(win1_l[opp], opp, 2)
        return _safe_return((opp_w1 & -opp_w1).bit_length() - 1)

    # 3. Immediate unstoppable Live Four (from Live Three)
    if live4_l[me]:
        return _safe_return(get_first_cell(live4_l[me], me, 3))

    # 4. Immediate unstoppable 4-4 fork
    f44 = find_44_fork(me)
    if f44 != -1:
        return _safe_return(f44)

    # 5. Root VCF Attack Solver (finds forced continuous-four wins up to 18 plies)
    if four_l[me]:
        vcf_win = run_vcf(me, 18, 3500, start_time + 0.12)
        if vcf_win != -1:
            return _safe_return(vcf_win)

    # 6. Detect if opponent currently threatens a VCF (collect threat cells to ensure defense is considered)
    opp_vcf_cells = set()
    if four_l[opp] or live4_l[opp]:
        run_vcf(opp, 14, 1500, start_time + 0.18, trace_out=opp_vcf_cells)

    extra_bm = 0
    for c in opp_vcf_cells:
        if board[c] == 0:
            extra_bm |= 1 << c
        extra_bm |= D1_MASK[c] & ~state[0]

    # 7. Generate root candidate moves
    root_tt_key = state[3] if me == 1 else (state[3] ^ ZOBRIST_SIDE)
    tt_entry = TT.get(root_tt_key)
    tt_move = tt_entry[3] if tt_entry is not None else -1

    root_moves, _ = generate_moves(me, opp, 6, 0, tt_move, extra_bmask=extra_bm)
    if not root_moves:
        # Fallback if opponent has unstoppable 3-3 fork: pick any legal move blocking a live-3
        if live4_l[opp]:
            c = get_first_cell(live4_l[opp], opp, 3)
            return _safe_return(c)
        return _safe_return(60)

    if len(root_moves) == 1:
        return _safe_return(root_moves[0])

    # 8. Filter out root moves that allow an opponent VCF
    if four_l[opp] or live4_l[opp] or state[4] >= 6:
        vcf_deadline = start_time + 0.30
        safe_moves = []
        losing_moves = []
        for m in root_moves:
            if time.perf_counter() >= vcf_deadline:
                safe_moves.append(m)
                continue
            undo = make_move(m, me)
            if win1_l[opp] or live4_l[opp] or four_l[opp]:
                opp_v = run_vcf(opp, 12, 350, vcf_deadline)
            else:
                opp_v = -1
            unmake_move(m, me, undo)
            if opp_v != -1:
                losing_moves.append(m)
            else:
                safe_moves.append(m)

        if safe_moves:
            root_moves = safe_moves
            if len(root_moves) == 1:
                return _safe_return(root_moves[0])

    # Decay history and reset killers for this search
    h1 = history[1]
    h2 = history[2]
    for i in range(CELLS):
        h1[i] >>= 1
        h2[i] >>= 1
    for i in range(64):
        killers[i][0] = -1
        killers[i][1] = -1

    # 9. Iterative Deepening Principal Variation Search
    best_move = root_moves[0]
    best_val = -INF
    search_ctrl[0] = 0
    search_ctrl[1] = 0
    search_ctrl[2] = hard_deadline

    opp_has_live3 = live4_l[opp] != 0

    for depth in range(1, 20):
        if depth > 1 and time.perf_counter() >= soft_deadline:
            break

        # Move current best_move to front of root_moves
        if root_moves[0] != best_move and best_move in root_moves:
            root_moves.remove(best_move)
            root_moves.insert(0, best_move)

        alpha = -INF
        beta = INF
        iter_best_move = best_move
        iter_best_val = -INF
        first_done = False

        for idx in range(len(root_moves)):
            m = root_moves[idx]
            undo = make_move(m, me)

            if idx == 0:
                val = -negamax(depth - 1, -beta, -alpha, 1, opp, 10)
            else:
                val = -negamax(depth - 1, -alpha - 1, -alpha, 1, opp, 10)
                if alpha < val < beta and not search_ctrl[1]:
                    val = -negamax(depth - 1, -beta, -alpha, 1, opp, 10)

            unmake_move(m, me, undo)

            if search_ctrl[1]:
                break

            if idx == 0:
                first_done = True
                iter_best_val = val
                iter_best_move = m
                alpha = val
            elif val > iter_best_val:
                iter_best_val = val
                iter_best_move = m
                if val > alpha:
                    alpha = val
                    best_move = m
                    best_val = val

            if val >= WIN_THRESH:
                break

        if first_done:
            best_move = iter_best_move
            best_val = iter_best_val
            TT[root_tt_key] = (depth, FLAG_EXACT, best_val, best_move)

        if search_ctrl[1]:
            break
        if best_val >= WIN_THRESH:
            break
        if best_val <= -WIN_THRESH and depth >= 4 and not opp_has_live3:
            break

    return _safe_return(best_move)
```