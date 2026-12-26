from gomoku.board import BLACK, EMPTY, WHITE, Board
from gomoku.strategy import BaseStrategy


class MyStrategy(BaseStrategy):
    """
    Your custom Gomoku AI!

    How it works:
      The game loop (in BaseStrategy.choose_move) tries every legal empty square,
      places your stone on a copy of the board, and calls your score_board().
      It always plays the move with the highest score (picking randomly on ties).

    Steps:
      1. Update get_student_name() to return YOUR name.
      2. Improve score_board(board, player) using board.grid, board.get(r, c),
         board.check_winner(), board.last_move, and board.iter_lines().
      3. Open the 'Gomoku Arena' tab to play against your AI, inspect its
         Score Heatmap, and click 'Upload Strategy to Arena' to battle classmates!
    """

    # Tip: Leave as None to score every empty square on the board.
    # For heavy heuristics on 15x15, you can set candidate_radius = 2.
    candidate_radius = None

    def get_student_name(self) -> str:
        # TODO: Replace with your real name before uploading to the Arena!
        return "Your Name Here"

    def score_board(self, board: Board, player: int) -> float:
        opponent = WHITE if player == BLACK else BLACK

        # 1. Always take an immediate 5-in-a-row win!
        winner = board.check_winner()
        if winner == player:
            return 1_000_000.0
        if winner == opponent:
            return -1_000_000.0

        # 2. TODO: Score board layouts!
        # Ideas to try:
        #   - Loop through `for line in board.iter_lines():`
        #   - Reward your own 2-in-a-row, 3-in-a-row, and 4-in-a-row runs
        #     (especially open runs with EMPTY on both ends!)
        #   - Subtract big points when `opponent` has 3 or 4 in a row so you block!
        #   - Add a small center bonus so opening moves start near the middle.
        center = (board.size - 1) / 2.0
        if board.last_move is not None:
            lr, lc = board.last_move
            return max(0.0, board.size - (abs(lr - center) + abs(lc - center)))
        return 0.0
