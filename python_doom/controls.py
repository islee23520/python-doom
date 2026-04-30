"""Keyboard input handling for python-doom.

This module covers two related slices of the input pipeline:

* **Sub-AC 2 of AC 2** — reading 8-directional movement input from the
  keyboard and turning it into a normalized velocity vector for the
  player.

* **Sub-AC 2 of AC 3 (this revision)** — reading 8-directional *shoot*
  input from the keyboard and turning it into a unit direction vector
  for the bullet. The shoot vector is intentionally *not* scaled by a
  speed value: the spawn site (next sub-AC of AC 3) hands it to
  :meth:`Projectile.fired`, which applies
  :data:`~python_doom.projectiles.PROJECTILE_SPEED` itself. Keeping the
  input layer responsible for *direction only* mirrors the movement
  helper's split between "what direction did the player ask for" and
  "what speed do we travel at", and means a future power-up that
  changes bullet speed needs only one edit (in
  :mod:`python_doom.projectiles`).

Control scheme — twin-stick keyboard
------------------------------------

The MVP uses a classic twin-stick keyboard layout:

* **WASD** drives the player's *movement* (left hand).
* **Arrow keys** drive the player's *shoot direction* (right hand).

Movement and shooting are therefore independent — the player can
strafe right (D) while firing up-left (Up + Left), exactly the
kiting feel expected from a top-down Doom-like. This is a deliberate
narrowing of the earlier "WASD *and* arrows both move the player"
binding from sub-AC 2 of AC 2: dedicating arrow keys to shooting is
the cleanest way to give the player a separate aim axis without
introducing a fire modifier (which would force one hand to leave its
home row whenever the player wants to shoot off-axis from their
movement). The trade-off — losing arrow-key movement — is the right
call for an MVP whose whole point is the shoot-while-moving combat
loop.

Design notes
------------

* **Pure logic, no Pyxel coupling.** The helpers exposed here take a
  ``is_pressed`` callable rather than calling :func:`pyxel.btn`
  directly. The Pyxel layer (:mod:`python_doom.app`) passes
  ``pyxel.btn`` in at runtime, but unit tests can hand a fake in
  without booting a window. This keeps input behaviour testable
  headlessly — important because Pyxel's main loop is non-trivial to
  drive from a test harness.

* **Opposing keys cancel.** Holding W and S simultaneously yields zero
  vertical movement input (and similarly for A/D, Up/Down,
  Left/Right). This matches classic shooter feel — the player stops,
  rather than the last-pressed key winning — and falls out of the
  simple ``±1`` accumulation below. The same rule applies to the
  shoot axes: Up+Down or Left+Right cancels to zero on that axis, so
  a player whose hand brushes both arrow keys at once doesn't get a
  surprise diagonal shot.

* **Diagonal normalization.** Treating the eight directions as a
  square would let diagonal motion / shots be ``√2`` times faster /
  longer than cardinal ones. Multiplying by ``1/√2`` on the diagonal
  restores uniform magnitude. Cardinal input stays at exactly
  ``±speed`` (or ``±1.0`` for shots) on one axis with zero on the
  other — no rounding error from a normalize-everything path — which
  keeps on-axis motion pixel-aligned and on-axis shots crisp.

* **Pixels per frame, not per second.** The game runs at a fixed
  60 FPS update tick (see :mod:`python_doom.app`), so per-frame units
  match the rest of the codebase — :class:`Player.speed` is already in
  pixels per frame. The shoot helper returns a unit direction (no
  per-frame component) because the projectile's own speed constant
  handles the px/frame conversion at spawn time.
"""

from __future__ import annotations

import math
from typing import Callable

import pyxel  # type: ignore[import-not-found]


# ---------------------------------------------------------------------------
# Key bindings
# ---------------------------------------------------------------------------
# Tuples (rather than sets) so iteration order is deterministic — purely
# cosmetic, but makes any future debug logging stable.
#
# Twin-stick layout: WASD moves, arrow keys shoot. See module docstring
# for the rationale on giving each hand its own axis.

#: Keys that move the player up (decrease ``y``).
MOVE_UP_KEYS: tuple[int, ...] = (pyxel.KEY_W,)

#: Keys that move the player down (increase ``y``).
MOVE_DOWN_KEYS: tuple[int, ...] = (pyxel.KEY_S,)

#: Keys that move the player left (decrease ``x``).
MOVE_LEFT_KEYS: tuple[int, ...] = (pyxel.KEY_A,)

#: Keys that move the player right (increase ``x``).
MOVE_RIGHT_KEYS: tuple[int, ...] = (pyxel.KEY_D,)

#: Keys that fire a shot upward (decrease ``y``).
SHOOT_UP_KEYS: tuple[int, ...] = (pyxel.KEY_UP,)

#: Keys that fire a shot downward (increase ``y``).
SHOOT_DOWN_KEYS: tuple[int, ...] = (pyxel.KEY_DOWN,)

#: Keys that fire a shot leftward (decrease ``x``).
SHOOT_LEFT_KEYS: tuple[int, ...] = (pyxel.KEY_LEFT,)

#: Keys that fire a shot rightward (increase ``x``).
SHOOT_RIGHT_KEYS: tuple[int, ...] = (pyxel.KEY_RIGHT,)


# Precomputed once so the per-frame hot path doesn't repeat the sqrt.
_INV_SQRT_2: float = 1.0 / math.sqrt(2.0)


#: Type alias: ``is_pressed(keycode) -> bool``. ``pyxel.btn`` matches this
#: shape. Tests pass a plain dict-backed lambda.
KeyPressedFn = Callable[[int], bool]


def read_movement_axes(is_pressed: KeyPressedFn) -> tuple[int, int]:
    """Read the player's raw movement axes from current key state.

    Returns ``(dx, dy)`` where each component is in ``{-1, 0, 1}``.
    Pyxel's screen-space y axis grows downward, so "up" is ``-1`` and
    "down" is ``+1`` — same convention used everywhere else in the
    codebase. Opposing keys cancel.

    This is the building block for :func:`movement_vector`; exposed
    separately so collision / animation code in later sub-ACs can also
    consult the raw axis state without re-deriving it.
    """
    dx = 0
    dy = 0
    if any(is_pressed(k) for k in MOVE_UP_KEYS):
        dy -= 1
    if any(is_pressed(k) for k in MOVE_DOWN_KEYS):
        dy += 1
    if any(is_pressed(k) for k in MOVE_LEFT_KEYS):
        dx -= 1
    if any(is_pressed(k) for k in MOVE_RIGHT_KEYS):
        dx += 1
    return dx, dy


def movement_vector(
    is_pressed: KeyPressedFn,
    speed: float,
) -> tuple[float, float]:
    """Return a per-frame velocity vector ``(vx, vy)`` for the player.

    The output is a unit movement direction (8-way) scaled by
    ``speed``. Diagonal motion is normalized by ``1/√2`` so the player
    moves at exactly ``speed`` pixels per frame regardless of which of
    the eight directions is held — no diagonal speed boost.

    With no keys held this returns ``(0.0, 0.0)``, which the caller
    can hand straight to :meth:`Player.set_velocity` to stop motion.
    """
    dx, dy = read_movement_axes(is_pressed)

    if dx == 0 and dy == 0:
        return (0.0, 0.0)

    if dx != 0 and dy != 0:
        # Diagonal: scale each axis by 1/√2 so the resulting vector has
        # magnitude ``speed`` rather than ``speed * √2``.
        scale = speed * _INV_SQRT_2
        return (dx * scale, dy * scale)

    # Pure cardinal: avoid the sqrt scaling so the result is exactly
    # ``±speed`` on one axis and ``0`` on the other. Keeps cardinal
    # motion pixel-aligned at the MVP's modest fractional speeds.
    return (dx * speed, dy * speed)


# ---------------------------------------------------------------------------
# Shoot input — Sub-AC 2 of AC 3
# ---------------------------------------------------------------------------
# Mirrors the movement pair above so callers see a consistent shape:
# ``read_shoot_axes`` exposes the raw ``(±1, 0, ±1)`` axes for any
# downstream system that wants the unscaled state, and ``shoot_vector``
# returns a unit direction vector (or zero) ready to hand to
# :meth:`python_doom.projectiles.Projectile.fired`.
#
# Crucially this returns a *unit direction*, not a per-frame velocity.
# The projectile's own ``PROJECTILE_SPEED`` constant scales the
# direction at spawn time; keeping that conversion in the projectile
# module means a future power-up that boosts bullet speed touches
# exactly one place and the input layer stays direction-only.


def read_shoot_axes(is_pressed: KeyPressedFn) -> tuple[int, int]:
    """Read the player's raw shoot axes from current key state.

    Returns ``(dx, dy)`` where each component is in ``{-1, 0, 1}``.
    Pyxel's screen-space y axis grows downward, so "fire up" is ``-1``
    and "fire down" is ``+1`` — same convention used by the movement
    axes. Opposing keys (Up+Down or Left+Right) cancel.

    This is the building block for :func:`shoot_vector`; exposed
    separately so future sub-ACs that need the raw axis state (e.g.
    setting a sprite's facing without re-deriving the unit vector) can
    consult it without re-walking ``pyxel.btn``.
    """
    dx = 0
    dy = 0
    if any(is_pressed(k) for k in SHOOT_UP_KEYS):
        dy -= 1
    if any(is_pressed(k) for k in SHOOT_DOWN_KEYS):
        dy += 1
    if any(is_pressed(k) for k in SHOOT_LEFT_KEYS):
        dx -= 1
    if any(is_pressed(k) for k in SHOOT_RIGHT_KEYS):
        dx += 1
    return dx, dy


def shoot_vector(is_pressed: KeyPressedFn) -> tuple[float, float]:
    """Return a unit-length shoot direction vector ``(dir_x, dir_y)``.

    Output semantics:

    * ``(0.0, 0.0)`` — no shoot key held this frame. The caller treats
      this as "don't fire" and shouldn't pass it to
      :meth:`Projectile.fired`, which expects a non-zero unit
      direction.

    * One of the eight non-zero unit directions otherwise. Cardinal
      directions resolve to exactly ``±1.0`` on one axis with ``0.0``
      on the other; diagonals are scaled by ``1/√2`` so all eight
      directions have the same magnitude (and therefore all bullets
      travel at the same speed when the spawn site multiplies by
      :data:`~python_doom.projectiles.PROJECTILE_SPEED`).

    No ``speed`` argument by design — see module docstring for why
    direction-only is the right boundary between input and projectile
    physics.
    """
    dx, dy = read_shoot_axes(is_pressed)

    if dx == 0 and dy == 0:
        return (0.0, 0.0)

    if dx != 0 and dy != 0:
        # Diagonal: 1/√2 on each axis so the unit vector has magnitude
        # 1.0 (within float rounding). The projectile speed multiply at
        # spawn time then yields uniform travel speed in all 8 dirs.
        return (dx * _INV_SQRT_2, dy * _INV_SQRT_2)

    # Pure cardinal: exactly ``±1.0`` on one axis. Avoids the sqrt
    # round-trip so a straight-up shot has zero drift on the x axis.
    return (float(dx), float(dy))
