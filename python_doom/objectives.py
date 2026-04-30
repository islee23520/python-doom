"""Level objective tracking for python-doom.

This module covers **AC 9**: reaching/activating the switch and exit
markers triggers a level clear. The win loop is intentionally a tiny
two-state state machine — the MVP only ships a single room with a
single switch and a single exit, so there is no need for a more
elaborate quest / objective system yet.

Win loop
--------

1. **Switch armed.** At level start the switch is "armed" — drawn on
   the map, not yet flipped. The exit is "locked" — drawn on the map,
   but walking onto it does nothing.
2. **Player overlaps the switch tile.** Activation is *passive*: the
   player just walks onto (or into) the switch. There is no extra
   "press E to interact" key, which keeps the keyboard control surface
   tight (movement + shooting only). The switch flips to "activated"
   and the exit "unlocks."
3. **Player overlaps the unlocked exit tile.** The level clears. The
   game loop reads :attr:`Objectives.level_cleared` and freezes
   gameplay (no more movement, no more enemy AI, no more projectiles)
   so the win banner can render against a stable scene.

Why proximity-based and not a key press
---------------------------------------

The switch and exit markers are :data:`TileKind.FLOOR` cells in the
level grid (see :mod:`python_doom.level`) — the player can walk freely
through them, the same as any other floor tile. Proximity-based
activation reuses that walkability: the win condition lands the moment
the player's body circle overlaps the marker's tile rect, with the
same circle-vs-AABB math that backs every other gameplay collision in
the codebase. No new input key, no new tile kind, no new collision
path.

Why a separate module
---------------------

The level loader is pure data and the player / enemies modules own
their own per-frame state. Win/lose is a *game-loop* concern that
spans both — it reads the player's position and the level's marker
data and gates other systems (movement, enemies, HUD overlay) on the
result. Keeping the state machine in its own small module keeps
``app.py`` readable: the game loop's ``update`` / ``draw`` callbacks
delegate to :meth:`Objectives.update` / :meth:`Objectives.draw_overlay`
and don't have to inline the proximity test or the win banner.

Public API
----------

``Objectives``
    Per-level win-loop state. Instantiated once per level by
    :class:`python_doom.app.Game`.
"""

from __future__ import annotations

from dataclasses import dataclass

import pyxel  # type: ignore[import-not-found]

from python_doom.level import Exit, Level, Switch
from python_doom.player import Player


# Frames the level-clear banner pulses on for visibility. Display is
# permanent (no auto-advance to a next level in the MVP), but the value
# is exposed in case a later AC adds a fade or restart prompt.
LEVEL_CLEAR_BANNER_FRAMES: int = 0  # 0 == "draw forever"

# Banner colors picked from the Pyxel default palette to read against
# either the navy floor or a dark overlay. Final visuals come later.
_BANNER_BG = 0          # black
_BANNER_BORDER = 10     # yellow — matches the switch color so the
                        # "objective complete" link is visually obvious
_BANNER_TEXT = 7        # white


@dataclass
class Objectives:
    """Win-loop state machine for a single level.

    Attributes
    ----------
    switch_activated:
        ``False`` while the switch is still armed (player has not yet
        touched it). Flips to ``True`` the first frame the player's
        body overlaps the switch tile and stays ``True`` for the rest
        of the level. The HUD reads this to render
        ``SWITCH ACTIVE`` / ``EXIT UNLOCKED``.
    level_cleared:
        ``False`` until the player walks onto the unlocked exit tile.
        Flipping this to ``True`` is the trigger the game loop reads
        to freeze gameplay and draw the level-clear banner. Once
        cleared, the state never reverts — :meth:`update` short-
        circuits so a player who somehow steps off the exit doesn't
        un-clear the level.

    Both flags are public so the HUD layer can read them directly. Use
    :meth:`update` to advance the state machine; do not flip the flags
    by hand from gameplay code.
    """

    switch_activated: bool = False
    level_cleared: bool = False

    # ------------------------------------------------------------------
    # Per-frame update
    # ------------------------------------------------------------------

    def update(self, player: Player, level: Level) -> None:
        """Advance the win-loop state machine by one frame.

        Called from the Pyxel update callback after the player's
        post-collision position has been resolved for the frame, so
        the proximity check sees the player's *final* position rather
        than a one-frame-stale ghost.

        Order of checks is deliberate:

        1. **Already cleared?** Short-circuit. Once the level is
           cleared, the gameplay loop is frozen by the caller; we
           still skip the proximity tests defensively in case a later
           AC changes the freeze policy.
        2. **Player dead?** Skip activation. A player who walks onto a
           switch on the same frame they die shouldn't trigger a
           win-on-death edge case.
        3. **Switch.** If still armed and the player overlaps it, flip
           it. Activation is one-way; once flipped it stays flipped.
        4. **Exit.** Only checked when the switch is already activated
           — walking onto a still-locked exit does nothing. If the
           player overlaps the unlocked exit, set
           :attr:`level_cleared`.

        Steps 3 and 4 in the same frame is supported: a player who
        somehow stands on both markers simultaneously will activate
        the switch *and* clear the level on the same tick. The MVP
        room layout doesn't allow that placement, but we don't go out
        of our way to forbid it either — a designer who wants a
        "single tile clear" speedrun room can just put switch and
        exit on the same coordinate.
        """
        if self.level_cleared:
            return
        if not player.alive:
            return

        if not self.switch_activated and level.switch is not None:
            if _player_overlaps_marker(player, level.switch, level.tile_size):
                self.switch_activated = True

        if self.switch_activated and level.exit is not None:
            if _player_overlaps_marker(player, level.exit, level.tile_size):
                self.level_cleared = True

    # ------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------

    def draw_overlay(
        self, screen_width: int, playfield_height: int
    ) -> None:
        """Render the level-clear banner if the level has been cleared.

        Drawn as a centered card over the playfield (above the HUD
        strip). The visual is intentionally simple — a filled black
        rectangle with a yellow border and two lines of white text —
        so a later AC can swap in proper Doom-style "FINISHED" art
        without disturbing the win-loop logic. Returns immediately
        when the level is not yet cleared so callers can blindly
        invoke this every frame.
        """
        if not self.level_cleared:
            return

        # Banner extents — sized to fit the longest text line with a
        # small gutter on each side. Hand-tuned for the MVP's 320 px
        # width; if a later AC changes the screen size, recompute.
        banner_w = 160
        banner_h = 40
        bx = (screen_width - banner_w) // 2
        by = (playfield_height - banner_h) // 2

        pyxel.rect(bx, by, banner_w, banner_h, _BANNER_BG)
        pyxel.rectb(bx, by, banner_w, banner_h, _BANNER_BORDER)

        # Pyxel's default font is 4 px wide / 6 px tall per glyph;
        # center each line by hand to avoid pulling in a font-metrics
        # helper for two strings.
        line1 = "LEVEL CLEAR"
        line2 = "SECTOR SECURED"
        line1_x = bx + (banner_w - len(line1) * 4) // 2
        line2_x = bx + (banner_w - len(line2) * 4) // 2
        pyxel.text(line1_x, by + 12, line1, _BANNER_TEXT)
        pyxel.text(line2_x, by + 24, line2, _BANNER_TEXT)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _player_overlaps_marker(
    player: Player, marker: Switch | Exit, tile_size: int
) -> bool:
    """Return True if the player's body circle overlaps a marker tile.

    Standard closest-point-on-AABB-to-circle-center test, the same
    primitive :meth:`Level.circle_hits_solid` uses for wall collision.
    Inlined here (rather than calling that helper) because the marker
    rect isn't part of the solid-tile grid: markers sit on top of
    floor cells, so the existing primitive would never report them as
    hits. The math is one closest-point clamp + one distance check —
    not worth lifting into a shared module for two call sites.

    The player's body circle (radius :attr:`Player.radius`) is the
    same hitbox enemy contact damage and enemy projectiles use, so
    "close enough to flip the switch" feels consistent with "close
    enough to take a hit."
    """
    x, y, w, h = marker.pixel_rect(tile_size)
    closest_x = max(x, min(player.x, x + w))
    closest_y = max(y, min(player.y, y + h))
    dx = player.x - closest_x
    dy = player.y - closest_y
    r = player.radius
    return dx * dx + dy * dy <= r * r
