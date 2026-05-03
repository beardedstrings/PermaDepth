# AI Guide

Before changing code:
1. Identify which files are likely involved.
2. Explain why each file may need changes.
3. Do not modify unrelated files.
4. Prefer config changes over logic changes when balancing numbers.
5. Preserve current behavior unless the task explicitly changes it.
6. For feature work, suggest tests or manual checks.

Current architecture goal:
- main.py should start the game only.
- engine.py should coordinate flow and timing.
- combat.py should handle combat rules.
- dungeon.py should handle dungeon generation.
- render.py should handle display.
- config.toml should hold tunable values.
