"""Gomoku Strategy Arena — pure Python game engine."""

from .board import BLACK, EMPTY, WHITE, Board
from .bots import BUILTIN_BOTS, CenterStrategy, GreedyLineStrategy, RandomStrategy
from .engine import GameResult, MoveRecord, play_game, run_tournament
from .strategy import BaseStrategy

__all__ = [
    "EMPTY",
    "BLACK",
    "WHITE",
    "Board",
    "BaseStrategy",
    "RandomStrategy",
    "CenterStrategy",
    "GreedyLineStrategy",
    "BUILTIN_BOTS",
    "MoveRecord",
    "GameResult",
    "play_game",
    "run_tournament",
]
