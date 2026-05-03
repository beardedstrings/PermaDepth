"""Game engine: state, input, turn loop, combat, AI, regen, levels, save."""
from __future__ import annotations

import curses
import pickle
import random
from collections import deque
from pathlib import Path

import combat
import fov
import text
from config import cfg
from dungeon import Dungeon
from entity import (
    Player, Chest, Corpse, Monster, Rat,
    make_zombie_from_corpse,
)
from messages import MessageLog
from tiles import DOOR_CLOSED, DOOR_OPEN, STAIRS_UP, STAIRS_DOWN


SAVE_FILE = Path(__file__).parent / "permadepth_save.pkl"
SCORES_FILE = Path(__file__).parent / cfg.leaderboard.file


def _load_scores():
    import json
    if not SCORES_FILE.exists():
        return []
    try:
        return json.loads(SCORES_FILE.read_text())
    except Exception:
        return []


def _save_scores(scores):
    import json
    try:
        SCORES_FILE.write_text(json.dumps(scores, indent=2))
    except OSError:
        pass


def record_death_score(player, depth):
    """Append a score entry, sort, trim to top N, persist."""
    import datetime
    score = (depth * cfg.leaderboard.score_depth_multiplier
             + player.gold + player.xp)
    entry = {
        "name":    player.name,
        "class":   getattr(player, "class_name", "Adventurer"),
        "depth":   depth,
        "level":   player.level,
        "xp":      player.xp,
        "gold":    player.gold,
        "kills":   player.kills,
        "score":   score,
        "date":    datetime.datetime.now().isoformat(timespec="minutes"),
    }
    scores = _load_scores()
    scores.append(entry)
    scores.sort(key=lambda e: e.get("score", 0), reverse=True)
    scores = scores[: cfg.leaderboard.keep_top_n]
    _save_scores(scores)
    return entry, scores


# --- input map -------------------------------------------------------

MOVE_KEYS = {
    curses.KEY_UP: (0, -1), curses.KEY_DOWN: (0, 1),
    curses.KEY_LEFT: (-1, 0), curses.KEY_RIGHT: (1, 0),
    ord("h"): (-1, 0), ord("j"): (0, 1),
    ord("k"): (0, -1), ord("l"): (1, 0),
    ord("y"): (-1, -1), ord("u"): (1, -1),
    ord("b"): (-1, 1), ord("n"): (1, 1),
}
WAIT_KEYS = {ord(".")}
HELP_KEYS = {ord("?")}
QUIT_KEYS = {ord("q")}
LOG_SCROLL_UP_KEYS = {curses.KEY_PPAGE}
LOG_SCROLL_DOWN_KEYS = {curses.KEY_NPAGE}
SEARCH_KEYS = {ord("s")}
OPEN_KEYS = {ord("o")}
PICKUP_KEYS = {ord(",")}
INVENTORY_KEYS = {ord("i")}
CHARSHEET_KEYS = {ord("c")}
TORCH_TOGGLE_KEYS = {ord("T")}
HARVEST_KEYS = {ord("h"), ord("H")}        # h overlaps with vi-left, see input dispatch
CRAFT_KEYS = {ord("C")}
EAT_KEYS = {ord("e"), ord("E")}
DESCEND_KEYS = {ord(">")}
ASCEND_KEYS = {ord("<")}
CONSOLE_KEYS = {ord("`"), ord("~")}
BASH_KEYS = {ord("B")}
WEAR_KEYS = {ord("W")}
REMOVE_ARMOR_KEYS = {ord("R")}
DROP_KEYS = {ord("D")}
DRINK_KEYS = {ord("Q")}
TAKE_ALL_KEYS = {ord("T")}
CLOSE_MODAL_KEYS = {27, ord(" ")}

KEY_ENTER_VALUES = {curses.KEY_ENTER, 10, 13}
KEY_BACKSPACE_VALUES = {curses.KEY_BACKSPACE, 127, 8}
KEY_ESCAPE = 27


class Engine:
    def __init__(self):
        self.rng = random.Random()
        self.depth = 1
        self.max_depth = cfg.dungeon.max_depth
        self.levels = {}                  # depth -> Dungeon (cached)
        first = Dungeon()
        first.generate(rng=self.rng, depth=1)
        self.levels[1] = first
        self.dungeon = first
        self.player = Player(*self.dungeon.player_start)
        self.player.depth = 1
        self.log = MessageLog()
        self.running = True
        self.wants_new_game = False

        # Modals.
        self.show_help = False
        self.show_inventory = False
        self.show_charsheet = False
        self.show_chest = None
        self.show_quit_confirm = False
        self.show_torch_warning = False
        self.show_crafting = False
        self.show_death = False
        self.show_eat_menu = False
        self.show_wear_menu = False
        self.show_drop_menu = False
        self.show_drink_menu = False

        # Console.
        self.console_open = False
        self.console_buffer = ""
        self.console_output = deque(maxlen=10)

        # Debug flags.
        self.debug_reveal_map = False
        self.debug_full_light = False

        # Visibility (current level).
        self.visible = set()

        # Counters / state.
        self._first_step_taken = False
        self._last_seen_torch_walls = set()
        self._still_turns = 0
        self._regen_counter = 0
        self._safe_regen_counter = 0
        self._monster_spawn_counter = 0
        self._torch_warned = False
        self._was_in_combat = False
        self.bash_noise = 0.0
        self.death_entry = None
        self.death_scores = []

        self.recompute_fov()
        self.log.add(text.get("scenes.wake_up"))

    # --- per-dungeon "seen" memory --------------------------------

    @property
    def seen(self):
        # Each dungeon has its own seen set so memory is per-level.
        s = getattr(self.dungeon, "seen", None)
        if s is None:
            s = set()
            self.dungeon.seen = s
        return s

    # --- light / dark helpers ------------------------------------

    def in_lit_room(self):
        ridx = self.dungeon.room_index_at(self.player.x, self.player.y)
        return self.dungeon.is_room_lit(ridx)

    def in_spawn_room(self):
        # Only depth 1's room 0 is the safe rest room.
        return (self.depth == 1
                and self.dungeon.room_index_at(self.player.x, self.player.y) == 0)

    def is_in_dark(self):
        return not self.player.torch_lit and not self.in_lit_room()

    def visible_monsters(self):
        return [
            ent for ent in self.dungeon.entities
            if isinstance(ent, Monster) and (ent.x, ent.y) in self.visible
        ]

    # --- FOV -----------------------------------------------------

    def recompute_fov(self):
        if self.debug_full_light:
            self.visible = {(x, y) for y in range(self.dungeon.height)
                            for x in range(self.dungeon.width)}
            self.seen.update(self.visible)
            return
        if self.player.torch_lit:
            self.visible = fov.compute_fov(
                self.dungeon, self.player.x, self.player.y, cfg.fov.torch_radius,
            )
        else:
            self.visible = fov.compute_fov(
                self.dungeon, self.player.x, self.player.y,
                cfg.fov.innate_radius, radius_sq=cfg.fov.innate_radius_sq,
            )
        ridx = self.dungeon.room_index_at(self.player.x, self.player.y)
        if self.dungeon.is_room_lit(ridx):
            for pos in fov.lit_room_tiles(self.dungeon, ridx):
                self.visible.add(pos)
        self.seen.update(self.visible)

    # --- input ---------------------------------------------------

    def handle_input(self, key):
        # Console swallows everything when open.
        if self.console_open:
            self._handle_console_input(key); return

        # Death modal: y plays again, anything else quits.
        if self.show_death:
            if key in (ord("y"), ord("Y")):
                self.wants_new_game = True
            self.running = False
            self.show_death = False
            return

        if self.show_torch_warning:
            if key in (ord("y"), ord("Y")):
                self._swap_torch()
            self.show_torch_warning = False
            return

        if self.show_quit_confirm:
            if key in (ord("y"), ord("Y")):
                self._save_and_quit()
            self.show_quit_confirm = False
            return

        if self.show_chest is not None:
            self._handle_chest_input(key); return

        if self.show_crafting:
            self._handle_crafting_input(key); return

        if self.show_eat_menu:
            self._handle_eat_input(key); return

        if self.show_wear_menu:
            self._handle_wear_input(key); return

        if self.show_drop_menu:
            self._handle_drop_input(key); return

        if self.show_drink_menu:
            self._handle_drink_input(key); return

        if self.show_help or self.show_inventory or self.show_charsheet:
            self.show_help = False
            self.show_inventory = False
            self.show_charsheet = False
            return

        if key in CONSOLE_KEYS:
            self.console_open = True
            self.console_buffer = ""
            return
        if key in HELP_KEYS:        self.show_help = True; return
        if key in INVENTORY_KEYS:   self.show_inventory = True; return
        if key in CHARSHEET_KEYS:   self.show_charsheet = True; return
        if key in CRAFT_KEYS:       self.show_crafting = True; return
        if key in QUIT_KEYS:        self.show_quit_confirm = True; return
        if key in LOG_SCROLL_UP_KEYS:   self.log.scroll(+1); return
        if key in LOG_SCROLL_DOWN_KEYS: self.log.scroll(-1); return

        # h/H is shared with vi-left/up-left. We disambiguate: harvest only
        # triggers on uppercase H, leaving lowercase h for movement.
        if key == ord("H"):
            self._do_harvest(); return
        if key in EAT_KEYS:
            self._do_eat(); return
        if key in DESCEND_KEYS:
            self._do_descend(); return
        if key in ASCEND_KEYS:
            self._do_ascend(); return

        if key in WAIT_KEYS:    self._do_wait(); return
        if key in SEARCH_KEYS:  self._do_search(); return
        if key in OPEN_KEYS:    self._do_open_or_torch_or_burn(); return
        if key in PICKUP_KEYS:  self._do_pickup_or_take(); return
        if key in TORCH_TOGGLE_KEYS:  self._do_toggle_held_torch(); return
        if key in BASH_KEYS:          self._do_bash(); return
        if key in WEAR_KEYS:          self._do_wear_open(); return
        if key in REMOVE_ARMOR_KEYS:  self._do_remove_armor(); return
        if key in DROP_KEYS:          self._do_drop_open(); return
        if key in DRINK_KEYS:         self._do_drink_open(); return
        if key in MOVE_KEYS:
            dx, dy = MOVE_KEYS[key]
            self._try_move(dx, dy); return

    # --- movement / combat ----------------------------------------

    def _try_move(self, dx, dy):
        nx, ny = self.player.x + dx, self.player.y + dy
        target_ent = self.dungeon.entity_at(nx, ny)
        if isinstance(target_ent, Monster):
            self._player_attack(target_ent)
            self._take_turn(1)
            return

        tile = self.dungeon.get_tile(nx, ny)
        if tile == DOOR_CLOSED:
            self.dungeon.set_tile(nx, ny, DOOR_OPEN)
            self.log.add(text.get("actions.open_door"))
            self._still_turns = 0
            self._take_turn(1)
            return

        if not self.dungeon.is_walkable(nx, ny):
            self.log.add(text.get("actions.bump_wall"))
            return

        was_dark = self.is_in_dark()
        self.player.move(dx, dy)
        self._still_turns = 0
        if was_dark:
            self.log.add(text.get("actions.dark_shuffle"))
        self._take_turn(cfg.movement.dark_turns_per_move if was_dark else 1)

        if not self._first_step_taken:
            self._first_step_taken = True
            self.log.add(text.get("scenes.first_step"))

        from entity import ItemOnFloor
        ent = self.dungeon.entity_at(self.player.x, self.player.y)
        if isinstance(ent, Chest) and not ent.opened:
            if ent.locked:
                self.log.add(f"There is a locked chest here. (B to bash, {ent.hp}/{ent.hp_max} HP)")
            else:
                self.log.add("There is a chest here. (press , to open)")
        elif isinstance(ent, Chest) and ent.opened:
            self.log.add("There is an opened chest here. (, to view contents)")
        elif isinstance(ent, Corpse):
            hints = ["H to harvest"]
            if self.player.torch_lit:
                hints.append("o to burn")
            self.log.add(
                f"There is a {ent.source_name} corpse here. ({', '.join(hints)})"
            )
        elif isinstance(ent, ItemOnFloor):
            self.log.add(f"There is a {ent.name} here. (, to pick up)")

        # Stairs prompt -- single key reminder when you step onto stairs.
        here_tile = self.dungeon.get_tile(self.player.x, self.player.y)
        if here_tile == STAIRS_DOWN:
            self.log.add("Stairs lead down. (> to descend)")
        elif here_tile == STAIRS_UP:
            self.log.add("Stairs lead up. (< to ascend)")

        adjacent = set(self.dungeon.torch_walls_adjacent_to(self.player.x, self.player.y))
        new_torches = adjacent - self._last_seen_torch_walls
        if new_torches:
            self.log.add("There is a torch on the wall here. (, to take, o to toggle)")
        self._last_seen_torch_walls = adjacent

    def _player_attack(self, monster):
        hit, total, crit = combat.attack_roll(
            self.player.attack_bonus, monster.ac, self.rng,
        )
        weapon = self.player.weapon_name
        if not hit:
            self.log.add(f"You swing your {weapon} at the {monster.name} -- miss. ({total} vs AC {monster.ac})")
            return
        dmg = combat.damage_roll(
            self.player.damage_dice, self.player.damage_die,
            self.player.damage_bonus, crit=crit, rng=self.rng,
        )
        monster.hp -= dmg
        crit_str = " *critical hit!*" if crit else ""
        self.log.add(f"You hit the {monster.name} for {dmg} damage.{crit_str}")
        if monster.hp <= 0:
            self.log.add(f"The {monster.name} dies. (+{monster.xp} XP)")
            self.player.kills += 1
            # Gold drop (configured per monster kind).
            gmin = getattr(monster, 'gold_min', 0)
            gmax = getattr(monster, 'gold_max', 0)
            if gmax > 0:
                drop = self.rng.randint(gmin, gmax)
                if drop > 0:
                    self.player.add_gold(drop)
                    self.log.add(f"You loot {drop} gold from the {monster.name}.")
            # Award XP -- may level up. Capture stats before to compute deltas.
            old_hp_max = self.player.hp_max
            old_prof = self.player.proficiency_bonus()
            new_level = self.player.add_xp(monster.xp)
            if new_level is not None:
                self.log.add("=" * 28)
                self.log.add(f"** LEVEL UP -- you are now level {new_level}! **")
                gained = self.player.hp_max - old_hp_max
                self.log.add(f"   Max HP: {old_hp_max} -> {self.player.hp_max} (+{gained}); fully healed.")
                new_prof = self.player.proficiency_bonus()
                if new_prof != old_prof:
                    self.log.add(f"   Proficiency bonus: +{old_prof} -> +{new_prof}")
                if self.player.equipped_weapon:
                    self.log.add(
                        f"   {self.player.equipped_weapon}: +{self.player.attack_bonus} hit, "
                        f"{self.player.damage_dice}d{self.player.damage_die}+{self.player.damage_bonus} damage"
                    )
                self.log.add("=" * 28)
            self.dungeon.entities.remove(monster)
            self._spawn_corpse(monster)

    def _spawn_corpse(self, monster):
        # Zombies don't leave new corpses (avoids zombie-zombie chains).
        if monster.is_zombie:
            return
        kind = monster.source_kind
        if kind == "rat":
            yield_ = {"meat_scraps": 1}
            color = "red"
        else:
            yield_ = {}
            color = monster.color
        corpse = Corpse(
            monster.x, monster.y,
            source_name=monster.name,
            source_color=color,
            harvest_yield=yield_,
            zombify_at_turn=self.player.turn + cfg.corpse.zombify_after_turns,
            source_depth=self.depth,
        )
        self.dungeon.entities.append(corpse)

    def _monster_attack(self, monster):
        hit, total, crit = combat.attack_roll(
            monster.attack_bonus, self.player.ac, self.rng,
        )
        if not hit:
            self.log.add(f"The {monster.name} bites at you -- misses.")
            return
        dmg = combat.damage_roll(
            monster.damage_dice, monster.damage_die,
            monster.damage_bonus, crit=crit, rng=self.rng,
        )
        self.player.hp -= dmg
        crit_str = " *critical!*" if crit else ""
        self.log.add(f"The {monster.name} bites you for {dmg}.{crit_str}")
        if self.player.hp <= 0:
            self.player.hp = 0
            self.log.add(text.get("scenes.game_over"))
            self.show_death = True
            entry, scores = record_death_score(self.player, self.depth)
            self.death_entry = entry
            self.death_scores = scores
            try:
                if SAVE_FILE.exists():
                    SAVE_FILE.unlink()
            except OSError:
                pass

    # --- actions -------------------------------------------------

    def _do_wait(self):
        self.log.add(text.get("actions.wait"))
        self._still_turns += 1
        self._take_turn(1)
        self._maybe_rest_in_place_tick()

    def _do_search(self):
        self.log.add(text.get("actions.search_nothing"))
        self._still_turns += 1
        self._take_turn(1)
        self._maybe_rest_in_place_tick()

    def _do_open_or_torch_or_burn(self):
        # 1) Standing on a corpse + holding a lit torch -> burn.
        ent = self.dungeon.entity_at(self.player.x, self.player.y)
        if isinstance(ent, Corpse) and self.player.torch_lit:
            self.dungeon.entities.remove(ent)
            self.player.torch_charges = max(
                0, self.player.torch_charges - cfg.corpse.burn_torch_charge_cost,
            )
            self.log.add(f"You burn the {ent.name} with your torch.")
            self._take_turn(1)
            return

        # 2) Adjacent closed door -> open.
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                if dx == 0 and dy == 0: continue
                tx, ty = self.player.x + dx, self.player.y + dy
                if self.dungeon.get_tile(tx, ty) == DOOR_CLOSED:
                    self.dungeon.set_tile(tx, ty, DOOR_OPEN)
                    self.log.add(text.get("actions.open_door"))
                    self._still_turns = 0
                    self._take_turn(1)
                    return

        # 3) Adjacent wall torch -> toggle.
        for pos in self.dungeon.torch_walls_adjacent_to(self.player.x, self.player.y):
            new_state = self.dungeon.toggle_torch_wall(pos)
            self.log.add(text.get("actions.relight_wall_torch") if new_state
                         else text.get("actions.douse_wall_torch"))
            self._take_turn(1)
            return
        self.log.add("There's nothing to open here.")

    def _do_pickup_or_take(self):
        ent = self.dungeon.entity_at(self.player.x, self.player.y)
        # Items dropped on the floor.
        from entity import ItemOnFloor
        if isinstance(ent, ItemOnFloor):
            if self.player.add_item(ent.item_kind):
                self.log.add(f"You pick up the {ent.name}.")
                self.dungeon.entities.remove(ent)
                self._auto_light_if_first()
                self._take_turn(1)
            else:
                self.log.add(f"Your pack can't hold the {ent.name}.")
            return
        if isinstance(ent, Chest):
            if ent.locked:
                self.log.add("This chest is locked. (B to bash)")
                return
            if not ent.opened:
                ent.opened = True
                self.log.add(text.get("actions.chest_opened"))
                gold = getattr(ent, "gold", 0)
                if gold > 0:
                    self.player.add_gold(gold)
                    ent.gold = 0
                    self.log.add(f"You find {gold} gold pieces in the chest!")
                self._take_turn(1)
            self.show_chest = ent
            return
        adjacent = list(self.dungeon.torch_walls_adjacent_to(self.player.x, self.player.y))
        if adjacent:
            self._take_wall_torch(adjacent[0]); return
        self.log.add("Nothing here to pick up.")

    def _take_wall_torch(self, pos):
        if not self.player.add_torch():
            self.log.add(text.get("actions.torch_full")); return
        self.dungeon.take_torch_wall(pos)
        self.log.add(text.get("actions.take_torch_from_wall"))
        self._auto_light_if_first()
        self._take_turn(1)

    def _auto_light_if_first(self):
        if not self.player.auto_light_next: return
        if self.player.torch_lit or self.player.torches <= 0: return
        if self.player.light_torch(self.rng):
            self.player.auto_light_next = False
            self._torch_warned = False
            self.log.add(text.get("actions.first_torch_lit"))

    def _do_toggle_held_torch(self):
        if self.player.torch_lit:
            if self.player.douse_torch():
                self.log.add(text.get("actions.douse_torch"))
                self._take_turn(1)
            return
        if self.player.torches <= 0:
            self.log.add(text.get("actions.no_torch_to_light")); return
        if self.player.light_torch(self.rng):
            self.player.auto_light_next = False
            self._torch_warned = False
            self.log.add(text.get("actions.light_torch"))
            self._take_turn(1)

    def _swap_torch(self):
        if self.player.torches <= 0: return
        if self.player.torch_lit:
            self.player.douse_torch()
            self.player.add_wood_scraps(1)
        if self.player.light_torch(self.rng):
            self._torch_warned = False
            self.log.add(text.get("actions.light_torch"))

    def _do_harvest(self):
        ent = self.dungeon.entity_at(self.player.x, self.player.y)
        if not isinstance(ent, Corpse):
            self.log.add("Nothing here to harvest."); return
        if not ent.harvest_yield:
            self.log.add(f"The {ent.name} can't be harvested."); return
        for k, v in ent.harvest_yield.items():
            if k == "meat_scraps":
                self.player.meat_scraps += v
                self.log.add(
                    f"You harvest the {ent.name}. "
                    f"(meat scraps: {self.player.meat_scraps}/{cfg.crafting.ration_from_scraps.meat_scraps_cost})"
                )
        self.dungeon.entities.remove(ent)
        self._take_turn(1)

    def _do_eat(self):
        items = self.eat_recipes()
        if not items:
            self.log.add("You have nothing edible in your pack."); return
        self.show_eat_menu = True

    def eat_recipes(self):
        """List of (letter, name, count, can_eat) for the eat modal."""
        items = []
        i = 0
        if self.player.rations > 0:
            items.append((chr(ord("a") + i), "ration", self.player.rations, True))
            i += 1
        return items

    def _handle_eat_input(self, key):
        if key in CLOSE_MODAL_KEYS:
            self.show_eat_menu = False; return
        if ord("a") <= key <= ord("z"):
            idx = key - ord("a")
            items = self.eat_recipes()
            if 0 <= idx < len(items):
                _, name, _, can = items[idx]
                if can:
                    self._eat_named(name)
                    self.show_eat_menu = False

    def _eat_named(self, name):
        if name == "ration":
            if self.player.rations <= 0:
                return
            self.player.eat_ration(self.rng)
            self.log.add(text.get("actions.eat_ration"))
            self._take_turn(1)

    # --- stairs / level switching --------------------------------

    def _do_descend(self):
        tile = self.dungeon.get_tile(self.player.x, self.player.y)
        if tile != STAIRS_DOWN:
            self.log.add("There are no down-stairs here.")
            return
        if self.depth >= self.max_depth:
            self.log.add("This is the deepest level. There is no way further down.")
            return
        self.depth += 1
        self.player.depth = self.depth
        if self.depth in self.levels:
            self.dungeon = self.levels[self.depth]
            sx, sy = self.dungeon.stairs_up
        else:
            new_dungeon = Dungeon()
            new_dungeon.generate(rng=self.rng, depth=self.depth)
            sx, sy = new_dungeon.player_start
            new_dungeon.set_tile(sx, sy, STAIRS_UP)
            new_dungeon.stairs_up = (sx, sy)
            self.levels[self.depth] = new_dungeon
            self.dungeon = new_dungeon
        self.player.x, self.player.y = sx, sy
        self._last_seen_torch_walls = set()
        self.recompute_fov()
        self.log.add(f"You descend to depth {self.depth}.")

    def _do_ascend(self):
        tile = self.dungeon.get_tile(self.player.x, self.player.y)
        if tile != STAIRS_UP:
            self.log.add("There are no up-stairs here.")
            return
        if self.depth <= 1:
            self.log.add("There's nowhere up from here.")
            return
        self.depth -= 1
        self.player.depth = self.depth
        self.dungeon = self.levels[self.depth]
        self.player.x, self.player.y = self.dungeon.stairs_down
        self._last_seen_torch_walls = set()
        self.recompute_fov()
        self.log.add(f"You climb back up to depth {self.depth}.")

    # --- chest modal --------------------------------------------

    def _handle_chest_input(self, key):
        chest = self.show_chest
        if key in CLOSE_MODAL_KEYS:
            self.show_chest = None; return
        if key in TAKE_ALL_KEYS:
            self._chest_take_all(chest); return
        if ord("a") <= key <= ord("z"):
            idx = key - ord("a")
            if 0 <= idx < len(chest.contents):
                self._chest_take_index(chest, idx)
            return

    def _chest_take_index(self, chest, idx):
        item = chest.contents[idx]
        if self._take_item_into_player(item):
            chest.contents.pop(idx)
            self.log.add(f"You take the {item}.")
            self._auto_light_if_first()
        else:
            self.log.add(text.get("actions.torch_full") if item == "torch" else "Your pack is full.")

    def _chest_take_all(self, chest):
        if not chest.contents: return
        taken, remaining = [], []
        for item in chest.contents:
            (taken if self._take_item_into_player(item) else remaining).append(item)
        chest.contents = remaining
        if taken:
            self.log.add(f"You take {len(taken)} item{'s' if len(taken)!=1 else ''} from the chest.")
            self._auto_light_if_first()
        if remaining:
            self.log.add("Some items wouldn't fit in your pack.")

    def _take_item_into_player(self, item):
        if item == "torch":
            return self.player.add_torch()
        return self.player.add_item(item)

    # --- crafting modal -----------------------------------------

    def crafting_recipes(self):
        """Return list of (key_letter, name, can_craft, requirements_str)."""
        recipes = []
        cost = cfg.crafting.ration_from_scraps.meat_scraps_cost
        recipes.append((
            "a", "ration",
            self.player.meat_scraps >= cost,
            f"{cost} meat scraps (you have {self.player.meat_scraps})",
        ))
        return recipes

    def _handle_crafting_input(self, key):
        if key in CLOSE_MODAL_KEYS:
            self.show_crafting = False; return
        if ord("a") <= key <= ord("z"):
            idx = key - ord("a")
            recipes = self.crafting_recipes()
            if 0 <= idx < len(recipes):
                self._craft(idx)

    def _craft(self, idx):
        recipes = self.crafting_recipes()
        letter, name, can, req = recipes[idx]
        if not can:
            self.log.add(f"You can't craft a {name}: needs {req}.")
            return
        if name == "ration":
            cost = cfg.crafting.ration_from_scraps.meat_scraps_cost
            self.player.meat_scraps -= cost
            self.player.add_ration(1)
            self.log.add(f"You craft a ration from meat scraps. (rations: {self.player.rations})")
            self._take_turn(1)



    # --- drinking potions ---------------------------------------

    def drink_recipes(self):
        items = []
        i = 0
        if self.player.potions > 0:
            items.append((chr(ord("a") + i), "potion of healing", self.player.potions, True))
            i += 1
        return items

    def _do_drink_open(self):
        if not self.drink_recipes():
            self.log.add("You have nothing to drink.")
            return
        self.show_drink_menu = True

    def _handle_drink_input(self, key):
        if key in CLOSE_MODAL_KEYS:
            self.show_drink_menu = False; return
        if ord("a") <= key <= ord("z"):
            idx = key - ord("a")
            opts = self.drink_recipes()
            if 0 <= idx < len(opts):
                _, name, _, can = opts[idx]
                if can and name == "potion of healing":
                    healed = self.player.drink_potion_healing(self.rng)
                    self.log.add(f"You drink the potion of healing. (+{healed} HP)")
                    self._take_turn(1)
                self.show_drink_menu = False

    # --- bashing chests --------------------------------------------

    def _do_bash(self):
        # Find a chest adjacent or on tile.
        target = None
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                ent = self.dungeon.entity_at(self.player.x + dx, self.player.y + dy)
                if isinstance(ent, Chest) and not ent.opened:
                    target = ent; break
            if target: break
        if target is None:
            self.log.add("There's nothing here to bash.")
            return
        # Attack roll vs chest AC.
        hit, total, crit = combat.attack_roll(
            self.player.attack_bonus, target.ac, self.rng,
        )
        if hit:
            dmg = combat.damage_roll(
                self.player.damage_dice, self.player.damage_die,
                self.player.damage_bonus, crit=crit, rng=self.rng,
            )
            target.hp -= dmg
            crit_str = " *crit*" if crit else ""
            self.log.add(f"You bash the chest for {dmg}{crit_str}. ({max(0, target.hp)}/{target.hp_max} HP)")
            if target.hp <= 0:
                target.locked = False
                target.opened = True
                self.log.add("The chest splinters open!")
                gold = getattr(target, "gold", 0)
                if gold > 0:
                    self.player.add_gold(gold)
                    target.gold = 0
                    self.log.add(f"Coins spill out -- {gold} gold pieces.")
        else:
            self.log.add(f"Your blow glances off the chest. ({total} vs AC {target.ac})")
        # Noise. Each attempt adds noise; a roll triggers a spawn.
        self.bash_noise += cfg.bash.noise_per_attempt
        if self.rng.random() * 100 < self.bash_noise:
            self.bash_noise = 0.0
            self._bash_summon()
        self._take_turn(1)


    def _bash_summon(self):
        """Spawn a depth-appropriate monster group from the noise check."""
        if self.depth in (1, 2):
            kind, count = "rat", 3
        elif self.depth == 3:
            kind, count = "giant_rat", 1
        else:
            kind = cfg.bash.spawn_rules.default_kind
            count = cfg.bash.spawn_rules.default_count
        spawned_any = None
        for _ in range(count):
            m = self.dungeon._spawn_monster_of_kind(
                self.rng, kind,
                exclude_room_indices={0} if self.depth == 1 else set(),
                min_distance_from=(self.player.x, self.player.y),
                min_distance=cfg.bash.spawn_min_distance,
            )
            if m is not None:
                spawned_any = m
        if spawned_any is None:
            return
        if (spawned_any.x, spawned_any.y) in self.visible:
            self.log.add(
                f"The noise rouses {count} {spawned_any.name}{'s' if count != 1 else ''} -- they close in!"
            )
        else:
            self.log.add(f"Something skitters in the dark, drawn by the noise.")

    # --- equipment: wear / remove / drop ---------------------------

    def wearable_items(self):
        """Inventory entries the player could wear, wield, or equip.
        Returns list of (letter, name, kind) where kind is
        'armor', 'shield', or 'weapon'."""
        out = []
        i = 0
        for item in self.player.inventory:
            if item == "leather_armor":
                out.append((chr(ord("a") + i), item, "armor")); i += 1
            elif item == "shield":
                out.append((chr(ord("a") + i), item, "shield")); i += 1
            elif item in ("dagger", "club"):
                out.append((chr(ord("a") + i), item, "weapon")); i += 1
        return out

    def droppable_items(self):
        items = []
        i = 0
        if self.player.torches > 0:
            items.append((chr(ord("a") + i), "torch", self.player.torches)); i += 1
        if self.player.rations > 0:
            items.append((chr(ord("a") + i), "ration", self.player.rations)); i += 1
        if self.player.potions > 0:
            items.append((chr(ord("a") + i), "potion_healing", self.player.potions)); i += 1
        for entry in self.player.inventory:
            items.append((chr(ord("a") + i), entry, 1)); i += 1
        if self.player.equipped_armor:
            items.append((chr(ord("a") + i), self.player.equipped_armor + " (worn)", 1)); i += 1
        if self.player.equipped_shield:
            items.append((chr(ord("a") + i), self.player.equipped_shield + " (worn)", 1)); i += 1
        return items

    def _do_wear_open(self):
        if not self.wearable_items():
            self.log.add("You have nothing to wear.")
            return
        self.show_wear_menu = True

    def _handle_wear_input(self, key):
        if key in CLOSE_MODAL_KEYS:
            self.show_wear_menu = False; return
        if ord("a") <= key <= ord("z"):
            idx = key - ord("a")
            opts = self.wearable_items()
            if 0 <= idx < len(opts):
                _, name, kind = opts[idx]
                if kind == "armor" and self.player.equip_armor(name):
                    self.log.add(f"You put on the {name.replace('_', ' ')}. (AC {self.player.ac})")
                    self._take_turn(1)
                elif kind == "weapon" and self.player.equip_weapon(name):
                    self.log.add(
                        f"You wield the {name}. "
                        f"(+{self.player.attack_bonus} hit, "
                        f"{self.player.damage_dice}d{self.player.damage_die}+{self.player.damage_bonus})"
                    )
                    self._take_turn(1)
                elif kind == "shield" and self.player.equip_shield(name):
                    self.log.add(f"You ready the shield. (AC {self.player.ac})")
                    self._take_turn(1)
                self.show_wear_menu = False

    def _do_remove_armor(self):
        # Prefer to remove armor; if nothing worn, take off the shield.
        name = self.player.remove_armor()
        if name is None:
            name = self.player.remove_shield()
        if name is None:
            self.log.add("You have nothing equipped.")
            return
        self.log.add(f"You take off the {name.replace('_', ' ')}. (AC {self.player.ac})")
        self._take_turn(1)

    def _do_drop_open(self):
        if not self.droppable_items():
            self.log.add("You have nothing to drop.")
            return
        self.show_drop_menu = True

    def _handle_drop_input(self, key):
        if key in CLOSE_MODAL_KEYS:
            self.show_drop_menu = False; return
        if ord("a") <= key <= ord("z"):
            idx = key - ord("a")
            opts = self.droppable_items()
            if 0 <= idx < len(opts):
                _, name, _ = opts[idx]
                self._drop_item(name)
                self.show_drop_menu = False
        self.show_drink_menu = False

    def _drop_item(self, name):
        from entity import ItemOnFloor
        worn = name.endswith(" (worn)")
        if worn:
            name = name[: -len(" (worn)")]
            if name == "shield" and self.player.equipped_shield == "shield":
                self.player.equipped_shield = None
            else:
                self.player.equipped_armor = None
        elif name == "torch":
            if self.player.torches <= 0: return
            self.player.torches -= 1
        elif name == "ration":
            if self.player.rations <= 0: return
            self.player.rations -= 1
        elif name == "potion_healing":
            if self.player.potions <= 0: return
            self.player.potions -= 1
        else:
            if name in self.player.inventory:
                self.player.inventory.remove(name)
            else:
                return
        item = ItemOnFloor(self.player.x, self.player.y, name)
        self.dungeon.entities.append(item)
        self.log.add(f"You drop the {name.replace('_', ' ')}.")
        self._take_turn(1)

    # --- turn ---------------------------------------------------

    def _take_turn(self, turns=1):
        for _ in range(turns):
            self.player.turn += 1
            # Torch burn
            if self.player.torch_lit and self.player.torch_charges > 0:
                self.player.torch_charges -= 1
                if self.player.torch_charges <= 0:
                    self.player.torch_lit = False
                    self.player.add_wood_scraps(1)
                    self._torch_warned = False
                    self.log.add(text.get("actions.torch_burns_out"))
            # Monster turns
            self._monster_turns()
            # Zombification check
            self._check_zombification()
            # Spawn timer
            self._monster_spawn_counter += 1
            if self._monster_spawn_counter >= cfg.monsters.spawn_interval:
                self._monster_spawn_counter = 0
                self._spawn_wave()
            # Hunger ticks (combat-end bonus is handled below).
            self._handle_hunger()
            # Regen ticks (uses hunger-aware combat detection)
            self._handle_regen()
        self.log.reset_scroll()
        self.recompute_fov()
        self._maybe_torch_warning()

    def _spawn_wave(self):
        n = cfg.monsters.spawn_rats_base + (self.depth - 1) * cfg.monsters.spawn_rats_per_depth
        for _ in range(n):
            m = self.dungeon.spawn_random_monster(
                self.rng, depth=self.depth, player_level=self.player.level,
                exclude_room_indices={0} if self.depth == 1 else set(),
                min_distance_from=(self.player.x, self.player.y),
                min_distance=cfg.monsters.spawn_min_distance_from_player,
            )
            if m is not None and (m.x, m.y) in self.visible:
                self.log.add(f"A {m.name} appears in your view.")

    def _check_zombification(self):
        for ent in list(self.dungeon.entities):
            if not isinstance(ent, Corpse): continue
            if self.player.turn < ent.zombify_at_turn: continue
            zombie = make_zombie_from_corpse(ent)
            if zombie is None: continue
            self.dungeon.entities.remove(ent)
            self.dungeon.entities.append(zombie)
            if (zombie.x, zombie.y) in self.visible:
                self.log.add(f"The {ent.name} stirs and rises as a zombie!")

    def _maybe_rest_in_place_tick(self):
        if self._still_turns > 0 and self._still_turns % cfg.rest.rest_in_place_turns == 0:
            if self.player.hp < self.player.hp_max:
                self.player.hp += 1
                self.log.add("You rest. You feel a little better. (+1 HP)")

    def _handle_regen(self):
        in_combat = bool(self.visible_monsters())
        if in_combat:
            self._regen_counter = 0
        else:
            self._regen_counter += 1
            if self._regen_counter >= cfg.rest.passive_regen_turns:
                self._regen_counter = 0
                if self.player.hp < self.player.hp_max:
                    self.player.hp += 1
        if self.in_spawn_room() and not in_combat:
            self._safe_regen_counter += 1
            if self._safe_regen_counter >= cfg.rest.spawn_room_regen_turns:
                self._safe_regen_counter = 0
                if self.player.hp < self.player.hp_max:
                    self.player.hp += 1
        else:
            self._safe_regen_counter = 0

    def _handle_hunger(self):
        # Detect combat transitions for the hunger-cost penalty.
        in_combat_now = bool(self.visible_monsters())
        if self._was_in_combat and not in_combat_now:
            self.player.hunger_counter += self.rng.randint(
                cfg.hunger.combat_penalty_min, cfg.hunger.combat_penalty_max,
            )
        self._was_in_combat = in_combat_now
        # Per-turn tick.
        self.player.hunger_counter += 1
        if self.player.hunger_counter >= self.player.hunger_threshold:
            self.player.hunger_counter = 0
            self.player.hunger_threshold = self.rng.randint(
                cfg.hunger.min_turns_per_drop, cfg.hunger.max_turns_per_drop,
            )
            if self.player.hunger > 0:
                self.player.hunger -= 1

    def _maybe_torch_warning(self):
        if not self.player.torch_lit:
            self._torch_warned = False; return
        if self._torch_warned: return
        if self.player.torch_charges <= cfg.torches.warning_threshold:
            self._torch_warned = True
            if self.player.torches > 0:
                self.show_torch_warning = True
            else:
                self.log.add("Your torch is sputtering -- and you have no spare.")

    # --- monster AI ---------------------------------------------

    def _monster_turns(self):
        for monster in list(self.dungeon.entities):
            if not isinstance(monster, Monster): continue
            if monster.hp <= 0: continue
            self._take_monster_turn(monster)

    def _take_monster_turn(self, monster):
        dx = self.player.x - monster.x
        dy = self.player.y - monster.y
        dist = max(abs(dx), abs(dy))
        sees_player = (dist <= monster.sight_range
                       and fov.has_los(self.dungeon, monster.x, monster.y,
                                       self.player.x, self.player.y))
        if sees_player:
            monster.aware_of_player = True
            if dist == 1:
                self._monster_attack(monster); return
            self._monster_step_toward(monster); return
        # Wander -- pause every 2-3 moves (random).
        monster.aware_of_player = False
        if monster.moves_since_pause >= monster.next_pause_at:
            monster.moves_since_pause = 0
            monster.next_pause_at = self.rng.randint(
                monster.move_pause_min, monster.move_pause_max,
            )
            return
        self._monster_random_step(monster)

    def _monster_step_toward(self, monster):
        dx = self.player.x - monster.x
        dy = self.player.y - monster.y
        sx = (1 if dx > 0 else (-1 if dx < 0 else 0))
        sy = (1 if dy > 0 else (-1 if dy < 0 else 0))
        for tx, ty in (
            (monster.x + sx, monster.y + sy),
            (monster.x + sx, monster.y),
            (monster.x, monster.y + sy),
        ):
            if self._monster_can_step(monster, tx, ty):
                monster.x, monster.y = tx, ty
                return

    def _monster_random_step(self, monster):
        options = [(-1,0),(1,0),(0,-1),(0,1),(-1,-1),(1,-1),(-1,1),(1,1)]
        self.rng.shuffle(options)
        for dx, dy in options:
            tx, ty = monster.x + dx, monster.y + dy
            if self._monster_can_step(monster, tx, ty):
                monster.x, monster.y = tx, ty
                monster.moves_since_pause += 1
                return

    def _monster_can_step(self, monster, x, y):
        if not self.dungeon.in_bounds(x, y): return False
        if not self.dungeon.tiles[y][x].walkable: return False
        if (x, y) == (self.player.x, self.player.y): return False
        other = self.dungeon.entity_at(x, y)
        if other is not None and other is not monster and other.blocks_movement:
            return False
        return True

    # --- save / load --------------------------------------------

    @classmethod
    def has_save(cls):
        return SAVE_FILE.exists()

    def save(self):
        try:
            with SAVE_FILE.open("wb") as f:
                pickle.dump(self, f)
            return True
        except Exception:
            return False

    @classmethod
    def load(cls):
        try:
            with SAVE_FILE.open("rb") as f:
                return pickle.load(f)
        except Exception:
            return None

    def _save_and_quit(self):
        self.save()
        self.running = False
        self.log.add("Game saved.")

    # --- console ------------------------------------------------

    def _handle_console_input(self, key):
        if key == KEY_ESCAPE or key in CONSOLE_KEYS:
            self._close_console(); return
        if key in KEY_ENTER_VALUES:
            cmd = self.console_buffer.strip()
            self.console_buffer = ""
            if cmd: self._execute_console(cmd)
            return
        if key in KEY_BACKSPACE_VALUES:
            self.console_buffer = self.console_buffer[:-1]; return
        if 32 <= key <= 126 and len(self.console_buffer) < 200:
            self.console_buffer += chr(key)

    def _close_console(self):
        self.console_open = False
        self.console_buffer = ""

    def _console_print(self, line):
        self.console_output.append(line)

    def _execute_console(self, cmd):
        parts = cmd.split()
        if not parts: return
        name, args = parts[0].lower(), parts[1:]
        try:
            handler = self._CONSOLE_COMMANDS.get(name)
            if handler is None:
                self._console_print(f"unknown: {name} (try 'help')"); return
            handler(self, args)
        except Exception as e:
            self._console_print(f"error: {e}")

    def _cmd_help(self, args):
        self._console_print(text.get("ui.console_help"))

    def _cmd_where(self, args):
        p = self.player
        ridx = self.dungeon.room_index_at(p.x, p.y)
        room = f"room {ridx}" if ridx is not None else "corridor/void"
        lit = "lit" if self.dungeon.is_room_lit(ridx) else "dark"
        self._console_print(
            f"x={p.x} y={p.y} depth={p.depth} ({room}, {lit}) "
            f"hp={p.hp}/{p.hp_max} xp={p.xp} hunger={p.hunger}/{cfg.hunger.max}"
        )

    def _cmd_heal(self, args):
        self.player.hp = self.player.hp_max
        self._console_print(f"HP restored to {self.player.hp_max}")

    def _cmd_mana(self, args):
        self.player.mp = self.player.mp_max
        self._console_print(f"MP restored to {self.player.mp_max}")

    def _cmd_tp(self, args):
        if len(args) != 2: self._console_print("usage: tp X Y"); return
        try: x, y = int(args[0]), int(args[1])
        except ValueError: self._console_print("usage: tp X Y"); return
        if not self.dungeon.in_bounds(x, y):
            self._console_print("out of bounds"); return
        self.player.x, self.player.y = x, y
        self.recompute_fov()
        self._console_print(f"teleported to ({x},{y})")

    def _cmd_level(self, args):
        if len(args) != 1: self._console_print("usage: level N"); return
        try: n = int(args[0])
        except ValueError: self._console_print("usage: level N"); return
        self.player.depth = n
        self._console_print(f"depth label set to {n}")

    def _cmd_clear(self, args):
        self.log.messages.clear()
        self._console_print("log cleared")

    def _cmd_reveal(self, args):
        self.debug_reveal_map = not self.debug_reveal_map
        self._console_print(f"reveal-map {'on' if self.debug_reveal_map else 'off'}")

    def _cmd_light(self, args):
        self.debug_full_light = not self.debug_full_light
        self.recompute_fov()
        self._console_print(f"full-light {'on' if self.debug_full_light else 'off'}")

    def _cmd_close(self, args):
        self._close_console()

    def _cmd_torch(self, args):
        if not args:
            self._console_print(
                f"pack: {self.player.torches}, lit: {self.player.torch_lit}, "
                f"charges: {self.player.torch_charges}, scraps: {self.player.wood_scraps}"
            ); return
        if args[0] == "lit":
            ok = self.player.light_torch(self.rng)
            if ok: self.player.auto_light_next = False; self._torch_warned = False
            self.recompute_fov()
            self._console_print("lit one" if ok else "couldn't light"); return
        if args[0] == "douse":
            ok = self.player.douse_torch()
            self.recompute_fov()
            self._console_print("doused" if ok else "no torch lit"); return
        try: n = int(args[0].lstrip("+"))
        except ValueError: self._console_print("usage: torch [N|lit|douse]"); return
        for _ in range(max(0, n)): self.player.add_torch()
        self._console_print(f"pack: {self.player.torches}")

    def _cmd_spawn(self, args):
        m = self.dungeon.spawn_random_monster(
            self.rng, depth=self.depth, player_level=self.player.level,
            exclude_room_indices={0} if self.depth == 1 else set(),
        )
        if m: self._console_print(f"spawned {m.name} at ({m.x},{m.y}) hp={m.hp}")
        else: self._console_print("couldn't spawn")

    def _cmd_kill(self, args):
        before = sum(1 for e in self.dungeon.entities if isinstance(e, Monster))
        self.dungeon.entities = [e for e in self.dungeon.entities if not isinstance(e, Monster)]
        self._console_print(f"removed {before} monsters")

    def _cmd_descend(self, args):
        # Force descent regardless of standing on stairs.
        if self.depth >= self.max_depth:
            self._console_print("at max depth"); return
        self.depth += 1; self.player.depth = self.depth
        if self.depth in self.levels:
            self.dungeon = self.levels[self.depth]
            self.player.x, self.player.y = self.dungeon.stairs_up
        else:
            new_dungeon = Dungeon()
            new_dungeon.generate(rng=self.rng, depth=self.depth)
            sx, sy = new_dungeon.player_start
            new_dungeon.set_tile(sx, sy, STAIRS_UP)
            new_dungeon.stairs_up = (sx, sy)
            self.levels[self.depth] = new_dungeon
            self.dungeon = new_dungeon
            self.player.x, self.player.y = sx, sy
        self.recompute_fov()
        self._console_print(f"descended to depth {self.depth}")

    def _cmd_hunger(self, args):
        if not args:
            self._console_print(f"hunger {self.player.hunger}/{cfg.hunger.max}, counter={self.player.hunger_counter}/{self.player.hunger_threshold}")
            return
        try: n = int(args[0])
        except ValueError: self._console_print("usage: hunger [N]"); return
        self.player.hunger = max(0, min(cfg.hunger.max, n))
        self._console_print(f"hunger set to {self.player.hunger}")

    _CONSOLE_COMMANDS = {
        "help":   _cmd_help,   "where":  _cmd_where,
        "heal":   _cmd_heal,   "mana":   _cmd_mana,
        "tp":     _cmd_tp,     "level":  _cmd_level,
        "clear":  _cmd_clear,  "reveal": _cmd_reveal,
        "light":  _cmd_light,  "close":  _cmd_close,
        "torch":  _cmd_torch,  "spawn":  _cmd_spawn,
        "kill":   _cmd_kill,   "descend": _cmd_descend,
        "hunger": _cmd_hunger,
    }
