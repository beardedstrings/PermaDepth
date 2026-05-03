"""Game entities -- anything that occupies a tile.

Numerical stats come from `config.toml` via `config.cfg`. Wall torches
are tracked on the dungeon, not as entities.
"""
from __future__ import annotations

import random

from config import cfg


class Entity:
    def __init__(self, x, y, glyph, name, color="white", blocks_movement=False):
        self.x = x
        self.y = y
        self.glyph = glyph
        self.name = name
        self.color = color
        self.blocks_movement = blocks_movement
        self.render_order = 0

    def move(self, dx, dy):
        self.x += dx
        self.y += dy


class Chest(Entity):
    def __init__(self, x, y, *, locked=False, hp=None, ac=None, pick_dc=None,
                 rng=None):
        super().__init__(x=x, y=y, glyph="&", name="chest", color="yellow",
                         blocks_movement=False)
        self.opened = False
        self.locked = locked
        self.contents = []
        c = cfg.chest
        rng = rng or random
        self.ac      = ac      if ac      is not None else c.ac
        self.pick_dc = pick_dc if pick_dc is not None else c.pick_dc
        if hp is None:
            hp = rng.randint(c.hp_min, c.hp_max)
        self.hp_max = hp
        self.hp = hp
        self.render_order = 1


class Corpse(Entity):
    """A monster's remains. Can be harvested or burned, otherwise turns
    into a zombie of the source type after `zombify_at_turn`."""

    def __init__(self, x, y, *, source_name, source_color, harvest_yield,
                 zombify_at_turn, source_depth):
        super().__init__(x=x, y=y, glyph="%", name=f"{source_name} corpse",
                         color=source_color, blocks_movement=False)
        self.source_name = source_name
        self.source_color = source_color
        self.harvest_yield = harvest_yield  # dict: e.g. {"rat_harvest": 1}
        self.zombify_at_turn = zombify_at_turn
        self.source_depth = source_depth
        self.render_order = 2


class Torch:
    name = "torch"
    glyph = "("

    @classmethod
    def fresh_charges(cls, rng=None):
        rng = rng or random
        return rng.randint(cfg.torches.min_charges, cfg.torches.max_charges)


class Player(Entity):
    """Hardcoded vertical-slice player. Stats come from cfg.player."""

    def __init__(self, x=0, y=0):
        super().__init__(x=x, y=y, glyph="@", name="Adventurer",
                         color="player", blocks_movement=True)
        p = cfg.player
        self.hp_max = p.hp_max
        self.hp = p.hp_max
        self.mp_max = 5
        self.mp = 5
        self._base_ac = p.ac
        self.equipped_weapon = "dagger"   # default starting weapon

        self.strength    = p.strength
        self.dexterity   = p.dexterity
        self.constitution= p.constitution
        self.intelligence= p.intelligence
        self.wisdom      = getattr(p, "wisdom", 10)
        self.charisma    = getattr(p, "charisma", 10)
        self.class_name  = getattr(p, "class", "Adventurer")

        self.depth = 1
        self.turn = 0
        self.xp = 0
        self.level = 1
        self.kills = 0   # for the death screen
        self.gold = 0
        self.potions = 0

        # --- inventory ---
        self.inventory = []
        self.torches = 0
        self.torch_lit = False
        self.torch_charges = 0
        self.wood_scraps = 0
        self.rations = 0
        self.meat_scraps = 0
        self.auto_light_next = True
        self.equipped_armor = None
        self.equipped_shield = None

        # --- hunger (hidden from player) ---
        self.hunger = cfg.hunger.start
        self.hunger_counter = 0
        self.hunger_threshold = random.randint(
            cfg.hunger.min_turns_per_drop, cfg.hunger.max_turns_per_drop
        )

        self.render_order = 10

    # --- inventory helpers --------------------------------------

    def add_torch(self):
        if self.torches >= cfg.torches.carry_limit:
            return False
        self.torches += 1
        return True

    def light_torch(self, rng=None):
        if self.torch_lit or self.torches <= 0:
            return False
        self.torches -= 1
        self.torch_lit = True
        self.torch_charges = Torch.fresh_charges(rng)
        return True

    def douse_torch(self):
        if not self.torch_lit:
            return False
        self.torch_lit = False
        self.torch_charges = 0
        return True

    def add_wood_scraps(self, n=1):
        self.wood_scraps += n

    def add_ration(self, n=1):
        self.rations += n

    def add_item(self, name):
        if name == "torch":
            return self.add_torch()
        if name == "ration":
            self.add_ration(); return True
        if name == "potion_healing":
            self.add_potion(); return True
        self.inventory.append(name)
        return True


    # --- equipment ----------------------------------------------

    @property
    def ac(self):
        # 10 + DEX modifier + worn-armor + shield bonuses.
        base = 10 + self.ability_mod("dex")
        if self.equipped_armor == "leather_armor":
            base += cfg.items.leather_armor.ac_bonus
        if self.equipped_shield == "shield":
            base += cfg.items.shield.ac_bonus
        return base

    def equip_armor(self, name):
        """Equip an armor item already in the inventory.
        Returns True on success."""
        if name not in self.inventory:
            return False
        # Swap any currently-equipped armor back into inventory.
        if self.equipped_armor is not None:
            self.inventory.append(self.equipped_armor)
        self.inventory.remove(name)
        self.equipped_armor = name
        return True

    def remove_armor(self):
        """Unequip currently-worn armor back into inventory."""
        if self.equipped_armor is None:
            return None
        name = self.equipped_armor
        self.equipped_armor = None
        self.inventory.append(name)
        return name



    # --- D&D 5e math helpers ----------------------------------

    def ability_mod(self, name):
        """Return the modifier for a stat name ('str','dex','con','int','wis','cha')."""
        score = {
            "str": self.strength,    "dex": self.dexterity,
            "con": self.constitution, "int": self.intelligence,
            "wis": self.wisdom,       "cha": self.charisma,
        }.get(name, 10)
        return (score - 10) // 2

    def proficiency_bonus(self):
        """5e curve: +2 at 1-4, +3 at 5-8, +4 at 9-12, +5 at 13-16, +6 at 17-20."""
        return 2 + max(0, (self.level - 1) // 4)

    # --- shield equip / remove --------------------------------

    def equip_shield(self, name="shield"):
        if name not in self.inventory:
            return False
        if self.equipped_shield is not None:
            self.inventory.append(self.equipped_shield)
        self.inventory.remove(name)
        self.equipped_shield = name
        return True

    def remove_shield(self):
        if self.equipped_shield is None:
            return None
        n = self.equipped_shield
        self.equipped_shield = None
        self.inventory.append(n)
        return n

    # --- weapon (property-based; reads cfg.weapons[<name>]) ----

    def _weapon_cfg(self):
        return getattr(cfg.weapons, self.equipped_weapon, cfg.weapons.dagger)

    @property
    def weapon_name(self):
        return self.equipped_weapon

    @property
    def attack_bonus(self):
        w = self._weapon_cfg()
        ability = getattr(w, "ability", "dex")
        proficient = getattr(w, "proficient", True)
        bonus = self.ability_mod(ability)
        if proficient:
            bonus += self.proficiency_bonus()
        # Plus any flat weapon attack_bonus override (rare).
        bonus += getattr(w, "attack_bonus", 0)
        return bonus

    @property
    def damage_dice(self):
        return self._weapon_cfg().damage_dice

    @property
    def damage_die(self):
        return self._weapon_cfg().damage_die

    @property
    def damage_bonus(self):
        w = self._weapon_cfg()
        ability = getattr(w, "ability", "dex")
        return self.ability_mod(ability) + getattr(w, "damage_bonus", 0)

    def equip_weapon(self, name):
        """Pick up a weapon from the inventory and wield it. The
        currently-wielded weapon swaps back into the inventory."""
        if name not in self.inventory:
            return False
        self.inventory.append(self.equipped_weapon)
        self.inventory.remove(name)
        self.equipped_weapon = name
        return True

    # --- leveling ----------------------------------------------

    def xp_threshold_for(self, level):
        """XP needed to be at the given level (cumulative)."""
        table = list(cfg.player.leveling.xp_table)
        idx = max(1, min(level, len(table))) - 1
        return table[idx]

    def add_xp(self, amount):
        """Returns the new level if the player leveled up, else None."""
        self.xp += amount
        gained = None
        table = list(cfg.player.leveling.xp_table)
        # Step up while we cross thresholds.
        while self.level < len(table):
            next_threshold = table[self.level]  # XP needed for next level
            if self.xp < next_threshold:
                break
            self.level += 1
            self.hp_max += cfg.player.leveling.hp_per_level
            self.hp = self.hp_max  # full heal on level up
            gained = self.level
        return gained

    # --- potions ------------------------------------------------

    def add_potion(self, n=1):
        self.potions += n

    def drink_potion_healing(self, rng=None):
        if self.potions <= 0:
            return 0
        rng = rng or random
        c = cfg.items.potion_healing
        roll = c.heal_bonus
        for _ in range(c.heal_dice):
            roll += rng.randint(1, c.heal_die)
        before = self.hp
        self.hp = min(self.hp_max, self.hp + roll)
        self.potions -= 1
        return self.hp - before

    # --- gold ---------------------------------------------------

    def add_gold(self, n):
        self.gold += n

    def eat_ration(self, rng=None):
        if self.rations <= 0:
            return 0
        rng = rng or random
        restore = rng.randint(cfg.hunger.ration_restore_min, cfg.hunger.ration_restore_max)
        self.rations -= 1
        self.hunger = min(cfg.hunger.max, self.hunger + restore)
        return restore



    # --- descriptive labels (player-facing UX) ----------------

    def hunger_label(self):
        """Word for hunger level (player-facing -- never the number)."""
        h = self.hunger
        if h >= 10: return "Stuffed"
        if h >= 8:  return "Sated"
        if h >= 6:  return "Fine"
        if h >= 4:  return "Peckish"
        if h >= 2:  return "Hungry"
        if h >= 1:  return "Famished"
        return "Starving"

    def torch_label(self):
        """Word for held-torch brightness (or None when not lit)."""
        if not self.torch_lit:
            return None
        b = cfg.torches.brightness
        c = self.torch_charges
        if c >= b.bright_min:     return "Bright"
        if c >= b.steady_min:     return "Steady"
        if c >= b.flickering_min: return "Flickering"
        if c > 0:                 return "Dying"
        return None


class Monster(Entity):
    def __init__(self, x, y, *, glyph, name, color, hp, ac, attack_bonus,
                 damage_dice, damage_die, damage_bonus, xp, sight_range,
                 move_pause_min=2, move_pause_max=3, source_kind="rat"):
        super().__init__(x=x, y=y, glyph=glyph, name=name, color=color,
                         blocks_movement=True)
        self.hp_max = hp
        self.hp = hp
        self.ac = ac
        self.attack_bonus = attack_bonus
        self.damage_dice = damage_dice
        self.damage_die = damage_die
        self.damage_bonus = damage_bonus
        self.xp = xp
        self.sight_range = sight_range
        self.move_pause_min = move_pause_min
        self.move_pause_max = move_pause_max
        self.source_kind = source_kind  # "rat" -> harvest yields rat_harvest
        # AI state
        self.moves_since_pause = 0
        self.next_pause_at = move_pause_min
        self.aware_of_player = False
        self.is_zombie = False
        self.render_order = 5


class Rat(Monster):
    @classmethod
    def from_config(cls, x, y, depth=1, rng=None):
        rng = rng or random
        r = cfg.monsters.rat
        depth_offset = max(0, depth - 1)
        return cls(
            x, y,
            glyph=r.glyph, name=r.name, color=r.color,
            hp=r.hp_max + depth_offset * r.hp_per_depth,
            ac=r.ac, attack_bonus=r.attack_bonus,
            damage_dice=r.damage_dice, damage_die=r.damage_die,
            damage_bonus=r.damage_bonus + depth_offset * r.damage_per_depth,
            xp=r.xp, sight_range=r.sight_range,
            move_pause_min=r.move_pause_min,
            move_pause_max=r.move_pause_max,
            source_kind="rat",
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)


def make_zombie_from_corpse(corpse):
    """Spawn a zombie monster from a Corpse, scaled to its source depth."""
    if corpse.source_name == "rat":
        r = cfg.monsters.rat
        depth_offset = max(0, corpse.source_depth - 1)
        z = Monster(
            corpse.x, corpse.y,
            glyph="z",
            name=f"zombie {corpse.source_name}",
            color="magenta",
            hp=r.hp_max + depth_offset * r.hp_per_depth + cfg.corpse.zombie_hp_bonus,
            ac=r.ac,
            attack_bonus=r.attack_bonus,
            damage_dice=r.damage_dice, damage_die=r.damage_die,
            damage_bonus=r.damage_bonus + depth_offset * r.damage_per_depth,
            xp=r.xp + cfg.corpse.zombie_xp_bonus,
            sight_range=r.sight_range,
            move_pause_min=r.move_pause_min,
            move_pause_max=r.move_pause_max,
            source_kind="zombie_rat",
        )
        z.is_zombie = True
        return z
    # Fallback (no other monster types yet).
    return None


class ItemOnFloor(Entity):
    """An item dropped or placed on the dungeon floor.

    Walking onto an ItemOnFloor logs a "press , to pick up" hint;
    the engine handles the actual transfer.
    """

    GLYPHS = {
        "torch":          "(",
        "ration":         "%",
        "leather_armor":  "[",
        "shield":         ")",
        "club":           "/",
        "potion_healing": "!",
    }
    COLORS = {
        "torch":          "yellow",
        "ration":         "green",
        "leather_armor":  "yellow",
        "shield":         "yellow",
        "club":           "yellow",
        "potion_healing": "magenta",
    }

    def __init__(self, x, y, item_kind):
        super().__init__(
            x=x, y=y,
            glyph=self.GLYPHS.get(item_kind, "?"),
            name=item_kind.replace("_", " "),
            color=self.COLORS.get(item_kind, "white"),
            blocks_movement=False,
        )
        self.item_kind = item_kind
        self.render_order = 1


def make_rat(x, y, depth=1, rng=None):
    """Spec-v2 rat: HP 1-3 random, +2 hit, 1 dmg flat, 10 XP, no scaling."""
    rng = rng or random
    r = cfg.monsters.rat_v2
    hp = rng.randint(r.hp_min, r.hp_max)
    return Monster(
        x, y,
        glyph=r.glyph, name=r.name, color=r.color,
        hp=hp, ac=r.ac,
        attack_bonus=r.attack_bonus,
        damage_dice=r.damage_dice, damage_die=r.damage_die,
        damage_bonus=r.damage_bonus,
        xp=r.xp, sight_range=r.sight_range,
        move_pause_min=r.move_pause_min,
        move_pause_max=r.move_pause_max,
        source_kind="rat",
    )


def make_giant_rat(x, y, rng=None):
    r = cfg.monsters.giant_rat
    m = Monster(
        x, y,
        glyph=r.glyph, name=r.name, color=r.color,
        hp=r.hp_max, ac=r.ac,
        attack_bonus=r.attack_bonus,
        damage_dice=r.damage_dice, damage_die=r.damage_die,
        damage_bonus=r.damage_bonus,
        xp=r.xp, sight_range=r.sight_range,
        move_pause_min=r.move_pause_min,
        move_pause_max=r.move_pause_max,
        source_kind="giant_rat",
    )
    m.gold_min = r.gold_min
    m.gold_max = r.gold_max
    return m


def make_goblin(x, y, rng=None):
    g = cfg.monsters.goblin
    m = Monster(
        x, y,
        glyph=g.glyph, name=g.name, color=g.color,
        hp=g.hp_max, ac=g.ac,
        attack_bonus=g.attack_bonus,
        damage_dice=g.damage_dice, damage_die=g.damage_die,
        damage_bonus=g.damage_bonus,
        xp=g.xp, sight_range=g.sight_range,
        move_pause_min=g.move_pause_min,
        move_pause_max=g.move_pause_max,
        source_kind="goblin",
    )
    m.gold_min = g.gold_min
    m.gold_max = g.gold_max
    return m


def make_bat(x, y, rng=None):
    b = cfg.monsters.bat
    return Monster(
        x, y,
        glyph=b.glyph, name=b.name, color=b.color,
        hp=b.hp_max, ac=b.ac,
        attack_bonus=b.attack_bonus,
        damage_dice=b.damage_dice, damage_die=b.damage_die,
        damage_bonus=b.damage_bonus,
        xp=b.xp, sight_range=b.sight_range,
        move_pause_min=b.move_pause_min,
        move_pause_max=b.move_pause_max,
        source_kind="bat",
    )
