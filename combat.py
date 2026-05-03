"""D&D-style attack and damage rolls.

Rules implemented:
    attack_roll(bonus, ac) -> (hit, total, crit)
        roll 1d20 + bonus; nat 1 always misses, nat 20 always hits +
        is a critical hit. Otherwise hit if total >= ac.
    damage_roll(dice, die, bonus, *, crit) -> int
        roll `dice`d`die` + bonus. On crit, the dice (not the bonus)
        are doubled (5e style). `die` of 1 means flat damage of
        `dice` (no random roll).
"""
from __future__ import annotations

import random


def attack_roll(bonus, ac, rng=None):
    rng = rng or random
    d20 = rng.randint(1, 20)
    total = d20 + bonus
    if d20 == 1:
        return (False, total, False)
    if d20 == 20:
        return (True, total, True)
    return (total >= ac, total, False)


def damage_roll(dice, die, bonus, *, crit=False, rng=None):
    rng = rng or random
    if die <= 1:
        # flat damage; crit doubles dice (the "1 per die" portion)
        rolls = dice * 2 if crit else dice
        return rolls + bonus
    rolls = dice * 2 if crit else dice
    total = bonus
    for _ in range(rolls):
        total += rng.randint(1, die)
    return total
