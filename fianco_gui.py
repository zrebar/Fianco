import pygame
import sys
import random
from typing import List, Tuple, Optional
import time
import logging
import re
from fianco_game import FiancoGame

logging.basicConfig(level=logging.DEBUG)

from settings import *

# Initialize Pygame
pygame.init()
screen = pygame.display.set_mode((WINDOW_SIZE + LOG_WIDTH, WINDOW_SIZE))
pygame.display.set_caption("Fianco")
font = pygame.font.Font(None, 24)


class FiancoGUI:
    def __init__(self):
        self.game = FiancoGame()
        self.ai_mode = "Manual vs Manual"
        self.ai_player = 2
        self.ai_thinking = False



    def draw_board(self):
        screen.fill(WHITE)
        for i in range(BOARD_SIZE):
            for j in range(BOARD_SIZE):
                rect = pygame.Rect(j * SQUARE_SIZE + BOARD_OFFSET, i * SQUARE_SIZE + BOARD_OFFSET, SQUARE_SIZE,
                                   SQUARE_SIZE)
                color = WHITE if (i + j) % 2 == 0 else GRAY
                pygame.draw.rect(screen, color, rect)
                if self.game.board[i][j] == 1:
                    pygame.draw.circle(screen, BLACK, rect.center, SQUARE_SIZE // 2 - 5)
                elif self.game.board[i][j] == 2:
                    pygame.draw.circle(screen, WHITE, rect.center, SQUARE_SIZE // 2 - 5)
                    pygame.draw.circle(screen, BLACK, rect.center, SQUARE_SIZE // 2 - 5, 2)

        # Draw labels
        for i in range(BOARD_SIZE):
            # Draw row labels (numbers)
            label = font.render(str(BOARD_SIZE - i), True, BLACK)
            screen.blit(label, (BOARD_OFFSET - 30, i * SQUARE_SIZE + BOARD_OFFSET + SQUARE_SIZE // 2 - 10))

            # Draw column labels (letters)
            label = font.render(chr(65 + i), True, BLACK)
            screen.blit(label, (
            i * SQUARE_SIZE + BOARD_OFFSET + SQUARE_SIZE // 2 - 5, BOARD_OFFSET + BOARD_SIZE * SQUARE_SIZE + 10))

        # Highlight valid moves
        if self.game.selected_piece:
            for move in self.game.valid_moves:
                rect = pygame.Rect(move[1] * SQUARE_SIZE + BOARD_OFFSET, move[0] * SQUARE_SIZE + BOARD_OFFSET,
                                   SQUARE_SIZE, SQUARE_SIZE)
                pygame.draw.rect(screen, YELLOW, rect, 3)

        # Draw log section
        log_rect = pygame.Rect(WINDOW_SIZE, 0, LOG_WIDTH, WINDOW_SIZE)
        pygame.draw.rect(screen, LIGHT_BLUE, log_rect)

        # Draw move logg
        log_offset = 10
        for i, move in enumerate(self.game.move_log[-20:]):  # Show last 20 moves
            log_text = font.render(move, True, BLACK)
            screen.blit(log_text, (WINDOW_SIZE + 10, log_offset + i * 25))

        # Draw buttons
        undo_button = pygame.Rect(WINDOW_SIZE + BUTTON_MARGIN, WINDOW_SIZE - 2 * (BUTTON_HEIGHT + BUTTON_MARGIN),
                                  BUTTON_WIDTH, BUTTON_HEIGHT)
        redo_button = pygame.Rect(WINDOW_SIZE + BUTTON_MARGIN, WINDOW_SIZE - (BUTTON_HEIGHT + BUTTON_MARGIN),
                                  BUTTON_WIDTH, BUTTON_HEIGHT)

        pygame.draw.rect(screen, GRAY, undo_button)
        pygame.draw.rect(screen, GRAY, redo_button)

        undo_text = font.render("Undo", True, BLACK)
        redo_text = font.render("Redo", True, BLACK)

        screen.blit(undo_text, (
        undo_button.centerx - undo_text.get_width() // 2, undo_button.centery - undo_text.get_height() // 2))
        screen.blit(redo_text, (
        redo_button.centerx - redo_text.get_width() // 2, redo_button.centery - redo_text.get_height() // 2))

        # Draw current player indicator
        player_text = font.render(f"Current Player: {'Black' if self.game.current_player == 1 else 'White'}", True,
                                  BLACK)
        screen.blit(player_text, (WINDOW_SIZE + 10, WINDOW_SIZE - 3 * (BUTTON_HEIGHT + BUTTON_MARGIN)))

        # Draw mode selection buttons
        modes = ["Manual vs Manual", "Manual vs AI", "AI vs AI"]
        for i, mode in enumerate(modes):
            button = pygame.Rect(WINDOW_SIZE + BUTTON_MARGIN - 200, i * (BUTTON_HEIGHT + BUTTON_MARGIN), BUTTON_WIDTH,
                                 BUTTON_HEIGHT)
            color = GREEN if self.ai_mode == mode else GRAY
            pygame.draw.rect(screen, color, button)
            text = font.render(mode, True, BLACK)
            screen.blit(text, (button.centerx - text.get_width() // 2, button.centery - text.get_height() // 2))

        # Draw current mode
        mode_text = font.render(f"Current Mode: {self.ai_mode}", True, BLACK)
        screen.blit(mode_text, (WINDOW_SIZE + 10 - 300, 3 * (BUTTON_HEIGHT + BUTTON_MARGIN)))

        pygame.display.flip()

    def handle_click(self, pos):
        x, y = pos
        board_x = (x - BOARD_OFFSET) // SQUARE_SIZE
        board_y = (y - BOARD_OFFSET) // SQUARE_SIZE

        if 0 <= board_x < BOARD_SIZE and 0 <= board_y < BOARD_SIZE:
            all_captures = self.game.get_all_capture_moves()

            if all_captures:
                # If there are capture moves, only allow those
                if self.game.selected_piece:
                    if (board_y, board_x) in [move for start, move in all_captures if
                                              start == self.game.selected_piece]:
                        self.game.make_move(self.game.selected_piece, (board_y, board_x))
                        self.game.selected_piece = None
                        self.game.valid_moves = []
                    else:
                        self.game.selected_piece = None
                        self.game.valid_moves = []
                elif self.game.board[board_y][board_x] == self.game.current_player:
                    self.game.selected_piece = (board_y, board_x)
                    self.game.valid_moves = [move for start, move in all_captures if start == (board_y, board_x)]
            else:
                # If no capture moves, proceed with regular moves
                if self.game.selected_piece:
                    if (board_y, board_x) in self.game.valid_moves:
                        self.game.make_move(self.game.selected_piece, (board_y, board_x))
                        self.game.selected_piece = None
                        self.game.valid_moves = []
                    else:
                        self.game.selected_piece = None
                        self.game.valid_moves = []
                elif self.game.board[board_y][board_x] == self.game.current_player:
                    self.game.selected_piece = (board_y, board_x)
                    self.game.valid_moves = self.game.get_valid_moves(board_y, board_x)

        # Check for button clicks
        undo_button = pygame.Rect(WINDOW_SIZE + BUTTON_MARGIN, WINDOW_SIZE - 2 * (BUTTON_HEIGHT + BUTTON_MARGIN),
                                  BUTTON_WIDTH, BUTTON_HEIGHT)
        redo_button = pygame.Rect(WINDOW_SIZE + BUTTON_MARGIN, WINDOW_SIZE - (BUTTON_HEIGHT + BUTTON_MARGIN),
                                  BUTTON_WIDTH, BUTTON_HEIGHT)

        if undo_button.collidepoint(pos):
            self.game.undo_move()
        elif redo_button.collidepoint(pos):
            self.game.redo_move()

        modes = ["Manual vs Manual", "Manual vs AI", "AI vs AI"]
        for i, mode in enumerate(modes):
            button = pygame.Rect(WINDOW_SIZE + BUTTON_MARGIN - 200, i * (BUTTON_HEIGHT + BUTTON_MARGIN),
                                 BUTTON_WIDTH, BUTTON_HEIGHT)
            if button.collidepoint(pos):
                self.ai_mode = mode
                break

    def ai_move(self):
        self.ai_thinking = True
        self.draw_board()  # Redraw to show "AI thinking" indicator
        start_time = time.time()
        move = self.game.iterative_deepening(max_depth=AI_MAX_DEPTH, max_time=AI_MAX_TIME)
        end_time = time.time()
        print(f"AI move took {end_time - start_time:.2f} seconds")
        if move:
            self.game.make_move(move[0], move[1])
        else:
            print("AI couldn't find a valid move!")
        self.ai_thinking = False

    def run(self):
        clock = pygame.time.Clock()
        running = True
        move_count = 0
        while running:
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.MOUSEBUTTONDOWN:
                    if event.button == 1:  # Left mouse button
                        self.handle_click(event.pos)
                elif event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_m:
                        # Toggle game mode
                        if self.ai_mode == "Manual vs Manual":
                            self.ai_mode = "Manual vs AI"
                        elif self.ai_mode == "Manual vs AI":
                            self.ai_mode = "AI vs AI"
                        else:
                            self.ai_mode = "Manual vs Manual"
                    elif event.key == pygame.K_a:
                        # Toggle AI player
                        self.ai_player = 3 - self.ai_player

            if not self.game.game_over:
                if self.ai_mode == "AI vs AI" or (
                        self.ai_mode == "Manual vs AI" and self.game.current_player == self.ai_player):
                    self.ai_move()
                    move_count += 1
                    logging.info(f"Move {move_count} completed. Current player: {self.game.current_player}")

            self.draw_board()
            if self.game.game_over:
                winner_text = f"Player {self.game.winner} wins!"
                logging.info(winner_text)
                text_surface = font.render(winner_text, True, BLACK)
                screen.blit(text_surface, (WINDOW_SIZE // 2 - text_surface.get_width() // 2, 20))
                pygame.display.flip()
                pygame.time.wait(5000)  # Wait for 5 seconds before closing
                running = False

            clock.tick(60)

        pygame.quit()
        sys.exit()
