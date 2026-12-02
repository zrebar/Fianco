"""Zobrist hashing and bounded Transposition Table for classical game-tree search."""

from dataclasses import dataclass
import random
from typing import Dict, List, Optional, Tuple

from settings import BOARD_SIZE, PLAYER_2, TT_MAX_SIZE, WIN_SCORE

Move = Tuple[Tuple[int, int], Tuple[int, int]]

EXACT = "EXACT"
LOWERBOUND = "LOWERBOUND"
UPPERBOUND = "UPPERBOUND"

# Threshold used to identify terminal win/loss scores that depend on ply distance.
MATE_THRESHOLD = WIN_SCORE - 1_000


@dataclass(slots=True)
class TTEntry:
    """Single entry in the transposition table."""

    depth: int
    score: int
    flag: str
    best_move: Optional[Move] = None


class ZobristHasher:
    """Incremental 64-bit Zobrist hashing including side-to-move."""

    def __init__(self, board_size: int = BOARD_SIZE, seed: int = 20250101):
        rng = random.Random(seed)
        # piece_keys[row][col][player] for player in (1, 2); index 0 is unused (0).
        self.piece_keys: List[List[Tuple[int, int, int]]] = [
            [
                (0, rng.getrandbits(64), rng.getrandbits(64))
                for _ in range(board_size)
            ]
            for _ in range(board_size)
        ]
        self.side_to_move_key: int = rng.getrandbits(64)

    def compute_hash(self, board: List[List[int]], current_player: int) -> int:
        """Compute full Zobrist hash from scratch for a board and side to move."""
        h = 0
        piece_keys = self.piece_keys
        for r, row in enumerate(board):
            row_keys = piece_keys[r]
            for c, cell in enumerate(row):
                if cell:
                    h ^= row_keys[c][cell]
        if current_player == PLAYER_2:
            h ^= self.side_to_move_key
        return h


def score_to_tt(score: int, ply: int) -> int:
    """Normalize a ply-relative win/loss score so it is stored ply-independently."""
    if score >= MATE_THRESHOLD:
        return score + ply
    if score <= -MATE_THRESHOLD:
        return score - ply
    return score


def score_from_tt(score: int, ply: int) -> int:
    """Convert a stored TT score back to a ply-relative score."""
    if score >= MATE_THRESHOLD:
        return score - ply
    if score <= -MATE_THRESHOLD:
        return score + ply
    return score


class TranspositionTable:
    """Bounded transposition table with depth-preferred replacement and telemetry."""

    def __init__(self, max_size: int = TT_MAX_SIZE):
        self.max_size = max_size
        self.table: Dict[int, TTEntry] = {}
        self.lookups: int = 0
        self.hits: int = 0
        self.stores: int = 0

    def store(
        self,
        board_hash: int,
        depth: int,
        score: int,
        flag: str,
        best_move: Optional[Move] = None,
        ply: int = 0,
    ) -> None:
        """Store or replace an entry using a depth-preferred strategy."""
        normalized_score = score_to_tt(score, ply)
        existing = self.table.get(board_hash)

        if existing is not None:
            # Prefer deeper searches, or exact bounds at equal depth; preserve best_move if missing.
            if depth < existing.depth and flag != EXACT:
                return
            if best_move is None:
                best_move = existing.best_move
            self.table[board_hash] = TTEntry(depth, normalized_score, flag, best_move)
            self.stores += 1
            return

        if len(self.table) >= self.max_size:
            # Evict oldest inserted entry (O(1) in Python 3.7+ dicts).
            oldest_key = next(iter(self.table))
            del self.table[oldest_key]

        self.table[board_hash] = TTEntry(depth, normalized_score, flag, best_move)
        self.stores += 1

    def lookup(self, board_hash: int) -> Optional[TTEntry]:
        """Look up a Zobrist hash in the table."""
        self.lookups += 1
        entry = self.table.get(board_hash)
        if entry is not None:
            self.hits += 1
        return entry

    def clear(self) -> None:
        """Clear all cached entries and reset telemetry."""
        self.table.clear()
        self.reset_stats()

    def reset_stats(self) -> None:
        """Reset lookup/hit/store counters for the next search."""
        self.lookups = 0
        self.hits = 0
        self.stores = 0

    @property
    def hit_rate(self) -> float:
        """Return TT hit ratio in [0.0, 1.0]."""
        if self.lookups == 0:
            return 0.0
        return self.hits / self.lookups

    def __len__(self) -> int:
        return len(self.table)
