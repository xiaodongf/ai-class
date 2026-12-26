import math
import random
from typing import Dict, List, Optional, Tuple

from .board import EMPTY, Board


class BaseStrategy:
    """
    Base class for all Gomoku strategies.

    Students inherit from BaseStrategy and implement:
      1. get_student_name(self) -> str
      2. score_board(self, board: Board, player: int) -> float

    The main move loop in choose_move() is already built:
      - Tests every candidate empty cell on a defensive copy of the board
      - Calls score_board(next_board, player) to rate each resulting layout
      - Picks the move with the highest score (breaking ties uniformly at random!)
    """

    # None = evaluate every empty cell on the board.
    # Advanced students may set e.g. candidate_radius = 2 to focus near existing stones.
    candidate_radius: Optional[int] = None

    def get_student_name(self) -> str:
        """Return the name of the student who authored this strategy."""
        raise NotImplementedError("Please implement get_student_name(self) -> str")

    def get_strategy_name(self) -> str:
        """Display name for this strategy class (defaults to class name)."""
        return self.__class__.__name__

    def score_board(self, board: Board, player: int) -> float:
        """
        Score a board layout from `player`'s perspective (BLACK=1, WHITE=2).
        Higher scores indicate a better position for `player`.
        """
        raise NotImplementedError("Please implement score_board(self, board, player) -> float")

    def candidate_moves(self, board: Board) -> List[Tuple[int, int]]:
        """Return candidate legal moves to evaluate."""
        if self.candidate_radius is None or board.move_count == 0:
            return board.empty_cells()

        radius = max(1, int(self.candidate_radius))
        n = board.size
        grid = board.grid
        candidates = set()
        for r in range(n):
            for c in range(n):
                if grid[r][c] != EMPTY:
                    r0 = max(0, r - radius)
                    r1 = min(n - 1, r + radius)
                    c0 = max(0, c - radius)
                    c1 = min(n - 1, c + radius)
                    for nr in range(r0, r1 + 1):
                        for nc in range(c0, c1 + 1):
                            if grid[nr][nc] == EMPTY:
                                candidates.add((nr, nc))
        if not candidates:
            return board.empty_cells()
        return sorted(candidates)

    def evaluate_moves(
        self, board: Board, player: int
    ) -> Dict[Tuple[int, int], float]:
        """Evaluate all candidate moves by scoring each resulting board layout."""
        moves = self.candidate_moves(board)
        if not moves:
            raise ValueError("No legal moves available on a full board")

        scores: Dict[Tuple[int, int], float] = {}
        for r, c in moves:
            # Always pass a fresh defensive copy so student code cannot mutate real game state
            candidate_board = board.copy()
            candidate_board.place(r, c, player)
            raw_score = self.score_board(candidate_board, player)
            if not isinstance(raw_score, (int, float)) or isinstance(raw_score, bool):
                raise ValueError(
                    f"score_board() must return a number (int/float), got {type(raw_score).__name__}"
                )
            score_val = float(raw_score)
            if math.isnan(score_val):
                raise ValueError("score_board() returned NaN")
            scores[(r, c)] = score_val
        return scores

    def choose_move_with_scores(
        self, board: Board, player: int
    ) -> Tuple[Tuple[int, int], Dict[Tuple[int, int], float]]:
        """Choose the highest-scoring move (breaking ties randomly) and return all scores."""
        scores = self.evaluate_moves(board, player)
        best_score = max(scores.values())
        best_moves = [move for move, score in scores.items() if score == best_score]
        chosen = random.choice(best_moves)
        return chosen, scores

    def choose_move(self, board: Board, player: int) -> Tuple[int, int]:
        """Main loop: always pick a move leading to the highest-scoring layout (random on ties)."""
        chosen, _ = self.choose_move_with_scores(board, player)
        return chosen
