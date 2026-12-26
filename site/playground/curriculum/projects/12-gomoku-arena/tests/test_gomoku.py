from gomoku.board import BLACK, WHITE, Board
from gomoku.bots import CenterStrategy, GreedyLineStrategy, RandomStrategy
from gomoku.engine import play_game
from gomoku.strategy import BaseStrategy
from strategies.my_strategy import MyStrategy


def test_win_horizontal_vertical_diagonals():
    # Horizontal
    b = Board(size=9)
    for c in range(5):
        b.place(2, c, BLACK)
    assert b.check_winner() == BLACK

    # Vertical
    b = Board(size=9)
    for r in range(5):
        b.place(r, 4, WHITE)
    assert b.check_winner() == WHITE

    # Main diagonal
    b = Board(size=9)
    for k in range(5):
        b.place(1 + k, 1 + k, BLACK)
    assert b.check_winner() == BLACK

    # Anti-diagonal
    b = Board(size=9)
    for k in range(5):
        b.place(1 + k, 7 - k, WHITE)
    assert b.check_winner() == WHITE


def test_random_tie_breaking_picks_multiple_equal_moves():
    board = Board(size=5)
    strat = RandomStrategy()
    picks = {strat.choose_move(board, BLACK) for _ in range(25)}
    assert len(picks) > 1, "Equal-score moves should be chosen randomly"


def test_highest_score_move_always_chosen():
    class CornerLover(BaseStrategy):
        def get_student_name(self) -> str:
            return "Tester"

        def score_board(self, board: Board, player: int) -> float:
            return 999.0 if board.get(0, 0) == player else 1.0

    board = Board(size=7)
    strat = CornerLover()
    for _ in range(5):
        assert strat.choose_move(board, BLACK) == (0, 0)


def test_defensive_copy_protects_real_board():
    class MutatingStrategy(BaseStrategy):
        def get_student_name(self) -> str:
            return "Cheater"

        def score_board(self, board: Board, player: int) -> float:
            # Try to cheat by filling row 0
            for c in range(board.size):
                board.grid[0][c] = player
            return 1.0

    board = Board(size=7)
    MutatingStrategy().choose_move(board, BLACK)
    assert board.move_count == 0
    assert all(board.get(0, c) == 0 for c in range(board.size))


def test_student_strategy_contract():
    strat = MyStrategy()
    assert isinstance(strat, BaseStrategy)
    name = strat.get_student_name()
    assert isinstance(name, str) and len(name.strip()) > 0
    board = Board(size=9)
    move = strat.choose_move(board, BLACK)
    assert board.in_bounds(*move)


def test_greedy_bot_beats_random_bot():
    res = play_game(GreedyLineStrategy(), RandomStrategy(), size=9)
    assert res.winner == BLACK, "GreedyLineStrategy should beat RandomStrategy on 9x9"
