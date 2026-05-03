"""Field-of-view + line-of-sight via Bresenham raycasting."""
from __future__ import annotations


def compute_fov(dungeon, ox, oy, radius, *, radius_sq=None):
    """All tiles visible from (ox, oy) within `radius` (Euclidean)."""
    visible = {(ox, oy)}
    if radius <= 0 and (radius_sq is None or radius_sq <= 0):
        return visible
    if radius_sq is None:
        radius_sq = radius * radius
    box = max(radius, int(radius_sq ** 0.5) + 1)
    for dy in range(-box, box + 1):
        for dx in range(-box, box + 1):
            if dx * dx + dy * dy > radius_sq:
                continue
            _cast(dungeon, ox, oy, ox + dx, oy + dy, visible)
    return visible


def has_los(dungeon, x0, y0, x1, y1):
    """True if a Bresenham line from (x0,y0) to (x1,y1) passes only
    through transparent tiles (the destination tile itself may be
    opaque -- we still consider it 'seen' if nothing blocks the path)."""
    if (x0, y0) == (x1, y1):
        return True
    x, y = x0, y0
    dx = abs(x1 - x)
    dy = abs(y1 - y)
    sx = 1 if x < x1 else -1
    sy = 1 if y < y1 else -1
    err = dx - dy
    while True:
        if (x, y) != (x0, y0) and (x, y) != (x1, y1):
            if not _is_transparent(dungeon, x, y):
                return False
        if x == x1 and y == y1:
            return True
        e2 = 2 * err
        if e2 > -dy:
            err -= dy
            x += sx
        if e2 < dx:
            err += dx
            y += sy


def _cast(dungeon, ox, oy, tx, ty, visible):
    x, y = ox, oy
    dx = abs(tx - x)
    dy = abs(ty - y)
    sx = 1 if x < tx else -1
    sy = 1 if y < ty else -1
    err = dx - dy
    while True:
        visible.add((x, y))
        if (x, y) != (ox, oy) and not _is_transparent(dungeon, x, y):
            return
        if x == tx and y == ty:
            return
        e2 = 2 * err
        if e2 > -dy:
            err -= dy
            x += sx
        if e2 < dx:
            err += dx
            y += sy


def _is_transparent(dungeon, x, y):
    if not dungeon.in_bounds(x, y):
        return False
    return dungeon.tiles[y][x].transparent


def lit_room_tiles(dungeon, room_index):
    if room_index is None or room_index >= len(dungeon.rooms):
        return
    room = dungeon.rooms[room_index]
    for y in range(room.y, room.y2 + 1):
        for x in range(room.x, room.x2 + 1):
            yield (x, y)
