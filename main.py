"""PermaDepth -- entry point with save-load prompt and restart loop."""
from __future__ import annotations

import curses

import render
import text
from engine import Engine, SAVE_FILE


def _ask_continue(stdscr):
    """If a save exists, ask the player whether to continue or start new.
    Returns True for 'continue saved game', False for 'new game'."""
    if not Engine.has_save():
        return False
    h, w = stdscr.getmaxyx()
    lines = [
        "Saved game found.",
        "",
        "  y  continue from save",
        "  any other key  start a new game (overwrites the save)",
    ]
    box_w = max(len(s) for s in lines) + 4
    box_h = len(lines) + 2
    x0 = max(0, (w - box_w) // 2)
    y0 = max(0, (h - box_h) // 2)
    try:
        for i in range(box_h):
            stdscr.addstr(y0 + i, x0, " " * box_w, curses.A_REVERSE)
        for i, line in enumerate(lines):
            stdscr.addstr(y0 + 1 + i, x0 + 2, line, curses.A_REVERSE)
    except curses.error:
        pass
    stdscr.refresh()
    key = stdscr.getch()
    return key in (ord("y"), ord("Y"))


def _make_engine(continue_save):
    if continue_save:
        loaded = Engine.load()
        if loaded is not None:
            return loaded
    # Fresh game: wipe any stale save so it doesn't haunt us.
    try:
        if SAVE_FILE.exists():
            SAVE_FILE.unlink()
    except OSError:
        pass
    return Engine()


def _main(stdscr):
    curses.curs_set(0)
    stdscr.keypad(True)
    render.init_colors()

    text.load("texts.toml")
    text.load_variants("variants.toml")  # silently no-ops if absent

    while True:
        wants_continue = _ask_continue(stdscr)
        engine = _make_engine(wants_continue)

        while engine.running:
            if render.too_small_screen(stdscr):
                render.draw_too_small(stdscr)
                stdscr.getch()
                continue
            render.render(stdscr, engine)
            try:
                key = stdscr.getch()
            except KeyboardInterrupt:
                engine.save()
                break
            engine.handle_input(key)

        if engine.wants_new_game:
            try:
                if SAVE_FILE.exists():
                    SAVE_FILE.unlink()
            except OSError:
                pass
            continue
        break


def main():
    try:
        curses.wrapper(_main)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
