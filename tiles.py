"""Tile types for the dungeon.

Glyphs follow Nethack conventions:
    .   floor
    -   horizontal wall
    |   vertical wall
    +   wall corner / closed door (disambiguated by Tile identity)
    '   open door
    #   corridor
    <   stairs up
    >   stairs down
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Tile:
    glyph: str
    walkable: bool
    transparent: bool
    name: str


VOID = Tile(glyph=" ", walkable=False, transparent=False, name="void")
FLOOR = Tile(glyph=".", walkable=True, transparent=True, name="floor")
WALL_HORIZ = Tile(glyph="-", walkable=False, transparent=False, name="wall")
WALL_VERT = Tile(glyph="|", walkable=False, transparent=False, name="wall")
WALL_CORNER = Tile(glyph="+", walkable=False, transparent=False, name="wall")
CORRIDOR = Tile(glyph="#", walkable=True, transparent=True, name="corridor")
DOOR_CLOSED = Tile(glyph="+", walkable=True, transparent=False, name="closed door")
DOOR_OPEN = Tile(glyph="'", walkable=True, transparent=True, name="open door")
STAIRS_DOWN = Tile(glyph=">", walkable=True, transparent=True, name="stairs down")
STAIRS_UP = Tile(glyph="<", walkable=True, transparent=True, name="stairs up")

WALL_TILES = {WALL_HORIZ, WALL_VERT, WALL_CORNER}
