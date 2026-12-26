"""Exact optimal solver for the 4x4 sliding puzzle (15-puzzle).

Method: A* search with an additive (disjoint) pattern-database
heuristic. The fifteen tiles are split into three groups of five.
For each group a precomputed table (tables.txt) gives, for every
placement of the group's tiles and the blank, the smallest possible
number of moves of that group's tiles that brings them home with
the blank ending in the bottom-right cell, where sliding a tile
outside the group costs nothing in that group's account. Every
move of the puzzle slides exactly one tile, so it is charged to
exactly one group, and the sum of the three table values never
overestimates the true number of moves still needed.

The same three tables are read a second time for the transposed
partition: transposing the board across the main diagonal maps
each group to a different set of five tiles, and the transposed
groups also partition the fifteen tiles. The heuristic is the
larger of the two partition sums. It is consistent (one move
changes it by at most one), so A* with a best-known-cost table
proves each answer optimal: the search only stops when the
solved board is taken from the front of the queue, at which
point no shorter solution can exist.

Table encoding: a table value equals the Manhattan distance of
the group's tiles plus a small delta (0..10). Only the delta is
stored, one byte per placement, indexed by the base-16 packing
of the five tile positions times eleven plus the blank's rank
among the eleven cells the group does not occupy. The three
tables are concatenated, compressed with LZMA and written as
base64 text in tables.txt. They are unpacked once per run.

The program reads /input/<id>.in and writes /output/<id>.out
(the directories can be overridden with the MAKEFUN_INPUT_DIR
and MAKEFUN_OUTPUT_DIR environment variables). If no input file
is present it falls back to standard input and output, which is
handy for local testing. Standard library only, no network, and
the output is deterministic.
"""

import base64
import lzma
import os
import sys

# The three tile groups of the partition.
GROUPS = ((1, 2, 3, 4, 6), (7, 8, 11, 12, 15), (5, 9, 10, 13, 14))

# Transpose of each cell across the main diagonal: (r, c) -> (c, r).
TCELL = [(p % 4) * 4 + p // 4 for p in range(16)]

# Neighbour cells of each cell (where the blank can move to).
NEIGH = []
for _p in range(16):
    _r, _c = divmod(_p, 4)
    _ns = []
    if _r > 0:
        _ns.append(_p - 4)
    if _r < 3:
        _ns.append(_p + 4)
    if _c > 0:
        _ns.append(_p - 1)
    if _c < 3:
        _ns.append(_p + 1)
    NEIGH.append(tuple(_ns))

# For each blank cell, its moves as (target cell, 4*target,
# transposed target cell).
NEIGH_DATA = [[(q, 4 * q, TCELL[q]) for q in NEIGH[b]] for b in range(16)]

# MANH[tile][cell]: Manhattan distance from cell to tile's home.
MANH = [[abs(p // 4 - (t - 1) // 4) + abs(p % 4 - (t - 1) % 4)
         for p in range(16)] for t in range(16)]

# Group index and slot shift of each tile, in the plain partition
# and in the transposed partition. A tile's slot is its position
# within its group; the slot shift is where its cell is packed in
# the group's base-16 tile index.
GROUP_OF = [0] * 16
SLOT = [0] * 16
TGROUP_OF = [0] * 16
TSLOT = [0] * 16
for _gi, _g in enumerate(GROUPS):
    for _si, _t in enumerate(_g):
        GROUP_OF[_t] = _gi
        SLOT[_t] = 4 * _si
        _tt = TCELL[_t - 1] + 1
        TGROUP_OF[_tt] = _gi
        TSLOT[_tt] = 4 * _si

# Size in bytes of one table: one delta byte for each of the
# 16**5 base-16 tile packings and each of the eleven possible
# blank ranks.
TABLE_BYTES = 1048576 * 11


def make_bd_tables():
    """Blank-rank lookup tables.

    BD[q][mask] is the rank of cell q among the cells not set in
    the 16-bit mask: q minus the number of set bits below q. Only
    the low q bits of the mask matter, so the table for q is a
    pattern of length 2**q repeated. The pattern for q + 1 is
    the pattern for q with every value raised by one, followed
    by the pattern for q itself (the new top bit either is clear,
    leaving one more free cell below q + 1, or is set).
    """
    increment = bytes([i + 1 if i < 255 else 255 for i in range(256)])
    tables = [bytes(65536)]
    pattern = b"\x00"
    for q in range(1, 16):
        pattern = pattern.translate(increment) + pattern
        tables.append(pattern * (65536 // (1 << q)))
    return tables


BD = make_bd_tables()


def load_tables():
    """Read and unpack the three pattern tables from tables.txt."""
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "tables.txt"), "rb") as fh:
        packed = base64.b64decode(fh.read())
    raw = lzma.decompress(packed)
    tables = []
    for gi in range(3):
        start = gi * TABLE_BYTES
        tables.append(raw[start:start + TABLE_BYTES])
    return tables


def solve(board, tables):
    """Return the fewest moves that solve one board.

    board is a list of sixteen tile numbers in row order, 0 for
    the blank. The search is A* ordered by f = g + h, breaking
    ties toward the smallest h (deepest board first), which
    reaches the solved board early in the final f layer while
    still expanding every board that could lead to a shorter
    solution.
    """
    tab0, tab1, tab2 = tables
    group_of = GROUP_OF
    slot = SLOT
    tgroup_of = TGROUP_OF
    tslot = TSLOT
    pos = [0] * 16
    packed = 0
    manh = 0
    for i, t in enumerate(board):
        pos[t] = i
        packed |= t << (4 * i)
        if t:
            manh += MANH[t][i]
    blank = pos[0]

    # Per-group state, packed into one integer: the base-16 index
    # of the group's tile positions in the low twenty bits, and a
    # sixteen-bit mask of the cells the group's tiles occupy
    # above that. One such state per group for the plain
    # partition (s0..s2 in the queue nodes) and one per group for
    # the transposed partition (t0..t2), whose positions are
    # transposed cells.
    s = [0, 0, 0]
    ts = [0, 0, 0]
    for t in range(1, 16):
        p = pos[t]
        s[group_of[t]] |= (p << slot[t]) | ((1 << p) << 20)
        tp = TCELL[p]
        ts[tgroup_of[t]] |= (tp << tslot[t]) | ((1 << tp) << 20)

    # Starting heuristic: Manhattan distance plus the table
    # deltas of both partitions, taking the larger sum.
    bd = BD[blank]
    d = 0
    for gi in range(3):
        st = s[gi]
        idx = (st & 1048575) * 11 + bd[st >> 20]
        d += tables[gi][idx]
    h1 = manh + d
    tbd = BD[TCELL[blank]]
    d = 0
    for gi in range(3):
        st = ts[gi]
        idx = (st & 1048575) * 11 + tbd[st >> 20]
        d += tables[gi][idx]
    h2 = manh + d
    h = h1 if h1 >= h2 else h2
    if h == 0:
        return 0

    # Priority queue as buckets: buckets[(f << 6) | h] is a stack
    # of boards with that f and h, and masks[f] has bit h set
    # while that stack is non-empty. f never decreases along the
    # search (the heuristic is consistent), so a single pointer
    # cur_f walks the f values in order, and inside one f the
    # lowest set bit of masks[f] is the smallest h present.
    buckets = [None] * 8192
    masks = [0] * 128
    cur_f = h
    # Queue node: packed board, blank and previous blank packed
    # as blank*16+prev, Manhattan distance, then the six group
    # states. g is recovered as f - h, so it is not stored.
    buckets[(h << 6) | h] = [(packed, blank << 4 | blank, manh,
                              s[0], s[1], s[2], ts[0], ts[1], ts[2])]
    masks[h] = 1 << h
    best = {packed: 0}
    neigh_data = NEIGH_DATA
    tcell = TCELL
    manh_tab = MANH
    bd_tab = BD

    while True:
        m = masks[cur_f]
        while m == 0:
            cur_f += 1
            m = masks[cur_f]
        hh = (m & -m).bit_length() - 1
        stack = buckets[(cur_f << 6) | hh]
        packed, bp, manh, s0, s1, s2, t0, t1, t2 = stack.pop()
        if not stack:
            masks[cur_f] = m ^ (1 << hh)
        g = cur_f - hh
        if best.get(packed, 999) < g:
            continue
        if hh == 0:
            # Every tile is home, so this board is solved, and
            # because it came from the front of the queue its g
            # is the fewest possible number of moves.
            return g
        blank = bp >> 4
        prev = bp & 15
        ng = g + 1
        tbl = tcell[blank]
        blank4 = 4 * blank
        for q, q4, tq in neigh_data[blank]:
            if q == prev:
                # Sliding the same tile straight back can never
                # be part of a shortest solution.
                continue
            tile = (packed >> q4) & 15
            npacked = packed ^ (tile << q4) ^ (tile << blank4)
            if best.get(npacked, 999) <= ng:
                continue
            nmanh = manh + manh_tab[tile][blank] - manh_tab[tile][q]

            # Plain partition: only the moved tile's group state
            # changes; the other groups keep their state and are
            # simply read again at the new blank cell.
            grp = group_of[tile]
            delta_idx = (blank - q) << slot[tile]
            mask_delta = ((1 << blank) | (1 << q)) << 20
            if grp == 0:
                ns0 = (s0 + delta_idx) ^ mask_delta
                ns1 = s1
                ns2 = s2
            elif grp == 1:
                ns0 = s0
                ns1 = (s1 + delta_idx) ^ mask_delta
                ns2 = s2
            else:
                ns0 = s0
                ns1 = s1
                ns2 = (s2 + delta_idx) ^ mask_delta
            bd = bd_tab[q]
            idx = (ns0 & 1048575) * 11 + bd[ns0 >> 20]
            d = tab0[idx]
            idx = (ns1 & 1048575) * 11 + bd[ns1 >> 20]
            d += tab1[idx]
            idx = (ns2 & 1048575) * 11 + bd[ns2 >> 20]
            d += tab2[idx]
            nh1 = nmanh + d

            # Transposed partition, in transposed coordinates.
            tgrp = tgroup_of[tile]
            tdelta_idx = (tbl - tq) << tslot[tile]
            tmask_delta = ((1 << tbl) | (1 << tq)) << 20
            if tgrp == 0:
                nt0 = (t0 + tdelta_idx) ^ tmask_delta
                nt1 = t1
                nt2 = t2
            elif tgrp == 1:
                nt0 = t0
                nt1 = (t1 + tdelta_idx) ^ tmask_delta
                nt2 = t2
            else:
                nt0 = t0
                nt1 = t1
                nt2 = (t2 + tdelta_idx) ^ tmask_delta
            tbd = bd_tab[tq]
            idx = (nt0 & 1048575) * 11 + tbd[nt0 >> 20]
            d = tab0[idx]
            idx = (nt1 & 1048575) * 11 + tbd[nt1 >> 20]
            d += tab1[idx]
            idx = (nt2 & 1048575) * 11 + tbd[nt2 >> 20]
            d += tab2[idx]
            nh2 = nmanh + d

            nh = nh1 if nh1 >= nh2 else nh2
            best[npacked] = ng
            nf = ng + nh
            nkey = (nf << 6) | nh
            node = (npacked, q << 4 | blank, nmanh,
                    ns0, ns1, ns2, nt0, nt1, nt2)
            st = buckets[nkey]
            if st:
                st.append(node)
            elif st is None:
                buckets[nkey] = [node]
                masks[nf] |= 1 << nh
            else:
                st.append(node)
                masks[nf] |= 1 << nh


def solve_text(text, tables):
    """Solve every board in a text holding boards back to back.

    Each board is sixteen whole numbers; there is no count and
    nothing between boards. Returns one answer per line.
    """
    nums = [int(x) for x in text.split()]
    answers = []
    for start in range(0, len(nums) - 15, 16):
        answers.append(str(solve(nums[start:start + 16], tables)))
    return "\n".join(answers) + ("\n" if answers else "")


def main():
    tables = load_tables()
    input_dir = os.environ.get("MAKEFUN_INPUT_DIR", "/input")
    output_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    names = []
    if os.path.isdir(input_dir):
        names = sorted(name for name in os.listdir(input_dir)
                       if name.endswith(".in"))
    if names:
        os.makedirs(output_dir, exist_ok=True)
        for name in names:
            with open(os.path.join(input_dir, name), "r",
                      encoding="utf-8") as fh:
                text = fh.read()
            out_name = name[:-3] + ".out"
            with open(os.path.join(output_dir, out_name), "w",
                      encoding="utf-8") as fh:
                fh.write(solve_text(text, tables))
    else:
        sys.stdout.write(solve_text(sys.stdin.read(), tables))


if __name__ == "__main__":
    main()
