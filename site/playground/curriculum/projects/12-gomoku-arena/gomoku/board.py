from typing import Iterator, List, Optional, Tuple

EMPTY = 0
BLACK = 1
WHITE = 2

_DIRECTIONS = ((0, 1), (1, 0), (1, 1), (1, -1))


class Board:
    """Freestyle Gomoku board (5 or more in a row wins)."""

    def __init__(self, size: int = 15, grid: Optional[List[List[int]]] = None):
        if size < 5:
            raise ValueError("Board size must be at least 5")
        self.size = size
        if grid is not None:
            self.grid: List[List[int]] = [list(row) for row in grid]
        else:
            self.grid = [[EMPTY] * size for _ in range(size)]
        self.last_move: Optional[Tuple[int, int]] = None
        self.move_count: int = sum(
            1 for row in self.grid for cell in row if cell != EMPTY
        )

    def copy(self) -> "Board":
        """Return a fast defensive copy so student strategies cannot mutate game state."""
        clone = Board.__new__(Board)
        clone.size = self.size
        clone.grid = [row[:] for row in self.grid]
        clone.last_move = self.last_move
        clone.move_count = self.move_count
        return clone

    def in_bounds(self, r: int, c: int) -> bool:
        return 0 <= r < self.size and 0 <= c < self.size

    def get(self, r: int, c: int) -> int:
        if not self.in_bounds(r, c):
            raise IndexError(f"Coordinates ({r}, {c}) out of bounds for size {self.size}")
        return self.grid[r][c]

    def empty_cells(self) -> List[Tuple[int, int]]:
        size = self.size
        grid = self.grid
        return [
            (r, c)
            for r in range(size)
            for c in range(size)
            if grid[r][c] == EMPTY
        ]

    def place(self, r: int, c: int, player: int) -> "Board":
        if player not in (BLACK, WHITE):
            raise ValueError(f"Invalid player: {player}")
        if not self.in_bounds(r, c):
            raise ValueError(f"Move ({r}, {c}) is out of bounds")
        if self.grid[r][c] != EMPTY:
            raise ValueError(f"Cell ({r}, {c}) is already occupied")
        self.grid[r][c] = player
        self.last_move = (r, c)
        self.move_count += 1
        return self

    def undo(self, r: int, c: int, prev_last_move: Optional[Tuple[int, int]] = None) -> None:
        if self.grid[r][c] != EMPTY:
            self.grid[r][c] = EMPTY
            self.move_count -= 1
            self.last_move = prev_last_move

    def is_full(self) -> bool:
        return self.move_count >= self.size * self.size

    def iter_lines(self) -> Iterator[List[int]]:
        """Yield every row, column, and diagonal with length >= 5."""
        n = self.size
        g = self.grid

        # Rows
        for r in range(n):
            yield g[r]

        # Columns
        for c in range(n):
            yield [g[r][c] for r in range(n)]

        # Main diagonals (top-left -> bottom-right)
        for start_r in range(n - 4):
            length = n - start_r
            yield [g[start_r + k][k] for k in range(length)]
        for start_c in range(1, n - 4):
            length = n - start_c
            yield [g[k][start_c + k] for k in range(length)]

        # Anti-diagonals (top-right -> bottom-left)
        for start_c in range(4, n):
            length = start_c + 1
            yield [g[k][start_c - k] for k in range(length)]
        for start_r in range(1, n - 4):
            length = n - start_r
            yield [g[start_r + k][n - 1 - k] for k in range(length)]

    def winning_line(self) -> Tuple[int, List[Tuple[int, int]]]:
        """Return (winner, list_of_coords) if any player has 5+ in a row, else (0, [])."""
        n = self.size
        g = self.grid

        # Fast path: check around last_move first if present
        if self.last_move is not None:
            lr, lc = self.last_move
            stone = g[lr][lc]
            if stone != EMPTY:
                for dr, dc in _DIRECTIONS:
                    coords = [(lr, lc)]
                    r, c = lr + dr, lc + dc
                    while 0 <= r < n and 0 <= c < n and g[r][c] == stone:
                        coords.append((r, c))
                        r += dr
                        c += dc
                    r, c = lr - dr, lc - dc
                    while 0 <= r < n and 0 <= c < n and g[r][c] == stone:
                        coords.insert(0, (r, c))
                        r -= dr
                        c -= dc
                    if len(coords) >= 5:
                        return stone, coords

        # Full scan fallback (handles manually constructed boards)
        for r in range(n):
            for c in range(n):
                stone = g[r][c]
                if stone == EMPTY:
                    continue
                for dr, dc in _DIRECTIONS:
                    pr, pc = r - dr, c - dc
                    if 0 <= pr < n and 0 <= pc < n and g[pr][pc] == stone:
                        continue
                    coords = [(r, c)]
                    nr, nc = r + dr, c + dc
                    while 0 <= nr < n and 0 <= nc < n and g[nr][nc] == stone:
                        coords.append((nr, nc))
                        nr += dr
                        nc += dc
                    if len(coords) >= 5:
                        return stone, coords
        return EMPTY, []

    def check_winner(self) -> int:
        winner, _ = self.winning_line()
        return winner

    def _repr_svg_(self) -> str:
        """Render a crisp SVG Gomoku board automatically inside notebook cells."""
        n = self.size
        cell = 26
        pad = 24
        dim = pad * 2 + cell * (n - 1)
        parts = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{dim}" height="{dim}" viewBox="0 0 {dim} {dim}">',
            f'<rect width="{dim}" height="{dim}" rx="10" fill="#e5ba73" stroke="#9c6f33" stroke-width="2"/>',
        ]
        for i in range(n):
            p = pad + i * cell
            parts.append(
                f'<line x1="{pad}" y1="{p}" x2="{dim - pad}" y2="{p}" stroke="#5b3d18" stroke-width="1"/>'
            )
            parts.append(
                f'<line x1="{p}" y1="{pad}" x2="{p}" y2="{dim - pad}" stroke="#5b3d18" stroke-width="1"/>'
            )
        _, win_coords = self.winning_line()
        win_set = set(win_coords)
        for r in range(n):
            for c in range(n):
                stone = self.grid[r][c]
                if stone == EMPTY:
                    continue
                cx = pad + c * cell
                cy = pad + r * cell
                fill = "#18181b" if stone == BLACK else "#f8fafc"
                stroke = "#000000" if stone == BLACK else "#475569"
                parts.append(
                    f'<circle cx="{cx}" cy="{cy}" r="{cell * 0.42:.1f}" fill="{fill}" stroke="{stroke}" stroke-width="1.2"/>'
                )
                if (r, c) in win_set:
                    parts.append(
                        f'<circle cx="{cx}" cy="{cy}" r="4" fill="#22c55e"/>'
                    )
                elif self.last_move == (r, c):
                    parts.append(
                        f'<circle cx="{cx}" cy="{cy}" r="3.5" fill="#ef4444"/>'
                    )
        parts.append("</svg>")
        return "".join(parts)
