"""All curses rendering."""
from __future__ import annotations

import curses
from typing import TYPE_CHECKING

from tiles import (
    FLOOR, CORRIDOR, WALL_HORIZ, WALL_VERT, WALL_CORNER,
    DOOR_CLOSED, DOOR_OPEN, STAIRS_DOWN, STAIRS_UP, VOID,
)

if TYPE_CHECKING:
    from engine import Engine


SIDEBAR_WIDTH = 22
LOG_HEIGHT = 6
MIN_WIDTH = 80
MIN_HEIGHT = 24

COLOR_PLAYER = 1
COLOR_WALL = 2
COLOR_FLOOR = 3
COLOR_DOOR = 4
COLOR_STAIRS = 5
COLOR_HP_GOOD = 6
COLOR_HP_OKAY = 7
COLOR_HP_BAD = 8
COLOR_DIM = 9
COLOR_ACCENT = 10
COLOR_ITEM = 11
COLOR_TORCH_WALL = 12
COLOR_MONSTER = 13

ENTITY_COLOR_MAP = {
    "player":  (COLOR_PLAYER, True),
    "yellow":  (COLOR_ITEM, True),
    "white":   (COLOR_WALL, False),
    "red":     (COLOR_MONSTER, True),
    "green":   (COLOR_HP_GOOD, False),
    "cyan":    (COLOR_STAIRS, True),
    "magenta": (COLOR_ACCENT, True),
}


def init_colors():
    if not curses.has_colors():
        return
    curses.start_color()
    try:
        curses.use_default_colors()
        bg = -1
    except curses.error:
        bg = curses.COLOR_BLACK
    curses.init_pair(COLOR_PLAYER, curses.COLOR_YELLOW, bg)
    curses.init_pair(COLOR_WALL, curses.COLOR_WHITE, bg)
    curses.init_pair(COLOR_FLOOR, curses.COLOR_WHITE, bg)
    curses.init_pair(COLOR_DOOR, curses.COLOR_YELLOW, bg)
    curses.init_pair(COLOR_STAIRS, curses.COLOR_CYAN, bg)
    curses.init_pair(COLOR_HP_GOOD, curses.COLOR_GREEN, bg)
    curses.init_pair(COLOR_HP_OKAY, curses.COLOR_YELLOW, bg)
    curses.init_pair(COLOR_HP_BAD, curses.COLOR_RED, bg)
    curses.init_pair(COLOR_DIM, curses.COLOR_WHITE, bg)
    curses.init_pair(COLOR_ACCENT, curses.COLOR_MAGENTA, bg)
    curses.init_pair(COLOR_ITEM, curses.COLOR_YELLOW, bg)
    curses.init_pair(COLOR_TORCH_WALL, curses.COLOR_YELLOW, bg)
    curses.init_pair(COLOR_MONSTER, curses.COLOR_RED, bg)


def _tile_attr(tile, *, dim=False, torch_wall=False, torch_lit=True):
    if torch_wall:
        if dim:
            return curses.color_pair(COLOR_DIM) | curses.A_DIM
        if torch_lit:
            return curses.color_pair(COLOR_TORCH_WALL) | curses.A_BOLD
        return curses.color_pair(COLOR_WALL)
    if tile in (WALL_HORIZ, WALL_VERT, WALL_CORNER):
        attr = curses.color_pair(COLOR_WALL)
    elif tile == DOOR_CLOSED:
        attr = curses.color_pair(COLOR_DOOR)
    elif tile == DOOR_OPEN:
        attr = curses.color_pair(COLOR_DOOR) | curses.A_BOLD
    elif tile in (STAIRS_DOWN, STAIRS_UP):
        attr = curses.color_pair(COLOR_STAIRS) | curses.A_BOLD
    elif tile == FLOOR or tile == CORRIDOR:
        attr = curses.color_pair(COLOR_FLOOR) | curses.A_DIM
    else:
        attr = 0
    if dim:
        return curses.color_pair(COLOR_DIM) | curses.A_DIM
    return attr


def _entity_attr(entity, *, dim=False):
    if dim:
        return curses.color_pair(COLOR_DIM) | curses.A_DIM
    pair_id, bold = ENTITY_COLOR_MAP.get(entity.color, (COLOR_WALL, False))
    attr = curses.color_pair(pair_id)
    if bold:
        attr |= curses.A_BOLD
    return attr


def too_small_screen(stdscr):
    h, w = stdscr.getmaxyx()
    return w < MIN_WIDTH or h < MIN_HEIGHT


def draw_too_small(stdscr):
    stdscr.erase()
    h, w = stdscr.getmaxyx()
    msg = f"Please resize your terminal to at least {MIN_WIDTH}x{MIN_HEIGHT}."
    cur = f"(currently {w}x{h})"
    try:
        stdscr.addstr(max(0, h // 2 - 1), max(0, (w - len(msg)) // 2), msg[: max(1, w - 1)])
        stdscr.addstr(max(0, h // 2), max(0, (w - len(cur)) // 2), cur[: max(1, w - 1)])
    except curses.error:
        pass
    stdscr.refresh()


def render(stdscr, engine):
    if too_small_screen(stdscr):
        draw_too_small(stdscr); return
    stdscr.erase()
    term_h, term_w = stdscr.getmaxyx()
    sidebar_x = term_w - SIDEBAR_WIDTH
    map_w = sidebar_x - 1
    map_h = term_h - LOG_HEIGHT - 1
    _draw_map(stdscr, engine, 0, 0, map_w, map_h)
    _draw_sidebar(stdscr, engine, sidebar_x, 0, SIDEBAR_WIDTH, map_h)
    _draw_dividers(stdscr, term_w, map_w, map_h)
    _draw_log(stdscr, engine, 0, map_h + 1, term_w, LOG_HEIGHT)

    if engine.show_death:          draw_death(stdscr, engine)
    elif engine.show_help:         draw_help(stdscr)
    elif engine.show_inventory:    draw_inventory(stdscr, engine)
    elif engine.show_charsheet:    draw_charsheet(stdscr, engine)
    elif engine.show_chest:        draw_chest(stdscr, engine)
    elif engine.show_crafting:     draw_crafting(stdscr, engine)
    elif engine.show_eat_menu:     draw_eat(stdscr, engine)
    elif engine.show_wear_menu:    draw_wear(stdscr, engine)
    elif engine.show_drop_menu:    draw_drop(stdscr, engine)
    elif engine.show_drink_menu:   draw_drink(stdscr, engine)
    elif engine.show_torch_warning: draw_torch_warning(stdscr)
    elif engine.show_quit_confirm: draw_quit_confirm(stdscr)

    if engine.console_open:
        _draw_console(stdscr, engine, term_h, term_w)
    stdscr.refresh()


def _draw_map(stdscr, engine, x0, y0, w, h):
    dungeon = engine.dungeon
    player = engine.player
    visible = engine.visible
    seen = engine.seen
    debug_reveal = engine.debug_reveal_map
    debug_light = engine.debug_full_light

    cam_x = player.x - w // 2
    cam_y = player.y - h // 2
    cam_x = max(0, min(cam_x, max(0, dungeon.width - w)))
    cam_y = max(0, min(cam_y, max(0, dungeon.height - h)))

    for sy in range(h):
        for sx in range(w):
            mx = cam_x + sx
            my = cam_y + sy
            pos = (mx, my)
            in_visible = debug_light or (pos in visible)
            in_seen = in_visible or (pos in seen) or debug_reveal
            if not in_seen: continue
            tile = dungeon.get_tile(mx, my)
            torch_lit = dungeon.torch_walls.get(pos, None)
            is_torch_wall = torch_lit is not None
            attr = _tile_attr(tile, dim=not in_visible,
                              torch_wall=is_torch_wall and in_visible,
                              torch_lit=bool(torch_lit))
            try:
                stdscr.addstr(y0 + sy, x0 + sx, tile.glyph, attr)
            except curses.error:
                pass

    # Static entities (chests) follow tile rules; monsters only when visible.
    from entity import Monster
    statics = [e for e in dungeon.entities if not isinstance(e, Monster)]
    monsters = [e for e in dungeon.entities if isinstance(e, Monster)]
    for ent in sorted(statics, key=lambda e: e.render_order):
        pos = (ent.x, ent.y)
        in_visible = debug_light or (pos in visible)
        in_seen = in_visible or (pos in seen) or debug_reveal
        if not in_seen: continue
        sx = ent.x - cam_x; sy = ent.y - cam_y
        if not (0 <= sx < w and 0 <= sy < h): continue
        ent_dim = (not in_visible) or getattr(ent, "opened", False)
        try: stdscr.addstr(y0 + sy, x0 + sx, ent.glyph, _entity_attr(ent, dim=ent_dim))
        except curses.error: pass
    for ent in sorted(monsters, key=lambda e: e.render_order):
        pos = (ent.x, ent.y)
        if not (debug_light or (pos in visible)): continue
        sx = ent.x - cam_x; sy = ent.y - cam_y
        if not (0 <= sx < w and 0 <= sy < h): continue
        try: stdscr.addstr(y0 + sy, x0 + sx, ent.glyph, _entity_attr(ent))
        except curses.error: pass

    psx = player.x - cam_x; psy = player.y - cam_y
    if 0 <= psx < w and 0 <= psy < h:
        try: stdscr.addstr(y0 + psy, x0 + psx, player.glyph, _entity_attr(player))
        except curses.error: pass


def _draw_sidebar(stdscr, engine, x0, y0, w, h):
    p = engine.player
    bar_w = max(4, w - 6)
    def safe(y, x, s, attr=0):
        try: stdscr.addstr(y, x, s[: max(0, w - (x - x0))], attr)
        except curses.error: pass

    safe(y0, x0, f"{p.name} the {getattr(p, 'class_name', '')}", curses.A_BOLD)
    safe(y0 + 1, x0, f"Lvl {p.level}  XP {p.xp}")
    safe(y0 + 2, x0, f"Depth {p.depth}  Gold {p.gold}", curses.color_pair(COLOR_HP_OKAY))

    hp_ratio = p.hp / p.hp_max if p.hp_max else 0
    if hp_ratio > 0.66: hp_attr = curses.color_pair(COLOR_HP_GOOD)
    elif hp_ratio > 0.33: hp_attr = curses.color_pair(COLOR_HP_OKAY)
    else: hp_attr = curses.color_pair(COLOR_HP_BAD)
    filled = int(bar_w * hp_ratio)
    hp_bar = "[" + "#" * filled + "." * (bar_w - filled) + "]"
    safe(y0 + 3, x0, "HP", curses.A_BOLD)
    safe(y0 + 3, x0 + 3, hp_bar, hp_attr)
    safe(y0 + 4, x0 + 3, f"{p.hp}/{p.hp_max}", hp_attr)

    armor_str = "/" + p.equipped_armor.replace("_"," ") if p.equipped_armor else ""
    safe(y0 + 6, x0, f"AC {p.ac}{armor_str}")
    safe(y0 + 6, x0 + 18, p.weapon_name[:4], curses.A_DIM)
    safe(y0 + 7, x0, f" +{p.attack_bonus} hit, {p.damage_dice}d{p.damage_die}+{p.damage_bonus} dmg")

    safe(y0 + 9, x0, f"STR {p.strength:2d}   DEX {p.dexterity:2d}")
    safe(y0 + 10, x0, f"CON {p.constitution:2d}   INT {p.intelligence:2d}")
    safe(y0 + 12, x0, f"Turn: {p.turn}")

    if p.torch_lit:
        label = p.torch_label() or "Lit"
        safe(y0 + 14, x0, f"Torch: {label}",
             curses.color_pair(COLOR_TORCH_WALL) | curses.A_BOLD)
    elif engine.in_lit_room():
        safe(y0 + 14, x0, "Light: lit room", curses.color_pair(COLOR_HP_GOOD))
    else:
        safe(y0 + 14, x0, "Light: DARK",
             curses.color_pair(COLOR_HP_BAD) | curses.A_BOLD)
        safe(y0 + 15, x0, "  (slow!)", curses.color_pair(COLOR_HP_BAD))
    safe(y0 + 15 if not p.torch_lit else y0 + 15, x0, "")  # spacer
    safe(y0 + 16, x0, f"Hunger: {p.hunger_label()}",
         curses.color_pair(COLOR_HP_OKAY) if p.hunger <= 3 else 0)
    safe(y0 + 17, x0, f"T{p.torches} R{p.rations} P{p.potions} M{p.meat_scraps}")
    if p.wood_scraps > 0:
        safe(y0 + 18, x0, f"Scraps: {p.wood_scraps}", curses.A_DIM)

    if engine.visible_monsters():
        safe(y0 + 19, x0, "!! IN COMBAT !!",
             curses.color_pair(COLOR_HP_BAD) | curses.A_BOLD | curses.A_BLINK)

    if h >= 28:
        hints = [
            "i  inventory",
            "c  character",
            "T  light/douse",
            "s  search",
            ",  pickup/chest",
            "o  open / torch",
            "?  help",
            "~  console",
            "q  quit",
        ]
        start = y0 + h - len(hints) - 1
        for i, line in enumerate(hints):
            safe(start + i, x0, line, curses.A_DIM)


def _draw_dividers(stdscr, term_w, map_w, map_h):
    try:
        for y in range(map_h):
            stdscr.addch(y, map_w, curses.ACS_VLINE)
        for x in range(term_w):
            stdscr.addch(map_h, x, curses.ACS_HLINE)
        stdscr.addch(map_h, map_w, curses.ACS_BTEE)
    except curses.error:
        pass


def _draw_log(stdscr, engine, x0, y0, w, h):
    log = engine.log
    visible = log.visible(h)
    for i, msg in enumerate(visible):
        text_ = msg.text
        if msg.count > 1:
            text_ = f"{text_} (x{msg.count})"
        try:
            stdscr.addstr(y0 + i, x0 + 1, text_[: w - 2])
        except curses.error:
            pass
    if log.scroll_offset > 0:
        marker = f"^ scrolled back {log.scroll_offset} (PgDn)"
        try:
            stdscr.addstr(y0, max(x0 + 1, x0 + w - len(marker) - 2),
                          marker, curses.A_DIM | curses.A_REVERSE)
        except curses.error:
            pass


def _draw_modal(stdscr, lines, header_idx=None):
    h, w = stdscr.getmaxyx()
    box_w = max(len(line) for line in lines) + 4
    box_h = len(lines) + 2
    box_w = min(box_w, max(10, w - 4))
    box_h = min(box_h, max(5, h - 4))
    x0 = max(0, (w - box_w) // 2)
    y0 = max(0, (h - box_h) // 2)
    try:
        for i in range(box_h):
            stdscr.addstr(y0 + i, x0, " " * box_w, curses.A_REVERSE)
        for i, line in enumerate(lines[: box_h - 2]):
            attr = curses.A_REVERSE
            if i == header_idx:
                attr |= curses.A_BOLD
            stdscr.addstr(y0 + 1 + i, x0 + 2, line[: box_w - 4], attr)
    except curses.error:
        pass


def draw_help(stdscr):
    lines = [
        "PermaDepth -- Controls",
        "",
        "MOVEMENT",
        "  arrows / hjkl    cardinal step",
        "  yubn             diagonal step",
        "  .                wait one turn",
        "",
        "ACTIONS",
        "  bump enemy       attack with weapon",
        "  o                open door / toggle wall torch / burn corpse",
        "  ,                pickup wall torch / open chest",
        "  H                harvest a corpse on your tile",
        "  T                toggle held torch (light or douse)",
        "  e                eat (opens menu of edible items)",
        "  Q                quaff a potion (opens menu)",
        "  s                search the area",
        "  B                bash a chest (locked or stuck)",
        "  W / R            wear / remove armor",
        "  D                drop an item",
        "  >                descend stairs (when on > tile)",
        "  <                ascend stairs (when on < tile)",
        "",
        "SCREENS",
        "  i                inventory",
        "  c                character sheet",
        "  C                crafting menu",
        "  ?                this help screen",
        "",
        "LOG & SYSTEM",
        "  PgUp / PgDn      scroll the message log",
        "  ~ or `           debug console (type 'help' inside)",
        "  q                quit (saves the game; asks to confirm)",
        "",
        "(press any key to return)",
    ]
    _draw_modal(stdscr, lines, header_idx=0)


def draw_inventory(stdscr, engine):
    p = engine.player
    lines = ["Inventory", ""]
    lines.append(f"  Level {p.level}    XP {p.xp}    Gold {p.gold}")
    lines.append("")
    if p.torch_lit:
        lines.append(f"  in hand:  torch ({p.torch_label() or 'lit'})")
    else:
        lines.append("  in hand:  -")
    lines.append(f"  weapon:   {p.equipped_weapon} (+{p.attack_bonus} hit, "
                 f"{p.damage_dice}d{p.damage_die}+{p.damage_bonus} dmg)")
    lines.append(f"  worn:     {p.equipped_armor.replace('_',' ') if p.equipped_armor else '-'}")
    lines.append("")
    lines.append("  pack:")
    if p.torches > 0:
        lines.append(f"    torches      x{p.torches}")
    if p.rations > 0:
        lines.append(f"    rations          x{p.rations}")
    if p.potions > 0:
        lines.append(f"    potion of healing x{p.potions}")
    if p.meat_scraps > 0:
        lines.append(f"    meat scraps  x{p.meat_scraps}")
    if p.wood_scraps > 0:
        lines.append(f"    wood scraps  x{p.wood_scraps}")
    for it in p.inventory:
        lines.append(f"    {it.replace('_',' ')}")
    if (p.torches == 0 and p.rations == 0 and p.meat_scraps == 0
            and p.wood_scraps == 0 and not p.inventory):
        lines.append("    (empty)")
    lines += ["", "  T light/douse torch", "  W wear  R remove  D drop",
              "", "(press any key to return)"]
    _draw_modal(stdscr, lines, header_idx=0)


def draw_charsheet(stdscr, engine):
    p = engine.player
    lines = [
        "Character Sheet", "",
        f"  Name:    {p.name}",
        f"  Depth:   {p.depth}",
        f"  Turn:    {p.turn}",
        f"  XP:      {p.xp}",
        "",
        f"  HP:  {p.hp:>3} / {p.hp_max}",
        f"  AC:  {p.ac}",
        "",
        f"  Weapon:  {p.weapon_name} (+{p.attack_bonus} hit, {p.damage_dice}d{p.damage_die}+{p.damage_bonus} dmg)",
        "",
        f"  STR  {p.strength:>2}    DEX  {p.dexterity:>2}",
        f"  CON  {p.constitution:>2}    INT  {p.intelligence:>2}",
        "",
        "  (Class & leveling system not implemented yet.)",
        "",
        "(press any key to return)",
    ]
    _draw_modal(stdscr, lines, header_idx=0)


def draw_chest(stdscr, engine):
    chest = engine.show_chest
    lines = ["Chest"]
    if chest.locked:
        lines += ["", "  This chest is locked.", "", "(press any key to return)"]
        _draw_modal(stdscr, lines, header_idx=0); return
    lines.append("")
    if not chest.contents:
        lines.append("  (empty)")
    else:
        for i, item in enumerate(chest.contents):
            letter = chr(ord("a") + i)
            lines.append(f"  {letter})  {item}")
    lines += ["", "  letter to take that item", "  T  take all",
              "  Esc / Space  close"]
    _draw_modal(stdscr, lines, header_idx=0)


def draw_quit_confirm(stdscr):
    lines = ["Really quit?", "",
             "  y  yes, quit",
             "  any other key  cancel"]
    _draw_modal(stdscr, lines, header_idx=0)


def draw_torch_warning(stdscr):
    lines = ["Torch dying!", "",
             "  Your torch is sputtering and almost out.",
             "  Light a fresh one from your pack?",
             "",
             "  y  yes (the dying one becomes wood scraps)",
             "  any other key  no, keep the dying one"]
    _draw_modal(stdscr, lines, header_idx=0)


def _draw_console(stdscr, engine, term_h, term_w):
    try:
        prompt_row = term_h - 1
        if engine.console_output:
            out = engine.console_output[-1]
            stdscr.addstr(prompt_row - 1, 0, out[: term_w - 1].ljust(term_w - 1),
                          curses.color_pair(COLOR_ACCENT))
        prompt = f"~ {engine.console_buffer}"
        stdscr.addstr(prompt_row, 0, prompt[: term_w - 2].ljust(term_w - 1),
                      curses.A_REVERSE | curses.A_BOLD)
        cx = min(term_w - 1, len(prompt))
        stdscr.addstr(prompt_row, cx, "_", curses.A_REVERSE | curses.A_BLINK)
    except curses.error:
        pass


def draw_death(stdscr, engine):
    p = engine.player
    entry = getattr(engine, "death_entry", None) or {}
    scores = getattr(engine, "death_scores", []) or []
    score = entry.get("score", "-")
    lines = [
        "You have died.",
        "",
        f"  Class:           {getattr(p, 'class_name', '-')}  (level {p.level})",
        f"  Depth reached:   {p.depth}",
        f"  Turns survived:  {p.turn}",
        f"  Kills:           {p.kills}",
        f"  XP earned:       {p.xp}",
        f"  Gold:            {p.gold}",
        f"  Final score:     {score}",
        "",
        "  --- LEADERBOARD ---",
    ]
    if not scores:
        lines.append("  (no scores yet)")
    else:
        lines.append(f"  {'#':>2} {'depth':>5} {'lvl':>3} {'xp':>6} {'gold':>5} {'score':>6}")
        for i, s in enumerate(scores[:10], 1):
            mark = " *" if entry and s == entry else "  "
            lines.append(
                f"  {i:>2}{mark}{s.get('depth',0):>4} "
                f"{s.get('level',0):>3} {s.get('xp',0):>6} "
                f"{s.get('gold',0):>5} {s.get('score',0):>6}"
            )
    lines += ["", "Play again?  y / N"]
    _draw_modal(stdscr, lines, header_idx=0)


def draw_crafting(stdscr, engine):
    lines = ["Crafting", ""]
    recipes = engine.crafting_recipes()
    if not recipes:
        lines.append("  (nothing learned yet)")
    for letter, name, can, req in recipes:
        marker = "x" if can else " "
        lines.append(f"  {letter})  [{marker}]  {name}")
        lines.append(f"          {req}")
    lines += ["", "  letter to craft", "  Esc / Space  close"]
    _draw_modal(stdscr, lines, header_idx=0)


def draw_eat(stdscr, engine):
    items = engine.eat_recipes()
    lines = ["Eat what?", ""]
    if not items:
        lines.append("  (nothing edible in your pack)")
    else:
        for letter, name, count, can in items:
            mark = " " if can else "x"
            lines.append(f"  {letter})  [{mark}]  {name}  x{count}")
    lines += ["", "  letter to eat", "  Esc / Space  cancel"]
    _draw_modal(stdscr, lines, header_idx=0)


def draw_wear(stdscr, engine):
    opts = engine.wearable_items()
    lines = ["Wear / Wield what?", ""]
    if not opts:
        lines.append("  (nothing wearable in your pack)")
    for entry in opts:
        if len(entry) == 3:
            letter, name, kind = entry
            lines.append(f"  {letter})  {name.replace('_',' ')}  ({kind})")
        else:
            letter, name = entry
            lines.append(f"  {letter})  {name.replace('_',' ')}")
    lines += ["", "  letter to wear/wield", "  Esc / Space  cancel"]
    _draw_modal(stdscr, lines, header_idx=0)


def draw_drop(stdscr, engine):
    opts = engine.droppable_items()
    lines = ["Drop what?", ""]
    if not opts:
        lines.append("  (nothing to drop)")
    for letter, name, count in opts:
        suffix = f"  x{count}" if count > 1 else ""
        lines.append(f"  {letter})  {name.replace('_', ' ')}{suffix}")
    lines += ["", "  letter to drop", "  Esc / Space  cancel"]
    _draw_modal(stdscr, lines, header_idx=0)



def draw_drink(stdscr, engine):
    opts = engine.drink_recipes()
    lines = ["Drink what?", ""]
    if not opts:
        lines.append("  (nothing to drink)")
    for letter, name, count, can in opts:
        lines.append(f"  {letter})  {name}  x{count}")
    lines += ["", "  letter to quaff", "  Esc / Space  cancel"]
    _draw_modal(stdscr, lines, header_idx=0)
