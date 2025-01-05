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
```




# Fianco Game 🎮

Welcome to **Fianco Game**, an exciting and strategic board game powered by cutting-edge AI algorithms! 🚀

## Features ✨

- **AI-Powered Gameplay**: Experience intelligent moves and challenging gameplay with our advanced AI algorithms.
- **Transposition Table**: Efficient move storage and retrieval for faster decision-making.
- **Iterative Deepening**: Dynamic depth search for optimal moves within time constraints.
- **Negamax Algorithm**: Enhanced game evaluation and move selection.
- **Real-Time Logging**: Stay informed with detailed move logs and game state updates.

## How It Works 🧠

Our AI leverages the power of the **Negamax** algorithm combined with **Transposition Tables** to evaluate and predict the best possible moves. The **Iterative Deepening** technique ensures that the AI makes the most optimal decisions within the given time frame.

## Installation 🛠️

1. Clone the repository:
    ```bash
    git clone https://github.com/aras-sfh/fianco_game.git
    ```
2. Navigate to the project directory:
    ```bash
    cd fianco_game
    ```
3. Install the required dependencies:
    ```bash
    pip install -r requirements.txt
    ```

## Usage 🚀

Run the game using the following command:
```bash
python fianco_game.py