# PermaDepth

A terminal-based roguelike inspired by Nethack — without Nethack's
60-keystroke learning curve. Procedurally generated dungeons, classic
glyphs (`@`, `#`, `.`, `+`), modern UX (always-visible status panel,
scrollable message log, on-screen hints, `?` help any time).

This is the first vertical slice: wake up in a procedurally generated
dungeon, walk around, look at things. No combat, no items yet.

## Requirements

- Python 3.10 or newer
- A Linux/macOS terminal (or anything with the `curses` stdlib module)
- Terminal at least 80×24

PermaDepth uses TOML for its content files. Python 3.11+ has `tomllib`
in the standard library; on 3.10 the same code is installed via the
`tomli` backport (declared in `requirements.txt` with an environment
marker, so it's only installed where it's needed).

## Setup (WSL / Linux)

On Ubuntu 22.04 you'll need the venv package once:

```sh
sudo apt install python3-venv
```

Then from the project directory:

```sh
./setup.sh        # creates .venv and installs runtime deps
./setup.sh --dev  # also installs pytest
```


## Tuning

All numerical balance lives in [`config.toml`](config.toml) -- player
stats, dagger damage, monster stats, torch durations, regen rates, FOV
ranges, dungeon dimensions. Edit and restart. The game loads it once
through `config.py` and exposes it everywhere as `cfg.<section>.<key>`.

## Run

```sh
./run.sh
```

…or, if you'd rather drive the venv yourself:

```sh
source .venv/bin/activate
python main.py
```

## Controls

| Key             | Action                                              |
| --------------- | --------------------------------------------------- |
| arrows / `hjkl` | move (cardinal)                                     |
| `yubn`          | move (diagonals)                                    |
| `.`             | wait one turn                                       |
| bump enemy      | melee attack with your weapon                       |
| `o`             | open door / toggle wall torch / burn corpse         |
| `,`             | pickup wall torch / open chest (modal: a-z, T)      |
| `H`             | harvest a corpse on your tile                       |
| `T`             | toggle the held torch (light or douse)              |
| `e`             | eat (opens menu of edible items)                    |
| `Q`             | quaff a potion (opens menu)                         |
| `s`             | search the area                                     |
| `B`             | bash a chest (locked or stuck)                      |
| `W`             | wear armor (opens menu)                             |
| `R`             | remove worn armor                                   |
| `D`             | drop an item (opens menu)                           |
| `>` / `<`       | descend / ascend stairs (when on the matching tile) |
| `i`             | open inventory                                      |
| `c`             | open character sheet                                |
| `C`             | crafting menu                                       |
| `?`             | help screen (lists every key)                       |
| `PgUp` / `PgDn` | scroll the message log                              |
| `~` or `` ` ``  | open the debug console                              |
| `q`             | quit (saves the game; asks to confirm)              |

Most of the above is also reachable on-screen: the help modal (`?`)
lists the full set, the sidebar shows the most common keys as hints,
and the log shows what to press when you step onto something
interactable ("press , to open the chest", "H to harvest", etc.).

In the chest / crafting / eat modals: press a letter (`a`, `b`, ...)
to pick that entry, `T` for take-all (chest only), Esc or Space to
close.

Hunger and torch brightness are shown as **words** in the sidebar
(Stuffed / Sated / Fine / Peckish / Hungry / Famished / Starving for
hunger; Bright / Steady / Flickering / Dying for the held torch). The
underlying numbers are tunable in `config.toml` (`[hunger]`,
`[torches.brightness]`).


### Debug console

Press `` ` `` (or `~`) to open a single-line prompt at the bottom of
the screen. Type `help` and press Enter for the full list. Useful
ones today:

| Command       | Effect                                              |
| ------------- | --------------------------------------------------- |
| `help`        | list all console commands                           |
| `where`       | print player coords + room                          |
| `heal`        | restore HP to max                                   |
| `mana`        | restore MP to max                                   |
| `tp X Y`      | teleport to (X, Y)                                  |
| `level N`     | set displayed depth                                 |
| `torch +N`    | add N torches to the pack (debug)                   |
| `torch lit`   | light a torch from the pack                         |
| `clear`       | clear the message log                               |
| `reveal`      | toggle: show whole map as remembered                |
| `light`       | toggle: treat every tile as lit (overrides FOV)     |
| `close`       | close the console (Esc and `~` also work)           |



### Combat

Bump into an enemy to attack with your equipped weapon. Resolution is
D&D-flavored: roll d20 + attack bonus vs. target AC. Nat 1 misses,
nat 20 crits (damage dice doubled). Damage is `Nd<die> + bonus`. All
weapon and monster numbers are in `config.toml`.

**Weapons (one wielded at a time):**
- Dagger -- starting weapon. `+3` to hit, `1d4+1` damage.
- Club -- found in a chest on depth 2. `+2` to hit, `1d6` damage.

Pick a weapon up with `,`, swap to it with `W` (the menu lists both
armor and weapons; the previous weapon goes back into the pack).

**Monsters:**
- Rat -- depths 1-10. AC 10, HP 1-3, `+2` to hit, 1 damage. 10 XP.
- Giant rat -- depth 3 only (one). AC 13, HP 7, `+5` to hit,
  5 damage. 25 XP. Drops 1d6 gold.
- Goblin -- starts spawning on every depth once you reach
  **player level 3**. AC 12, HP 7, `+4` to hit, 4 damage.
  25 XP. Drops 1d6 gold.

**Leveling**: standard D&D 5e XP table (300 / 900 / 2700 / 6500 / ...).
Each level grants `+10` max HP and a full heal.

**Resting / regen** is unchanged: 5 still turns → `+1` HP, `+1` HP
every 100 turns out of combat, `+1` every 3 turns inside the spawn room.



### Chests & equipment

Some chests spawn locked. A locked chest's `,` won't open it -- bash it
with `B` instead. Each swing is a normal weapon attack roll vs the
chest's AC (15 by default); on a hit you do regular weapon damage to
its 10-18 HP. Bashing makes noise -- each attempt adds `+2.5%` to a
running chance to summon a depth-appropriate monster near you. Chest
HP/AC, lock chance, and noise rate are all in `config.toml`.

Leather armor (`+1` AC) drops in roughly one chest per dungeon. Pick
it up with `,`, equip with `W`, take off with `R`, drop with `D`. The
sidebar shows your AC including any worn armor.


### Items & loot

| Item                | Where it shows up                                   |
| ------------------- | --------------------------------------------------- |
| Torch               | Spawn room chest + most chests on most depths       |
| Ration              | Spawn room chest                                    |
| Leather armor (`+1` AC) | Roughly one chest per dungeon                   |
| Club                | Guaranteed in a chest on depth 2                    |
| Potion of Healing   | 5% chance per chest. Heals 2d4+4 HP                 |

Pick up with `,`. Drop with `D`. Wear/wield with `W`, take off armor
with `R`. Eat with `e`, drink potions with `Q`. The sidebar shows
your current Level, XP, Depth, Gold, AC (with armor bonus included),
and your held torch's brightness as a word ("Bright" / "Steady" /
"Flickering" / "Dying").

## Project layout

| File          | Purpose                                                         |
| ------------- | --------------------------------------------------------------- |
| `main.py`     | Entry point and curses setup.                                   |
| `engine.py`   | Game loop, input dispatch, turn logic, debug console.           |
| `dungeon.py`  | Map data + procedural generation; chest & wall-torch placement. |
| `tiles.py`    | Tile types (walls, floor, doors, stairs, corridor).             |
| `entity.py`   | `Entity`, `Player`, `Chest`, `Torch` item bookkeeping.          |
| `messages.py` | Scrollable message log with stacking & history.                 |
| `render.py`   | All `curses` drawing -- map, sidebar, log, modals, console.     |
| `fov.py`      | Bresenham-raycast FOV + line-of-sight checks.                   |
| `combat.py`   | D&D-style attack and damage rolls.                              |
| `config.py`   | Loads `config.toml`; exposes `cfg.player.hp_max` etc.           |
| `config.toml` | All numerical tunables (player, monsters, regen, FOV, etc.)     |
| `text.py`     | Narration loader (LLM-ready).                                   |
| `texts.toml`  | Narration content: `default` text + `llm_prompt` per key.       |

## Narration & the LLM seam

Narration text lives in `texts.toml`, not in code. Each entry has:

- `default` -- the line we display today, and the fallback used if no
  generated variant is available.
- `llm_prompt` -- instructions an LLM (local or remote, TBD) will use
  *offline* to produce a batch of variants. The batch will be written
  to `variants.toml` as `"key.path" = ["...", "..."]`. At runtime
  `text.get(key)` picks one at random; if the file is absent it falls
  back to `default`.

Live LLM calls are not wired up yet -- only the seam exists, so we
can plug in OpenAI, Ollama, llama.cpp, etc., later without touching
the game code.

## Roadmap (rough)

- Hunger / eating rations
- More monster types and combat balance work
- Stairs that actually descend (depth 2+, harder dungeons)
- Crafting (wood scraps + ?? -> torches; lockpicks; locked doors/chests)
- Auto-explore (BFS to nearest unseen tile, halt on anything new)
- Character classes, leveling, scaling stats
- Sound & music via `pygame.mixer` (optional dep)
- LLM variant generator + `variants.toml`
- Save/load
