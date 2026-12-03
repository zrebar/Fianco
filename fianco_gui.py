"""Modern Pygame graphical interface for Fianco with live Symbolic AI telemetry."""

from dataclasses import dataclass
import logging
import os
from pathlib import Path
import sys
import threading
import time
from typing import Dict, List, Optional, Tuple

import pygame

from fianco_game import FiancoGame, SearchStats
from settings import (
    ACCENT_AMBER,
    ACCENT_BLUE,
    AI_MAX_DEPTH,
    AI_MAX_TIME,
    AI_TIME_OPTIONS,
    BG_COLOR,
    BLACK_PIECE,
    BLACK_PIECE_BORDER,
    BLACK_PIECE_HIGHLIGHT,
    BOARD_FRAME_COLOR,
    BOARD_OFFSET_X,
    BOARD_OFFSET_Y,
    BOARD_PANEL_WIDTH,
    BOARD_PIXEL_SIZE,
    BOARD_SIZE,
    BUTTON_ACTIVE,
    BUTTON_ACTIVE_TEXT,
    BUTTON_BG,
    BUTTON_DANGER,
    BUTTON_DISABLED,
    BUTTON_HOVER,
    CAPTURE_MOVE_COLOR,
    CARD_BG,
    CARD_BORDER,
    DARK_SQUARE,
    GRID_LINE_COLOR,
    LAST_MOVE_COLOR,
    LIGHT_SQUARE,
    MANDATORY_CAPTURE_RING,
    PLAYER_1,
    PLAYER_2,
    SELECTED_COLOR,
    SIDEBAR_BG,
    SIDEBAR_WIDTH,
    SQUARE_SIZE,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    VALID_MOVE_COLOR,
    WHITE_PIECE,
    WHITE_PIECE_BORDER,
    WHITE_PIECE_HIGHLIGHT,
    WINDOW_HEIGHT,
    WINDOW_WIDTH,
)
from transposition_table import MATE_THRESHOLD, Move

logger = logging.getLogger(__name__)

MODE_HUMAN_VS_HUMAN = "Human vs Human"
MODE_HUMAN_VS_AI = "Human vs AI"
MODE_AI_VS_AI = "AI vs AI"
MODES = [MODE_HUMAN_VS_HUMAN, MODE_HUMAN_VS_AI, MODE_AI_VS_AI]


@dataclass
class _PendingAIResult:
    generation: int
    move: Optional[Move]
    stats: Optional[SearchStats]


APP_ID = "io.github.zrebar.Fianco"


def _load_window_icon() -> Optional[pygame.Surface]:
    """Load the bundled application icon for source, PyInstaller, Flatpak, and Snap runs."""
    base_dir = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    icon_path = base_dir / "assets" / "fianco-icon.png"
    if not icon_path.is_file():
        return None
    try:
        return pygame.image.load(str(icon_path))
    except pygame.error:
        logger.debug("Could not load window icon from %s", icon_path, exc_info=True)
        return None


class FiancoGUI:
    """Interactive Pygame GUI for Fianco with threaded AI search and telemetry."""

    def __init__(self, initial_mode: str = MODE_HUMAN_VS_AI):
        os.environ.setdefault("SDL_VIDEO_X11_WMCLASS", APP_ID)
        pygame.init()
        icon = _load_window_icon()
        if icon is not None:
            pygame.display.set_icon(icon)
        self.screen = pygame.display.set_mode((WINDOW_WIDTH, WINDOW_HEIGHT))
        pygame.display.set_caption("Fianco — Classical Symbolic AI")

        self.font_title = pygame.font.SysFont("dejavusans", 26, bold=True)
        self.font_heading = pygame.font.SysFont("dejavusans", 16, bold=True)
        self.font_body = pygame.font.SysFont("dejavusans", 16)
        self.font_small = pygame.font.SysFont("dejavusans", 14)
        self.font_mono = pygame.font.SysFont("dejavusansmono", 14)
        self.font_coord = pygame.font.SysFont("dejavusans", 17, bold=True)
        self.font_banner = pygame.font.SysFont("dejavusans", 28, bold=True)

        self.game = FiancoGame()
        self.ai_mode: str = initial_mode if initial_mode in MODES else MODE_HUMAN_VS_AI
        self.ai_player: int = PLAYER_2
        self.ai_max_time: float = AI_MAX_TIME
        self.ai_paused: bool = False

        # Background AI thread state
        self._ai_thinking: bool = False
        self._search_generation: int = 0
        self._active_clone: Optional[FiancoGame] = None
        self._pending_result: Optional[_PendingAIResult] = None
        self._result_lock = threading.Lock()
        self._ai_start_time: float = 0.0

        # Precomputed sidebar button rects
        self._buttons: Dict[str, pygame.Rect] = {}
        self._time_buttons: Dict[float, pygame.Rect] = {}
        self._mode_buttons: Dict[str, pygame.Rect] = {}
        self._build_layout()

    def _build_layout(self) -> None:
        """Compute static button rectangles inside the right sidebar."""
        sx = BOARD_PANEL_WIDTH + 16
        sw = SIDEBAR_WIDTH - 32

        # Mode buttons (inside Mode card, y ~ 152)
        mode_y = 160
        for i, mode in enumerate(MODES):
            self._mode_buttons[mode] = pygame.Rect(sx + 10, mode_y + i * 34, sw - 20, 28)

        # AI Control buttons (inside AI Settings card, y = 274)
        self._buttons["toggle_ai_side"] = pygame.Rect(sx + 10, 302, (sw - 28) // 2, 28)
        self._buttons["toggle_pause"] = pygame.Rect(
            sx + 18 + (sw - 28) // 2, 302, (sw - 28) // 2, 28
        )

        # Time budget selector pills
        pill_y = 338
        pill_gap = 6
        pill_w = (sw - 20 - pill_gap * (len(AI_TIME_OPTIONS) - 1)) // len(AI_TIME_OPTIONS)
        for i, t_val in enumerate(AI_TIME_OPTIONS):
            self._time_buttons[t_val] = pygame.Rect(
                sx + 10 + i * (pill_w + pill_gap), pill_y, pill_w, 26
            )

        # Bottom action buttons (Undo, Redo, New Game)
        action_y = WINDOW_HEIGHT - 72
        btn_gap = 8
        btn_w = (sw - 2 * btn_gap) // 3
        self._buttons["undo"] = pygame.Rect(sx, action_y, btn_w, 34)
        self._buttons["redo"] = pygame.Rect(sx + btn_w + btn_gap, action_y, btn_w, 34)
        self._buttons["reset"] = pygame.Rect(sx + 2 * (btn_w + btn_gap), action_y, btn_w, 34)

    # ------------------------------------------------------------------
    # AI Thread Management
    # ------------------------------------------------------------------

    def _is_ai_turn(self) -> bool:
        if self.game.game_over:
            return False
        if self.ai_mode == MODE_AI_VS_AI:
            return not self.ai_paused
        if self.ai_mode == MODE_HUMAN_VS_AI:
            return self.game.current_player == self.ai_player
        return False

    def _cancel_ai_search(self) -> None:
        """Cancel any in-flight AI search and invalidate its pending result."""
        self._search_generation += 1
        if self._active_clone is not None:
            self._active_clone.cancel_search()
            self._active_clone = None
        self._ai_thinking = False
        with self._result_lock:
            self._pending_result = None

    def _start_ai_search(self) -> None:
        """Launch AI iterative deepening search in a background worker thread."""
        if self._ai_thinking or self.game.game_over:
            return

        self._search_generation += 1
        gen = self._search_generation
        clone = self.game.clone_for_search()
        max_time = self.ai_max_time

        self._active_clone = clone
        self._ai_thinking = True
        self._ai_start_time = time.perf_counter()

        def worker() -> None:
            move = clone.iterative_deepening(max_depth=AI_MAX_DEPTH, max_time=max_time)
            with self._result_lock:
                self._pending_result = _PendingAIResult(
                    generation=gen,
                    move=move,
                    stats=clone.last_search_stats,
                )

        thread = threading.Thread(target=worker, daemon=True)
        thread.start()

    def _poll_ai_result(self) -> None:
        """Apply completed AI move on the main thread if generation still matches."""
        result: Optional[_PendingAIResult] = None
        with self._result_lock:
            if self._pending_result is not None:
                result = self._pending_result
                self._pending_result = None

        if result is None:
            return

        if result.generation != self._search_generation:
            return

        self._ai_thinking = False
        self._active_clone = None

        if result.move is not None and not self.game.game_over:
            self.game.last_search_stats = result.stats
            self.game.make_move(result.move[0], result.move[1])

    # ------------------------------------------------------------------
    # Rendering Helpers
    # ------------------------------------------------------------------

    def _draw_button(
        self,
        rect: pygame.Rect,
        label: str,
        mouse_pos: Tuple[int, int],
        active: bool = False,
        disabled: bool = False,
        danger: bool = False,
    ) -> None:
        if disabled:
            bg = BUTTON_DISABLED
            fg = TEXT_MUTED
        elif active:
            bg = BUTTON_ACTIVE
            fg = BUTTON_ACTIVE_TEXT
        elif danger:
            bg = (210, 80, 80) if rect.collidepoint(mouse_pos) else BUTTON_DANGER
            fg = TEXT_PRIMARY
        else:
            bg = BUTTON_HOVER if rect.collidepoint(mouse_pos) else BUTTON_BG
            fg = TEXT_PRIMARY

        pygame.draw.rect(self.screen, bg, rect, border_radius=6)
        if not active and not disabled:
            pygame.draw.rect(self.screen, CARD_BORDER, rect, 1, border_radius=6)

        text = self.font_small.render(label, True, fg)
        self.screen.blit(
            text,
            (rect.centerx - text.get_width() // 2, rect.centery - text.get_height() // 2),
        )

    def _draw_card(self, x: int, y: int, w: int, h: int, title: Optional[str] = None) -> None:
        rect = pygame.Rect(x, y, w, h)
        pygame.draw.rect(self.screen, CARD_BG, rect, border_radius=10)
        pygame.draw.rect(self.screen, CARD_BORDER, rect, 1, border_radius=10)
        if title:
            lbl = self.font_heading.render(title, True, TEXT_SECONDARY)
            self.screen.blit(lbl, (x + 12, y + 8))

    def _draw_stone(self, center: Tuple[int, int], player: int, radius: int) -> None:
        cx, cy = center
        # Soft drop shadow
        shadow_surf = pygame.Surface((radius * 2 + 8, radius * 2 + 8), pygame.SRCALPHA)
        pygame.draw.circle(shadow_surf, (0, 0, 0, 75), (radius + 4, radius + 6), radius)
        self.screen.blit(shadow_surf, (cx - radius - 4, cy - radius - 4))

        if player == PLAYER_1:
            pygame.draw.circle(self.screen, BLACK_PIECE, (cx, cy), radius)
            pygame.draw.circle(self.screen, BLACK_PIECE_BORDER, (cx, cy), radius, 2)
            # Subtle specular glint
            pygame.draw.circle(
                self.screen,
                BLACK_PIECE_HIGHLIGHT,
                (cx - radius // 3, cy - radius // 3),
                max(3, radius // 4),
            )
        else:
            pygame.draw.circle(self.screen, WHITE_PIECE, (cx, cy), radius)
            pygame.draw.circle(self.screen, WHITE_PIECE_BORDER, (cx, cy), radius, 2)
            pygame.draw.circle(
                self.screen,
                WHITE_PIECE_HIGHLIGHT,
                (cx - radius // 3, cy - radius // 3),
                max(3, radius // 4),
            )

    def _format_eval_score(self, stats: SearchStats) -> str:
        if stats.forced_move:
            return "Forced"
        score = stats.score
        if abs(score) >= MATE_THRESHOLD:
            plies = max(1, 100_000 - abs(score))
            return f"{'Win' if score > 0 else 'Loss'} in {plies}"
        return f"{score:+d}"

    def draw(self) -> None:
        """Render the complete board, pieces, highlights, sidebar, and overlays."""
        mouse_pos = pygame.mouse.get_pos()
        self.screen.fill(BG_COLOR)

        self._draw_board_panel()
        self._draw_sidebar(mouse_pos)

        if self.game.game_over:
            self._draw_game_over_banner()

        pygame.display.flip()

    def _draw_board_panel(self) -> None:
        # Outer wooden frame
        frame_pad = 10
        frame_rect = pygame.Rect(
            BOARD_OFFSET_X - frame_pad,
            BOARD_OFFSET_Y - frame_pad,
            BOARD_PIXEL_SIZE + 2 * frame_pad,
            BOARD_PIXEL_SIZE + 2 * frame_pad,
        )
        pygame.draw.rect(self.screen, BOARD_FRAME_COLOR, frame_rect, border_radius=10)

        # Precompute mandatory capture sources to guide human players
        captures = [] if self.game.game_over else self.game.get_all_capture_moves()
        capture_sources = {start for start, _ in captures}
        is_human_turn = not self._is_ai_turn() and not self.game.game_over

        # Draw squares
        for r in range(BOARD_SIZE):
            for c in range(BOARD_SIZE):
                sq_rect = pygame.Rect(
                    BOARD_OFFSET_X + c * SQUARE_SIZE,
                    BOARD_OFFSET_Y + r * SQUARE_SIZE,
                    SQUARE_SIZE,
                    SQUARE_SIZE,
                )
                color = LIGHT_SQUARE if (r + c) % 2 == 0 else DARK_SQUARE
                pygame.draw.rect(self.screen, color, sq_rect)
                pygame.draw.rect(self.screen, GRID_LINE_COLOR, sq_rect, 1)

        # Highlight last move squares
        if self.game.last_move is not None:
            for mr, mc in self.game.last_move:
                hl = pygame.Surface((SQUARE_SIZE, SQUARE_SIZE), pygame.SRCALPHA)
                hl.fill(LAST_MOVE_COLOR)
                self.screen.blit(
                    hl,
                    (BOARD_OFFSET_X + mc * SQUARE_SIZE, BOARD_OFFSET_Y + mr * SQUARE_SIZE),
                )

        # Highlight selected square
        if self.game.selected_piece is not None:
            sr, sc = self.game.selected_piece
            sel_rect = pygame.Rect(
                BOARD_OFFSET_X + sc * SQUARE_SIZE,
                BOARD_OFFSET_Y + sr * SQUARE_SIZE,
                SQUARE_SIZE,
                SQUARE_SIZE,
            )
            pygame.draw.rect(self.screen, SELECTED_COLOR, sel_rect, 4)

        # Draw pieces & mandatory capture indicators
        stone_radius = SQUARE_SIZE // 2 - 8
        for r in range(BOARD_SIZE):
            for c in range(BOARD_SIZE):
                cell = self.game.board[r][c]
                if cell == 0:
                    continue
                center = (
                    BOARD_OFFSET_X + c * SQUARE_SIZE + SQUARE_SIZE // 2,
                    BOARD_OFFSET_Y + r * SQUARE_SIZE + SQUARE_SIZE // 2,
                )
                self._draw_stone(center, cell, stone_radius)

                if is_human_turn and (r, c) in capture_sources:
                    pygame.draw.circle(
                        self.screen,
                        MANDATORY_CAPTURE_RING,
                        center,
                        stone_radius + 4,
                        3,
                    )

        # Draw valid move markers for the selected stone
        if self.game.selected_piece is not None:
            sr, _ = self.game.selected_piece
            for er, ec in self.game.valid_moves:
                center = (
                    BOARD_OFFSET_X + ec * SQUARE_SIZE + SQUARE_SIZE // 2,
                    BOARD_OFFSET_Y + er * SQUARE_SIZE + SQUARE_SIZE // 2,
                )
                is_capture = abs(er - sr) == 2
                if is_capture:
                    pygame.draw.circle(self.screen, CAPTURE_MOVE_COLOR, center, stone_radius - 6, 4)
                    pygame.draw.circle(self.screen, CAPTURE_MOVE_COLOR, center, 8)
                else:
                    pygame.draw.circle(self.screen, VALID_MOVE_COLOR, center, 10)

        # Draw rank (1-9) and file (A-I) labels
        for i in range(BOARD_SIZE):
            row_lbl = self.font_coord.render(str(BOARD_SIZE - i), True, TEXT_SECONDARY)
            self.screen.blit(
                row_lbl,
                (
                    BOARD_OFFSET_X - 28,
                    BOARD_OFFSET_Y + i * SQUARE_SIZE + SQUARE_SIZE // 2 - row_lbl.get_height() // 2,
                ),
            )
            col_lbl = self.font_coord.render(chr(ord("A") + i), True, TEXT_SECONDARY)
            self.screen.blit(
                col_lbl,
                (
                    BOARD_OFFSET_X + i * SQUARE_SIZE + SQUARE_SIZE // 2 - col_lbl.get_width() // 2,
                    BOARD_OFFSET_Y + BOARD_PIXEL_SIZE + 16,
                ),
            )

        # Subtle mandatory-capture top alert bar
        if is_human_turn and capture_sources:
            notice = self.font_heading.render(
                "Mandatory capture available (highlighted in amber)", True, ACCENT_AMBER
            )
            self.screen.blit(
                notice,
                (BOARD_OFFSET_X + (BOARD_PIXEL_SIZE - notice.get_width()) // 2, 12),
            )

    def _draw_sidebar(self, mouse_pos: Tuple[int, int]) -> None:
        sidebar_rect = pygame.Rect(BOARD_PANEL_WIDTH, 0, SIDEBAR_WIDTH, WINDOW_HEIGHT)
        pygame.draw.rect(self.screen, SIDEBAR_BG, sidebar_rect)
        pygame.draw.line(
            self.screen, CARD_BORDER, (BOARD_PANEL_WIDTH, 0), (BOARD_PANEL_WIDTH, WINDOW_HEIGHT), 1
        )

        sx = BOARD_PANEL_WIDTH + 16
        sw = SIDEBAR_WIDTH - 32

        # 1. Header & Turn Status Card
        self._draw_card(sx, 14, sw, 108)
        title = self.font_title.render("FIANCO", True, TEXT_PRIMARY)
        subtitle = self.font_small.render("Classical Symbolic AI", True, ACCENT_BLUE)
        self.screen.blit(title, (sx + 14, 22))
        self.screen.blit(subtitle, (sx + 124, 30))

        # Turn status line
        turn_y = 60
        if self.game.game_over:
            winner_name = "Black" if self.game.winner == PLAYER_1 else "White"
            status_surf = self.font_heading.render(f"Winner: {winner_name}", True, BUTTON_ACTIVE)
            self.screen.blit(status_surf, (sx + 14, turn_y))
        elif self._ai_thinking:
            dots = "." * (int((time.perf_counter() - self._ai_start_time) * 3) % 4)
            side_name = "Black" if self.game.current_player == PLAYER_1 else "White"
            status_surf = self.font_heading.render(
                f"AI ({side_name}) thinking{dots}", True, ACCENT_AMBER
            )
            self.screen.blit(status_surf, (sx + 14, turn_y))
        elif self.ai_mode == MODE_AI_VS_AI and self.ai_paused:
            status_surf = self.font_heading.render("AI vs AI — Paused", True, ACCENT_AMBER)
            self.screen.blit(status_surf, (sx + 14, turn_y))
        else:
            self._draw_stone((sx + 24, turn_y + 9), self.game.current_player, 9)
            turn_name = "Black to move" if self.game.current_player == PLAYER_1 else "White to move"
            status_surf = self.font_heading.render(turn_name, True, TEXT_PRIMARY)
            self.screen.blit(status_surf, (sx + 42, turn_y))

        # Stone counts row
        p1_count, p2_count = self.game.get_piece_counts()
        counts_y = 92
        self._draw_stone((sx + 24, counts_y + 7), PLAYER_1, 7)
        c1 = self.font_small.render(f"Black: {p1_count}", True, TEXT_SECONDARY)
        self.screen.blit(c1, (sx + 38, counts_y))

        self._draw_stone((sx + 150, counts_y + 7), PLAYER_2, 7)
        c2 = self.font_small.render(f"White: {p2_count}", True, TEXT_SECONDARY)
        self.screen.blit(c2, (sx + 164, counts_y))

        # 2. Game Mode Card
        self._draw_card(sx, 132, sw, 134, title="GAME MODE")
        for mode, rect in self._mode_buttons.items():
            self._draw_button(rect, mode, mouse_pos, active=(self.ai_mode == mode))

        # 3. AI Settings Card
        self._draw_card(sx, 274, sw, 100, title="AI CONTROLS & TIME BUDGET")
        ai_side_label = f"AI: {'White' if self.ai_player == PLAYER_2 else 'Black'}"
        self._draw_button(
            self._buttons["toggle_ai_side"],
            ai_side_label,
            mouse_pos,
            disabled=(self.ai_mode != MODE_HUMAN_VS_AI),
        )
        pause_label = "Resume AI" if self.ai_paused else "Pause AI"
        self._draw_button(
            self._buttons["toggle_pause"],
            pause_label,
            mouse_pos,
            active=(self.ai_mode == MODE_AI_VS_AI and self.ai_paused),
            disabled=(self.ai_mode != MODE_AI_VS_AI),
        )
        for t_val, rect in self._time_buttons.items():
            lbl = f"{t_val:.1f}s" if t_val < 1 else f"{int(t_val)}s"
            self._draw_button(rect, lbl, mouse_pos, active=(self.ai_max_time == t_val))

        # 4. Symbolic AI Telemetry Card
        self._draw_card(sx, 384, sw, 92, title="SYMBOLIC AI TELEMETRY")
        stats = self.game.last_search_stats
        if stats is not None:
            line1 = self.font_mono.render(
                f"Depth: {stats.depth:<3}   Eval: {self._format_eval_score(stats)}",
                True,
                TEXT_PRIMARY,
            )
            line2 = self.font_mono.render(
                f"Nodes: {stats.nodes:,}  ({stats.nps:,}/s)", True, TEXT_SECONDARY
            )
            line3 = self.font_mono.render(
                f"TT Hit: {stats.tt_hit_rate * 100:4.1f}%  Time: {stats.elapsed:.2f}s",
                True,
                TEXT_SECONDARY,
            )
            self.screen.blit(line1, (sx + 12, 412))
            self.screen.blit(line2, (sx + 12, 432))
            self.screen.blit(line3, (sx + 12, 452))
        else:
            info1 = self.font_small.render("Negamax · Alpha-Beta · Killer Moves", True, TEXT_SECONDARY)
            info2 = self.font_small.render("Iterative Deepening · Zobrist TT", True, TEXT_MUTED)
            self.screen.blit(info1, (sx + 12, 414))
            self.screen.blit(info2, (sx + 12, 438))

        # 5. Move History Card
        hist_y = 486
        hist_h = WINDOW_HEIGHT - hist_y - 84
        self._draw_card(sx, hist_y, sw, hist_h, title=f"MOVE HISTORY ({len(self.game.move_log)})")
        max_rows = max(1, (hist_h - 34) // 18)
        visible_moves = self.game.move_log[-max_rows:]
        start_idx = len(self.game.move_log) - len(visible_moves) + 1
        if visible_moves:
            for i, move_str in enumerate(visible_moves):
                entry_color = TEXT_PRIMARY if i == len(visible_moves) - 1 else TEXT_SECONDARY
                txt = self.font_mono.render(f"{start_idx + i:2d}. {move_str}", True, entry_color)
                self.screen.blit(txt, (sx + 12, hist_y + 32 + i * 18))
        else:
            empty_txt = self.font_small.render("No moves played yet.", True, TEXT_MUTED)
            self.screen.blit(empty_txt, (sx + 12, hist_y + 34))

        # 6. Action Buttons
        self._draw_button(
            self._buttons["undo"],
            "Undo",
            mouse_pos,
            disabled=(len(self.game.history) == 0),
        )
        self._draw_button(
            self._buttons["redo"],
            "Redo",
            mouse_pos,
            disabled=(len(self.game.redo_stack) == 0),
        )
        self._draw_button(self._buttons["reset"], "New Game", mouse_pos, danger=True)

        # 7. Keyboard shortcut footer
        footer = self.font_small.render(
            "M: Mode · A: AI Side · Space: Pause · Z/Y · R: Reset", True, TEXT_MUTED
        )
        self.screen.blit(footer, (sx + (sw - footer.get_width()) // 2, WINDOW_HEIGHT - 28))

    def _draw_game_over_banner(self) -> None:
        banner_w, banner_h = 440, 120
        bx = BOARD_OFFSET_X + (BOARD_PIXEL_SIZE - banner_w) // 2
        by = BOARD_OFFSET_Y + (BOARD_PIXEL_SIZE - banner_h) // 2

        overlay = pygame.Surface((banner_w, banner_h), pygame.SRCALPHA)
        pygame.draw.rect(overlay, (15, 23, 42, 230), overlay.get_rect(), border_radius=14)
        pygame.draw.rect(overlay, BUTTON_ACTIVE, overlay.get_rect(), 2, border_radius=14)
        self.screen.blit(overlay, (bx, by))

        winner_name = "Black" if self.game.winner == PLAYER_1 else "White"
        title = self.font_banner.render(f"{winner_name} Wins!", True, BUTTON_ACTIVE)
        reason = self.font_body.render(self.game.win_reason, True, TEXT_PRIMARY)
        hint = self.font_small.render(
            "Press R or click New Game to play again, or Undo to review", True, TEXT_SECONDARY
        )
        self.screen.blit(title, (bx + (banner_w - title.get_width()) // 2, by + 18))
        self.screen.blit(reason, (bx + (banner_w - reason.get_width()) // 2, by + 56))
        self.screen.blit(hint, (bx + (banner_w - hint.get_width()) // 2, by + 86))

    # ------------------------------------------------------------------
    # Input Handling
    # ------------------------------------------------------------------

    def _handle_undo(self) -> None:
        self._cancel_ai_search()
        if self.ai_mode == MODE_AI_VS_AI:
            self.ai_paused = True

        if self.ai_mode == MODE_HUMAN_VS_AI:
            # Undo back to the human's turn so the AI doesn't immediately overwrite the undo
            if not self.game.history:
                return
            self.game.undo_move()
            if self.game.current_player == self.ai_player and self.game.history:
                self.game.undo_move()
        else:
            self.game.undo_move()

    def _handle_redo(self) -> None:
        self._cancel_ai_search()
        if self.ai_mode == MODE_AI_VS_AI:
            self.ai_paused = True

        if self.ai_mode == MODE_HUMAN_VS_AI:
            if not self.game.redo_stack:
                return
            self.game.redo_move()
            if self.game.current_player == self.ai_player and self.game.redo_stack:
                self.game.redo_move()
        else:
            self.game.redo_move()

    def _handle_reset(self) -> None:
        self._cancel_ai_search()
        self.ai_paused = False
        self.game.reset()

    def _cycle_mode(self) -> None:
        self._cancel_ai_search()
        idx = (MODES.index(self.ai_mode) + 1) % len(MODES)
        self.ai_mode = MODES[idx]
        self.ai_paused = False

    def handle_click(self, pos: Tuple[int, int]) -> None:
        """Process a left-click on either sidebar controls or the game board."""
        # Sidebar mode buttons
        for mode, rect in self._mode_buttons.items():
            if rect.collidepoint(pos):
                if self.ai_mode != mode:
                    self._cancel_ai_search()
                    self.ai_mode = mode
                    self.ai_paused = False
                return

        # AI settings buttons
        if self._buttons["toggle_ai_side"].collidepoint(pos) and self.ai_mode == MODE_HUMAN_VS_AI:
            self._cancel_ai_search()
            self.ai_player = 3 - self.ai_player
            return

        if self._buttons["toggle_pause"].collidepoint(pos) and self.ai_mode == MODE_AI_VS_AI:
            self.ai_paused = not self.ai_paused
            if self.ai_paused:
                self._cancel_ai_search()
            return

        for t_val, rect in self._time_buttons.items():
            if rect.collidepoint(pos):
                self.ai_max_time = t_val
                return

        # Action buttons
        if self._buttons["undo"].collidepoint(pos):
            self._handle_undo()
            return
        if self._buttons["redo"].collidepoint(pos):
            self._handle_redo()
            return
        if self._buttons["reset"].collidepoint(pos):
            self._handle_reset()
            return

        # Board click handling (only on human turn while game is active)
        if self.game.game_over or self._is_ai_turn() or self._ai_thinking:
            return

        x, y = pos
        col = (x - BOARD_OFFSET_X) // SQUARE_SIZE
        row = (y - BOARD_OFFSET_Y) // SQUARE_SIZE
        if not (0 <= row < BOARD_SIZE and 0 <= col < BOARD_SIZE):
            self.game.selected_piece = None
            self.game.valid_moves = []
            return

        # If clicking a valid destination for the already-selected stone, play the move
        if self.game.selected_piece is not None and (row, col) in self.game.valid_moves:
            self.game.make_move(self.game.selected_piece, (row, col))
            return

        # Clicking one of the current player's own stones selects it (or switches selection)
        if self.game.board[row][col] == self.game.current_player:
            moves = self.game.get_valid_moves(row, col)
            if moves:
                self.game.selected_piece = (row, col)
                self.game.valid_moves = moves
            else:
                self.game.selected_piece = None
                self.game.valid_moves = []
            return

        # Clicking anywhere else clears selection
        self.game.selected_piece = None
        self.game.valid_moves = []

    def handle_key(self, key: int) -> None:
        """Handle keyboard shortcuts."""
        if key == pygame.K_m:
            self._cycle_mode()
        elif key == pygame.K_a and self.ai_mode == MODE_HUMAN_VS_AI:
            self._cancel_ai_search()
            self.ai_player = 3 - self.ai_player
        elif key == pygame.K_SPACE and self.ai_mode == MODE_AI_VS_AI:
            self.ai_paused = not self.ai_paused
            if self.ai_paused:
                self._cancel_ai_search()
        elif key == pygame.K_z:
            self._handle_undo()
        elif key == pygame.K_y:
            self._handle_redo()
        elif key == pygame.K_r:
            self._handle_reset()

    def run(self) -> None:
        """Main Pygame event and render loop."""
        clock = pygame.time.Clock()
        running = True

        while running:
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    self.handle_click(event.pos)
                elif event.type == pygame.KEYDOWN:
                    self.handle_key(event.key)

            self._poll_ai_result()

            if self._is_ai_turn() and not self._ai_thinking:
                self._start_ai_search()

            self.draw()
            clock.tick(60)

        self._cancel_ai_search()
        pygame.quit()
        sys.exit(0)
