"""YAML level loader for python-doom.

Sub-AC 2 of AC 4 introduced the room/wall/obstacle pieces of the level
schema. Sub-AC 3 of AC 4 added enemy placements. **Sub-AC 4 of AC 4
(this revision)** completes the schema by parsing the three remaining
single-cell markers needed for the MVP win loop:

* the **player spawn** — where the player avatar starts,
* the **switch**     — the in-room object the player must activate,
* the **exit**       — the tile the player walks to (after activating
  the switch) to clear the level.

These three markers are intentionally point-data rather than tile
classes: they sit on top of a floor cell, the player and bullets pass
through them, and the gameplay layer (later ACs) tracks their state
(switch armed / exit unlocked).

Why keep tiles, enemies, and markers in the same loader / file?

* The level designer thinks about all of these *spatially*, alongside
  the room layout. Authoring everything inline in the same ASCII grid
  keeps the data file readable and avoids multiple sources of truth.
* Mid-game we still need O(1) collision queries on tiles, so glyphs
  that represent non-tile objects (enemies, player, switch, exit) are
  stripped out of the rendered grid (the tile becomes
  :attr:`TileKind.FLOOR`) and surfaced as separate records.

Schema additions
----------------

The ``legend`` mapping accepts these value shapes per glyph:

* a plain string — ``"floor"`` / ``"wall"`` / ``"obstacle"`` for the
  static tile renderer, OR ``"player_spawn"`` / ``"switch"`` /
  ``"exit"`` for the single-cell markers introduced here.
* a mapping ``{ kind: enemy, archetype: <name> }`` for enemy spawns,
  OR a verbose mapping ``{ kind: <tile-or-marker> }`` as an
  alternative spelling of the bare string.

Each marker glyph (player spawn / switch / exit) MUST appear exactly
once in the ``tiles`` grid. The single-room MVP needs exactly one
player to spawn, exactly one switch to flip, and exactly one exit to
walk into; declaring zero or many would leave the win condition
ambiguous, so the loader rejects both cases up front.

Public API additions (vs. sub-AC 3)
-----------------------------------

``PlayerSpawn`` / ``Switch`` / ``Exit``
    Immutable records of single-cell markers. Each carries a
    ``(col, row)`` and the same ``pixel_center`` / ``pixel_rect``
    helpers as :class:`EnemySpawn`.

``Level.player_spawn`` / ``Level.switch`` / ``Level.exit``
    The three required markers parsed from the level file.

Existing public API
-------------------

``TileKind``
    Enum of recognised tile kinds (``FLOOR``, ``WALL``, ``OBSTACLE``).

``Tile``
    Immutable record of a single grid cell (column, row, kind).

``EnemyArchetype``
    Enum of the three MVP enemy roles (``GRUNT``, ``IMP``, ``DEMON``).

``EnemySpawn``
    Immutable record of a single enemy spawn (column, row, archetype),
    with a ``pixel_center(tile_size)`` helper for placement.

``Room``
    Immutable room dimensions in tiles plus pixel-space helpers.

``Level``
    The fully-parsed level: name, tile size, room, grid,
    pre-computed wall / obstacle tile lists, enemy spawns, and the
    player spawn / switch / exit markers.

``load_level(path)``
    Parse a YAML level file from disk and return a :class:`Level`.

``LevelLoadError``
    Raised on schema or shape violations.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Mapping, Sequence

import yaml


# ---------------------------------------------------------------------------
# Constants matching the room/HUD layout decided in app.py and sub-AC 1.
# Kept here (rather than imported from app.py) so the loader has no runtime
# dependency on Pyxel — it's pure data, easy to test headlessly.
# ---------------------------------------------------------------------------

SUPPORTED_SCHEMA_VERSION = 1

# The Pyxel window is 320x240; the bottom 40 px are reserved for the HUD,
# so the playfield (where tiles render) is 320x200.
PLAYFIELD_WIDTH_PX = 320
PLAYFIELD_HEIGHT_PX = 200


class LevelLoadError(ValueError):
    """Raised when a level file is malformed or schema-incompatible."""


class TileKind(str, Enum):
    """Tile kinds the AC-4.2 loader knows how to render and collide with."""

    FLOOR = "floor"
    WALL = "wall"
    OBSTACLE = "obstacle"

    @property
    def is_solid(self) -> bool:
        """Return True if this tile blocks movement and bullets."""
        return self in (TileKind.WALL, TileKind.OBSTACLE)


class MarkerKind(str, Enum):
    """Single-cell point markers (sub-AC 4.4).

    These glyphs sit on top of a floor cell rather than describing the
    tile itself. They are surfaced as standalone :class:`PlayerSpawn`,
    :class:`Switch`, :class:`Exit` records so the gameplay layer can
    track state on each one without consulting the grid.
    """

    PLAYER_SPAWN = "player_spawn"
    SWITCH = "switch"
    EXIT = "exit"


class EnemyArchetype(str, Enum):
    """The three MVP enemy archetypes (Doom-inspired roles).

    The names are kept generic so we can swap in proper Doom-themed
    sprite art later without renaming the YAML schema. Their *roles*
    (wired up across the AC-7 sub-ACs) cover the three combat niches
    a single-room shooter needs:

    * ``GRUNT``  — slow heavy bruiser / tank (mancubus-style anchor).
                   Huge HP pool, slow movement, devastating contact
                   damage. Implemented by :class:`~python_doom.enemies.TankBrute`.
    * ``IMP``    — ranged projectile thrower (imp analog). Holds a
                   preferred standoff range and lobs fireballs.
    * ``DEMON``  — fast melee charger (pinky / demon analog). Closes
                   distance and bites for moderate contact damage.

    The ``GRUNT`` enum value is preserved (rather than renamed to
    ``TANK``) so existing level YAML using the ``grunt`` archetype
    string still loads. The role description above is the source of
    truth for what a grunt spawn now does in-game.
    """

    GRUNT = "grunt"
    IMP = "imp"
    DEMON = "demon"


@dataclass(frozen=True)
class Tile:
    """A single tile in the room grid."""

    col: int
    row: int
    kind: TileKind

    def pixel_rect(self, tile_size: int) -> tuple[int, int, int, int]:
        """Return ``(x, y, w, h)`` in screen pixels for this tile."""
        return (
            self.col * tile_size,
            self.row * tile_size,
            tile_size,
            tile_size,
        )


@dataclass(frozen=True)
class EnemySpawn:
    """A single enemy spawn point parsed from a level file.

    Spawns are stored in *tile* coordinates so the data file stays
    resolution-independent. Use :meth:`pixel_center` (or the more
    explicit :meth:`pixel_rect`) to project into screen-space when the
    enemy is instantiated by the runtime.
    """

    col: int
    row: int
    archetype: EnemyArchetype

    def pixel_center(self, tile_size: int) -> tuple[int, int]:
        """Return the pixel-space center of the spawn tile."""
        return (
            self.col * tile_size + tile_size // 2,
            self.row * tile_size + tile_size // 2,
        )

    def pixel_rect(self, tile_size: int) -> tuple[int, int, int, int]:
        """Return ``(x, y, w, h)`` of the spawn tile in screen pixels."""
        return (
            self.col * tile_size,
            self.row * tile_size,
            tile_size,
            tile_size,
        )


@dataclass(frozen=True)
class _CellMarker:
    """Shared base shape for single-cell markers.

    Marker dataclasses (player spawn / switch / exit) are otherwise
    distinguished only by *type*, not by their fields. Keeping the
    shared layout in one place avoids three near-identical class
    bodies and gives every marker the same ``pixel_center`` /
    ``pixel_rect`` helpers as :class:`EnemySpawn`.
    """

    col: int
    row: int

    def pixel_center(self, tile_size: int) -> tuple[int, int]:
        """Return the pixel-space center of the marker tile."""
        return (
            self.col * tile_size + tile_size // 2,
            self.row * tile_size + tile_size // 2,
        )

    def pixel_rect(self, tile_size: int) -> tuple[int, int, int, int]:
        """Return ``(x, y, w, h)`` of the marker tile in screen pixels."""
        return (
            self.col * tile_size,
            self.row * tile_size,
            tile_size,
            tile_size,
        )


@dataclass(frozen=True)
class PlayerSpawn(_CellMarker):
    """Where the player avatar appears at level start."""


@dataclass(frozen=True)
class Switch(_CellMarker):
    """The lever / switch the player must activate to unlock the exit."""


@dataclass(frozen=True)
class Exit(_CellMarker):
    """The tile the player walks into to clear the level."""


@dataclass(frozen=True)
class Room:
    """Room extents, in tiles. Pixel-space helpers depend on tile size."""

    width: int  # tiles
    height: int  # tiles

    def width_px(self, tile_size: int) -> int:
        return self.width * tile_size

    def height_px(self, tile_size: int) -> int:
        return self.height * tile_size


@dataclass(frozen=True)
class Level:
    """A fully-parsed level ready for rendering and collision queries."""

    schema_version: int
    name: str
    tile_size: int
    room: Room
    # 2D grid indexed as ``grid[row][col]``. Always ``room.height`` rows of
    # ``room.width`` tiles. Stored as tuples so the dataclass is hashable
    # and effectively immutable.
    grid: tuple[tuple[TileKind, ...], ...]
    walls: tuple[Tile, ...]
    obstacles: tuple[Tile, ...]
    # Enemy spawns parsed from the level (sub-AC 4.3). Empty tuple when
    # the level declares no enemies. Order is row-major (top-to-bottom,
    # left-to-right) so spawn order is deterministic.
    enemies: tuple[EnemySpawn, ...] = field(default_factory=tuple)
    # Required single-cell markers (sub-AC 4.4). The loader guarantees
    # that each is present exactly once; downstream code can rely on
    # these being non-None without a defensive check.
    player_spawn: PlayerSpawn | None = None
    switch: Switch | None = None
    exit: Exit | None = None

    # ------------------------------------------------------------------
    # Convenience accessors
    # ------------------------------------------------------------------

    def tile_at(self, col: int, row: int) -> TileKind:
        """Return the tile kind at ``(col, row)``.

        Out-of-bounds queries return ``TileKind.WALL`` so the collision
        system can treat the world edge as solid without special casing.
        """
        if col < 0 or row < 0 or col >= self.room.width or row >= self.room.height:
            return TileKind.WALL
        return self.grid[row][col]

    def is_solid_at(self, col: int, row: int) -> bool:
        """Return True if ``(col, row)`` blocks movement / bullets."""
        return self.tile_at(col, row).is_solid

    def circle_hits_solid(self, cx: float, cy: float, radius: int) -> bool:
        """Return True if a circle at ``(cx, cy)`` overlaps any solid tile.

        Sub-AC 3 of AC 2 uses this from the player to enforce *room
        boundary* collision: the YAML-authored outer ring of walls
        bounds the playfield, so a circle test against solid tiles is
        all that's needed to keep the player inside the room. Enemy AI
        (sub-AC 1 of AC 7) uses the same primitive for its slide-along-
        wall chase, so the helper lives on :class:`Level` rather than
        being duplicated per-entity.

        Implementation
        --------------
        Standard closest-point-on-AABB-to-circle-center test against
        every tile the circle's bounding box could cover. For an MVP
        radius (≤ ~7 px) and a 20 px tile size this scans at most a
        3×3 block of tiles — cheap to call per-axis, per-entity, every
        frame. Out-of-bounds tiles are reported solid by
        :meth:`tile_at`, so the world edge automatically blocks
        movement even if a designer forgets to ring the room with
        walls.
        """
        ts = self.tile_size
        if ts <= 0:  # defensive — the loader already rejects this.
            return False

        min_col = int((cx - radius) // ts)
        max_col = int((cx + radius) // ts)
        min_row = int((cy - radius) // ts)
        max_row = int((cy + radius) // ts)
        r2 = radius * radius

        for col in range(min_col, max_col + 1):
            for row in range(min_row, max_row + 1):
                if not self.is_solid_at(col, row):
                    continue
                tile_left = col * ts
                tile_top = row * ts
                tile_right = tile_left + ts
                tile_bottom = tile_top + ts
                # Closest point on tile rect to circle center.
                closest_x = max(tile_left, min(cx, tile_right))
                closest_y = max(tile_top, min(cy, tile_bottom))
                ddx = cx - closest_x
                ddy = cy - closest_y
                if ddx * ddx + ddy * ddy <= r2:
                    return True
        return False

    @property
    def solid_tiles(self) -> tuple[Tile, ...]:
        """All wall and obstacle tiles, in row-major order."""
        return self.walls + self.obstacles

    def enemies_of(self, archetype: EnemyArchetype) -> tuple[EnemySpawn, ...]:
        """Return all enemy spawns of the given archetype.

        Convenience for AI/spawn code that wants to instantiate one
        enemy class at a time. Preserves the original spawn order.
        """
        return tuple(e for e in self.enemies if e.archetype is archetype)


# ---------------------------------------------------------------------------
# Public loader entry point
# ---------------------------------------------------------------------------


def load_level(path: str | Path) -> Level:
    """Load a level YAML file from ``path`` and return a :class:`Level`.

    Raises :class:`LevelLoadError` if the file is missing required keys,
    has mismatched dimensions, or declares an unsupported schema version.
    """
    p = Path(path)
    try:
        raw_text = p.read_text(encoding="utf-8")
    except OSError as exc:
        raise LevelLoadError(f"could not read level file {p!s}: {exc}") from exc

    try:
        data = yaml.safe_load(raw_text)
    except yaml.YAMLError as exc:
        raise LevelLoadError(f"invalid YAML in {p!s}: {exc}") from exc

    return _parse_level(data, source=str(p))


# ---------------------------------------------------------------------------
# Parsing internals
# ---------------------------------------------------------------------------


def _parse_level(data: Any, *, source: str) -> Level:
    if not isinstance(data, Mapping):
        raise LevelLoadError(
            f"{source}: top-level YAML must be a mapping, got {type(data).__name__}"
        )

    schema_version = _require_int(data, "schema_version", source)
    if schema_version != SUPPORTED_SCHEMA_VERSION:
        raise LevelLoadError(
            f"{source}: unsupported schema_version {schema_version!r} "
            f"(expected {SUPPORTED_SCHEMA_VERSION})"
        )

    name = _require_str(data, "name", source)
    tile_size = _require_int(data, "tile_size", source)
    if tile_size <= 0:
        raise LevelLoadError(f"{source}: tile_size must be positive, got {tile_size}")

    room_data = data.get("room")
    if not isinstance(room_data, Mapping):
        raise LevelLoadError(f"{source}: missing or invalid 'room' mapping")
    width = _require_int(room_data, "width", f"{source}.room")
    height = _require_int(room_data, "height", f"{source}.room")
    if width <= 0 or height <= 0:
        raise LevelLoadError(
            f"{source}: room dimensions must be positive, got {width}x{height}"
        )

    # Make sure the room actually fits in the playfield. This catches off-by-one
    # mistakes early instead of clipping silently at draw time.
    if width * tile_size > PLAYFIELD_WIDTH_PX:
        raise LevelLoadError(
            f"{source}: room width {width} * tile_size {tile_size} = "
            f"{width * tile_size}px exceeds playfield width {PLAYFIELD_WIDTH_PX}px"
        )
    if height * tile_size > PLAYFIELD_HEIGHT_PX:
        raise LevelLoadError(
            f"{source}: room height {height} * tile_size {tile_size} = "
            f"{height * tile_size}px exceeds playfield height {PLAYFIELD_HEIGHT_PX}px"
        )

    tile_legend, enemy_legend, marker_legend = _parse_legend(
        data.get("legend"), source=source
    )

    tiles_raw = data.get("tiles")
    if not isinstance(tiles_raw, Sequence) or isinstance(tiles_raw, (str, bytes)):
        raise LevelLoadError(f"{source}: 'tiles' must be a list of row strings")
    if len(tiles_raw) != height:
        raise LevelLoadError(
            f"{source}: 'tiles' has {len(tiles_raw)} rows but room.height is {height}"
        )

    grid_rows: list[tuple[TileKind, ...]] = []
    walls: list[Tile] = []
    obstacles: list[Tile] = []
    enemies: list[EnemySpawn] = []
    # Marker -> list of (col, row) where it was found, so we can give a
    # precise diagnostic on duplicates and reject zero/many uniformly.
    marker_hits: dict[MarkerKind, list[tuple[int, int]]] = {
        kind: [] for kind in MarkerKind
    }

    for row_idx, row in enumerate(tiles_raw):
        if not isinstance(row, str):
            raise LevelLoadError(
                f"{source}: tiles[{row_idx}] must be a string, got {type(row).__name__}"
            )
        if len(row) != width:
            raise LevelLoadError(
                f"{source}: tiles[{row_idx}] has length {len(row)} but room.width is {width}"
            )

        row_kinds: list[TileKind] = []
        for col_idx, glyph in enumerate(row):
            kind = tile_legend.get(glyph)
            archetype = enemy_legend.get(glyph)
            marker = marker_legend.get(glyph)

            if archetype is not None:
                # Enemy glyphs sit on a walkable floor cell so the spawned
                # enemy (and the player's bullets) can move through it.
                # If the legend *also* declared this glyph as a tile kind,
                # the explicit tile wins for the grid cell — but we still
                # record the enemy spawn so designers can stack a spawn on
                # an obstacle if they want one.
                enemies.append(
                    EnemySpawn(col=col_idx, row=row_idx, archetype=archetype)
                )
                if kind is None:
                    kind = TileKind.FLOOR

            if marker is not None:
                # Markers (player spawn / switch / exit) likewise overlay
                # a floor cell; the player must be able to stand on the
                # spawn tile, walk onto the switch, and reach the exit.
                marker_hits[marker].append((col_idx, row_idx))
                if kind is None:
                    kind = TileKind.FLOOR

            # Glyphs not present in any legend are treated as floor.
            # Dropping unknowns keeps the loader forward-compatible
            # with future schema additions.
            if kind is None:
                kind = TileKind.FLOOR

            row_kinds.append(kind)
            if kind is TileKind.WALL:
                walls.append(Tile(col=col_idx, row=row_idx, kind=kind))
            elif kind is TileKind.OBSTACLE:
                obstacles.append(Tile(col=col_idx, row=row_idx, kind=kind))

        grid_rows.append(tuple(row_kinds))

    # Each marker kind must appear exactly once. Zero would leave the
    # win loop unable to start (no player) or finish (no switch/exit);
    # many would make the win condition ambiguous. Catch both here.
    for marker_kind, hits in marker_hits.items():
        if len(hits) == 0:
            raise LevelLoadError(
                f"{source}: missing required marker {marker_kind.value!r} "
                f"in 'tiles' grid (declare it via the 'legend' and place "
                f"its glyph exactly once in the room)"
            )
        if len(hits) > 1:
            placements = ", ".join(f"({c},{r})" for c, r in hits)
            raise LevelLoadError(
                f"{source}: marker {marker_kind.value!r} appears "
                f"{len(hits)} times in 'tiles' grid (at {placements}); "
                f"exactly one is required"
            )

    (player_col, player_row) = marker_hits[MarkerKind.PLAYER_SPAWN][0]
    (switch_col, switch_row) = marker_hits[MarkerKind.SWITCH][0]
    (exit_col, exit_row) = marker_hits[MarkerKind.EXIT][0]
    player_spawn = PlayerSpawn(col=player_col, row=player_row)
    switch = Switch(col=switch_col, row=switch_row)
    exit_marker = Exit(col=exit_col, row=exit_row)

    # Validate all enemy spawns land inside the room. They were derived
    # from the tile grid so this should always hold, but a defensive check
    # protects against future code paths that add enemies from a separate
    # top-level list.
    for spawn in enemies:
        if (
            spawn.col < 0
            or spawn.row < 0
            or spawn.col >= width
            or spawn.row >= height
        ):
            raise LevelLoadError(
                f"{source}: enemy spawn {spawn!r} is outside the room "
                f"({width}x{height} tiles)"
            )

    return Level(
        schema_version=schema_version,
        name=name,
        tile_size=tile_size,
        room=Room(width=width, height=height),
        grid=tuple(grid_rows),
        walls=tuple(walls),
        obstacles=tuple(obstacles),
        enemies=tuple(enemies),
        player_spawn=player_spawn,
        switch=switch,
        exit=exit_marker,
    )


def _parse_legend(
    raw: Any, *, source: str
) -> tuple[
    dict[str, TileKind],
    dict[str, EnemyArchetype],
    dict[str, MarkerKind],
]:
    """Translate the YAML legend into glyph -> kind / archetype / marker maps.

    Returns a triple ``(tile_legend, enemy_legend, marker_legend)``:

    * ``tile_legend`` maps glyph -> :class:`TileKind` for the wall /
      obstacle / floor renderer (sub-AC 4.2).
    * ``enemy_legend`` maps glyph -> :class:`EnemyArchetype` for enemy
      spawns (sub-AC 4.3).
    * ``marker_legend`` maps glyph -> :class:`MarkerKind` for the
      player spawn / switch / exit point markers (sub-AC 4.4).

    Two value shapes are accepted per legend entry:

    * a string — the bare form. Recognised values are the
      :class:`TileKind` values (``"floor"``, ``"wall"``, ``"obstacle"``)
      and the :class:`MarkerKind` values (``"player_spawn"``,
      ``"switch"``, ``"exit"``). Unknown strings are silently dropped to
      keep the schema forward-compatible.
    * a mapping with a ``kind`` field. We recognise ``kind: enemy``
      (which also requires an ``archetype`` field) and ``kind: <tile
      or marker>`` as a verbose alternative to the bare string. Any
      other ``kind`` is silently dropped.

    Single-character glyphs are required because the ``tiles`` rows are
    parsed character-by-character.
    """
    tile_legend: dict[str, TileKind] = {}
    enemy_legend: dict[str, EnemyArchetype] = {}
    marker_legend: dict[str, MarkerKind] = {}

    if raw is None:
        # Allow legend-less levels (everything would be floor); harmless
        # — the higher-level marker-presence check will still fail loud.
        return tile_legend, enemy_legend, marker_legend
    if not isinstance(raw, Mapping):
        raise LevelLoadError(f"{source}: 'legend' must be a mapping if present")

    known_tile_kinds = {kind.value: kind for kind in TileKind}
    known_markers = {marker.value: marker for marker in MarkerKind}
    known_archetypes = {a.value: a for a in EnemyArchetype}

    def _bind_known_name(glyph: str, name: str) -> bool:
        """Bind ``glyph`` to a tile or marker by name. Returns True if matched."""
        tile_kind = known_tile_kinds.get(name)
        if tile_kind is not None:
            tile_legend[glyph] = tile_kind
            return True
        marker_kind = known_markers.get(name)
        if marker_kind is not None:
            marker_legend[glyph] = marker_kind
            return True
        return False

    for glyph, value in raw.items():
        if not isinstance(glyph, str) or len(glyph) != 1:
            raise LevelLoadError(
                f"{source}: legend key {glyph!r} must be a single character"
            )

        if isinstance(value, str):
            # Unknown bare strings are reserved for future schema
            # additions and silently dropped, matching sub-AC 2 behaviour.
            _bind_known_name(glyph, value)
            continue

        if isinstance(value, Mapping):
            kind_name = value.get("kind")
            if not isinstance(kind_name, str):
                raise LevelLoadError(
                    f"{source}: legend entry for {glyph!r} must include a "
                    f"string 'kind' field"
                )

            if kind_name == "enemy":
                arch_name = value.get("archetype")
                if not isinstance(arch_name, str):
                    raise LevelLoadError(
                        f"{source}: legend entry for enemy glyph {glyph!r} "
                        f"must include a string 'archetype' field"
                    )
                arch = known_archetypes.get(arch_name)
                if arch is None:
                    valid = ", ".join(sorted(known_archetypes))
                    raise LevelLoadError(
                        f"{source}: legend entry for {glyph!r} has unknown "
                        f"archetype {arch_name!r} (valid: {valid})"
                    )
                enemy_legend[glyph] = arch
                continue

            # Tile or marker via verbose mapping. Unknown kinds are
            # silently dropped to stay forward-compatible.
            _bind_known_name(glyph, kind_name)
            continue

        raise LevelLoadError(
            f"{source}: legend value for {glyph!r} must be a string or mapping, "
            f"got {type(value).__name__}"
        )

    return tile_legend, enemy_legend, marker_legend


def _require_int(mapping: Mapping[str, Any], key: str, source: str) -> int:
    if key not in mapping:
        raise LevelLoadError(f"{source}: missing required key {key!r}")
    value = mapping[key]
    # ``bool`` is a subclass of ``int`` in Python; reject it explicitly so
    # ``schema_version: true`` doesn't quietly become 1.
    if isinstance(value, bool) or not isinstance(value, int):
        raise LevelLoadError(
            f"{source}: {key!r} must be an int, got {type(value).__name__}"
        )
    return value


def _require_str(mapping: Mapping[str, Any], key: str, source: str) -> str:
    if key not in mapping:
        raise LevelLoadError(f"{source}: missing required key {key!r}")
    value = mapping[key]
    if not isinstance(value, str):
        raise LevelLoadError(
            f"{source}: {key!r} must be a string, got {type(value).__name__}"
        )
    return value
