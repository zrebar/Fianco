import pygame
import sys
import random
from typing import List, Tuple, Optional
import time
import logging
import re


class TranspositionTable:
    def __init__(self):
        self.table = {}

    def store(self, board_hash: int, depth: int, score: int, flag: str):
        self.table[board_hash] = (depth, score, flag)

    def lookup(self, board_hash: int) -> Optional[Tuple[int, int, str]]:
        return self.table.get(board_hash)
