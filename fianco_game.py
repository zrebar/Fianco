"""Core Fianco rules engine and classical symbolic AI search implementation.

Implements official 9x9 Fianco rules:
- Player 1 (Black) starts at the bottom (rows 5-8) and advances UP toward row 0.
- Player 2 (White) starts at the top (rows 0-3) and advances DOWN toward row 8.
- Quiet moves: 1 square orthogonally forward or sideways onto an empty square.
- Captures: Mandatory 2-square diagonal forward jump over an adjacent opponent
  stone onto an empty landing square (single capture per turn).
- Win conditions: Reaching the opponent's back rank, capturing all opponent
  stones, or leaving the opponent with no legal moves.

AI Engine (Classical / Symbolic AI):
- Negamax with Alpha-Beta Pruning
- Iterative Deepening with strict time-budget management
- Incremental 64-bit Zobrist Hashing (including side-to-move)
- Bounded Transposition Table (EXACT / LOWERBOUND / UPPERBOUND + PV move)
- Move Ordering (TT/PV move, winning moves, killer moves, captures, advances)
- Symmetric domain-specific heuristic evaluation (material, non-linear
  advancement PST, passed-runner cone detection, diagonal phalanx defense)
"""

from dataclasses import dataclass
import logging
import random
import time
from typing import List, Optional, Tuple

from settings import (
    AI_MAX_DEPTH,
    AI_MAX_TIME,
    BOARD_SIZE,
    EMPTY,
    PLAYER_1,
    PLAYER_2,
    ROOT_TIE_BREAK_RANDOMNESS,
    TT_MAX_SIZE,
    WIN_SCORE,
)
from transposition_table import (
    EXACT,
    LOWERBOUND,
    MATE_THRESHOLD,
    Move,
    TranspositionTable,
    UPPERBOUND,
    ZobristHasher,
    score_from_tt,
)

logger = logging.getLogger(__name__)

# Precomputed symmetric Piece-Square Tables (PST) for Player 1 and Player 2.
# Advancement bonus grows non-linearly as stones approach the promotion rank.
_ADV_BONUS = (0, 6, 14, 24, 38, 56, 84, 130, 0)
_FILE_BONUS = (2, 4, 6, 8, 9, 8, 6, 4, 2)

# Bonus for an unobstructed passed runner indexed by distance to goal rank (0..8).
_PASSED_RUNNER_BONUS = (0, 260, 170, 100, 55, 25, 0, 0, 0)

P1_PST: Tuple[Tuple[int, ...], ...] = tuple(
    tuple(_ADV_BONUS[BOARD_SIZE - 1 - r] + _FILE_BONUS[c] for c in range(BOARD_SIZE))
    for r in range(BOARD_SIZE)
)
P2_PST: Tuple[Tuple[int, ...], ...] = tuple(reversed(P1_PST))

MATERIAL_VALUE = 120
DIAGONAL_DEFENSE_BONUS = 8
HORIZONTAL_PHALANX_BONUS = 3

# Check wall-clock time every 256 nodes to avoid syscall overhead per node.
_TIME_CHECK_MASK = 255


class _SearchTimeout(Exception):
    """Internal exception raised when iterative deepening exceeds its time budget."""


@dataclass(slots=True)
class MoveRecord:
    """Structured record of a played move for lossless Undo/Redo."""

    start: Tuple[int, int]
    end: Tuple[int, int]
    player: int
    captured_pos: Optional[Tuple[int, int]]
    captured_piece: int
    notation: str


@dataclass(slots=True)
class SearchStats:
    """Telemetry from the most recent AI search."""

    depth: int = 0
    score: int = 0
    nodes: int = 0
    tt_hits: int = 0
    tt_lookups: int = 0
    elapsed: float = 0.0
    best_move: Optional[Move] = None
    forced_move: bool = False

    @property
    def nps(self) -> int:
        if self.elapsed <= 0:
            return 0
        return int(self.nodes / self.elapsed)

    @property
    def tt_hit_rate(self) -> float:
        if self.tt_lookups == 0:
            return 0.0
        return self.tt_hits / self.tt_lookups


def create_initial_board() -> List[List[int]]:
    """Return the official 9x9 Fianco starting board (15 stones per side)."""
    return [
        [2, 2, 2, 2, 2, 2, 2, 2, 2],
        [0, 2, 0, 0, 0, 0, 0, 2, 0],
        [0, 0, 2, 0, 0, 0, 2, 0, 0],
        [0, 0, 0, 2, 0, 2, 0, 0, 0],
        [0, 0, 0, 0, 0, 0, 0, 0, 0],
        [0, 0, 0, 1, 0, 1, 0, 0, 0],
        [0, 0, 1, 0, 0, 0, 1, 0, 0],
        [0, 1, 0, 0, 0, 0, 0, 1, 0],
        [1, 1, 1, 1, 1, 1, 1, 1, 1],
    ]


def coord_to_algebraic(pos: Tuple[int, int]) -> str:
    """Convert (row, col) coordinates to Fianco algebraic notation (e.g., (8, 0) -> 'A1')."""
    row, col = pos
    return f"{chr(ord('A') + col)}{BOARD_SIZE - row}"


def format_move_notation(
    player: int,
    start: Tuple[int, int],
    end: Tuple[int, int],
    is_capture: bool,
) -> str:
    """Format a move in clean human-readable notation."""
    name = "Black" if player == PLAYER_1 else "White"
    sep = "x" if is_capture else "-"
    return f"{name}: {coord_to_algebraic(start)}{sep}{coord_to_algebraic(end)}"


class FiancoGame:
    """Complete Fianco game state, rules engine, and symbolic AI player."""

    def __init__(self, tt_max_size: int = TT_MAX_SIZE):
        self.hasher = ZobristHasher(BOARD_SIZE)
        self.tt = TranspositionTable(max_size=tt_max_size)
        self.board: List[List[int]] = []
        self.current_player: int = PLAYER_1
        self.selected_piece: Optional[Tuple[int, int]] = None
        self.valid_moves: List[Tuple[int, int]] = []
        self.game_over: bool = False
        self.winner: Optional[int] = None
        self.win_reason: str = ""
        self.history: List[MoveRecord] = []
        self.redo_stack: List[MoveRecord] = []
        self.move_log: List[str] = []
        self.last_move: Optional[Move] = None
        self.zobrist_hash: int = 0
        self.last_search_stats: Optional[SearchStats] = None

        # Search-internal state
        self._nodes: int = 0
        self._deadline: float = 0.0
        self._cancelled: bool = False
        self._p1_count: int = 15
        self._p2_count: int = 15
        self._killers: List[List[Optional[Move]]] = [[None, None] for _ in range(64)]

        self.reset()

    def cancel_search(self) -> None:
        """Signal an in-progress search to terminate at the next check."""
        self._cancelled = True

    def clone_for_search(self) -> "FiancoGame":
        """Create an isolated search copy sharing the Transposition Table and Zobrist hasher."""
        clone = FiancoGame.__new__(FiancoGame)
        clone.hasher = self.hasher
        clone.tt = self.tt
        clone.board = [row[:] for row in self.board]
        clone.current_player = self.current_player
        clone.selected_piece = None
        clone.valid_moves = []
        clone.game_over = self.game_over
        clone.winner = self.winner
        clone.win_reason = self.win_reason
        clone.history = []
        clone.redo_stack = []
        clone.move_log = []
        clone.last_move = self.last_move
        clone.last_search_stats = None
        clone._nodes = 0
        clone._deadline = 0.0
        clone._cancelled = False
        clone._killers = [[None, None] for _ in range(64)]
        clone.sync_hash()
        return clone

    def reset(self) -> None:
        """Reset the game to the initial Fianco starting position."""
        self.board = create_initial_board()
        self.current_player = PLAYER_1
        self.selected_piece = None
        self.valid_moves = []
        self.game_over = False
        self.winner = None
        self.win_reason = ""
        self.history.clear()
        self.redo_stack.clear()
        self.move_log.clear()
        self.last_move = None
        self.last_search_stats = None
        self.tt.clear()
        self.sync_hash()

    def sync_hash(self) -> int:
        """Recompute Zobrist hash and piece counts from the current board state."""
        self.zobrist_hash = self.hasher.compute_hash(self.board, self.current_player)
        p1 = 0
        p2 = 0
        for row in self.board:
            for cell in row:
                if cell == PLAYER_1:
                    p1 += 1
                elif cell == PLAYER_2:
                    p2 += 1
        self._p1_count = p1
        self._p2_count = p2
        return self.zobrist_hash

    def get_piece_counts(self) -> Tuple[int, int]:
        """Return (player1_count, player2_count)."""
        p1 = sum(row.count(PLAYER_1) for row in self.board)
        p2 = sum(row.count(PLAYER_2) for row in self.board)
        return p1, p2

    def switch_player(self) -> None:
        self.current_player = 3 - self.current_player
        self.zobrist_hash ^= self.hasher.side_to_move_key

    def is_valid_move(self, start: Tuple[int, int], end: Tuple[int, int]) -> bool:
        """Check whether (start -> end) is a valid non-capturing move for current_player."""
        sr, sc = start
        er, ec = end
        if not (0 <= sr < BOARD_SIZE and 0 <= sc < BOARD_SIZE):
            return False
        if not (0 <= er < BOARD_SIZE and 0 <= ec < BOARD_SIZE):
            return False
        if self.board[sr][sc] != self.current_player or self.board[er][ec] != EMPTY:
            return False

        dr, dc = er - sr, ec - sc
        if self.current_player == PLAYER_1:
            return (dr == -1 and dc == 0) or (dr == 0 and abs(dc) == 1)
        return (dr == 1 and dc == 0) or (dr == 0 and abs(dc) == 1)

    def is_valid_capture(self, start: Tuple[int, int], end: Tuple[int, int]) -> bool:
        """Check whether (start -> end) is a valid diagonal forward capture."""
        sr, sc = start
        er, ec = end
        if not (0 <= sr < BOARD_SIZE and 0 <= sc < BOARD_SIZE):
            return False
        if not (0 <= er < BOARD_SIZE and 0 <= ec < BOARD_SIZE):
            return False
        if self.board[sr][sc] != self.current_player or self.board[er][ec] != EMPTY:
            return False

        dr, dc = er - sr, ec - sc
        expected_dr = -2 if self.current_player == PLAYER_1 else 2
        if dr != expected_dr or abs(dc) != 2:
            return False

        mid_r, mid_c = (sr + er) // 2, (sc + ec) // 2
        return self.board[mid_r][mid_c] == 3 - self.current_player

    def get_all_capture_moves(self) -> List[Move]:
        """Return all mandatory diagonal forward captures for the current player."""
        captures: List[Move] = []
        board = self.board
        player = self.current_player
        opponent = 3 - player
        dr = -2 if player == PLAYER_1 else 2
        mid_dr = -1 if player == PLAYER_1 else 1

        r_start = 2 if player == PLAYER_1 else 0
        r_end = BOARD_SIZE if player == PLAYER_1 else BOARD_SIZE - 2

        for r in range(r_start, r_end):
            row = board[r]
            mid_row = board[r + mid_dr]
            land_row = board[r + dr]
            for c in range(BOARD_SIZE):
                if row[c] != player:
                    continue
                if c >= 2 and mid_row[c - 1] == opponent and land_row[c - 2] == EMPTY:
                    captures.append(((r, c), (r + dr, c - 2)))
                if c <= BOARD_SIZE - 3 and mid_row[c + 1] == opponent and land_row[c + 2] == EMPTY:
                    captures.append(((r, c), (r + dr, c + 2)))
        return captures

    def get_valid_moves(self, row: int, col: int) -> List[Tuple[int, int]]:
        """Return all legal destination squares for the piece at (row, col)."""
        if self.board[row][col] != self.current_player:
            return []

        all_captures = self.get_all_capture_moves()
        if all_captures:
            return [end for start, end in all_captures if start == (row, col)]

        moves: List[Tuple[int, int]] = []
        forward_dr = -1 if self.current_player == PLAYER_1 else 1
        for dr, dc in ((forward_dr, 0), (0, -1), (0, 1)):
            nr, nc = row + dr, col + dc
            if 0 <= nr < BOARD_SIZE and 0 <= nc < BOARD_SIZE and self.board[nr][nc] == EMPTY:
                moves.append((nr, nc))
        return moves

    def get_all_valid_moves(self) -> List[Move]:
        """Return all legal moves for the current player (enforcing mandatory captures)."""
        captures = self.get_all_capture_moves()
        if captures:
            return captures

        moves: List[Move] = []
        board = self.board
        player = self.current_player
        forward_dr = -1 if player == PLAYER_1 else 1

        for r in range(BOARD_SIZE):
            row = board[r]
            for c in range(BOARD_SIZE):
                if row[c] != player:
                    continue
                nr = r + forward_dr
                if 0 <= nr < BOARD_SIZE and board[nr][c] == EMPTY:
                    moves.append(((r, c), (nr, c)))
                if c > 0 and row[c - 1] == EMPTY:
                    moves.append(((r, c), (r, c - 1)))
                if c < BOARD_SIZE - 1 and row[c + 1] == EMPTY:
                    moves.append(((r, c), (r, c + 1)))
        return moves

    def is_legal_move(self, start: Tuple[int, int], end: Tuple[int, int]) -> bool:
        """Check whether (start -> end) is completely legal (including mandatory captures)."""
        return (start, end) in self.get_all_valid_moves()

    def check_win_condition(self) -> Optional[int]:
        """Check all three Fianco win conditions and return the winning player or None."""
        winner, _ = self.check_win_with_reason()
        return winner

    def check_win_with_reason(self) -> Tuple[Optional[int], str]:
        """Return (winner, human_readable_reason) if the game is over, else (None, '')."""
        if PLAYER_1 in self.board[0]:
            return PLAYER_1, "Black reached the opposite rank!"
        if PLAYER_2 in self.board[BOARD_SIZE - 1]:
            return PLAYER_2, "White reached the opposite rank!"

        p1_pieces, p2_pieces = self.get_piece_counts()
        if p1_pieces == 0:
            return PLAYER_2, "All Black stones were captured!"
        if p2_pieces == 0:
            return PLAYER_1, "All White stones were captured!"

        if not self.get_all_valid_moves():
            winner = 3 - self.current_player
            loser_name = "Black" if self.current_player == PLAYER_1 else "White"
            return winner, f"{loser_name} has no legal moves!"

        return None, ""

    def make_move(self, start: Tuple[int, int], end: Tuple[int, int], validate: bool = True) -> bool:
        """Execute a move, update history/Zobrist hash, and evaluate win conditions."""
        if self.game_over:
            return False
        if validate and not self.is_legal_move(start, end):
            logger.warning("Rejected illegal move: %s -> %s", start, end)
            return False

        sr, sc = start
        er, ec = end
        player = self.current_player
        piece = self.board[sr][sc]
        is_capture = abs(er - sr) == 2

        captured_pos: Optional[Tuple[int, int]] = None
        captured_piece = EMPTY

        # Update board and incremental Zobrist hash
        keys = self.hasher.piece_keys
        self.zobrist_hash ^= keys[sr][sc][piece]
        self.zobrist_hash ^= keys[er][ec][piece]
        self.board[er][ec] = piece
        self.board[sr][sc] = EMPTY

        if is_capture:
            mid_r, mid_c = (sr + er) // 2, (sc + ec) // 2
            captured_pos = (mid_r, mid_c)
            captured_piece = self.board[mid_r][mid_c]
            self.zobrist_hash ^= keys[mid_r][mid_c][captured_piece]
            self.board[mid_r][mid_c] = EMPTY
            if captured_piece == PLAYER_1:
                self._p1_count -= 1
            elif captured_piece == PLAYER_2:
                self._p2_count -= 1

        notation = format_move_notation(player, start, end, is_capture)
        record = MoveRecord(
            start=start,
            end=end,
            player=player,
            captured_pos=captured_pos,
            captured_piece=captured_piece,
            notation=notation,
        )
        self.history.append(record)
        self.move_log.append(notation)
        self.redo_stack.clear()
        self.last_move = (start, end)
        self.selected_piece = None
        self.valid_moves = []

        self.switch_player()

        winner, reason = self.check_win_with_reason()
        if winner is not None:
            self.game_over = True
            self.winner = winner
            self.win_reason = reason
            logger.info("Game over: Player %d wins (%s)", winner, reason)

        logger.debug("Move played: %s", notation)
        return True

    def undo_move(self) -> bool:
        """Undo the most recent move cleanly using the structured move history."""
        if not self.history:
            return False

        record = self.history.pop()
        self.redo_stack.append(record)
        if self.move_log:
            self.move_log.pop()

        sr, sc = record.start
        er, ec = record.end
        piece = record.player
        keys = self.hasher.piece_keys

        # Switch player back first (XORs side_to_move_key)
        self.switch_player()

        # Restore piece to start square
        self.zobrist_hash ^= keys[er][ec][piece]
        self.zobrist_hash ^= keys[sr][sc][piece]
        self.board[sr][sc] = piece
        self.board[er][ec] = EMPTY

        # Restore captured stone if applicable
        if record.captured_pos is not None:
            mr, mc = record.captured_pos
            self.board[mr][mc] = record.captured_piece
            self.zobrist_hash ^= keys[mr][mc][record.captured_piece]
            if record.captured_piece == PLAYER_1:
                self._p1_count += 1
            elif record.captured_piece == PLAYER_2:
                self._p2_count += 1

        self.last_move = (self.history[-1].start, self.history[-1].end) if self.history else None
        self.selected_piece = None
        self.valid_moves = []
        self.game_over = False
        self.winner = None
        self.win_reason = ""
        return True

    def redo_move(self) -> bool:
        """Redo the most recently undone move."""
        if not self.redo_stack:
            return False

        record = self.redo_stack.pop()
        sr, sc = record.start
        er, ec = record.end
        piece = record.player
        keys = self.hasher.piece_keys

        self.zobrist_hash ^= keys[sr][sc][piece]
        self.zobrist_hash ^= keys[er][ec][piece]
        self.board[er][ec] = piece
        self.board[sr][sc] = EMPTY

        if record.captured_pos is not None:
            mr, mc = record.captured_pos
            self.zobrist_hash ^= keys[mr][mc][record.captured_piece]
            self.board[mr][mc] = EMPTY
            if record.captured_piece == PLAYER_1:
                self._p1_count -= 1
            elif record.captured_piece == PLAYER_2:
                self._p2_count -= 1

        self.history.append(record)
        self.move_log.append(record.notation)
        self.last_move = (record.start, record.end)
        self.selected_piece = None
        self.valid_moves = []

        self.switch_player()

        winner, reason = self.check_win_with_reason()
        self.game_over = winner is not None
        self.winner = winner
        self.win_reason = reason
        return True

    def board_to_string(self) -> str:
        """Return an ASCII representation of the board."""
        return "\n".join(" ".join(str(cell) for cell in row) for row in self.board)

    def board_hash(self) -> int:
        """Return the current Zobrist hash (including side to move)."""
        return self.hasher.compute_hash(self.board, self.current_player)

    # ------------------------------------------------------------------
    # Symbolic AI: Heuristic Evaluation & Game-Tree Search
    # ------------------------------------------------------------------

    def evaluate_board(self) -> int:
        """Evaluate the board from Player 1's perspective (positive favors Player 1).

        Strictly symmetric: vertically mirroring the board and swapping colors
        produces the exact negated score.
        """
        board = self.board

        # Immediate rank-win check
        if PLAYER_1 in board[0]:
            return WIN_SCORE
        if PLAYER_2 in board[BOARD_SIZE - 1]:
            return -WIN_SCORE

        p1_stones: List[Tuple[int, int]] = []
        p2_stones: List[Tuple[int, int]] = []
        score = 0

        for r in range(BOARD_SIZE):
            row = board[r]
            p1_pst_row = P1_PST[r]
            p2_pst_row = P2_PST[r]
            for c in range(BOARD_SIZE):
                cell = row[c]
                if cell == EMPTY:
                    continue
                if cell == PLAYER_1:
                    p1_stones.append((r, c))
                    score += MATERIAL_VALUE + p1_pst_row[c]
                    # Diagonal defense from behind directly blocks opponent diagonal jumps
                    if r + 1 < BOARD_SIZE:
                        behind = board[r + 1]
                        if c > 0 and behind[c - 1] == PLAYER_1:
                            score += DIAGONAL_DEFENSE_BONUS
                        if c < BOARD_SIZE - 1 and behind[c + 1] == PLAYER_1:
                            score += DIAGONAL_DEFENSE_BONUS
                    # Horizontal phalanx cohesion (count each pair once: right neighbor)
                    if c + 1 < BOARD_SIZE and row[c + 1] == PLAYER_1:
                        score += HORIZONTAL_PHALANX_BONUS
                else:
                    p2_stones.append((r, c))
                    score -= MATERIAL_VALUE + p2_pst_row[c]
                    if r > 0:
                        behind = board[r - 1]
                        if c > 0 and behind[c - 1] == PLAYER_2:
                            score -= DIAGONAL_DEFENSE_BONUS
                        if c < BOARD_SIZE - 1 and behind[c + 1] == PLAYER_2:
                            score -= DIAGONAL_DEFENSE_BONUS
                    if c + 1 < BOARD_SIZE and row[c + 1] == PLAYER_2:
                        score -= HORIZONTAL_PHALANX_BONUS

        if not p1_stones:
            return -WIN_SCORE
        if not p2_stones:
            return WIN_SCORE

        # Passed-runner cone evaluation: reward stones with no enemy defender
        # positioned ahead of them within interception reach.
        for r, c in p1_stones:
            if r <= 5:
                blocked = False
                for er, ec in p2_stones:
                    if er < r and abs(ec - c) <= (r - er) + 1:
                        blocked = True
                        break
                if not blocked:
                    score += _PASSED_RUNNER_BONUS[r]

        for r, c in p2_stones:
            dist = BOARD_SIZE - 1 - r
            if dist <= 5:
                blocked = False
                for er, ec in p1_stones:
                    if er > r and abs(ec - c) <= (er - r) + 1:
                        blocked = True
                        break
                if not blocked:
                    score -= _PASSED_RUNNER_BONUS[dist]

        return score

    def _apply_move_fast(self, move: Move) -> int:
        """Apply a move in-place during search and return the captured piece (or EMPTY)."""
        (sr, sc), (er, ec) = move
        board = self.board
        player = self.current_player
        keys = self.hasher.piece_keys

        board[er][ec] = player
        board[sr][sc] = EMPTY
        h = self.zobrist_hash ^ keys[sr][sc][player] ^ keys[er][ec][player] ^ self.hasher.side_to_move_key

        captured = EMPTY
        if abs(er - sr) == 2:
            mr, mc = (sr + er) // 2, (sc + ec) // 2
            captured = board[mr][mc]
            board[mr][mc] = EMPTY
            h ^= keys[mr][mc][captured]
            if captured == PLAYER_1:
                self._p1_count -= 1
            else:
                self._p2_count -= 1

        self.zobrist_hash = h
        self.current_player = 3 - player
        return captured

    def _undo_move_fast(self, move: Move, captured: int) -> None:
        """Undo a move in-place during search, restoring board, counts, and Zobrist hash."""
        (sr, sc), (er, ec) = move
        board = self.board
        player = 3 - self.current_player
        keys = self.hasher.piece_keys

        board[sr][sc] = player
        board[er][ec] = EMPTY
        h = self.zobrist_hash ^ keys[er][ec][player] ^ keys[sr][sc][player] ^ self.hasher.side_to_move_key

        if captured != EMPTY:
            mr, mc = (sr + er) // 2, (sc + ec) // 2
            board[mr][mc] = captured
            h ^= keys[mr][mc][captured]
            if captured == PLAYER_1:
                self._p1_count += 1
            else:
                self._p2_count += 1

        self.zobrist_hash = h
        self.current_player = player

    def _order_moves(
        self,
        moves: List[Move],
        tt_move: Optional[Move],
        ply: int,
    ) -> List[Move]:
        """Order legal moves to maximize Alpha-Beta cutoffs."""
        if len(moves) <= 1:
            return moves

        player = self.current_player
        goal_row = 0 if player == PLAYER_1 else BOARD_SIZE - 1
        killers = self._killers[ply] if ply < len(self._killers) else (None, None)
        killer0, killer1 = killers[0], killers[1]

        def move_priority(move: Move) -> int:
            if move == tt_move:
                return 1_000_000
            (sr, _sc), (er, ec) = move
            if er == goal_row:
                return 500_000
            if move == killer0:
                return 120_000
            if move == killer1:
                return 110_000

            is_capture = abs(er - sr) == 2
            adv = (BOARD_SIZE - 1 - er) if player == PLAYER_1 else er
            if is_capture:
                return 50_000 + adv * 100 + _FILE_BONUS[ec]
            is_forward = er != sr
            return (1_000 if is_forward else 0) + adv * 40 + _FILE_BONUS[ec]

        moves.sort(key=move_priority, reverse=True)
        return moves

    def _record_killer(self, ply: int, move: Move) -> None:
        """Record a quiet move that caused a beta cutoff at this ply."""
        if ply >= len(self._killers):
            return
        if abs(move[1][0] - move[0][0]) == 2:
            return  # Captures are already prioritized
        slots = self._killers[ply]
        if slots[0] != move:
            slots[1] = slots[0]
            slots[0] = move

    def _negamax(
        self,
        depth: int,
        alpha: int,
        beta: int,
        color: int,
        ply: int,
    ) -> int:
        """Negamax search with Alpha-Beta pruning, TT lookup/store, and killer moves."""
        self._nodes += 1
        if (self._nodes & _TIME_CHECK_MASK) == 0:
            if self._cancelled or time.perf_counter() >= self._deadline:
                raise _SearchTimeout

        # Check terminal states before depth cutoff so wins are never searched past
        if PLAYER_1 in self.board[0]:
            return color * (WIN_SCORE - ply)
        if PLAYER_2 in self.board[BOARD_SIZE - 1]:
            return -color * (WIN_SCORE - ply)
        if self._p1_count == 0:
            return -color * (WIN_SCORE - ply)
        if self._p2_count == 0:
            return color * (WIN_SCORE - ply)

        alpha_orig = alpha
        board_hash = self.zobrist_hash
        tt_move: Optional[Move] = None

        tt_entry = self.tt.lookup(board_hash)
        if tt_entry is not None:
            tt_move = tt_entry.best_move
            if tt_entry.depth >= depth:
                tt_score = score_from_tt(tt_entry.score, ply)
                if tt_entry.flag == EXACT:
                    return tt_score
                if tt_entry.flag == LOWERBOUND:
                    if tt_score > alpha:
                        alpha = tt_score
                elif tt_entry.flag == UPPERBOUND:
                    if tt_score < beta:
                        beta = tt_score
                if alpha >= beta:
                    return tt_score

        if depth == 0:
            return color * self.evaluate_board()

        moves = self.get_all_valid_moves()
        if not moves:
            # Side to move has no legal moves -> immediate loss
            return -(WIN_SCORE - ply)

        self._order_moves(moves, tt_move, ply)

        best_score = -WIN_SCORE * 2
        best_move: Optional[Move] = moves[0]

        for move in moves:
            captured = self._apply_move_fast(move)
            try:
                score = -self._negamax(depth - 1, -beta, -alpha, -color, ply + 1)
            finally:
                self._undo_move_fast(move, captured)

            if score > best_score:
                best_score = score
                best_move = move

            if score > alpha:
                alpha = score
                if alpha >= beta:
                    self._record_killer(ply, move)
                    break

        if best_score <= alpha_orig:
            flag = UPPERBOUND
        elif best_score >= beta:
            flag = LOWERBOUND
        else:
            flag = EXACT

        self.tt.store(board_hash, depth, best_score, flag, best_move=best_move, ply=ply)
        return best_score

    def iterative_deepening(
        self,
        max_depth: int = AI_MAX_DEPTH,
        max_time: float = AI_MAX_TIME,
    ) -> Optional[Move]:
        """Find the best move via Iterative Deepening Negamax within max_time seconds."""
        start_time = time.perf_counter()
        self._deadline = start_time + max_time
        self._nodes = 0
        self._cancelled = False
        self.tt.reset_stats()
        self.sync_hash()

        for slot in self._killers:
            slot[0] = None
            slot[1] = None

        moves = self.get_all_valid_moves()
        if not moves:
            logger.warning("No valid moves available for Player %d", self.current_player)
            self.last_search_stats = SearchStats(elapsed=time.perf_counter() - start_time)
            return None

        # Instant response when only one legal move exists (e.g., single mandatory capture)
        if len(moves) == 1:
            only_move = moves[0]
            self.last_search_stats = SearchStats(
                depth=1,
                score=0,
                nodes=1,
                elapsed=time.perf_counter() - start_time,
                best_move=only_move,
                forced_move=True,
            )
            return only_move

        # Optional gentle variety among symmetric root moves without polluting TT/search
        if ROOT_TIE_BREAK_RANDOMNESS:
            random.shuffle(moves)

        color = 1 if self.current_player == PLAYER_1 else -1
        best_move: Move = moves[0]
        best_score = 0
        completed_depth = 0

        for depth in range(1, max_depth + 1):
            if self._cancelled or (depth > 1 and time.perf_counter() >= self._deadline):
                break

            # Put previous iteration's PV move first for strong root alpha-beta pruning
            tt_entry = self.tt.lookup(self.zobrist_hash)
            pv_move = best_move if completed_depth > 0 else (tt_entry.best_move if tt_entry else None)
            self._order_moves(moves, pv_move, ply=0)

            alpha = -WIN_SCORE * 2
            beta = WIN_SCORE * 2
            iter_best_move: Optional[Move] = None
            iter_best_score = -WIN_SCORE * 2
            timed_out = False

            for move in moves:
                if self._cancelled or (depth > 1 and time.perf_counter() >= self._deadline):
                    timed_out = True
                    break

                captured = self._apply_move_fast(move)
                try:
                    score = -self._negamax(depth - 1, -beta, -alpha, -color, ply=1)
                except _SearchTimeout:
                    timed_out = True
                    break
                finally:
                    self._undo_move_fast(move, captured)

                if score > iter_best_score:
                    iter_best_score = score
                    iter_best_move = move

                if score > alpha:
                    alpha = score

            if not timed_out and iter_best_move is not None:
                best_move = iter_best_move
                best_score = iter_best_score
                completed_depth = depth
                self.tt.store(
                    self.zobrist_hash,
                    depth,
                    best_score,
                    EXACT,
                    best_move=best_move,
                    ply=0,
                )
                # Stop early when a forced win is proven
                if best_score >= MATE_THRESHOLD:
                    break
            else:
                # If depth 1 itself timed out, still salvage the best move evaluated so far
                if completed_depth == 0 and iter_best_move is not None:
                    best_move = iter_best_move
                    best_score = iter_best_score
                    completed_depth = 1
                break

        elapsed = time.perf_counter() - start_time
        self.last_search_stats = SearchStats(
            depth=completed_depth,
            score=best_score,
            nodes=self._nodes,
            tt_hits=self.tt.hits,
            tt_lookups=self.tt.lookups,
            elapsed=elapsed,
            best_move=best_move,
            forced_move=False,
        )
        logger.info(
            "AI depth=%d score=%+d nodes=%d tt_hit=%.1f%% time=%.3fs move=%s->%s",
            completed_depth,
            best_score,
            self._nodes,
            self.tt.hit_rate * 100.0,
            elapsed,
            coord_to_algebraic(best_move[0]),
            coord_to_algebraic(best_move[1]),
        )
        return best_move
