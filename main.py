"""Entry point for the Fianco board game and Symbolic AI GUI."""

import argparse
import logging

from fianco_gui import (
    FiancoGUI,
    MODE_AI_VS_AI,
    MODE_HUMAN_VS_AI,
    MODE_HUMAN_VS_HUMAN,
)

MODE_ALIASES = {
    "pvp": MODE_HUMAN_VS_HUMAN,
    "ai": MODE_HUMAN_VS_AI,
    "aivsai": MODE_AI_VS_AI,
}


def main() -> None:
    parser = argparse.ArgumentParser(description="Play Fianco against a Classical Symbolic AI.")
    parser.add_argument(
        "--mode",
        choices=list(MODE_ALIASES.keys()),
        default="ai",
        help="Initial game mode: 'pvp' (Human vs Human), 'ai' (Human vs AI), or 'aivsai' (AI vs AI).",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Enable verbose debug logging.",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )

    gui = FiancoGUI(initial_mode=MODE_ALIASES[args.mode])
    gui.run()


if __name__ == "__main__":
    main()
