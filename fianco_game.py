from transposition_table import TranspositionTable
import pygame
import sys
import random
from typing import List, Tuple, Optional
import time
import logging
import re
from settings import *
import numpy as np

logging.basicConfig(level=logging.DEBUG)


class FiancoGame:
    def __init__(self):
        self.board = [
            [2, 2, 2, 2, 2, 2, 2, 2, 2],
            [0, 2, 0, 0, 0, 0, 0, 2, 0],
            [0, 0, 2, 0, 0, 0, 2, 0, 0],
            [0, 0, 0, 2, 0, 2, 0, 0, 0],
            [0, 0, 0, 0, 0, 0, 0, 0, 0],
            [0, 0, 0, 1, 0, 1, 0, 0, 0],
            [0, 0, 1, 0, 0, 0, 1, 0, 0],
            [0, 1, 0, 0, 0, 0, 0, 1, 0],
            [1, 1, 1, 1, 1, 1, 1, 1, 1]
        ]
        self.current_player = 1
        self.selected_piece = None
        self.valid_moves = []
        self.game_over = False
        self.winner = None
        self.move_log = []
        self.redo_log = []
        self.tt = TranspositionTable()  # Initialize the transposition table

    def switch_player(self):
        self.current_player = 3 - self.current_player

    def is_valid_move(self, start: Tuple[int, int], end: Tuple[int, int]) -> bool:
        if self.board[end[0]][end[1]] != 0:
            return False

        dx, dy = end[0] - start[0], end[1] - start[1]

        # Allow only forward or sideways movement
        if self.current_player == 1:
            return (dx == -1 and dy == 0) or (dx == 0 and abs(dy) == 1)
        else:
            return (dx == 1 and dy == 0) or (dx == 0 and abs(dy) == 1)

    def is_valid_capture(self, start: Tuple[int, int], end: Tuple[int, int]) -> bool:
        if self.board[end[0]][end[1]] != 0:
            return False

        dx, dy = end[0] - start[0], end[1] - start[1]
        mid_x, mid_y = start[0] + dx // 2, start[1] + dy // 2

        # Check if the move is forward (not backward)
        if (self.current_player == 1 and dx >= 0) or (self.current_player == 2 and dx <= 0):
            return False

        if abs(dx) != 2 or abs(dy) != 2:
            return False

        if self.board[mid_x][mid_y] == 3 - self.current_player:
            return True

        return False

    def get_all_capture_moves(self) -> List[Tuple[Tuple[int, int], Tuple[int, int]]]:
        captures = []
        for i in range(BOARD_SIZE):
            for j in range(BOARD_SIZE):
                if self.board[i][j] == self.current_player:
                    # Check only forward diagonal captures
                    if self.current_player == 1:
                        directions = [(-2, -2), (-2, 2)]  # Up-left, Up-right
                    else:
                        directions = [(2, -2), (2, 2)]  # Down-left, Down-right

                    for dx, dy in directions:
                        new_x, new_y = i + dx, j + dy
                        if 0 <= new_x < BOARD_SIZE and 0 <= new_y < BOARD_SIZE:
                            if self.is_valid_capture((i, j), (new_x, new_y)):
                                captures.append(((i, j), (new_x, new_y)))
        return captures

    def get_valid_moves(self, x: int, y: int) -> List[Tuple[int, int]]:
        all_captures = self.get_all_capture_moves()
        if all_captures:
            return [move for start, move in all_captures if start == (x, y)]

        moves = []
        # Check for regular moves (forward and sideways only)
        if self.current_player == 1:
            directions = [(-1, 0), (0, -1), (0, 1)]  # Up, Left, Right
        else:
            directions = [(1, 0), (0, -1), (0, 1)]  # Down, Left, Right

        for dx, dy in directions:
            new_x, new_y = x + dx, y + dy
            if 0 <= new_x < BOARD_SIZE and 0 <= new_y < BOARD_SIZE:
                if self.is_valid_move((x, y), (new_x, new_y)):
                    moves.append((new_x, new_y))

        return moves

    def check_win_condition(self) -> Optional[int]:
        # Check if any player has reached the opposite side
        if any(self.board[0][i] == 1 for i in range(BOARD_SIZE)):
            return 1
        if any(self.board[BOARD_SIZE - 1][i] == 2 for i in range(BOARD_SIZE)):
            return 2

        # Check if either player has no pieces left
        player1_pieces = sum(row.count(1) for row in self.board)
        player2_pieces = sum(row.count(2) for row in self.board)

        if player1_pieces == 0:
            return 2
        if player2_pieces == 0:
            return 1

        # Check if current player has any valid movs
        current_player_moves = self.get_all_valid_moves()
        if not current_player_moves:
            return 3 - self.current_player

        return None  # No winner yet (because we don't have awinner yet, check the debug again,)

    def make_move(self, start: Tuple[int, int], end: Tuple[int, int]):
        self.board[end[0]][end[1]] = self.board[start[0]][start[1]]
        self.board[start[0]][start[1]] = 0

        if abs(end[0] - start[0]) == 2:  # Capture move
            mid_x, mid_y = (start[0] + end[0]) // 2, (start[1] + end[1]) // 2
            self.board[mid_x][mid_y] = 0
            move_str = f"Player {self.current_player}: {chr(start[1] + 65)}{BOARD_SIZE - start[0]} captures {chr(end[1] + 65)}{BOARD_SIZE - end[0]}"
        else:
            move_str = f"Player {self.current_player}: {chr(start[1] + 65)}{BOARD_SIZE - start[0]} to {chr(end[1] + 65)}{BOARD_SIZE - end[0]}"

        self.move_log.append(move_str)
        self.redo_log.clear()

        logging.debug(f"Move made: {move_str}")
        logging.debug(f"Board state after move:\n{self.board_to_string()}")

        self.switch_player()

        # Check for win condition after the move is made and player is switched
        winner = self.check_win_condition()
        if winner is not None:
            self.game_over = True
            self.winner = winner
            logging.info(f"Player {winner} wins after move: {move_str}")

    def board_to_string(self) -> str:
        return "\n".join(" ".join(str(cell) for cell in row) for row in self.board)

    def undo_move(self):
        if not self.move_log:
            return

        last_move = self.move_log.pop()
        self.redo_log.append(last_move)

        # Parse the move string using regex
        match = re.match(r"Player \d+: ([A-I]\d) (captures|to) ([A-I]\d)", last_move)
        if not match:
            logging.error(f"Unexpected move format: {last_move}")
            return

        start, action, end = match.groups()

        try:
            # Validate start and end coordinates
            if len(start) != 2 or len(end) != 2 or not start[1].isdigit() or not end[1].isdigit():
                logging.error(f"Invalid move coordinates: {start}, {end}")
                return

            start = (BOARD_SIZE - int(start[1]), ord(start[0]) - 65)
            end = (BOARD_SIZE - int(end[1]), ord(end[0]) - 65)
        except Exception as e:
            logging.error(f"Error parsing move: {last_move}, {e}")
            return

        # Undo the move
        self.board[start[0]][start[1]] = self.board[end[0]][end[1]]
        self.board[end[0]][end[1]] = 0

        # If it was a capture, restore the captured piece
        # if action == "captures":
        # print(action)
        if "capture" in action:
            mid_x, mid_y = (start[0] + end[0]) // 2, (start[1] + end[1]) // 2
            self.board[mid_x][mid_y] = self.current_player

        self.switch_player()
        self.game_over = False
        self.winner = None

    def redo_move(self):
        if not self.redo_log:
            return

        next_move = self.redo_log.pop()
        self.move_log.append(next_move)

        # Parse the move string using regex
        match = re.match(r"Player \d+: ([A-I]\d) (captures|to) ([A-I]\d)", next_move)
        if not match:
            logging.error(f"Unexpected move format: {next_move}")
            return

        start, action, end = match.groups()

        try:
            # Validate start and end coordinates
            if len(start) != 2 or len(end) != 2 or not start[1].isdigit() or not end[1].isdigit():
                logging.error(f"Invalid move coordinates: {start}, {end}")
                return

            start = (BOARD_SIZE - int(start[1]), ord(start[0]) - 65)
            end = (BOARD_SIZE - int(end[1]), ord(end[0]) - 65)
        except Exception as e:
            logging.error(f"Error parsing move: {next_move}, {e}")
            return

        # Redo the move
        self.board[end[0]][end[1]] = self.board[start[0]][start[1]]
        self.board[start[0]][start[1]] = 0

        # If it was a capture, remove the captured piece
        if action == "captures":
            mid_x, mid_y = (start[0] + end[0]) // 2, (start[1] + end[1]) // 2
            self.board[mid_x][mid_y] = 0

        self.switch_player()
        self.check_game_over()

    def check_game_over(self):
        # Check if any player has reached the opposite side
        player1_won = any(self.board[0][i] == 1 for i in range(BOARD_SIZE))
        player2_won = any(self.board[BOARD_SIZE - 1][i] == 2 for i in range(BOARD_SIZE))

        if player1_won:
            self.game_over = True
            self.winner = 1
            logging.info(f"Player 1 won by reaching the opposite side. Board state: {self.board}")
            return
        elif player2_won:
            self.game_over = True
            self.winner = 2
            logging.info(f"Player 2 won by reaching the opposite side. Board state: {self.board}")
            return

        # Check if current player has any valid moves
        current_player_moves = self.get_all_valid_moves()
        if not current_player_moves:
            self.game_over = True
            self.winner = 3 - self.current_player
            logging.info(
                f"Player {3 - self.current_player} won because Player {self.current_player} has no valid moves. Board state: {self.board}")
            return

        # Check if either player has no pieces left
        player1_pieces = sum(row.count(1) for row in self.board)
        player2_pieces = sum(row.count(2) for row in self.board)

        if player1_pieces == 0:
            self.game_over = True
            self.winner = 2
            logging.info("Player 2 won because Player 1 has no pieces left.")
        elif player2_pieces == 0:
            self.game_over = True
            self.winner = 1
            logging.info("Player 1 won because Player 2 has no pieces left.")

    def evaluate_board(self):
        white_score = 0
        black_score = 0

        winner = self.check_win_condition()
        if winner == 1:
            return 1000000
        elif winner == 2:
            return -1000000

        # convert the board to a numpy array for easier & faster manipulation
        self.board = np.array(self.board)

        white_pieces = np.sum(self.board == 1)
        black_pieces = np.sum(self.board == 2)
        score_diff = (white_pieces - black_pieces) * 100

        black_position_value_map = [
            [0, 0, 0, 0, 0, 0, 0, 0, 0],
            [2, 2, 2, 2, 2, 2, 2, 2, 2],
            [4, 4, 4, 4, 4, 4, 4, 4, 4],
            [6, 6, 6, 6, 6, 6, 6, 6, 6],
            [8, 8, 8, 8, 8, 8, 8, 8, 8],
            [10, 10, 10, 10, 10, 10, 10, 10, 10],
            [12, 12, 12, 12, 12, 12, 12, 12, 12],
            [14, 14, 14, 14, 14, 14, 14, 14, 14],
            [16, 16, 16, 16, 16, 16, 16, 16, 16]
        ]
        white_position_value_map = black_position_value_map[::-1]

        white_score += np.where(self.board == 1, white_position_value_map, 0).sum()
        black_score += np.where(self.board == 2, black_position_value_map, 0).sum()

        # Penalizing for opponent's stones in your half
        opponent_in_white_half = (np.sum(self.board[5:9, :] == 2)) * 5  # Black stones in white's half
        opponent_in_black_half = np.sum(self.board[0:5, :] == 1) * 5  # White stones in black's half
        white_score -= opponent_in_white_half
        black_score -= opponent_in_black_half

        # Encourage going for gaps

        total_score = (white_score - black_score) + score_diff

        # Add randomness factor to total_score
        if RANDOMNESS:
            total_score += random.randint(-RANDOMNESS_FACTOR, RANDOMNESS_FACTOR)

        return total_score

    def board_hash(self) -> int:
        return hash(tuple(tuple(row) for row in self.board))

    def get_all_valid_moves(self) -> List[Tuple[Tuple[int, int], Tuple[int, int]]]:
        captures = self.get_all_capture_moves()
        if captures:
            return captures

        all_moves = []
        for i in range(BOARD_SIZE):
            for j in range(BOARD_SIZE):
                if self.board[i][j] == self.current_player:
                    moves = self.get_valid_moves(i, j)
                    all_moves.extend([((i, j), move) for move in moves])
        return all_moves

    def negamax(self, depth: int, alpha: int, beta: int, color: int, start_time: float, max_time: float) -> Optional[
        int]:
        # Check time limit
        if time.time() - start_time > max_time:
            return None  # Indicatte that time limit was reached

        alpha_orig = alpha
        board_hash = self.board_hash()
        tt_entry = self.tt.lookup(board_hash)

        if tt_entry is not None:
            tt_depth, tt_score, tt_flag = tt_entry
            if tt_depth >= depth:
                if tt_flag == "EXACT":
                    return tt_score
                elif tt_flag == "LOWERBOUND":
                    alpha = max(alpha, tt_score)
                elif tt_flag == "UPPERBOUND":
                    beta = min(beta, tt_score)
                if alpha >= beta:
                    return tt_score

        if depth == 0:
            return color * self.evaluate_board()

        max_score = -float('inf')
        moves = self.get_all_valid_moves()

        if not moves:
            return color * self.evaluate_board()

        for start, end in moves:
            # Make move
            original_board = [row[:] for row in self.board]
            original_player = self.current_player
            self.board[end[0]][end[1]] = self.board[start[0]][start[1]]
            self.board[start[0]][start[1]] = 0
            if abs(end[0] - start[0]) == 2:  # Capture move
                mid_x, mid_y = (start[0] + end[0]) // 2, (start[1] + end[1]) // 2
                self.board[mid_x][mid_y] = 0
            self.switch_player()

            # Recursive call
            score = self.negamax(depth - 1, -beta, -alpha, -color, start_time, max_time)
            if score is None:  # Time limit reached
                return None

            score = -score

            # Undo move
            self.board = original_board
            self.current_player = original_player

            max_score = max(max_score, score)
            alpha = max(alpha, score)
            if alpha >= beta:  # Pruningg
                break

        # Store the result in the transposition table
        if max_score <= alpha_orig:
            flag = "UPPERBOUND"
        elif max_score >= beta:
            flag = "LOWERBOUND"
        else:
            flag = "EXACT"
        self.tt.store(board_hash, depth, max_score, flag)

        return max_score

    def iterative_deepening(self, max_depth: int, max_time: float) -> Optional[Tuple[Tuple[int, int], Tuple[int, int]]]:
        start_time = time.time()
        best_move = None
        color = 1 if self.current_player == 1 else -1

        for depth in range(1, max_depth + 1):
            current_best_move = None
            best_score = -float('inf')

            moves = self.get_all_valid_moves()
            if not moves:
                logging.warning(f"No valid moves found for player {self.current_player}")
                break

            for start, end in moves:
                # Check if time limit is reached
                if time.time() - start_time > max_time:
                    logging.info(f"Time limit reached at depth {depth}")
                    return best_move

                # Make move
                original_board = [row[:] for row in self.board]
                original_player = self.current_player
                self.board[end[0]][end[1]] = self.board[start[0]][start[1]]
                self.board[start[0]][start[1]] = 0
                if abs(end[0] - start[0]) == 2:  # Capture move
                    mid_x, mid_y = (start[0] + end[0]) // 2, (start[1] + end[1]) // 2
                    self.board[mid_x][mid_y] = 0
                self.switch_player()

                # Evaluate move
                score = self.negamax(depth - 1, -float('inf'), float('inf'), -color, start_time, max_time)

                # Undo move
                self.board = original_board
                self.current_player = original_player

                if score is None:  # Time limit reached
                    logging.info(f"Time limit reached during search at depth {depth}")
                    return best_move

                score = -score

                if score > best_score:
                    best_score = score
                    current_best_move = (start, end)

            best_move = current_best_move

        if best_move is None:
            logging.error(f"AI failed to find a move. Current board state: {self.board}")

        return best_move
