<div align="center">

# ♟️ Fianco — Classical Symbolic AI

**A complete from-scratch implementation of the 9×9 abstract strategy game *Fianco*, powered by a deterministic Classical & Symbolic AI search engine in Python.**

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![Pygame](https://img.shields.io/badge/Pygame-2.6%2B-22C55E?style=for-the-badge)](https://www.pygame.org/)
[![AI Paradigm](https://img.shields.io/badge/AI-Classical%20%2F%20Symbolic-F59E0B?style=for-the-badge)](#symbolic-ai-architecture)
[![Tests](https://img.shields.io/badge/Tests-unittest%20Passing-10B981?style=for-the-badge)](#running-tests)

<br />

<img src="assets/fianco-screenshot.png" alt="Fianco Classical Symbolic AI Gameplay Screenshot" width="900" />

</div>

---

## Motivation

This project was built from scratch as a hands-on exploration of **Classical AI** and **Symbolic AI** — building a strong, time-constrained game-playing agent using purely interpretable search algorithms, state hashing, and domain-specific heuristics, with **zero machine learning or neural networks**. It was a project for Intelligent Search and Games, MSc Artificial Intelligence at the Maastricht University.

Every move decision comes from explicit game-tree search, logical pruning, cached position evaluations, and hand-crafted tactical knowledge of Fianco.

For full disclosure, I only created a very basic and a very ugly GUI and the core engine and basic AI algorithms like Negamax with alpha-beta pruning, iterative deepening, and transposition tables. Then Gemini immensely improved the GUI and added a lot of polish, Non-Blocking UI, including a live telemetry sidebar, rule-aware visual guides, incremental 64-bit ZobristHasher, tests and verification.

---

## About Fianco

**Fianco** (invented by Mark Steere, 2009) is a sharp two-player deterministic abstract strategy game played on a **9×9 board** with **15 stones per side**. It combines the forward race tension of Breakthrough with checkers-style mandatory diagonal captures.

### Rules at a Glance

| Rule | Description |
| :--- | :--- |
| **Objective** | Be the first player to reach the **opposite back rank**, capture **all opponent stones**, or leave the opponent with **no legal moves**. |
| **Regular Moves** | Move one stone **1 square orthogonally forward or sideways** (left/right) onto an empty square. Backward moves are not allowed. |
| **Mandatory Captures** | If any **diagonal forward jump** over an adjacent enemy stone onto an empty square is available, you **must** capture. Only a **single capture** is made per turn (no multi-jumps). |
| **Sides** | **Black** starts at the bottom (ranks 1–4) and advances upward toward rank 9. **White** starts at the top (ranks 6–9) and advances downward toward rank 1. |

---

## Symbolic AI Architecture

The engine reaches **depth 6+ in ~1 second** from the full 30-stone opening position in pure Python (~140k+ nodes/sec), scaling even deeper in the middlegame and endgame.

```mermaid
flowchart TD
    Root["Iterative Deepening<br/>(Depth 1 → Max Depth within Time Budget)"] --> Forced{"Single Legal Move?"}
    Forced -- Yes --> ReturnInstant["Return Immediately"]
    Forced -- No --> Order["Move Ordering<br/>(TT/PV Move → Goal Rank → Killers → Captures → Advances)"]
    Order --> Negamax["Negamax + Alpha-Beta Pruning"]
    Negamax --> Terminal{"Terminal State?<br/>(Rank Win / 0 Stones / Stalemate)"}
    Terminal -- Yes --> MateScore["Ply-Adjusted Win/Loss Score<br/>(±100,000 ∓ ply)"]
    Terminal -- No --> TTLookup["Zobrist Hash Lookup<br/>(Exact / Lower / Upper Bounds)"]
    TTLookup -- "Cutoff Hit" --> ReturnTT["Return Cached Score"]
    TTLookup -- "Miss / Shallow" --> DepthZero{"Depth == 0?"}
    DepthZero -- Yes --> Eval["Symmetric Symbolic Evaluation<br/>(Material · PST · Passed Runners · Phalanx Defense)"]
    DepthZero -- No --> Recurse["Make Move In-Place → Recurse → Unmake Move"]
    Recurse --> TTStore["Store Best Move & Bound in Transposition Table"]
```

### Core Techniques Implemented

- **Negamax with Alpha-Beta Pruning** ([`fianco_game.py`](fianco_game.py)): Zero-sum symmetric search tree pruning with strict ply-adjusted win/loss scores (`WIN_SCORE - ply`), ensuring the AI pursues the fastest forced win and resists losses as long as possible.
- **Iterative Deepening & Time Management**: Searches incrementally (`depth = 1, 2, ...`) under a configurable time budget (`0.5s` / `1s` / `2s` / `5s`), using the previous iteration's Principal Variation (PV) move to maximize root Alpha-Beta cutoffs and exiting immediately on forced single moves or proven wins.
- **Incremental 64-Bit Zobrist Hashing** ([`transposition_table.py`](transposition_table.py)): XOR-updated in $O(1)$ during make/unmake moves, incorporating both piece positions and **side-to-move** to prevent tempo collisions.
- **Bounded Transposition Table**: Depth-preferred cache storing `(depth, score, flag, best_move)` with `EXACT`, `LOWERBOUND`, and `UPPERBOUND` bounds and ply-normalized mate scores.
- **Move Ordering & Killer Heuristic**: Orders TT/PV moves, immediate promotion moves, 2-slot killer moves per ply, captures, and forward advances to prune branches aggressively.
- **Symmetric Domain Evaluation Function**:
  - **Material Balance**: Weighted stone advantage.
  - **Non-Linear Piece-Square Tables (PST)**: Exponentially rewards advancing closer to the opponent's back rank plus subtle central file control.
  - **Passed-Runner Cone Detection**: Identifies stones with no opposing stone positioned ahead within their forward interception cone and awards a steep distance-scaled bonus.
  - **Diagonal Phalanx Defense**: Specifically models Fianco capture geometry — friendly stones diagonally behind a piece physically occupy the opponent's jump-landing square, blocking captures.

> **Evaluation Experiments:** See [`Experiments.ipynb`](Experiments.ipynb) for an archive of earlier heuristic evaluation functions tested while developing the engine.

---

## Features

- **Flexible Game Modes** (switchable live mid-game):
  - **Human vs Human** — Local two-player play
  - **Human vs AI** — Play as Black or White against the Symbolic AI
  - **AI vs AI** — Watch two AI agents compete (with Pause / Resume)
- **Live Symbolic AI Telemetry**: Inspect real-time search depth, evaluation score (or forced win ply count), nodes searched, nodes/sec, TT hit rate, and elapsed thinking time right in the sidebar.
- **Non-Blocking Threaded UI**: AI search runs on an isolated board clone in a background thread so the interface stays smooth and responsive at 60 FPS.
- **Rule-Aware Visual Guides**: Highlights the last move, selected stone, legal destinations, and **mandatory captures** (amber ring + alert banner) so players immediately see forced jumps.
- **Lossless Undo / Redo & Move History**: Structured move records with algebraic notation (`D4xF6`, `C7-C6`) and smart 2-ply undo in Human vs AI mode.

---

## Quick Start

### 1. Clone the repository

```bash
git clone https://github.com/zrebar/Fianco.git
cd fianco
```

### 2. Install dependencies

```bash
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 3. Run the game

```bash
python main.py
```

#### Optional CLI flags

```bash
python main.py --mode ai       # Human vs AI (default)
python main.py --mode pvp      # Human vs Human
python main.py --mode aivsai   # AI vs AI
python main.py --debug         # Enable verbose debug logging
```

---

## Controls & Shortcuts

| Input | Action |
| :--- | :--- |
| **Left Click** | Select a stone, switch selection, or move to a highlighted square |
| **`M`** | Cycle game mode (`Human vs Human` → `Human vs AI` → `AI vs AI`) |
| **`A`** | Swap which side the AI controls (`White` / `Black`) in Human vs AI |
| **`Space`** | Pause / Resume in `AI vs AI` mode |
| **`Z` / `Y`** | Undo / Redo move |
| **`R`** | Start a new game |

---

## Running Tests

The repository includes a standard-library `unittest` suite covering Fianco rules, mandatory captures, all three win conditions, undo/redo invariants, Zobrist hashing, transposition table bounds, evaluation symmetry, and AI tactical puzzles:

```bash
python -m unittest discover -s tests -v
```

---

## Desktop Releases

GitHub Actions builds native, self-contained desktop packages, so players do not need to
install Python or Pygame:

| Platform | Architectures | Packages |
| :--- | :--- | :--- |
| Linux | x64, ARM64 | Portable `.tar.gz`, installable `.deb`, universal `.AppImage` (with `.zsync`) |
| Windows | x64, ARM64, x86 | Portable `.zip` |
| macOS | Apple Silicon, Intel | Application `.zip`, disk image `.dmg` |

Every push and pull request runs the test suite on Linux, Windows, and macOS via
[`ci.yml`](.github/workflows/ci.yml). The
[`release.yml`](.github/workflows/release.yml) workflow can also be run manually from
the **Actions** tab to produce downloadable build artifacts without publishing a release.

To publish a GitHub Release, push a version tag:

```bash
git tag v1.0.0
git push origin v1.0.0
```

The workflow builds all seven targets, smoke-tests each frozen executable, publishes the
packages together, and adds a `SHA256SUMS.txt` integrity file. The macOS application is
ad-hoc signed but not Apple-notarized, and the Windows executable is not Authenticode
signed, so those operating systems may show the usual warning for an independent,
unsigned download. Signing can be added later without changing the game code.

To make a package for the current machine locally:

```bash
python -m pip install -r requirements-build.txt
FIANCO_VERSION=0.1.0 python scripts/build_release.py
```

#### AppImage, Flatpak & Snap (Linux)

On Linux, `scripts/build_release.py` also builds a Type 2 `.AppImage` (with embedded `gh-releases-zsync` update info when `zsyncmake` is installed) whenever `appimagetool` is on `PATH` or pointed to by `FIANCO_APPIMAGETOOL`:

```bash
# Run a downloaded AppImage directly
chmod +x Fianco-*-x86_64.AppImage
./Fianco-*-x86_64.AppImage

# Build an AppImage locally (requires appimagetool)
FIANCO_VERSION=1.0.0 FIANCO_APPIMAGETOOL=/path/to/appimagetool python scripts/build_release.py
```

Manifests for Flatpak ([`packaging/flatpak/io.github.zrebar.Fianco.yml`](packaging/flatpak/io.github.zrebar.Fianco.yml)) and Snap ([`snap/snapcraft.yaml`](snap/snapcraft.yaml)) are also included:

```bash
# Flatpak (build & install locally)
flatpak-builder --user --install --force-clean flatpak-build packaging/flatpak/io.github.zrebar.Fianco.yml
flatpak run io.github.zrebar.Fianco

# Snap (pack & install locally)
snapcraft pack
sudo snap install --dangerous ./fianco_*.snap
```

---

## Configuration

Tune default search depth, time budget options, transposition table capacity, and UI colors in [`settings.py`](settings.py):

```python
AI_MAX_DEPTH = 20
AI_MAX_TIME = 2.0            # Default seconds per AI move
AI_TIME_OPTIONS = [0.5, 1.0, 2.0, 5.0]
TT_MAX_SIZE = 250_000        # Bounded transposition table size
ROOT_TIE_BREAK_RANDOMNESS = True
```

---

## Project Structure

```text
fianco/
├── main.py                  # CLI entry point & logging setup
├── fianco_game.py           # Core Fianco rules engine, heuristic eval & Negamax AI
├── transposition_table.py   # 64-bit Zobrist hashing & bounded Transposition Table
├── fianco_gui.py            # Responsive Pygame UI with threaded AI & telemetry
├── settings.py              # Board layout, AI parameters, and color theme
├── tests/
│   └── test_fianco.py       # Unit tests for rules, hashing, TT, and AI tactics
├── assets/
│   └── fianco-screenshot.png
├── Experiments.ipynb        # Historical evaluation function experiments
└── requirements.txt         # Runtime dependency (pygame)
```

---

## Future Classical AI Ideas

- **Bitboard Representation** (9×9 fits in two 81-bit Python integers for blazingly fast move generation)
- **Principal Variation Search (PVS)** & **Aspiration Windows** around iterative deepening scores
- **Quiescence Search** extending capture chains at leaf nodes to eliminate horizon effects
- **Opening Book** and **Endgame Tablebases** for reduced stone counts
