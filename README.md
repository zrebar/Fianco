# Fianco Game

Implementation of the Fianco game using Python. 
Negamax with Alpha Beta, TT, and Iterative Deepening are used to create an AI opponent.

We have undo/redo moves, change mode, and AI vs AI features.

We can easily change the playing mode even during the game. (eg. Manual vs Manual, Manual vs AI, AI vs AI)

## Features

- **Manual vs Manual**: Two players can play against each other.
- **Manual vs AI**: Play against an AI opponent.
- **AI vs AI**: Two AI players compete against each other.
- **Undo/Redo Moves**: Undo or redo moves during gameplay.
- **Change Mode**: Change the game mode during gameplay.
- **AI with NegaMax with Alpha Beta + Transposition Table (TT) + Iterative Deepening**: The AI uses iterative deepening to determine the best move within a specified time limit.

## Installation

1. **Clone the repository**:
    ```sh
    git clone https://github.com/aras-sfh/fianco-game.git
    cd fianco-game
    ```

2. **Install the required dependencies**:
    ```sh
    pip install -r requirements.txt
    ```

## Usage

Run the game using the following command:
```sh
python main.py