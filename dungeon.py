"""Dungeon map data and procedural generation.

Algorithm: rooms + L-shaped corridors. Corridors carve through VOID
into CORRIDOR, punch walls (60% door / 40% open archway), continue
past the punch through more VOID, and stop on entering FLOOR (so we
don't carve out the far side of an intermediate room).

After generation, BFS-check stairs reachability from spawn. If it
fails, regenerate (up to MAX_GEN_ATTEMPTS). After all attempts, a
brute-force `_force_connect` carves a guaranteed path as last resort.

Wall torches: dict {(x,y): bool}, True == lit. A room is "lit" iff
any of its perimeter walls has a lit torch. The first chest is in
the spawn room and always contains an extra torch + 2 rations.
"""
from __future__ import annotations

import random
from collections import deque
from dataclasses import dataclass

from tiles import (
    VOID, FLOOR, CORRIDOR,
    WALL_HORIZ, WALL_VERT, WALL_CORNER, WALL_TILES,
    DOOR_CLOSED, STAIRS_DOWN,
)
from entity import Chest, Rat, make_rat, make_giant_rat, make_goblin, make_bat
from config import cfg


@dataclass
class Rect:
    x: int
    y: int
    w: int
    h: int

    @property
    def x2(self):
        return self.x + self.w - 1

    @property
    def y2(self):
        return self.y + self.h - 1

    @property
    def center(self):
        return (self.x + self.w // 2, self.y + self.h // 2)

    def intersects(self, other, padding=1):
        return (
            self.x - padding <= other.x2
            and self.x2 + padding >= other.x
            and self.y - padding <= other.y2
            and self.y2 + padding >= other.y
        )

    def contains(self, x, y):
        return self.x <= x <= self.x2 and self.y <= y <= self.y2

    def interior_floor_tiles(self):
        for y in range(self.y + 1, self.y2):
            for x in range(self.x + 1, self.x2):
                yield (x, y)

    def perimeter_walls(self):
        for x in range(self.x + 1, self.x2):
            yield (x, self.y)
            yield (x, self.y2)
        for y in range(self.y + 1, self.y2):
            yield (self.x, y)
            yield (self.x2, y)


class Dungeon:
    def __init__(self, width=None, height=None):
        self.width = width if width is not None else cfg.dungeon.width
        self.height = height if height is not None else cfg.dungeon.height
        self._reset()

    def _reset(self):
        self.tiles = [[VOID for _ in range(self.width)] for _ in range(self.height)]
        self.rooms = []
        self.entities = []
        self.torch_walls = {}
        self.player_start = (0, 0)
        self.stairs_down = None

    # --- queries -----------------------------------------------------

    def in_bounds(self, x, y):
        return 0 <= x < self.width and 0 <= y < self.height

    def get_tile(self, x, y):
        if not self.in_bounds(x, y):
            return VOID
        return self.tiles[y][x]

    def set_tile(self, x, y, tile):
        if self.in_bounds(x, y):
            self.tiles[y][x] = tile

    def is_walkable(self, x, y):
        if not self.in_bounds(x, y):
            return False
        if not self.tiles[y][x].walkable:
            return False
        for ent in self.entities:
            if ent.x == x and ent.y == y and ent.blocks_movement:
                return False
        return True

    def entity_at(self, x, y):
        for ent in self.entities:
            if ent.x == x and ent.y == y:
                return ent
        return None

    def torch_walls_adjacent_to(self, x, y, *, lit_only=False, doused_only=False):
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                if dx == 0 and dy == 0:
                    continue
                p = (x + dx, y + dy)
                if p not in self.torch_walls:
                    continue
                lit = self.torch_walls[p]
                if lit_only and not lit:
                    continue
                if doused_only and lit:
                    continue
                yield p

    def room_index_at(self, x, y):
        for i, room in enumerate(self.rooms):
            if room.contains(x, y):
                return i
        return None

    def is_room_lit(self, room_index):
        if room_index is None or room_index >= len(self.rooms):
            return False
        room = self.rooms[room_index]
        for pos in room.perimeter_walls():
            if self.torch_walls.get(pos) is True:
                return True
        return False

    # --- generation --------------------------------------------------

    def generate(self, rng=None, depth=1):
        self.depth = depth
        rng = rng or random.Random()
        for _ in range(cfg.dungeon.max_gen_attempts):
            self._reset()
            self._lay_out_rooms(rng)
            if not self.rooms:
                continue
            self.player_start = self.rooms[0].center
            self.stairs_down = self.rooms[-1].center
            sx, sy = self.stairs_down
            self.tiles[sy][sx] = STAIRS_DOWN
            if self._has_path(self.player_start, self.stairs_down):
                self._consolidate_doors()
                if self._has_path(self.player_start, self.stairs_down):
                    self._populate(rng)
                    return
        if self.rooms and self.stairs_down is None:
            self.stairs_down = self.rooms[-1].center
        self._force_connect(rng)
        self._populate(rng)

    def _force_connect(self, rng):
        if not self.rooms or self.stairs_down is None:
            return
        sx, sy = self.player_start
        tx, ty = self.stairs_down
        self._carve_h_corridor(sx, tx, sy, rng)
        self._carve_v_corridor(sy, ty, tx, rng)
        if not self._has_path(self.player_start, self.stairs_down):
            self._carve_v_corridor(sy, ty, sx, rng)
            self._carve_h_corridor(sx, tx, ty, rng)

    def _lay_out_rooms(self, rng):
        d = cfg.dungeon
        for _ in range(d.max_rooms):
            w = rng.randint(d.room_min, d.room_max)
            h = rng.randint(d.room_min, d.room_max)
            x = rng.randint(1, self.width - w - 2)
            y = rng.randint(1, self.height - h - 2)
            new_room = Rect(x, y, w, h)
            if any(new_room.intersects(r) for r in self.rooms):
                continue
            self._carve_room(new_room)
            if self.rooms:
                px, py = self.rooms[-1].center
                cx, cy = new_room.center
                if rng.random() < 0.5:
                    self._carve_h_corridor(px, cx, py, rng)
                    self._carve_v_corridor(py, cy, cx, rng)
                else:
                    self._carve_v_corridor(py, cy, px, rng)
                    self._carve_h_corridor(px, cx, cy, rng)
            self.rooms.append(new_room)

    def _carve_room(self, room):
        for y in range(room.y + 1, room.y2):
            for x in range(room.x + 1, room.x2):
                self.tiles[y][x] = FLOOR
        for x in range(room.x, room.x2 + 1):
            self.tiles[room.y][x] = WALL_HORIZ
            self.tiles[room.y2][x] = WALL_HORIZ
        for y in range(room.y, room.y2 + 1):
            self.tiles[y][room.x] = WALL_VERT
            self.tiles[y][room.x2] = WALL_VERT
        self.tiles[room.y][room.x] = WALL_CORNER
        self.tiles[room.y][room.x2] = WALL_CORNER
        self.tiles[room.y2][room.x] = WALL_CORNER
        self.tiles[room.y2][room.x2] = WALL_CORNER

    def _carve_h_corridor(self, x1, x2, y, rng):
        self._carve_segment(x1, x2, y, axis="h", rng=rng)

    def _carve_v_corridor(self, y1, y2, x, rng):
        self._carve_segment(y1, y2, x, axis="v", rng=rng)

    def _carve_segment(self, a1, a2, b, *, axis, rng):
        step = 1 if a2 >= a1 else -1
        a = a1
        end = a2 + step
        started = False
        while a != end:
            if axis == "h":
                x, y = a, b
            else:
                x, y = b, a
            if not self.in_bounds(x, y):
                return
            tile = self.tiles[y][x]
            if not started:
                if tile == FLOOR:
                    a += step
                    continue
                started = True
            if tile == FLOOR:
                return
            if tile == VOID:
                self.tiles[y][x] = CORRIDOR
            elif tile in WALL_TILES:
                if rng.random() < cfg.dungeon.door_chance:
                    self.tiles[y][x] = DOOR_CLOSED
                else:
                    self.tiles[y][x] = CORRIDOR
                na = a + step
                if axis == "h":
                    nx, ny = na, b
                else:
                    nx, ny = b, na
                if self.in_bounds(nx, ny) and self.tiles[ny][nx] == FLOOR:
                    return
            a += step

    def _consolidate_doors(self):
        while True:
            candidate = None
            for y in range(self.height):
                for x in range(self.width):
                    if self.tiles[y][x] is not DOOR_CLOSED:
                        continue
                    if x + 1 < self.width and self.tiles[y][x + 1] == DOOR_CLOSED:
                        candidate = (x, y, WALL_HORIZ); break
                    if y + 1 < self.height and self.tiles[y + 1][x] == DOOR_CLOSED:
                        candidate = (x, y, WALL_VERT); break
                if candidate: break
            if not candidate: return
            cx, cy, replacement = candidate
            original = self.tiles[cy][cx]
            self.tiles[cy][cx] = replacement
            if not self._has_path(self.player_start, self.stairs_down):
                self.tiles[cy][cx] = original
                return

    # --- reachability ------------------------------------------------

    def _has_path(self, src, dst):
        if src == dst:
            return True
        seen = {src}
        q = deque([src])
        while q:
            x, y = q.popleft()
            for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                nx, ny = x + dx, y + dy
                if (nx, ny) in seen: continue
                if not self.in_bounds(nx, ny): continue
                if not self.tiles[ny][nx].walkable: continue
                if (nx, ny) == dst: return True
                seen.add((nx, ny))
                q.append((nx, ny))
        return False

    # --- population --------------------------------------------------

    def _populate(self, rng):
        depth = getattr(self, 'depth', 1)
        d = cfg.dungeon
        # Wall torches: every room gets at least one (level 1 brief).
        for i, room in enumerate(self.rooms):
            n = d.spawn_torches if i == 0 else d.other_room_torches
            self._place_wall_torches(room, rng, n)

        # Spawn-room chest only on depth 1 (never locked, contains
        # torch + 2 rations). On other depths chests are placed at random.
        if depth == 1 and self.rooms:
            spot = self._random_open_floor(self.rooms[0], rng)
            if spot is not None:
                spawn_chest = Chest(*spot, locked=False, rng=rng)
                spawn_chest.contents = ["torch", "ration", "ration"]
                _maybe_add_chest_gold(spawn_chest, rng)
                self.entities.append(spawn_chest)

        # Other chests: spread across rooms. On depth 1 we exclude
        # room 0 (it already has the spawn chest); on deeper depths the
        # spawn room can host one too.
        n_chests = rng.randint(d.chest_count_min, d.chest_count_max)
        if depth == 1:
            candidates = list(range(1, len(self.rooms)))
        else:
            candidates = list(range(len(self.rooms)))
        rng.shuffle(candidates)
        placed_chests = []
        for ridx in candidates:
            if len(placed_chests) >= n_chests:
                break
            room = self.rooms[ridx]
            spot = self._random_open_floor(room, rng)
            if spot is None:
                continue
            locked = rng.random() < cfg.chest.lock_chance
            chest = Chest(*spot, locked=locked, rng=rng)
            chest.contents.append("torch")
            _maybe_add_chest_gold(chest, rng)
            self.entities.append(chest)
            placed_chests.append(chest)

        # Leather armor: drop into N random chests per dungeon (excluding
        # the spawn chest).
        n_armor = cfg.items.leather_armor.spawn_chests_per_level
        armor_targets = list(placed_chests)
        rng.shuffle(armor_targets)
        for ch in armor_targets[:n_armor]:
            ch.contents.append("leather_armor")

        # Club: guaranteed once in a chest on its spawn depth.
        if depth == cfg.items.club.spawn_depth and placed_chests:
            target = rng.choice(placed_chests)
            target.contents.append("club")

        # Shield: drop into N random chests per dungeon.
        n_shields = cfg.items.shield.spawn_chests_per_level
        shield_targets = list(placed_chests)
        rng.shuffle(shield_targets)
        for ch in shield_targets[:n_shields]:
            ch.contents.append("shield")

        # Potion of Healing: guaranteed in a chest on its target depth.
        guaranteed_depth = getattr(cfg.items.potion_healing, "guaranteed_on_depth", None)
        if guaranteed_depth is not None and depth == guaranteed_depth and placed_chests:
            target = rng.choice(placed_chests)
            target.contents.append("potion_healing")

        # Potion of healing: 5% chance per chest (including the spawn chest).
        all_chests = ([c for c in self.entities if isinstance(c, Chest)])
        for ch in all_chests:
            if rng.random() < cfg.items.potion_healing.spawn_chance_in_chest:
                ch.contents.append("potion_healing")

        # Initial monsters at gen time.
        n_rats = cfg.monsters.initial_count + (depth - 1) * cfg.monsters.initial_count_per_depth
        exclude = {0} if depth == 1 else set()
        # Rats only appear within their depth window.
        if cfg.monsters.rat_v2.appears_min_depth <= depth <= cfg.monsters.rat_v2.appears_max_depth:
            for _ in range(n_rats):
                self._spawn_monster_of_kind(rng, "rat", exclude_room_indices=exclude)
        # Giant rat: exactly one on its fixed depth.
        if depth == cfg.monsters.giant_rat.fixed_depth:
            self._spawn_monster_of_kind(rng, "giant_rat", exclude_room_indices=exclude)
        # Goblins are added by the spawn-wave loop later, gated on player level.

    def _place_wall_torches(self, room, rng, count):
        candidates = [
            (x, y) for (x, y) in room.perimeter_walls()
            if self.tiles[y][x] in WALL_TILES and (x, y) not in self.torch_walls
        ]
        rng.shuffle(candidates)
        for pos in candidates[:count]:
            self.torch_walls[pos] = True

    def _random_open_floor(self, room, rng):
        spots = [
            (x, y) for (x, y) in room.interior_floor_tiles()
            if self.tiles[y][x] == FLOOR
            and self.entity_at(x, y) is None
            and (x, y) != self.player_start
        ]
        if not spots:
            return None
        return rng.choice(spots)


    def _random_open_floor_near(self, origin, rng, *, radius=3):
        ox, oy = origin
        candidates = []
        for dy in range(-radius, radius + 1):
            for dx in range(-radius, radius + 1):
                x, y = ox + dx, oy + dy
                if not self.in_bounds(x, y):
                    continue
                if self.tiles[y][x] != FLOOR:
                    continue
                if self.entity_at(x, y) is not None:
                    continue
                candidates.append((x, y))
        if not candidates:
            return None
        return rng.choice(candidates)

    # --- monster placement / spawning -------------------------------

    def spawn_random_monster(self, rng, *, depth=1, player_level=1,
                             exclude_room_indices=None,
                             min_distance_from=None, min_distance=0):
        """Pick a depth-and-level appropriate monster type and place it.
        Returns the Monster or None if no spot/type was available."""
        types = available_monster_types(depth, player_level)
        if not types:
            return None
        kind = rng.choice(types)
        return self._spawn_monster_of_kind(rng, kind,
            exclude_room_indices=exclude_room_indices,
            min_distance_from=min_distance_from, min_distance=min_distance)

    def _spawn_monster_of_kind(self, rng, kind, *, exclude_room_indices=None,
                                min_distance_from=None, min_distance=0):
        """Place a Rat (only species so far) at a random walkable tile.
        Skips rooms in `exclude_room_indices` (e.g. the spawn room).
        Returns the Rat or None if no suitable tile was found."""
        exclude = exclude_room_indices or set()
        tries = 200
        for _ in range(tries):
            ridx = rng.randint(0, max(0, len(self.rooms) - 1))
            if ridx in exclude:
                continue
            room = self.rooms[ridx]
            spot = self._random_open_floor(room, rng)
            if spot is None:
                continue
            if min_distance_from is not None:
                fx, fy = min_distance_from
                if max(abs(spot[0] - fx), abs(spot[1] - fy)) < min_distance:
                    continue
            if kind == "rat":
                m = make_rat(*spot, rng=rng)
            elif kind == "giant_rat":
                m = make_giant_rat(*spot, rng=rng)
            elif kind == "goblin":
                m = make_goblin(*spot, rng=rng)
            elif kind == "bat":
                m = make_bat(*spot, rng=rng)
                self.entities.append(m)
                # Bats arrive in swarms -- place additional bats nearby.
                for _ in range(max(0, cfg.monsters.bat.swarm_size - 1)):
                    near = self._random_open_floor_near(spot, rng, radius=3)
                    if near is None:
                        continue
                    self.entities.append(make_bat(*near, rng=rng))
                return m
            else:
                return None
            self.entities.append(m)
            return m
        return None

    def spawn_random_rat(self, rng, **kw):
        # Compatibility shim -- the spawn pool is decided by the engine
        # passing depth/player_level; this just delegates.
        return self.spawn_random_monster(rng, **kw)

    # --- mutation helpers used by the engine -----------------------

    def take_torch_wall(self, pos):
        if pos in self.torch_walls:
            del self.torch_walls[pos]
            return True
        return False

    def toggle_torch_wall(self, pos):
        if pos not in self.torch_walls:
            return None
        self.torch_walls[pos] = not self.torch_walls[pos]
        return self.torch_walls[pos]


def available_monster_types(depth, player_level):
    """Return weighted list of monster-kind strings (duplicates = higher weight)."""
    types = []
    rat = cfg.monsters.rat_v2
    if rat.appears_min_depth <= depth <= rat.appears_max_depth:
        types += ["rat"] * 3
    bat = cfg.monsters.bat
    if bat.appears_min_depth <= depth <= bat.appears_max_depth:
        types += ["bat"] * getattr(bat, "spawn_weight", 1)
    g = cfg.monsters.goblin
    if (player_level >= g.appears_after_player_level
            and g.appears_min_depth <= depth <= g.appears_max_depth):
        types += ["goblin"] * 2
    return types


def _maybe_add_chest_gold(chest, rng):
    g = cfg.chest.gold
    if rng.random() < g.chance:
        amount = rng.randint(g.amount_min, g.amount_max)
        chest.gold = amount
    else:
        chest.gold = 0
