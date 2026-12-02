"""Comprehensive unit tests for the Fianco rules engine and Symbolic AI."""

import unittest

from fianco_game import FiancoGame
from settings import BOARD_SIZE, EMPTY, PLAYER_1, PLAYER_2, WIN_SCORE
from transposition_table import EXACT, LOWERBOUND, TranspositionTable, score_from_tt, score_to_tt


def empty_board():
    return [[EMPTY for _ in range(BOARD_SIZE)] for _ in range(BOARD_SIZE)]


class TestFiancoRules(unittest.TestCase):
    def test_initial_setup_has_15_stones_each(self):
        game = FiancoGame()
        p1, p2 = game.get_piece_counts()
        self.assertEqual(p1, 15)
        self.assertEqual(p2, 15)
        self.assertEqual(game.current_player, PLAYER_1)
        self.assertFalse(game.game_over)
        self.assertEqual(game.zobrist_hash, game.board_hash())

    def test_forward_and_sideways_movement_no_backward(self):
        game = FiancoGame()
        game.board = empty_board()
        game.board[4][4] = PLAYER_1
        game.board[1][1] = PLAYER_2
        game.current_player = PLAYER_1
        game.sync_hash()

        moves = set(game.get_valid_moves(4, 4))
        self.assertEqual(moves, {(3, 4), (4, 3), (4, 5)})
        self.assertNotIn((5, 4), moves)  # No backward move

        game.current_player = PLAYER_2
        game.sync_hash()
        p2_moves = set(game.get_valid_moves(1, 1))
        self.assertEqual(p2_moves, {(2, 1), (1, 0), (1, 2)})
        self.assertNotIn((0, 1), p2_moves)  # No backward move

    def test_mandatory_forward_diagonal_capture(self):
        game = FiancoGame()
        game.board = empty_board()
        game.board[5][4] = PLAYER_1
        game.board[5][0] = PLAYER_1  # Another stone with quiet moves
        game.board[4][3] = PLAYER_2  # Capturable diagonally up-left
        game.board[6][5] = PLAYER_2  # Behind Player 1 (cannot capture backward!)
        game.current_player = PLAYER_1
        game.sync_hash()

        all_moves = game.get_all_valid_moves()
        # Only the mandatory forward capture is legal; quiet moves for (5,0) must be blocked
        self.assertEqual(all_moves, [((5, 4), (3, 2))])
        self.assertEqual(game.get_valid_moves(5, 0), [])
        self.assertFalse(game.make_move((5, 0), (4, 0)))

        self.assertTrue(game.make_move((5, 4), (3, 2)))
        self.assertEqual(game.board[4][3], EMPTY)
        self.assertEqual(game.board[3][2], PLAYER_1)
        self.assertEqual(game.current_player, PLAYER_2)  # Single capture per turn (no multi-jump)

    def test_win_by_reaching_opposite_rank(self):
        game = FiancoGame()
        game.board = empty_board()
        game.board[1][4] = PLAYER_1
        game.board[2][0] = PLAYER_2
        game.current_player = PLAYER_1
        game.sync_hash()

        self.assertTrue(game.make_move((1, 4), (0, 4)))
        self.assertTrue(game.game_over)
        self.assertEqual(game.winner, PLAYER_1)

    def test_win_by_capturing_last_piece(self):
        game = FiancoGame()
        game.board = empty_board()
        game.board[5][4] = PLAYER_1
        game.board[4][3] = PLAYER_2
        game.current_player = PLAYER_1
        game.sync_hash()

        self.assertTrue(game.make_move((5, 4), (3, 2)))
        self.assertTrue(game.game_over)
        self.assertEqual(game.winner, PLAYER_1)

    def test_win_by_stalemate_no_legal_moves(self):
        game = FiancoGame()
        game.board = empty_board()
        # Trap Player 2's single stone at (7, 0) surrounded by friendly/enemy blockers
        # Wait: put Player 2 at (0, 0) blocked at (1, 0) and (0, 1) by Player 1 stones,
        # and make sure diagonal jump (0,0)->(2,2) is blocked at (2,2)
        game.board[0][0] = PLAYER_2
        game.board[1][0] = PLAYER_1
        game.board[0][1] = PLAYER_1  # Wait: Player 1 on row 0 already wins!
        # Instead trap Player 2 at (2, 0) with P1 at (3, 0), P1 at (2, 1), P1 at (4, 2)
        game.board = empty_board()
        game.board[2][0] = PLAYER_2
        game.board[3][0] = PLAYER_1
        game.board[2][1] = PLAYER_1
        game.board[3][1] = PLAYER_1  # Enemy on diagonal...
        game.board[4][2] = PLAYER_1  # ...but landing square (4, 2) is occupied!
        game.current_player = PLAYER_2
        game.sync_hash()

        self.assertEqual(game.get_all_valid_moves(), [])
        self.assertEqual(game.check_win_condition(), PLAYER_1)

    def test_undo_and_redo_preserve_board_and_zobrist_hash(self):
        game = FiancoGame()
        game.board = empty_board()
        game.board[5][4] = PLAYER_1
        game.board[4][3] = PLAYER_2
        game.board[1][7] = PLAYER_2
        game.current_player = PLAYER_1
        game.sync_hash()

        initial_board = [row[:] for row in game.board]
        initial_hash = game.zobrist_hash

        self.assertTrue(game.make_move((5, 4), (3, 2)))
        self.assertEqual(game.zobrist_hash, game.board_hash())
        self.assertEqual(game.get_piece_counts(), (1, 1))

        self.assertTrue(game.make_move((1, 7), (2, 7)))
        self.assertEqual(game.zobrist_hash, game.board_hash())

        self.assertTrue(game.undo_move())
        self.assertEqual(game.zobrist_hash, game.board_hash())

        self.assertTrue(game.undo_move())
        self.assertEqual(game.board, initial_board)
        self.assertEqual(game.zobrist_hash, initial_hash)
        self.assertEqual(game.current_player, PLAYER_1)
        self.assertEqual(game.get_piece_counts(), (1, 2))

        self.assertTrue(game.redo_move())
        self.assertEqual(game.board[4][3], EMPTY)
        self.assertEqual(game.board[3][2], PLAYER_1)
        self.assertEqual(game.zobrist_hash, game.board_hash())


class TestZobristAndTT(unittest.TestCase):
    def test_zobrist_distinguishes_side_to_move(self):
        game = FiancoGame()
        h1 = game.zobrist_hash
        game.switch_player()
        h2 = game.zobrist_hash
        self.assertNotEqual(h1, h2)
        self.assertEqual(h2, game.board_hash())

    def test_mate_score_ply_normalization(self):
        for ply in (1, 3, 7):
            win_score = WIN_SCORE - ply
            stored = score_to_tt(win_score, ply)
            self.assertEqual(score_from_tt(stored, ply), win_score)
            self.assertEqual(score_from_tt(stored, ply + 2), WIN_SCORE - (ply + 2))

            loss_score = -(WIN_SCORE - ply)
            stored_loss = score_to_tt(loss_score, ply)
            self.assertEqual(score_from_tt(stored_loss, ply), loss_score)

    def test_transposition_table_bounded_eviction(self):
        tt = TranspositionTable(max_size=3)
        for i in range(5):
            tt.store(i, depth=2, score=i * 10, flag=EXACT)
        self.assertEqual(len(tt), 3)
        # Depth-preferred replacement should not overwrite deeper entry with shallow bound
        tt.store(4, depth=5, score=99, flag=EXACT)
        tt.store(4, depth=2, score=11, flag=LOWERBOUND)
        self.assertEqual(tt.lookup(4).depth, 5)


class TestSymbolicAI(unittest.TestCase):
    def test_evaluation_is_strictly_symmetric(self):
        game = FiancoGame()
        self.assertEqual(game.evaluate_board(), 0)

        # Build an asymmetric position and verify vertical mirror + color swap negates score
        game.board = empty_board()
        game.board[2][3] = PLAYER_1
        game.board[5][6] = PLAYER_1
        game.board[6][5] = PLAYER_1
        game.board[1][1] = PLAYER_2
        game.board[4][7] = PLAYER_2
        score1 = game.evaluate_board()

        mirrored = empty_board()
        for r in range(BOARD_SIZE):
            for c in range(BOARD_SIZE):
                cell = game.board[r][c]
                if cell != EMPTY:
                    mirrored[BOARD_SIZE - 1 - r][c] = 3 - cell
        game.board = mirrored
        score2 = game.evaluate_board()
        self.assertEqual(score1, -score2)

    def test_ai_finds_immediate_winning_move(self):
        game = FiancoGame()
        game.board = empty_board()
        game.board[1][4] = PLAYER_1  # 1 step from winning!
        game.board[6][2] = PLAYER_1
        game.board[3][6] = PLAYER_2
        game.board[2][1] = PLAYER_2
        game.current_player = PLAYER_1
        game.sync_hash()

        best = game.iterative_deepening(max_depth=4, max_time=1.0)
        self.assertEqual(best, ((1, 4), (0, 4)))
        self.assertIsInstance(game.board, list)  # Never mutated into numpy ndarray!

    def test_ai_blocks_opponent_immediate_win(self):
        game = FiancoGame()
        game.board = empty_board()
        # White threatens to win next turn via (7, 4) -> (8, 4).
        # Occupy (6, 5) so Black at (8, 3) cannot capture (7, 4) and must slide to (8, 4) to block.
        game.board[7][4] = PLAYER_2
        game.board[6][5] = PLAYER_2
        game.board[2][0] = PLAYER_2
        game.board[8][3] = PLAYER_1
        game.board[6][1] = PLAYER_1
        game.current_player = PLAYER_1
        game.sync_hash()

        best = game.iterative_deepening(max_depth=4, max_time=1.0)
        self.assertEqual(best, ((8, 3), (8, 4)))

    def test_ai_preserves_board_and_hash_after_timeout(self):
        game = FiancoGame()
        snapshot = [row[:] for row in game.board]
        expected_hash = game.zobrist_hash

        move = game.iterative_deepening(max_depth=12, max_time=0.15)
        self.assertIsNotNone(move)
        self.assertTrue(game.is_legal_move(move[0], move[1]))
        self.assertEqual(game.board, snapshot)
        self.assertEqual(game.zobrist_hash, expected_hash)
        self.assertEqual(game.current_player, PLAYER_1)
        self.assertIsNotNone(game.last_search_stats)
        self.assertGreaterEqual(game.last_search_stats.depth, 2)


if __name__ == "__main__":
    unittest.main()
