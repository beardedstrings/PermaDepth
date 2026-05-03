# Project Map

## Entry / Startup

### main.py
Likely role: Starts the game and launches the main game flow.

### run.sh
Likely role: Convenience script to run the game.

### setup.sh
Likely role: Setup/install helper.

---

## Core Game Flow

### engine.py
Likely role: Main game loop, turn flow, input handling, system coordination.

### config.py / config.toml
Likely role: Loads and stores tunable game settings.

---

## World / Dungeon

### dungeon.py
Likely role: Dungeon generation, floors, rooms, depth progression.

### tiles.py
Likely role: Tile definitions, terrain types, walkability, visibility traits.

### fov.py
Likely role: Field-of-view and visibility calculations.

---

## Entities / Combat

### entity.py
Likely role: Player, monsters, items, stats, positions.

### combat.py
Likely role: Attack logic, damage, death, combat messages.

---

## UI / Display / Text

### render.py
Likely role: Terminal rendering and screen display.

### messages.py
Likely role: Message log, combat/event messages.

### text.py
Likely role: Text formatting, loading, helper functions.

### texts.toml
Likely role: Game text/content strings.

---

## Data / Persistence

### permadepth_scores.json
Likely role: Score/history/save-like data.

---

## Dependencies

### requirements.txt
Runtime dependencies.

### requirements-dev.txt
Development/test dependencies.

---

## Ignore / Generated

### __pycache__/
Generated Python cache. Should be gitignored.
