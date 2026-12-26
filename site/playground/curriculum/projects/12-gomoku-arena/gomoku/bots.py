from typing import List, Type

from .board import BLACK, EMPTY, WHITE, Board
from .strategy import BaseStrategy


class RandomStrategy(BaseStrategy):
    """Level 1 Bot: Scores every layout 0.0 so choose_move picks uniformly at random."""

    def get_student_name(self) -> str:
        return "Built-in Bot (Easy)"

    def score_board(self, board: Board, player: int) -> float:
        return 0.0


class CenterStrategy(BaseStrategy):
    """Level 2 Bot: Takes immediate wins and otherwise prefers stones near the board center."""

    def get_student_name(self) -> str:
        return "Built-in Bot (Beginner)"

    def score_board(self, board: Board, player: int) -> float:
        if board.check_winner() == player:
            return 1_000_000.0
        center = (board.size - 1) / 2.0
        score = 0.0
        for r in range(board.size):
            row = board.grid[r]
            for c in range(board.size):
                if row[c] == player:
                    dist = abs(r - center) + abs(c - center)
                    score += max(0.0, board.size - dist)
        return score


def _score_line_runs(line: List[int], player: int, opponent: int) -> float:
    """Fast pattern scorer for a single row/column/diagonal."""
    n = len(line)
    total = 0.0
    i = 0
    while i < n:
        stone = line[i]
        if stone == EMPTY:
            i += 1
            continue
        j = i + 1
        while j < n and line[j] == stone:
            j += 1
        run_len = j - i
        open_left = 1 if (i > 0 and line[i - 1] == EMPTY) else 0
        open_right = 1 if (j < n and line[j] == EMPTY) else 0
        open_ends = open_left + open_right

        if run_len >= 5:
            val = 1_000_000.0
        elif open_ends == 0:
            val = 0.0
        elif run_len == 4:
            val = 50_000.0 if open_ends == 2 else 6_000.0
        elif run_len == 3:
            val = 3_500.0 if open_ends == 2 else 300.0
        elif run_len == 2:
            val = 180.0 if open_ends == 2 else 25.0
        else:
            val = 6.0 if open_ends == 2 else 1.0

        if stone == player:
            total += val
        elif stone == opponent:
            # Slightly prioritize blocking dangerous opponent threats
            total -= val * 1.15
        i = j
    return total


class GreedyLineStrategy(BaseStrategy):
    """Level 3 Bot: Evaluates open 2s/3s/4s across all lines to attack and block threats."""

    # Focus within 2 squares of existing stones for snappy 15x15 performance
    candidate_radius = 2

    def get_student_name(self) -> str:
        return "Built-in Bot (Medium)"

    def score_board(self, board: Board, player: int) -> float:
        opponent = WHITE if player == BLACK else BLACK
        score = 0.0
        for line in board.iter_lines():
            score += _score_line_runs(line, player, opponent)

        # Gentle center preference tie-breaker on opening moves
        if board.last_move is not None:
            lr, lc = board.last_move
            center = (board.size - 1) / 2.0
            score += max(0.0, 10.0 - (abs(lr - center) + abs(lc - center))) * 0.1
        return score


BUILTIN_BOTS: List[Type[BaseStrategy]] = [
    RandomStrategy,
    CenterStrategy,
    GreedyLineStrategy,
]
