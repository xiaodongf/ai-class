import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from .board import BLACK, EMPTY, WHITE, Board
from .strategy import BaseStrategy


@dataclass
class MoveRecord:
    turn: int
    player: int
    row: int
    col: int
    duration_ms: float


@dataclass
class GameResult:
    black_name: str
    white_name: str
    winner: int  # 0=draw, 1=BLACK, 2=WHITE
    moves: List[MoveRecord] = field(default_factory=list)
    winning_coords: List[Tuple[int, int]] = field(default_factory=list)
    board_size: int = 15
    forfeit_reason: Optional[str] = None
    final_board: Optional[Board] = None


def play_game(
    black_strategy: BaseStrategy,
    white_strategy: BaseStrategy,
    size: int = 15,
    max_moves: Optional[int] = None,
) -> GameResult:
    """Run a complete automated Gomoku match between two BaseStrategy instances."""
    board = Board(size=size)
    black_label = f"{black_strategy.get_student_name()} ({black_strategy.get_strategy_name()})"
    white_label = f"{white_strategy.get_student_name()} ({white_strategy.get_strategy_name()})"
    limit = max_moves if max_moves is not None else size * size
    moves: List[MoveRecord] = []
    current = BLACK

    for turn in range(1, limit + 1):
        strat = black_strategy if current == BLACK else white_strategy
        t0 = time.perf_counter()
        try:
            r, c = strat.choose_move(board.copy(), current)
            board.place(r, c, current)
        except Exception as exc:
            winner = WHITE if current == BLACK else BLACK
            return GameResult(
                black_name=black_label,
                white_name=white_label,
                winner=winner,
                moves=moves,
                board_size=size,
                forfeit_reason=f"{'Black' if current == BLACK else 'White'} error: {exc}",
                final_board=board,
            )
        dt_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        moves.append(MoveRecord(turn=turn, player=current, row=r, col=c, duration_ms=dt_ms))

        winner, win_coords = board.winning_line()
        if winner != EMPTY:
            return GameResult(
                black_name=black_label,
                white_name=white_label,
                winner=winner,
                moves=moves,
                winning_coords=win_coords,
                board_size=size,
                final_board=board,
            )
        if board.is_full():
            break
        current = WHITE if current == BLACK else BLACK

    return GameResult(
        black_name=black_label,
        white_name=white_label,
        winner=EMPTY,
        moves=moves,
        board_size=size,
        final_board=board,
    )


def run_tournament(
    strategies: List[BaseStrategy],
    size: int = 9,
    games_per_pair: int = 2,
) -> Dict[str, object]:
    """Run a Round-Robin tournament among strategies (swapping Black & White)."""
    standings: Dict[str, Dict[str, object]] = {}
    for s in strategies:
        label = f"{s.get_student_name()} ({s.get_strategy_name()})"
        standings[label] = {
            "label": label,
            "student": s.get_student_name(),
            "strategy": s.get_strategy_name(),
            "wins": 0,
            "draws": 0,
            "losses": 0,
            "points": 0,
        }

    matches: List[GameResult] = []
    for i in range(len(strategies)):
        for j in range(i + 1, len(strategies)):
            for game_idx in range(games_per_pair):
                if game_idx % 2 == 0:
                    b_strat, w_strat = strategies[i], strategies[j]
                else:
                    b_strat, w_strat = strategies[j], strategies[i]
                res = play_game(b_strat, w_strat, size=size)
                matches.append(res)
                b_row = standings[res.black_name]
                w_row = standings[res.white_name]
                if res.winner == BLACK:
                    b_row["wins"] = int(b_row["wins"]) + 1
                    b_row["points"] = int(b_row["points"]) + 3
                    w_row["losses"] = int(w_row["losses"]) + 1
                elif res.winner == WHITE:
                    w_row["wins"] = int(w_row["wins"]) + 1
                    w_row["points"] = int(w_row["points"]) + 3
                    b_row["losses"] = int(b_row["losses"]) + 1
                else:
                    b_row["draws"] = int(b_row["draws"]) + 1
                    b_row["points"] = int(b_row["points"]) + 1
                    w_row["draws"] = int(w_row["draws"]) + 1
                    w_row["points"] = int(w_row["points"]) + 1

    ranked = sorted(
        standings.values(),
        key=lambda r: (-int(r["points"]), -int(r["wins"]), str(r["label"])),
    )
    return {"standings": ranked, "matches": matches}
