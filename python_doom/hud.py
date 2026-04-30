"""Doom-style bottom HUD renderer for python-doom.

This module covers **Sub-AC 1 of AC 10**: rendering the bottom status
bar **background panel** with Doom-inspired styling — a dark outer
border, a beveled top/bottom edge, and vertical segment dividers that
carve the strip into the canonical Doom HUD sections (LEFT / CENTER /
RIGHT). Live text readouts (HEALTH / objective status / etc.) are
*not* this module's job — they continue to be drawn by the
:class:`python_doom.app.Game` HUD methods on top of the panel this
module paints. Subsequent sub-ACs of AC 10 will migrate those
readouts into here once the background contract has settled.

Why a separate module
---------------------

Before this AC the HUD was a handful of inline ``pyxel.rect`` /
``pyxel.text`` calls inside :meth:`Game._draw_hud` in ``app.py``. That
worked when the HUD was a single flat-colored rectangle, but a
proper Doom-style panel needs:

* an outer dark border (the classic "punched out of the chassis" look),
* a 1 px highlight along the top edge and a 1 px shadow along the
  bottom edge so the strip reads as a beveled metal plate,
* vertical dividers between segments so the strip looks like a row of
  status windows rather than a single billboard.

That is enough drawing primitives that inlining the layout in
``app.py`` would obscure the gameplay loop. Lifting the panel into its
own module keeps ``app.py`` reading top-down as ``update`` /
``draw`` /  small helpers, and gives later sub-ACs of AC 10 a single
file to extend when they add the FACE, AMMO, ARMOR sub-panels.

Layout contract
---------------

The panel is anchored to a screen-bottom rectangle whose extents are
provided by the caller (so the module makes no assumption about the
screen size or the playfield/HUD split — it draws whatever rectangle
it is handed). Internally the panel is divided into three vertical
segments using two divider lines:

* **LEFT segment** (~33% of width): level / objective readouts.
* **CENTER segment** (~34% of width): reserved for the FACE / ARMS
  / status mug-shot (later sub-AC 10 work). Empty in this sub-AC.
* **RIGHT segment** (~33% of width): HEALTH / armor / ammo readouts.

The fractions are exposed as module constants
(:data:`SECTION_LEFT_FRAC`, :data:`SECTION_CENTER_FRAC`) so future
sub-ACs that re-skin the HUD with sprite art can recompute segment
extents from the same source of truth as the divider draw, and so
test helpers can read the layout without re-deriving it.

Color palette
-------------

Pyxel-default-palette indices, picked to read as Doom-ish without us
having to swap palettes yet:

* :data:`HUD_PANEL_BG`        — dark navy panel fill,
* :data:`HUD_BORDER_DARK`     — black outer border / divider line,
* :data:`HUD_BORDER_HIGHLIGHT`— lighter shade for the 1 px top bevel,
* :data:`HUD_BORDER_SHADOW`   — darker shade for the 1 px bottom bevel.

Public API
----------

:func:`draw_panel_background`
    Paint the Doom-style panel background (fill, border, bevels,
    segment dividers) at the given screen rectangle. Idempotent and
    side-effect-free apart from the Pyxel draw calls — safe to invoke
    once per draw frame from ``Game.draw``.

:func:`section_bounds`
    Compute the ``(x, y, width, height)`` rectangle for a named
    segment of the panel. Useful for later sub-ACs that need to
    anchor the FACE mug or the AMMO readout inside the correct
    segment without re-deriving the layout math.
"""

from __future__ import annotations

from typing import Literal

import pyxel  # type: ignore[import-not-found]

# ---------------------------------------------------------------------------
# Palette
# ---------------------------------------------------------------------------
# Pyxel ships a 16-color default palette. The indices below are picked
# so the HUD reads as a dark Doom-ish status panel against the navy
# playfield without us having to ship a custom palette yet. When a
# later AC swaps in a custom palette, only these constants need to
# change for the panel to follow.

HUD_PANEL_BG: int = 1
"""Main panel fill color (navy)."""

HUD_BORDER_DARK: int = 0
"""Outer border and divider color (black)."""

HUD_BORDER_HIGHLIGHT: int = 5
"""1 px top-edge bevel highlight color (dark blue-grey)."""

HUD_BORDER_SHADOW: int = 0
"""1 px bottom-edge bevel shadow color (black)."""

HUD_DIVIDER_HIGHLIGHT: int = 5
"""1 px right-of-divider bevel highlight color (dark blue-grey).

Pairs with :data:`HUD_BORDER_DARK` on the left of each divider so the
two pixels together read as a recessed channel between segments — the
classic Doom STBAR look without us actually shipping a sprite atlas.
"""


# ---------------------------------------------------------------------------
# Layout
# ---------------------------------------------------------------------------
# Segment widths as fractions of the panel width. The MVP ships a
# 3-segment layout (LEFT / CENTER / RIGHT); the fractions below sum to
# 1.0 so no pixels are unaccounted for. CENTER is intentionally a hair
# wider than the side segments so it can host the FACE / ARMS mug
# shot — Doom's STBAR follows the same proportion.

SECTION_LEFT_FRAC: float = 0.33
"""Fractional width of the LEFT segment (level / objective info)."""

SECTION_CENTER_FRAC: float = 0.34
"""Fractional width of the CENTER segment (reserved for FACE/ARMS)."""

SECTION_RIGHT_FRAC: float = 0.33
"""Fractional width of the RIGHT segment (HEALTH / armor / ammo).

This value is computed-not-derived (i.e. it doesn't read the other
two and subtract them from 1.0) so a future sub-AC that wants a
4-segment HUD can change one constant without flipping a derivation
direction.
"""

SectionName = Literal["left", "center", "right"]
"""Names accepted by :func:`section_bounds`."""


# ---------------------------------------------------------------------------
# Public renderer
# ---------------------------------------------------------------------------


def draw_panel_background(x: int, y: int, width: int, height: int) -> None:
    """Render the Doom-style HUD panel background at ``(x, y, width, height)``.

    This is **only** the chrome — the panel fill, the outer border, the
    top/bottom bevel lines, and the vertical segment dividers. Live
    text readouts (HEALTH / objective / etc.) are layered on top by
    the caller after this method returns; this module makes no
    assumption about what text or sprites land in each segment.

    The contract:

    1. Paint the full rectangle with :data:`HUD_PANEL_BG` so any
       playfield pixels behind the strip are masked.
    2. Paint a 1 px highlight along the very top of the strip
       (:data:`HUD_BORDER_HIGHLIGHT`) and a 1 px shadow along the very
       bottom (:data:`HUD_BORDER_SHADOW`). Together they sell the
       "beveled metal plate" effect at a glance — exactly the trick
       the original Doom STBAR uses on its top edge.
    3. Stroke an outer 1 px border in :data:`HUD_BORDER_DARK` so the
       panel has a clean dark frame against the playfield, even when
       the playfield's background color is the same family as the
       panel fill (which it is, in the MVP — both are navy).
    4. Drop two vertical divider lines between the LEFT/CENTER and
       CENTER/RIGHT segments. Each divider is a 1 px black line plus
       a 1 px highlight column to its right, so the divider reads as
       a recessed channel rather than a flat seam.

    Parameters
    ----------
    x, y:
        Top-left pixel coordinate of the panel. Caller-supplied so the
        module makes no assumption about screen size.
    width, height:
        Pixel dimensions of the panel. ``width`` should be at least
        wide enough that the segment fractions resolve to ≥ 2 px each
        (i.e. ``width >= 6``); ``height`` should be at least 4 so the
        top bevel + bottom bevel + at least 2 interior pixel rows
        survive. The MVP uses 320×40, which is comfortably above both
        floors.

    The function is idempotent and has no return value — call it
    once per draw frame from the Pyxel draw callback, before drawing
    HUD text.
    """
    # 1. Solid fill. ``pyxel.rect`` is the cheapest mask available, and
    # we paint the whole strip every frame anyway — there's no point
    # trying to be clever about partial repaints when the playfield
    # behind us is also being repainted from scratch.
    pyxel.rect(x, y, width, height, HUD_PANEL_BG)

    # 2. Top/bottom bevel. 1 px lines (drawn as 1 px-tall rects so the
    # left/right ends butt cleanly against the outer border below).
    # The top highlight reads as light hitting a beveled edge; the
    # bottom shadow reads as the underside of the same bevel falling
    # into shadow.
    if height >= 2:
        pyxel.rect(x, y, width, 1, HUD_BORDER_HIGHLIGHT)
        pyxel.rect(x, y + height - 1, width, 1, HUD_BORDER_SHADOW)

    # 3. Outer dark border. Drawn after the bevel so the corners read
    # as dark pixels (the bevel highlight should not bleed into the
    # corner — that would look like a chamfer, not a frame).
    pyxel.rectb(x, y, width, height, HUD_BORDER_DARK)

    # 4. Segment dividers. Computed from the fractional layout
    # constants so a later sub-AC that re-tunes the proportions only
    # has to change the constants. The dividers stop short of the
    # outer border (start at y+1, end at y+height-2) so the corners
    # of the divider don't double up with the outer frame.
    if height >= 4 and width >= 6:
        left_end = x + max(1, int(width * SECTION_LEFT_FRAC))
        center_end = left_end + max(
            1, int(width * SECTION_CENTER_FRAC)
        )

        # Each divider is a dark column with a highlight column to its
        # right — the two together read as a recessed channel.
        for div_x in (left_end, center_end):
            # Skip dividers that would land on or past the right
            # border — defensive against tiny widths in tests.
            if div_x >= x + width - 1:
                continue
            pyxel.line(
                div_x, y + 1, div_x, y + height - 2, HUD_BORDER_DARK
            )
            highlight_x = div_x + 1
            if highlight_x < x + width - 1:
                pyxel.line(
                    highlight_x,
                    y + 1,
                    highlight_x,
                    y + height - 2,
                    HUD_DIVIDER_HIGHLIGHT,
                )


# ---------------------------------------------------------------------------
# Layout helpers
# ---------------------------------------------------------------------------


def section_bounds(
    x: int,
    y: int,
    width: int,
    height: int,
    section: SectionName,
) -> tuple[int, int, int, int]:
    """Return the ``(x, y, width, height)`` rectangle for a HUD segment.

    The returned rectangle is the *inner* region of the segment — i.e.
    the divider columns and the outer border are excluded so a caller
    that places text or sprites at the returned origin won't paint
    over the chrome that :func:`draw_panel_background` just laid down.

    Parameters
    ----------
    x, y, width, height:
        The same panel rectangle that was passed to
        :func:`draw_panel_background`. Pass these straight through;
        the helper does not assume a specific screen size.
    section:
        ``"left"``, ``"center"``, or ``"right"``. Maps to the LEFT
        (level info) / CENTER (reserved FACE) / RIGHT (HEALTH) panel
        segments described in the module docstring.

    Returns
    -------
    tuple[int, int, int, int]
        ``(sx, sy, swidth, sheight)`` — the inner pixel rectangle of
        the requested segment. ``sy`` is offset by 1 from the panel
        top to skip the top bevel; ``sheight`` is reduced by 2 to skip
        both bevels.
    """
    left_end = x + max(1, int(width * SECTION_LEFT_FRAC))
    center_end = left_end + max(1, int(width * SECTION_CENTER_FRAC))

    inner_y = y + 1
    inner_h = max(1, height - 2)

    if section == "left":
        # Skip the outer border on the left, and the divider on the
        # right (divider + its highlight column = 2 px).
        sx = x + 1
        sw = max(1, left_end - sx)
        return sx, inner_y, sw, inner_h
    if section == "center":
        # Skip the divider's highlight column on the left (+2) and the
        # second divider on the right.
        sx = left_end + 2
        sw = max(1, center_end - sx)
        return sx, inner_y, sw, inner_h
    if section == "right":
        sx = center_end + 2
        # Skip the outer border on the right.
        sw = max(1, (x + width - 1) - sx)
        return sx, inner_y, sw, inner_h

    # ``Literal`` keeps mypy honest, but a runtime guard is still
    # useful for callers that synthesise the section name from a
    # string at runtime (e.g. a YAML-driven config in a later AC).
    raise ValueError(
        f"unknown HUD section {section!r}; expected one of "
        "'left', 'center', 'right'"
    )
