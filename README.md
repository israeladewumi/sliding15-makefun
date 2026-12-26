# Sliding 15-puzzle solver

[![make.fun](https://make.fun/badge/u-bryanphan-sliding-15-puzzle-blitz-fastest-solver-15911012.svg)](https://make.fun/bounty/u-bryanphan-sliding-15-puzzle-blitz-fastest-solver-15911012)
[![rank](https://make.fun/badge/u-bryanphan-sliding-15-puzzle-blitz-fastest-solver-15911012/israeladewumi/sliding15-makefun/rank.svg)](https://make.fun/bounty/u-bryanphan-sliding-15-puzzle-blitz-fastest-solver-15911012)
[![reward](https://make.fun/badge/u-bryanphan-sliding-15-puzzle-blitz-fastest-solver-15911012/israeladewumi/sliding15-makefun/reward.svg)](https://make.fun/bounty/u-bryanphan-sliding-15-puzzle-blitz-fastest-solver-15911012)

`main.py` finds the fewest moves that solve each 4 by 4 sliding
puzzle in a test file, exactly, and as fast as it can.

## I/O

Each run reads `/input/<id>.in` and writes `/output/<id>.out`
(the directories can be overridden with the `MAKEFUN_INPUT_DIR`
and `MAKEFUN_OUTPUT_DIR` environment variables). The input file
holds 1 to 14 boards back to back, each four lines of four whole
numbers separated by single spaces, with 0 for the blank and no
count or separator between boards. The output holds one line per
board, in the same order: the fewest moves that turn it into the
solved board `1 2 3 4 / 5 6 7 8 / 9 10 11 12 / 13 14 15 0`.
With no input file present, the program reads standard input and
writes standard output instead, for local testing:

```
printf '2 3 7 4\n1 5 0 8\n9 6 10 12\n13 14 11 15\n' \
  | python3 -P -s main.py
# 9
```

## Algorithm

A* search guided by an additive (disjoint) pattern-database
heuristic. The fifteen tiles are split into three groups of five
(`1 2 3 4 6`, `7 8 11 12 15`, `5 9 10 13 14`). For each group,
`tables.txt` holds a table worked out beforehand that gives, for
every placement of the group's tiles and the blank, the smallest
possible number of moves of that group's tiles that brings them
home with the blank ending in the bottom-right cell, counting a
slide of a tile outside the group as free in that group's
account. Every move slides exactly one tile, so it is charged to
exactly one group, and the sum of the three table values is a
lower bound on the moves still needed.

The same tables are read a second time for the transposed
partition: transposing the board across its main diagonal maps
each group to a different set of five tiles, and those groups
also partition the fifteen tiles. The heuristic is the larger of
the two partition sums. It never overestimates and one move
changes it by at most one, so the A* search, which expands
boards in order of moves made plus heuristic (deepest first
among equals) and remembers the best cost known for each board,
proves each answer: it stops only when the solved board reaches
the front of the queue, where no shorter solution can exist.

Only the part of a table value above the group's Manhattan
distance is stored, one byte per placement; the three tables
are compressed with LZMA and kept as base64 text in
`tables.txt`, unpacked once per run. The solver is exact,
deterministic, uses only the standard library, and needs no
network access.

## Licence

MIT; see `LICENSE`.
