"""Player projectile entities for python-doom.

This module covers **Sub-AC 1 of AC 3**: the runtime entity class for
the player's bullets. AC 3 as a whole adds a player-shooting feedback
loop (input → spawn projectile → travel through the room → damage an
enemy or die against geometry); this sub-AC delivers the *entity* so
the spawn, the input wiring, and the game-loop integration in
subsequent sub-ACs have something concrete to plug into.

**Sub-AC 2 of AC 5 (this revision)** formalises the *resolution* side
of the projectile-vs-enemy contact: damage application, projectile
despawn, and enemy death state-change all run through a single,
documented pipeline inside :meth:`Projectile.update`. The detection
half (Sub-AC 5.1) returns the first overlapping live enemy as a pure
read-only query; this revision commits the resolution policy to:

* **Apply ``self.damage`` to the hit enemy via**
  :meth:`~python_doom.enemies.Enemy.take_damage`. Damage clamps at
  zero — an enemy is never "more dead than dead" — and a
  fire-once :meth:`~python_doom.enemies.Enemy.on_death` hook fires
  exactly when HP transitions from >0 to 0 (see the :class:`Enemy`
  docstring).
* **Despawn the projectile (``self.alive = False``).** First touch
  wins: a single bullet can never multi-hit a stack of enemies, so a
  high-HP target that survives one hit still costs the player one
  full bullet. The game loop's existing per-frame cull pass
  (``self.projectiles = [p for p in self.projectiles if p.alive]``,
  see :class:`python_doom.app.Game`) drops the spent projectile on
  the same frame.
* **Enemy death is a state change, not a removal.** When HP reaches
  zero the enemy stays in :attr:`python_doom.app.Game.enemies` but
  flips :attr:`~python_doom.enemies.Enemy.alive` to ``False``; the
  per-archetype AI ticks short-circuit on dead enemies, the renderer
  skips them, and :meth:`find_first_enemy_hit` ignores them so a
  bullet cannot be "used up" by a corpse. Future ACs (death
  animations, score popups, item drops) layer their own removal /
  fade-out logic on top of the :meth:`Enemy.on_death` hook without
  changing this baseline behaviour.

The :meth:`Projectile.update` flow is unchanged in shape — TTL → move
→ wall → out-of-bounds → enemy hit — but step 5 now composes the
Sub-AC 5.1 detector with this Sub-AC 5.2 resolver as two clearly
labelled lines so a reader can swap either half independently (e.g. a
piercing weapon overrides resolution but reuses detection; a
homing-aim weapon swaps detection but keeps the same despawn rule).

**Sub-AC 1 of AC 5** formalises the *projectile-enemy
collision detection* step as a stand-alone, pure helper —
:meth:`Projectile.find_first_enemy_hit` — that *identifies* a hit
between an active player projectile and a live enemy without applying
any side effects (no damage, no despawn, no HP mutation). The damage
application + projectile despawn that earlier wired into Sub-AC 3 of
AC 3's :meth:`Projectile.update` now routes through this detection
helper so:

* the detection rule (live projectile + live enemy + circle-vs-circle
  overlap with summed radii as the hit threshold) is named, documented,
  and queryable in isolation, which lets later Sub-ACs of AC 5 layer
  damage / death / scoring on top of a stable, testable primitive;
* the per-frame :meth:`Projectile.update` collision pass is unchanged
  in behaviour — it still spends the projectile and applies damage on
  the first overlap with a live enemy — but the *detection* and the
  *resolution* are no longer entangled, so a unit test (or a future
  hitscan / piercing weapon) can call the detector directly without
  re-implementing the geometry; and
* the contract stays consistent with the other shared collision
  primitive in the codebase (:meth:`Level.circle_hits_solid`): a
  pure, side-effect-free predicate that callers compose into their
  own resolution logic, rather than a method that quietly mutates
  state on every call.

The behaviour contract that AC 5.1 commits to is:

* Returns the *first* live overlapping enemy in iteration order, or
  ``None`` when there's no overlap. "First" means deterministic w.r.t.
  the iterable the caller hands in — so a game loop that wants
  front-most-target tie-breaking can sort the enemy list before
  passing it.
* Returns ``None`` when the projectile itself is not alive (a spent
  bullet cannot land a hit), so callers can blindly call this on every
  projectile each frame without pre-filtering.
* Skips dead enemies (``enemy.alive == False``) so a single bullet
  can't be "used up" by a corpse hitbox that hasn't yet been culled.
* Pure read-only on both the projectile and the enemy: no HP changes,
  no ``alive`` flag flips, no list mutations.

Why a dedicated module
----------------------

The enemies module already owns :class:`~python_doom.enemies.EnemyProjectile`
(imp fireballs). Player bullets are conceptually parallel — a moving
disc with a hitbox, a TTL, and a "kill on first contact" rule — but
their *targets* are inverted (player projectiles damage enemies; enemy
projectiles damage the player). Keeping the two classes in different
modules avoids:

* a circular import between :mod:`python_doom.enemies` and any future
  player-side weapon module that might want enemy types for hit
  resolution; and

* the temptation to over-abstract a "GenericProjectile" base class
  whose only payoff would be a ``target`` parameter — the two flavours
  have small enough bodies that parallel-and-independent reads more
  cleanly than shared-via-inheritance, exactly as
  :class:`~python_doom.enemies.TankBrute` and
  :class:`~python_doom.enemies.MeleeChaser` are kept parallel
  (see the rationale in :mod:`python_doom.enemies`).

Subsequent sub-ACs of AC 3 are expected to wire a "fire" key into
the input layer, give the player a per-shot cooldown, and drain a
per-frame buffer of fresh projectiles into the game loop's master
list (mirroring how the imp's fireballs drain into ``Game.enemy_projectiles``).
This module deliberately stops at the entity itself.

Design notes
------------

* **Pixel-space float positions.** Same convention as the player and
  every enemy: position is float, the renderer rounds to int at
  draw time. Sub-pixel motion at ``Projectile.SPEED`` keeps the
  bullet smooth even at fractional travel.

* **Velocity is set at spawn and never mutates.** No homing, no
  gravity — a fired bullet flies in a straight line until something
  stops it. The producer (later sub-AC) computes a unit aim direction
  and scales by :data:`PROJECTILE_SPEED` to populate ``vx`` / ``vy``.

* **Wall collision via the shared circle-vs-tile primitive.** The
  Coordinator-reviewed contract for AC 3 is that bullets reuse
  :meth:`Level.circle_hits_solid` rather than introducing a parallel
  collision path, so a corridor wide enough for the player is wide
  enough for the player's bullets — no asymmetry, no surprise
  pass-throughs.

* **Enemy collision routes through ``Enemy.take_damage``.** That API
  was deliberately exposed on the :class:`~python_doom.enemies.Enemy`
  base class in sub-AC 7.1 so the bullet-vs-enemy producer (i.e. this
  class) has a stable hook to call regardless of archetype. Damage
  saturates at zero HP; the projectile spends itself on the same
  contact so a single bullet can never multi-hit a stack of enemies.

* **Self-cleanup mirrors :class:`~python_doom.enemies.EnemyProjectile`.**
  TTL countdown → motion step → wall hit → out-of-bounds guard →
  enemy hit. The order is the same so future readers can compare the
  two ``update`` methods side-by-side without mentally remapping the
  steps.

* **``draw`` is on the entity, not in app.py.** The sub-AC wording
  (\"position, velocity, and update/draw methods\") puts the visual on
  the projectile itself. Practically that means the game loop's
  draw callback iterates ``for p in projectiles: p.draw()`` rather
  than reaching into projectile internals — a clean swap point for
  the eventual generate2dsprite tracer art (a single ``pyxel.blt``
  replaces the placeholder discs below without touching the game
  loop).

Public API
----------

``Projectile``
    The bullet entity. Carries position, velocity, radius, damage,
    alive flag, and a TTL counter. Exposes :meth:`Projectile.update`
    (advance + collide) and :meth:`Projectile.draw` (render).

``PROJECTILE_SPEED``, ``PROJECTILE_RADIUS``, ``PROJECTILE_DAMAGE``,
``PROJECTILE_MAX_LIFETIME_FRAMES``
    Tuning constants for the player bullet. Collected at module top
    so balancing is a one-stop edit, matching the
    :mod:`python_doom.enemies` style.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

import pyxel  # type: ignore[import-not-found]

from python_doom.enemies import Enemy
from python_doom.level import Level


# ---------------------------------------------------------------------------
# Tuning constants. Collected at module top so balancing the player's
# bullet is a one-stop edit (mirrors the convention in
# :mod:`python_doom.enemies`).
# ---------------------------------------------------------------------------

# Pixel-per-frame travel speed at 60 FPS. Faster than the imp's 2.5
# px/frame fireball (the player should *out*-range the imp's threat
# vector) and well above the player's own 1.5 px/frame walk speed so
# point-blank shots reliably outrun a sidestep.
PROJECTILE_SPEED: float = 4.0

# Visual / hitbox radius. Small so the bullet reads as a discrete
# tracer dot rather than a blob, and so chained shots through a
# crowded room don't visually merge. Sized to clearly fit through any
# one-tile gap that the player can.
PROJECTILE_RADIUS: int = 2

# Damage applied to the first enemy a bullet touches. Tuned against
# the demon's 30 HP / imp's 20 HP / tank's 80 HP pools (see
# :mod:`python_doom.enemies`): an imp falls to 2 hits, a demon to 3,
# and a tank takes a sustained 8 — so each archetype demands a
# different positional commitment from the player.
PROJECTILE_DAMAGE: int = 10

# Hard upper bound on bullet lifetime, in frames. At 4.0 px/frame *
# 120 frames = 480 px, comfortably more than the playfield's 320x200
# diagonal — any bullet still alive at this point is stuck on a
# geometry edge case and should be culled defensively. Same role as
# :data:`~python_doom.enemies.ENEMY_PROJECTILE_MAX_LIFETIME_FRAMES`.
PROJECTILE_MAX_LIFETIME_FRAMES: int = 120


# ---------------------------------------------------------------------------
# Render constants
# ---------------------------------------------------------------------------
# Pyxel default-palette indices for the placeholder bullet visual.
# Two-tone disc (white core, light-blue ring) reads as a hot tracer
# against the navy floor and is visually distinct from the imp's
# red/yellow fireball so the player can tell their own shots apart from
# an incoming threat at a glance. Final tracer art replaces these in a
# later AC (single ``pyxel.blt`` swap inside :meth:`Projectile.draw`).
COLOR_PROJECTILE_RING: int = 12  # light blue
COLOR_PROJECTILE_CORE: int = 7   # white


# ---------------------------------------------------------------------------
# Entity
# ---------------------------------------------------------------------------


@dataclass
class Projectile:
    """A player-fired bullet.

    Attributes
    ----------
    x, y:
        Position of the bullet *center* in pixel-space floats.
        Floats so motion accumulates smoothly at the high-ish
        :data:`PROJECTILE_SPEED`.
    vx, vy:
        Velocity vector in pixels per frame. Set at spawn time from
        the player's aim direction; never changes mid-flight (no
        homing, no gravity).
    radius:
        Half-extent used for both rendering (placeholder disc) and
        wall / enemy collision queries.
    damage:
        Hit points subtracted from the first enemy this bullet
        touches. Routed through
        :meth:`~python_doom.enemies.Enemy.take_damage` so archetypes
        can layer their own resistances on top later if needed.
    alive:
        Flag flipped to ``False`` once the bullet has spent itself
        (wall hit, enemy hit, out-of-bounds, or TTL expired). The
        game loop drops projectiles whose ``alive`` is false on the
        next cull pass, matching the enemy-projectile lifecycle.
    """

    x: float
    y: float
    vx: float
    vy: float
    radius: int = PROJECTILE_RADIUS
    damage: int = PROJECTILE_DAMAGE
    alive: bool = True
    # Frames remaining before the TTL guard culls this projectile.
    # Underscore-prefixed so callers don't poke it directly; the
    # countdown belongs to :meth:`update`.
    _frames_left: int = PROJECTILE_MAX_LIFETIME_FRAMES

    # ------------------------------------------------------------------
    # Construction helpers
    # ------------------------------------------------------------------

    @classmethod
    def fired(
        cls,
        x: float,
        y: float,
        dir_x: float,
        dir_y: float,
        *,
        speed: float = PROJECTILE_SPEED,
        damage: int = PROJECTILE_DAMAGE,
        radius: int = PROJECTILE_RADIUS,
    ) -> "Projectile":
        """Build a :class:`Projectile` aimed along the unit vector ``(dir_x, dir_y)``.

        Convenience for the upcoming spawn sub-AC: callers compute an
        aim direction (e.g. from the player's facing or the cursor)
        and hand it in raw — this method scales it by ``speed`` to
        populate the velocity components without a per-call
        normalize-and-multiply at every shoot site.

        ``(dir_x, dir_y)`` is expected to already be a unit vector;
        callers that haven't normalized should do so before calling
        (the producer site has the right context to handle a
        zero-length aim vector — silently fudging it here would hide
        a bug).
        """
        return cls(
            x=x,
            y=y,
            vx=dir_x * speed,
            vy=dir_y * speed,
            radius=radius,
            damage=damage,
        )

    # ------------------------------------------------------------------
    # Collision detection (Sub-AC 1 of AC 5)
    # ------------------------------------------------------------------

    def overlaps_enemy(self, enemy: Enemy) -> bool:
        """True iff this projectile's hitbox overlaps ``enemy``'s hitbox.

        Sub-AC 1 of AC 5 — the atomic, pure projectile-vs-enemy hit
        predicate. Two filters and one geometry check, in that order:

        1. **Liveness gate.** A spent projectile (``self.alive``
           ``False``) or a dead enemy (``enemy.alive`` ``False``) can
           never produce a hit. Doing the cheap boolean check before
           the squared-distance arithmetic keeps the per-frame cost
           negligible even when the game loop walks every projectile
           against every enemy.
        2. **Circle-vs-circle overlap.** Both entities are modelled as
           discs (the same model used by :meth:`Level.circle_hits_solid`
           for tile collisions and by every enemy AI for melee range
           checks). The overlap threshold is the sum of the two radii;
           comparing squared distance against the squared threshold
           avoids a ``sqrt`` per call without changing the geometry.

        Pure read-only: no HP changes, no ``alive`` flips, no list
        mutations. This is the predicate other systems should ask
        questions of (\"is this bullet currently touching that enemy?\")
        without paying the cost of the damage / despawn pipeline that
        :meth:`update` runs every frame.
        """
        if not self.alive or not enemy.alive:
            return False
        threshold = self.radius + enemy.radius
        ddx = enemy.x - self.x
        ddy = enemy.y - self.y
        return ddx * ddx + ddy * ddy <= threshold * threshold

    def find_first_enemy_hit(self, enemies: Iterable[Enemy]) -> Enemy | None:
        """Return the first live enemy this projectile overlaps, or ``None``.

        Sub-AC 1 of AC 5 — projectile-enemy collision *detection* as a
        stand-alone helper, separate from the damage / despawn
        resolution that :meth:`update` wraps around it. The return
        contract is:

        * the **first** live enemy in iteration order whose hitbox
          overlaps this projectile, OR
        * ``None`` if no live enemy overlaps (or this projectile is
          itself spent — a dead bullet cannot land a hit).

        \"First\" is deterministic w.r.t. the iterable the caller hands
        in. The game loop currently passes ``self.enemies`` (spawn
        order from YAML), but a caller that wants front-most-target
        tie-breaking can sort by distance to the bullet first; this
        helper deliberately doesn't bake in a tie-break policy.

        Pure read-only on both the projectile and every enemy: callers
        can use it freely from update / draw / debug code without
        worrying about hidden state mutations. The :meth:`update`
        method below applies the damage + despawn side effects on top
        of this detection result; later Sub-ACs of AC 5 (death
        confirmation, scoring) layer their own logic on the same
        helper rather than re-implementing the geometry.
        """
        if not self.alive:
            return None
        for enemy in enemies:
            if self.overlaps_enemy(enemy):
                return enemy
        return None

    # ------------------------------------------------------------------
    # Per-frame update
    # ------------------------------------------------------------------

    def update(self, enemies: Iterable[Enemy], level: Level) -> None:
        """Advance one frame of motion + collision resolution.

        Ordering matches :meth:`~python_doom.enemies.EnemyProjectile.update`
        so the two projectile flavours stay easy to compare:

        1. **TTL countdown.** Decrement first so a bullet that's
           already exhausted its frame budget dies before doing one
           more step's worth of work.
        2. **Move.** Add velocity to position. Subsequent collision
           checks run against the *post-move* position, which is what
           :meth:`Level.circle_hits_solid` and the enemy-overlap test
           expect.
        3. **Wall collision.** A bullet that ends its frame inside a
           solid tile dies in place — no penetration, no ricochet.
           Reuses :meth:`Level.circle_hits_solid` so bullet, player,
           and enemies all respect the exact same geometry (an
           explicit non-goal: separate parallel collision paths per
           entity type).
        4. **Out-of-bounds guard.** Defensive: a bullet that somehow
           sneaks past the wall ring shouldn't fly off forever.
        5. **Enemy collision.** Last so a bullet ending its frame
           *both* in a wall and on an enemy still resolves as a wall
           hit (no through-wall damage). The step composes two
           clearly-separated halves so future weapons can swap
           either independently:

           * **Detection (Sub-AC 1 of AC 5)** — :meth:`find_first_enemy_hit`,
             a pure helper that returns the first live overlapping
             enemy in iteration order, or ``None``. Iteration
             respects ``enemies`` order, so the game loop can dictate
             tie-breaks (e.g. \"front-most enemy\" by sorting the list)
             without changes here. Dead enemies are skipped so a
             single bullet can't be \"used up\" by a corpse.
           * **Resolution (Sub-AC 2 of AC 5)** — on a hit, apply
             ``self.damage`` to the enemy via
             :meth:`~python_doom.enemies.Enemy.take_damage` (which
             clamps HP at zero and fires the fire-once
             :meth:`~python_doom.enemies.Enemy.on_death` hook on a
             killing blow), then despawn the projectile by setting
             ``self.alive = False``. First-touch-wins: a bullet that
             damages a non-lethal hit on an enemy with 100 HP
             remaining is *still* spent — high-HP targets cost
             multiple bullet investments to remove, and dead enemies
             remain in the game-loop list as a state change (alive ==
             False) rather than being removed on the spot, leaving
             room for later death-animation / fade-out ACs to layer
             on top.
        """
        if not self.alive:
            return

        # 1. TTL countdown.
        self._frames_left -= 1
        if self._frames_left <= 0:
            self.alive = False
            return

        # 2. Move.
        self.x += self.vx
        self.y += self.vy

        # 3. Wall / obstacle collision. Same primitive as everything
        # else in the game so the geometry is consistent.
        if level.circle_hits_solid(self.x, self.y, self.radius):
            self.alive = False
            return

        # 4. Out-of-bounds defensive cull. The level loader requires a
        # walled room, so this is mostly belt-and-suspenders, but a
        # bullet that escapes via a missing tile shouldn't keep
        # ticking forever.
        ts = level.tile_size
        if (
            self.x < 0
            or self.y < 0
            or self.x > level.room.width_px(ts)
            or self.y > level.room.height_px(ts)
        ):
            self.alive = False
            return

        # 5. Enemy collision. First touch wins; the bullet despawns on
        # the same contact whether or not the enemy survives the hit.
        # Sub-AC 1 of AC 5: detection runs through the pure
        # :meth:`find_first_enemy_hit` helper so the *identification*
        # of the hit is a separately-callable, side-effect-free
        # primitive.
        hit = self.find_first_enemy_hit(enemies)
        if hit is not None:
            # Sub-AC 2 of AC 5 — resolution. Two side effects, in this
            # order, on every confirmed hit:
            #   (a) apply damage to the enemy. Routes through
            #       Enemy.take_damage so the HP clamp + fire-once
            #       on_death hook fire identically regardless of the
            #       weapon source. A killing blow flips the enemy's
            #       .alive property to False on this same call; the
            #       per-archetype AI / renderer / future-bullet
            #       collision passes all gate on .alive so a dead
            #       enemy disappears from the gameplay layer the
            #       very next frame without needing a separate
            #       removal step in the game loop.
            #   (b) spend the projectile. First-touch-wins is the
            #       weapon contract — a single bullet cannot multi-
            #       hit a stack of enemies, so a high-HP target that
            #       survives one hit still costs the player one full
            #       bullet of investment. The game loop's existing
            #       per-frame cull drops the projectile on the next
            #       tick.
            hit.take_damage(self.damage)
            self.alive = False
            return

    # ------------------------------------------------------------------
    # Render
    # ------------------------------------------------------------------

    def draw(self) -> None:
        """Render the bullet at its live position.

        Placeholder visual: a light-blue ring around a white core,
        chosen to read as a hot tracer against the navy floor and to
        be visually distinct from the imp's red-and-yellow fireball
        so the player can tell their own shots apart from an incoming
        threat at a glance.

        Rounds to int pixel coordinates at draw time only — gameplay
        math stays in float space, same convention used by the
        player and every enemy renderer. When the generate2dsprite
        tracer art lands in a later AC, the two ``pyxel.circ`` calls
        below collapse to a single ``pyxel.blt`` against the sprite
        atlas without touching anything else in the projectile or
        the game loop.
        """
        if not self.alive:
            return
        cx = int(self.x)
        cy = int(self.y)
        pyxel.circ(cx, cy, self.radius, COLOR_PROJECTILE_RING)
        # Inner core: 1 px disc at the center for the hot-spot look.
        # Skip if the radius is too small for the core to be visually
        # distinguishable (defensive against future tuning that
        # shrinks the bullet below 2 px).
        if self.radius >= 2:
            pyxel.circ(cx, cy, 1, COLOR_PROJECTILE_CORE)
