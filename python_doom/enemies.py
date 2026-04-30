"""Enemy entities for python-doom.

This module covers **Sub-AC 1 of AC 7** (the melee chaser / demon),
**Sub-AC 2 of AC 7** (the ranged attacker / imp), and
**Sub-AC 3 of AC 7** (the tank / heavy brute) — the three MVP enemy
roles. The melee chaser closes the distance to the player every
frame and deals contact damage when its hitbox overlaps the
player's. The ranged attacker keeps the player at arm's length and
lobs projectiles at them on a fixed cadence. The tank is a slow,
heavily-armored bruiser with a huge HP pool and devastating
contact-damage output, filling the "anchor threat" niche that
demands respect for room geometry rather than reflexes.

The combat layer here also satisfies **Sub-AC 1 of AC 6** (enemy
melee contact damage that reduces player HP, with a hit cooldown to
prevent rapid repeated damage). Both melee archetypes
(:class:`MeleeChaser` and :class:`TankBrute`) gate contact damage
through two independent timers:

* a **per-attacker attack cooldown** owned by the enemy and reset
  every time *that enemy* lands a hit — so a single demon can't
  drain HP every frame even if it stays glued to the player; and
* a **per-target i-frame window** owned by
  :class:`~python_doom.player.Player` (see
  :meth:`~python_doom.player.Player.take_contact_damage`) — so a
  swarm of enemies stacked on the player still rate-limits damage
  to one hit per i-frame window rather than one hit per attacker
  per frame.

The two timers are intentionally independent: an enemy that swings
during the player's i-frame window does *not* consume its own
cooldown, so the moment i-frames lift the queued attacker can land
its hit. This keeps melee combat readable (one hit per i-frame
window) without making i-frames an infinite shield against a single
patient enemy.

**Sub-AC 2 of AC 5** (this revision) extends :class:`Enemy` with the
death-resolution side of the player-bullet → enemy damage pipeline.
:meth:`Enemy.take_damage` was already the canonical HP-decrement entry
point (introduced opportunistically by Sub-AC 1 of AC 7); this revision
adds an explicit alive-gate so a corpse absorbs no further damage, and
a fire-once :meth:`Enemy.on_death` hook that fires exactly when HP
transitions from >0 to 0. The hook is a no-op by default — the MVP
combat loop (damage → despawn projectile → flip ``alive`` → skip from
AI / draw / collision) needs no per-archetype overrides — but it gives
later ACs (death sounds, score, item drops, death animations) a single
clean extension point that doesn't require walking the enemy list every
frame looking for fresh corpses.

The same module also satisfies **Sub-AC 2 of AC 6** (enemy
ranged/projectile attacks that damage the player on collision).
The shooter-type archetype (:class:`RangedAttacker`) spawns
:class:`EnemyProjectile` instances on a fixed cadence; each
projectile self-resolves a per-frame motion + collision step and,
on overlap with the player's hitbox, calls
:meth:`~python_doom.player.Player.take_contact_damage` so fireball
damage routes through the **same** damage path and i-frame gate as
melee contact (Sub-AC 1 of AC 6). That shared path means the
player's hit-flash, HP readout, and damage-rate guarantees are
identical regardless of whether the hit came from a demon's bite
or an imp's fireball — there is no ranged-only damage handler to
keep in sync. To prevent a single shot from double-hitting through
i-frames, the projectile spends itself on every player overlap
(damage-applying *or* i-frame-absorbed). Wall, out-of-bounds, and
TTL guards also despawn the projectile cleanly so a stray fireball
can't hover mid-air or loop forever.

Why a dedicated module
----------------------

The level loader stops at parsing :class:`EnemySpawn` records — it
knows *where* enemies start and *what kind* they are, but not how they
behave. Behavior is runtime state (position drifts every frame, HP
drops on hits) and lives separately from the immutable level data so
the level can be reloaded / restarted without churning the world data.
Keeping enemy AI in its own module also keeps ``app.py`` and
``level.py`` slim — every archetype's tuning constants and per-frame
update live here, in one easy-to-balance file.

Design notes for the melee chaser
---------------------------------

* **Pixel-space positions, floats.** Movement is sub-pixel so chase
  paths look smooth at the modest 0.9 px/frame speed; the renderer
  rounds at draw time.

* **Per-axis movement.** The chaser tries the X step and the Y step
  separately, accepting whichever doesn't push it into a solid tile.
  This makes it slide along walls instead of sticking on corners when
  the player is diagonally past a pillar.

* **Circle-vs-AABB collision.** Tile collisions go through
  :meth:`Level.circle_hits_solid`, a closest-point test against tile
  rectangles. The chaser's ``radius`` (not the tile grid) decides
  whether it fits through a gap, and the same primitive is shared
  with player movement (sub-AC 3 of AC 2) so both entities respect
  the same wall geometry without code duplication.

* **Per-enemy attack cooldown layered on top of player i-frames.** The
  player's own invulnerability window already gates damage from any
  source; the chaser's cooldown gates *its own* swings. Both gates
  open before another contact hit lands, so a single demon can't drain
  HP every frame and a swarm still rate-limits each member rather than
  trampling each other's hits.

Design notes for the ranged attacker
------------------------------------

* **Preferred-distance band, not a fixed radius.** The imp moves
  toward the player when too far, away when too close, and *holds
  position and shoots* while inside the band. A single "ideal range"
  causes oscillation when the player moves at a similar speed; the
  deadband makes positioning feel intentional rather than jittery,
  and gives the player a stable target while dodging fireballs.

* **Per-axis movement reuses the chaser's slide-along-wall pattern.**
  The same per-axis acceptance test against
  :meth:`Level.circle_hits_solid` means the imp won't wedge on a
  corner when retreating — it slides off the obstacle just like the
  demon does on approach.

* **Projectiles are owned by the imp until drained.** The AI appends
  freshly-fired :class:`EnemyProjectile` instances to a private
  buffer and the game loop calls
  :meth:`RangedAttacker.drain_projectiles` after each update tick.
  Keeping the buffer per-enemy means the AI doesn't need a back-
  reference to the world; the game loop owns the master list and the
  projectile lifecycle.

* **Staggered first shot per spawn.** Two imps standing on opposite
  sides of the room would otherwise volley in lockstep, giving the
  player synchronised dodge windows. The initial fire cooldown is
  seeded from the spawn coordinates so the cadence spreads out
  without an RNG (deterministic, easy to reason about).

* **Projectile self-cleanup.** :class:`EnemyProjectile` stops on the
  first solid-tile hit, on a player hit, when it leaves the room, or
  after a max-lifetime frame budget. The lifetime guard catches any
  edge case where the projectile sneaks past a wall corner so a
  stray fireball can't loop forever.

Design notes for the tank brute
-------------------------------

* **Same chase loop, different tuning.** The tank reuses the
  per-axis "step toward player, slide along walls" pattern from the
  melee chaser and the ranged attacker. The behavioural difference
  is entirely in the tuning constants (HP, speed, contact damage,
  attack cooldown), not in the AI shape — the tank is an *attribute*
  variation rather than a structural one. Keeping the chase pattern
  identical also means a player who has learned to kite the demon
  reads the tank's positioning instantly; the threat is its damage
  numbers, not a surprise behaviour.

* **Deliberately wider hitbox.** The tank's collision radius is
  larger than the demon's so it (a) reads as a heavier silhouette on
  screen and (b) actually fails to fit through one-tile gaps that
  the demon and imp can squeeze through. That asymmetry rewards the
  player for using cover: ducking behind a single obstacle pillar is
  enough to break the tank's line of approach without breaking the
  demon's. With the player and the smaller enemies all sharing the
  same collision primitive, this falls out naturally — no tank-only
  collision rule needed.

* **Heavy hits, slow swings.** Contact damage per landed hit is
  ~2.5× the demon's so a single tank that gets into melee range
  matters; the attack cooldown is correspondingly longer so a
  cornered player still has time to react between blows. The
  combination plus the player's i-frame window keeps a single tank
  punishing without being instant-kill, while a demon swarm + tank
  combination forces real positioning decisions.

Public API
----------

``Enemy``
    Base class — stationary placeholder with HP and a no-op update.
    Retained as a fallback for archetypes whose AI hasn't shipped
    (none, currently — the three MVP roles are all wired up).

``MeleeChaser``
    Demon-archetype chaser that pursues the player and deals contact
    damage on touch.

``RangedAttacker``
    Imp-archetype enemy that maintains a preferred distance from the
    player and fires :class:`EnemyProjectile` instances on a cooldown.

``TankBrute``
    Tank-archetype (grunt slot) heavy bruiser with a huge HP pool,
    slow movement, and high-damage contact attacks.

``EnemyProjectile``
    A simple ballistic projectile fired by the ranged attacker; moves
    at constant velocity, dies on wall / player / room-edge / TTL.

``make_enemy(spawn, tile_size)``
    Factory that instantiates the right subclass for an
    :class:`EnemySpawn` record.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from python_doom.level import (
    EnemyArchetype,
    EnemySpawn,
    Level,
)
from python_doom.player import Player


# ---------------------------------------------------------------------------
# Tuning constants. Collected at module top so balancing the demon (or any
# future melee enemy) is a one-stop edit.
# ---------------------------------------------------------------------------

# Demon / melee chaser ----------------------------------------------------
MELEE_CHASER_MAX_HP: int = 30
# Sized just under the player's radius so the demon reads as roughly
# the same body weight, fits through one-tile gaps, and presents a
# clear hitbox for the player's bullets in a later sub-AC.
MELEE_CHASER_RADIUS: int = 7
# Pixel-per-frame chase speed at 60 FPS. Slightly slower than the
# player's 1.5 px/frame so pure flight outpaces a single demon, but
# multiple chasers and corners still feel threatening.
MELEE_CHASER_SPEED: float = 0.9
# Damage dealt per successful contact hit.
MELEE_CHASER_CONTACT_DAMAGE: int = 10
# Frames between consecutive contact hits from the *same* chaser. The
# player's own i-frame window also gates damage; this cooldown stops
# one demon from stacking damage events back-to-back the moment the
# i-frames expire. 45 frames @ 60 FPS = 0.75 s.
MELEE_CHASER_ATTACK_COOLDOWN_FRAMES: int = 45

# Imp / ranged attacker ---------------------------------------------------
RANGED_ATTACKER_MAX_HP: int = 20
# A hair smaller than the player so the imp reads as nimble, fits
# through one-tile gaps, and presents a clean target for the player's
# bullets in a later sub-AC.
RANGED_ATTACKER_RADIUS: int = 6
# Pixel-per-frame movement speed for the kite/retreat motion. Slower
# than the demon (and the player) on purpose: the imp wants to stay at
# range, not race the player around the room.
RANGED_ATTACKER_SPEED: float = 0.6
# Preferred standoff range (pixel distance to the player). Inside this
# band the imp holds position and concentrates on shooting; outside it
# kites toward or away from the player. The deadband (min, max) avoids
# the dithering you get when the AI snaps to a single ideal distance.
# 70..110 px ≈ 3.5..5.5 tiles at the MVP's 20 px tile_size — enough
# space for fireballs to be visible in flight, close enough that the
# player can rush down an isolated imp.
RANGED_ATTACKER_PREFERRED_MIN: float = 70.0
RANGED_ATTACKER_PREFERRED_MAX: float = 110.0
# Frames between projectile shots from a single imp. 90 frames @ 60
# FPS = 1.5 s — sparse enough to dodge a single imp on reflexes, dense
# enough that a pair of them locks the player into careful movement.
RANGED_ATTACKER_FIRE_COOLDOWN_FRAMES: int = 90

# Tank / heavy brute (grunt slot) -----------------------------------------
# The grunt archetype slot is filled by a slow heavy bruiser rather
# than a hitscan soldier — see module docstring for the design notes.
# Tuning intent: roughly 2.5× the demon's HP, ~half the speed, and
# ~2.5× the contact damage, so a single tank is a positional threat
# the player has to commit damage to remove rather than something to
# burst down on reflex.
TANK_BRUTE_MAX_HP: int = 80
# Larger than both other archetypes so the tank reads as a heavier
# silhouette and so it cannot squeeze through one-tile gaps the demon
# and imp fit through. The asymmetric collision is intentional — see
# module docstring; the player can break the tank's approach by
# using a single obstacle pillar as cover.
TANK_BRUTE_RADIUS: int = 9
# Pixel-per-frame chase speed at 60 FPS. Well below the player's
# 1.5 px/frame, so a player who notices a tank approaching can
# always disengage. The threat is positional, not reflex-based.
TANK_BRUTE_SPEED: float = 0.4
# Damage dealt per successful contact hit. Heavy enough that a
# single tank landing two hits in quick succession nearly kills a
# fresh player — but the player's i-frame window plus the longer
# attack cooldown below keep it from being instant-kill on contact.
TANK_BRUTE_CONTACT_DAMAGE: int = 25
# Frames between consecutive contact hits from the *same* tank. 60
# frames @ 60 FPS = 1.0 s, longer than the demon's 0.75 s window so
# a cornered player has more time to react between heavy swings.
# Player i-frames still gate damage from any source on top of this.
TANK_BRUTE_ATTACK_COOLDOWN_FRAMES: int = 60

# Enemy projectile (imp fireball) -----------------------------------------
# Pixel-per-frame travel speed. Faster than the player's 1.5 px/frame so
# point-blank shots land, but slow enough to dodge at range.
ENEMY_PROJECTILE_SPEED: float = 2.5
# Visual / hitbox radius. Small so the projectile reads as a discrete
# dot rather than a blob, and so a player walking past at speed has a
# chance to thread between two simultaneous fireballs.
ENEMY_PROJECTILE_RADIUS: int = 3
# Damage per fireball that lands. Lower than the demon's contact
# damage so that taking ranged hits feels like attrition rather than a
# straight upgrade over melee.
ENEMY_PROJECTILE_DAMAGE: int = 8
# Hard upper bound on projectile lifetime. At 2.5 px/frame * 240
# frames = 600 px the fireball will have crossed the playfield's
# diagonal twice, so any still alive at this point is stuck on a
# geometry edge case and should be culled defensively.
ENEMY_PROJECTILE_MAX_LIFETIME_FRAMES: int = 240

# Generic placeholder radius used by the stationary :class:`Enemy`
# stand-in for archetypes whose AI hasn't been written yet. Matches
# the placeholder circle the renderer used before sub-AC 7.1 so the
# visual layout doesn't shift when this module takes over drawing.
_PLACEHOLDER_ENEMY_RADIUS: int = 6


# ---------------------------------------------------------------------------
# Base class
# ---------------------------------------------------------------------------


@dataclass
class Enemy:
    """Generic enemy with position, HP, and a no-op update.

    Subclasses override :meth:`update` to add behavior. The default
    implementation is stationary so archetypes that don't have real AI
    yet still appear in the room, take damage, and can be drawn by the
    same renderer as the demon.
    """

    x: float
    y: float
    archetype: EnemyArchetype
    radius: int = _PLACEHOLDER_ENEMY_RADIUS
    max_hp: int = 1
    hp: int = field(init=False)

    def __post_init__(self) -> None:
        # Initialise HP from max_hp so subclasses just set ``max_hp`` in
        # their own ``__init__`` and don't have to remember to mirror it.
        self.hp = self.max_hp

    # ------------------------------------------------------------------
    # State helpers
    # ------------------------------------------------------------------

    @property
    def alive(self) -> bool:
        """True while this enemy still has hit points."""
        return self.hp > 0

    @property
    def position(self) -> tuple[float, float]:
        """Center position in pixel-space, as a tuple."""
        return (self.x, self.y)

    def take_damage(self, amount: int) -> None:
        """Reduce HP by ``amount``, clamped to zero.

        Sub-AC 1 doesn't yet have player bullets, but exposing the
        damage path now means the bullet/AI sub-ACs that follow can
        plug into it without revisiting this class.

        **Sub-AC 2 of AC 5 (this revision)** formalises the *resolution*
        side of the bullet→enemy damage pipeline. The contract committed
        to here is:

        1. **Non-positive damage is a no-op.** Zero / negative ``amount``
           does not change HP and does not fire the death hook. Mirrors
           :meth:`Player.take_damage` so callers can blindly call this
           with a damage value derived from a possibly-misconfigured
           weapon stat without accidentally healing the enemy or firing
           a spurious death event.
        2. **HP is monotonic non-increasing.** Damage decreases HP and
           clamps at zero — an enemy is never "more dead than dead", so
           a stack of overkill bullets on the same frame all see HP=0
           after the first lands and the second/third can land their
           own hits on a *different* live enemy without being absorbed
           by the corpse (see :meth:`Projectile.find_first_enemy_hit`,
           which gates on :attr:`alive`).
        3. **The death hook fires exactly once on the killing blow.**
           Specifically: only when this call transitions HP from a
           positive value to zero. Subsequent ``take_damage`` calls on
           an already-dead enemy short-circuit at the alive check below
           and do *not* refire the hook. This is the extension point
           future ACs (sounds, particles, score, item drops) plug into
           — they override :meth:`on_death` rather than walking the
           enemy list every frame looking for fresh corpses.
        """
        if amount <= 0:
            return
        # Already-dead enemies absorb no further damage and fire no
        # additional death events. The :attr:`alive` gate keeps the
        # death hook strictly fire-once per enemy lifecycle.
        if not self.alive:
            return
        self.hp = max(0, self.hp - amount)
        if self.hp == 0:
            # Killing blow: HP transitioned >0 → 0 on this exact call,
            # so fire the death hook exactly once. Subclasses override
            # :meth:`on_death` to layer death-time side effects (sound
            # cues, particle spawns, score award, drop tables) on top
            # of the shared damage path.
            self.on_death()

    def on_death(self) -> None:
        """Hook fired exactly once when this enemy's HP reaches zero.

        Sub-AC 2 of AC 5 — the canonical extension point for death-time
        side effects. The default implementation is intentionally a
        no-op so the MVP combat loop (damage → despawn projectile →
        flip ``alive`` → skip from AI / draw / collision) needs no
        per-archetype overrides to function. Subclasses override this
        method when they need to do something *on the killing blow*
        (and only on the killing blow):

        * a future "death sound" sub-AC plays a per-archetype scream;
        * a future "score" sub-AC awards points;
        * a future "drop table" sub-AC spawns ammo / health pickups;
        * a future "death animation" sub-AC kicks off a fade timer
          before the enemy is culled from the game-loop list.

        The fire-once guarantee is enforced by :meth:`take_damage` (the
        only place this method is called from internally): the alive
        gate at the top of ``take_damage`` short-circuits subsequent
        calls on a dead enemy, so a stack of overkill bullets landing
        on the same frame produces *one* ``on_death`` call rather than
        N. Callers must not invoke :meth:`on_death` directly — go
        through :meth:`take_damage` so the contract is preserved.
        """

    # ------------------------------------------------------------------
    # Per-frame update
    # ------------------------------------------------------------------

    def update(self, player: Player, level: Level) -> None:
        """No-op default; subclasses override to add behaviour."""


# ---------------------------------------------------------------------------
# Melee chaser (demon archetype)
# ---------------------------------------------------------------------------


class MeleeChaser(Enemy):
    """Demon-archetype enemy: pursues the player and deals contact damage.

    The chase is greedy — every frame the chaser steps directly toward
    the player's current position, trying the X and Y components
    independently so it slides along walls rather than wedging on
    corners. Contact damage fires whenever the chaser's hitbox
    overlaps the player's, gated by both the player's i-frames and a
    per-chaser attack cooldown.
    """

    def __init__(self, x: float, y: float) -> None:
        super().__init__(
            x=x,
            y=y,
            archetype=EnemyArchetype.DEMON,
            radius=MELEE_CHASER_RADIUS,
            max_hp=MELEE_CHASER_MAX_HP,
        )
        # Frames remaining before this chaser can land another contact
        # hit. Kept private; the AI is the only thing that should drive
        # it. Counts down regardless of the player's i-frame state so a
        # bounced swing recharges normally.
        self._attack_cooldown: int = 0

    # ------------------------------------------------------------------
    # Per-frame update
    # ------------------------------------------------------------------

    def update(self, player: Player, level: Level) -> None:
        """Advance one frame: chase the player, then maybe damage them."""
        if not self.alive:
            return

        if self._attack_cooldown > 0:
            self._attack_cooldown -= 1

        # Bullets-and-corpses guarantee: a dead player should not get
        # smacked again on the way to the lose screen.
        if not player.alive:
            return

        self._chase(player, level)
        self._maybe_apply_contact_damage(player)

    # ------------------------------------------------------------------
    # Movement
    # ------------------------------------------------------------------

    def _chase(self, player: Player, level: Level) -> None:
        """Step one frame's worth of pursuit toward the player."""
        dx = player.x - self.x
        dy = player.y - self.y
        dist = math.hypot(dx, dy)
        if dist < 1e-6:
            # Already on top of the player — no movement needed; the
            # contact damage check below will still fire.
            return

        ux = dx / dist
        uy = dy / dist
        step = MELEE_CHASER_SPEED

        # Per-axis movement so a blocked X step doesn't cancel the Y step
        # and vice versa. The result is the classic "slides along walls"
        # behaviour every top-down chaser needs to feel non-broken.
        new_x = self.x + ux * step
        if not level.circle_hits_solid(new_x, self.y, self.radius):
            self.x = new_x
        new_y = self.y + uy * step
        if not level.circle_hits_solid(self.x, new_y, self.radius):
            self.y = new_y

    # ------------------------------------------------------------------
    # Contact damage
    # ------------------------------------------------------------------

    def _maybe_apply_contact_damage(self, player: Player) -> None:
        """If we're touching the player and our cooldown is up, hit them.

        Sub-AC 1 of AC 6 — enemy melee contact damage with hit cooldown.
        Two gates protect the player from per-frame damage stacking:

        * The chaser's own ``self._attack_cooldown`` (private to this
          enemy instance) gates *this demon's* swings — set to
          :data:`MELEE_CHASER_ATTACK_COOLDOWN_FRAMES` after every
          landed hit. A single demon glued to the player therefore
          only lands one hit per cooldown window even if it remains
          inside the player's hitbox the whole time.
        * The player's own i-frame window (see
          :meth:`Player.take_contact_damage`) gates damage from
          *every* source — so a stacked swarm of demons still only
          deals one damage event per i-frame window, not one per
          demon.
        """
        if self._attack_cooldown > 0:
            return

        threshold = self.radius + player.radius
        ddx = player.x - self.x
        ddy = player.y - self.y
        if ddx * ddx + ddy * ddy > threshold * threshold:
            return

        # Only start the attack cooldown if the swing actually landed.
        # Hits absorbed by player i-frames still count as the chaser
        # being "in melee," but the chaser is free to try again next
        # frame so the damage event lands the moment i-frames lift.
        if player.take_contact_damage(MELEE_CHASER_CONTACT_DAMAGE):
            self._attack_cooldown = MELEE_CHASER_ATTACK_COOLDOWN_FRAMES


# ---------------------------------------------------------------------------
# Enemy projectile (imp fireball)
# ---------------------------------------------------------------------------


@dataclass
class EnemyProjectile:
    """A simple ballistic projectile fired by a ranged enemy.

    Carries the **Sub-AC 2 of AC 6** damage path: every frame this
    entity lives, it advances one step, checks for a wall/player
    overlap, and — on a player hit — funnels damage through
    :meth:`~python_doom.player.Player.take_contact_damage` so fireball
    HP loss obeys the same i-frame window as melee contact (Sub-AC 1
    of AC 6). There is intentionally no ranged-only damage handler;
    keeping both damage paths on the same player method guarantees a
    consistent hit-flash, HP readout, and per-i-frame-window damage
    cap regardless of source.

    The projectile carries its own velocity so the firing AI doesn't
    have to track shots after spawn — once a fireball is in the air it
    self-resolves: it walks one step per frame, dies on the first
    collision with a solid tile or the player, and has a hard lifetime
    cap as a defensive backstop against geometry corner cases.

    Attributes
    ----------
    x, y:
        Position of the projectile *center* in pixel-space floats.
        Floats so movement accumulates smoothly at fractional speeds.
    vx, vy:
        Velocity vector in pixels per frame. Set at spawn time from
        the imp's aim direction; never changes mid-flight (no homing).
    radius:
        Half-extent used for both rendering (placeholder circle) and
        wall / player collision queries.
    damage:
        Hit points subtracted from the player on a successful contact.
        Routed through :meth:`Player.take_contact_damage` so the
        player's i-frames also gate fireball damage uniformly with
        melee contact.
    alive:
        Flag flipped to ``False`` once the projectile has spent itself
        (wall hit, player hit, out-of-bounds, or TTL expired). The
        game loop drops projectiles whose ``alive`` is false on the
        next cull pass, keeping the list bounded.
    """

    x: float
    y: float
    vx: float
    vy: float
    radius: int = ENEMY_PROJECTILE_RADIUS
    damage: int = ENEMY_PROJECTILE_DAMAGE
    alive: bool = True
    # Frames remaining before the TTL guard culls this projectile.
    # Underscore-prefixed because callers should not poke it directly;
    # ticking down is the projectile's own job inside ``update``.
    _frames_left: int = ENEMY_PROJECTILE_MAX_LIFETIME_FRAMES

    # ------------------------------------------------------------------
    # Per-frame update
    # ------------------------------------------------------------------

    def update(self, player: Player, level: Level) -> None:
        """Advance one frame of motion + collision resolution.

        Order of checks is deliberate:

        1. **TTL countdown.** Decrement first so a fireball that's
           already exhausted its budget dies before doing one more
           step's worth of work.
        2. **Move.** Add velocity to position. The collision checks
           below run on the *post-move* position, which is what
           :meth:`Level.circle_hits_solid` and the player-overlap test
           expect.
        3. **Wall collision.** A fireball that ends its frame inside a
           solid tile dies in place — no penetration, no bounce.
        4. **Out-of-bounds guard.** Defensive check: a projectile that
           somehow sneaks past the wall ring (e.g. a level missing its
           border) shouldn't fly off into negative coordinates forever.
        5. **Player collision.** Last so a fireball that ends the
           frame *both* in a wall and on the player still resolves as
           a wall hit (no through-wall damage). Both a successful hit
           (damage applied) and an i-frame absorb consume the
           projectile so a single fireball can't deal damage twice
           inside one i-frame window.
        """
        if not self.alive:
            return

        self._frames_left -= 1
        if self._frames_left <= 0:
            self.alive = False
            return

        self.x += self.vx
        self.y += self.vy

        # Wall / obstacle collision uses the same primitive as the
        # player and the demon so projectiles respect identical
        # geometry — a corridor wide enough for the imp is wide enough
        # for its fireballs.
        if level.circle_hits_solid(self.x, self.y, self.radius):
            self.alive = False
            return

        # Out-of-bounds defensive cull. The level loader requires a
        # walled room, so this is mostly belt-and-suspenders, but a
        # projectile that escapes via a missing tile shouldn't keep
        # ticking away CPU.
        ts = level.tile_size
        if (
            self.x < 0
            or self.y < 0
            or self.x > level.room.width_px(ts)
            or self.y > level.room.height_px(ts)
        ):
            self.alive = False
            return

        # Player overlap — the **Sub-AC 2 of AC 6** damage event.
        # Skip if the player is already dead so the win/lose handoff
        # later in the AC chain doesn't get spurious post-mortem
        # damage events.
        if not player.alive:
            return
        threshold = self.radius + player.radius
        ddx = player.x - self.x
        ddy = player.y - self.y
        if ddx * ddx + ddy * ddy <= threshold * threshold:
            # Route damage through the same player method that melee
            # contact uses (Sub-AC 1 of AC 6) so the i-frame gate,
            # hit-flash, and HP cap behave identically across damage
            # sources. Whether the hit landed or was absorbed by
            # i-frames, the fireball spends itself on this contact —
            # if we kept the projectile alive on i-frame absorbs it
            # could deal damage again the frame i-frames lift, which
            # is too punishing for a single shot and would also
            # silently bypass the per-source rate limit the i-frames
            # are meant to enforce.
            player.take_contact_damage(self.damage)
            self.alive = False


# ---------------------------------------------------------------------------
# Ranged attacker (imp archetype)
# ---------------------------------------------------------------------------


class RangedAttacker(Enemy):
    """Imp-archetype enemy: maintains distance and fires fireballs.

    The shooter side of **Sub-AC 2 of AC 6** (enemy ranged attacks
    that damage the player on collision). The imp owns *spawning*
    the projectile; the projectile owns *resolving* the hit. Damage
    routes through the same :meth:`Player.take_contact_damage`
    funnel as melee contact so fireball damage shares the player's
    i-frame window with every other contact source — there is no
    ranged-only damage gate to keep in sync with the melee one.

    Behaviour each frame:

    1. **Tick the fire cooldown.** Always counts down — even when the
       player is dead — so timing stays predictable and a level-restart
       hook won't have to reach in and zero this counter.
    2. **Maintain distance.** Compute pixel distance to the player. If
       it's shorter than :data:`RANGED_ATTACKER_PREFERRED_MIN`, step
       *away* along the player→imp axis. If it's longer than
       :data:`RANGED_ATTACKER_PREFERRED_MAX`, step *toward*. Inside
       the band, hold position. Movement is per-axis against the
       shared :meth:`Level.circle_hits_solid` check so the imp slides
       along walls instead of jamming on corners (same pattern as the
       melee chaser).
    3. **Fire.** When the cooldown reaches zero and the player is
       alive, queue a fresh :class:`EnemyProjectile` aimed at the
       player and reset the cooldown. The projectile spawns just
       outside the imp's body so it doesn't overlap its own hitbox at
       launch (also a tiny visual cue that the fireball *left* the
       imp).

    Spawned projectiles accumulate in a private buffer; the game loop
    drains them via :meth:`drain_projectiles` after each update tick.
    """

    def __init__(self, x: float, y: float) -> None:
        super().__init__(
            x=x,
            y=y,
            archetype=EnemyArchetype.IMP,
            radius=RANGED_ATTACKER_RADIUS,
            max_hp=RANGED_ATTACKER_MAX_HP,
        )
        # Stagger first shot per spawn so two imps placed at the same
        # time don't volley in lockstep. Seeding from the integer
        # spawn coordinates gives a deterministic offset (great for
        # tests) that still varies across spawns. Modulo by the
        # cooldown so the offset is bounded; the shot cadence after
        # the first volley is identical across imps.
        self._fire_cooldown: int = (
            int(x) + int(y)
        ) % RANGED_ATTACKER_FIRE_COOLDOWN_FRAMES
        self._pending_projectiles: list[EnemyProjectile] = []

    # ------------------------------------------------------------------
    # Per-frame update
    # ------------------------------------------------------------------

    def update(self, player: Player, level: Level) -> None:
        """Advance one frame: kite to preferred range, then maybe fire."""
        if not self.alive:
            return

        if self._fire_cooldown > 0:
            self._fire_cooldown -= 1

        # No point AI-ing toward / shooting at a corpse. Cooldown
        # still ticks (above) so behaviour resumes cleanly if the
        # player respawns later.
        if not player.alive:
            return

        dx = player.x - self.x
        dy = player.y - self.y
        dist = math.hypot(dx, dy)

        self._maintain_distance(dx, dy, dist, level)

        if self._fire_cooldown <= 0:
            self._fire_at(player)

    # ------------------------------------------------------------------
    # Movement
    # ------------------------------------------------------------------

    def _maintain_distance(
        self, dx: float, dy: float, dist: float, level: Level
    ) -> None:
        """Step toward / away to land inside the preferred-range band."""
        if dist < 1e-6:
            # Stacked exactly on the player — push isn't well-defined.
            # Skip movement; the firing branch will still fire next
            # frame and the player drifting away will resolve it.
            return

        if RANGED_ATTACKER_PREFERRED_MIN <= dist <= RANGED_ATTACKER_PREFERRED_MAX:
            # Inside the band — hold position and concentrate on
            # shooting. This is the default state during a duel.
            return

        # Direction to the player as a unit vector.
        ux = dx / dist
        uy = dy / dist
        # +1 closes the distance, -1 backs away.
        sign = 1.0 if dist > RANGED_ATTACKER_PREFERRED_MAX else -1.0
        step = RANGED_ATTACKER_SPEED * sign

        # Per-axis movement so a blocked X step doesn't cancel the Y
        # step and vice versa. Same pattern as :class:`MeleeChaser`,
        # backed by the same shared collision primitive.
        new_x = self.x + ux * step
        if not level.circle_hits_solid(new_x, self.y, self.radius):
            self.x = new_x
        new_y = self.y + uy * step
        if not level.circle_hits_solid(self.x, new_y, self.radius):
            self.y = new_y

    # ------------------------------------------------------------------
    # Shooting
    # ------------------------------------------------------------------

    def _fire_at(self, player: Player) -> None:
        """Queue a projectile aimed at the player and reset cooldown."""
        dx = player.x - self.x
        dy = player.y - self.y
        dist = math.hypot(dx, dy)
        if dist < 1e-6:
            # Aim direction is undefined when stacked exactly on the
            # player. Don't fire; the next frame will move us off.
            return

        ux = dx / dist
        uy = dy / dist
        # Spawn the projectile just outside the imp's body so it
        # doesn't immediately self-collide if a future revision adds
        # enemy-vs-projectile checks. The +1 keeps the spawn clear of
        # rounding edge cases in the radius sum.
        spawn_offset = self.radius + ENEMY_PROJECTILE_RADIUS + 1
        spawn_x = self.x + ux * spawn_offset
        spawn_y = self.y + uy * spawn_offset
        self._pending_projectiles.append(
            EnemyProjectile(
                x=spawn_x,
                y=spawn_y,
                vx=ux * ENEMY_PROJECTILE_SPEED,
                vy=uy * ENEMY_PROJECTILE_SPEED,
            )
        )
        self._fire_cooldown = RANGED_ATTACKER_FIRE_COOLDOWN_FRAMES

    # ------------------------------------------------------------------
    # Game-loop hook
    # ------------------------------------------------------------------

    def drain_projectiles(self) -> list[EnemyProjectile]:
        """Return projectiles fired since the last drain, then clear.

        The game loop calls this once per enemy per frame after
        :meth:`update`. Returning the buffer (and replacing it with a
        fresh empty list) lets the caller take ownership of the
        projectiles without copying — the imp keeps no references to
        in-flight shots, so a future bullet/AI sub-AC can despawn the
        imp without leaking its outstanding fireballs.
        """
        out = self._pending_projectiles
        self._pending_projectiles = []
        return out


# ---------------------------------------------------------------------------
# Tank / heavy brute (grunt archetype slot)
# ---------------------------------------------------------------------------


class TankBrute(Enemy):
    """Tank-archetype enemy: slow, heavy HP, devastating contact damage.

    Behaviour parallels the :class:`MeleeChaser` — pursue the player
    and deal contact damage on touch — but the tuning constants
    (HP, speed, damage, cooldown, radius) shift the role from "fast
    melee swarm member" to "anchor threat." See the module docstring
    for the rationale behind each constant; the per-frame loop is
    deliberately the same shape as the chaser's so the AI is easy to
    reason about and so the player's mental model of melee enemies
    transfers directly to the tank.

    Why not subclass :class:`MeleeChaser`?
    --------------------------------------
    The chaser hard-codes its own tuning constants in the body of
    :meth:`MeleeChaser._chase` /
    :meth:`MeleeChaser._maybe_apply_contact_damage`. Sharing those
    methods via inheritance would force every behavioural tweak (e.g.
    a future stomp attack, bonus knockback) to be cleanly factored
    into hooks before it could land on the tank without breaking the
    demon. For an MVP that's a lot of plumbing for ~10 lines of
    duplicated chase code; we keep the two classes parallel and
    independent so balancing one never accidentally moves the other.
    """

    def __init__(self, x: float, y: float) -> None:
        super().__init__(
            x=x,
            y=y,
            archetype=EnemyArchetype.GRUNT,
            radius=TANK_BRUTE_RADIUS,
            max_hp=TANK_BRUTE_MAX_HP,
        )
        # Frames remaining before this tank can land another contact
        # hit. Same private/cooldown pattern as :class:`MeleeChaser`.
        self._attack_cooldown: int = 0

    # ------------------------------------------------------------------
    # Per-frame update
    # ------------------------------------------------------------------

    def update(self, player: Player, level: Level) -> None:
        """Advance one frame: chase the player, then maybe damage them."""
        if not self.alive:
            return

        if self._attack_cooldown > 0:
            self._attack_cooldown -= 1

        # Don't keep stomping a corpse — the win/lose handoff in the
        # game loop should be able to read a stable post-death state.
        if not player.alive:
            return

        self._chase(player, level)
        self._maybe_apply_contact_damage(player)

    # ------------------------------------------------------------------
    # Movement
    # ------------------------------------------------------------------

    def _chase(self, player: Player, level: Level) -> None:
        """Step one (small) frame's worth of pursuit toward the player."""
        dx = player.x - self.x
        dy = player.y - self.y
        dist = math.hypot(dx, dy)
        if dist < 1e-6:
            # Already on top of the player — let the contact-damage
            # check resolve without a divide-by-zero in the unit
            # vector below.
            return

        ux = dx / dist
        uy = dy / dist
        step = TANK_BRUTE_SPEED

        # Per-axis movement so a blocked X step doesn't cancel the Y
        # step and vice versa — same wall-slide pattern as the chaser
        # and the imp, backed by the same collision primitive. The
        # tank's larger ``radius`` means more gaps register as solid,
        # which is the intended positional asymmetry vs. the smaller
        # archetypes (see module docstring).
        new_x = self.x + ux * step
        if not level.circle_hits_solid(new_x, self.y, self.radius):
            self.x = new_x
        new_y = self.y + uy * step
        if not level.circle_hits_solid(self.x, new_y, self.radius):
            self.y = new_y

    # ------------------------------------------------------------------
    # Contact damage
    # ------------------------------------------------------------------

    def _maybe_apply_contact_damage(self, player: Player) -> None:
        """If we're touching the player and our cooldown is up, hit them hard.

        Sub-AC 1 of AC 6 (tank variant) — same two-gate cooldown
        structure as :meth:`MeleeChaser._maybe_apply_contact_damage`,
        but tuned so each landed swing is a "heavy hit": ~2.5× the
        demon's damage, ~1.3× the cooldown. The longer per-tank
        cooldown plus the player's shared i-frame window keeps a
        single tank from trivially bursting a fresh player down.
        """
        if self._attack_cooldown > 0:
            return

        threshold = self.radius + player.radius
        ddx = player.x - self.x
        ddy = player.y - self.y
        if ddx * ddx + ddy * ddy > threshold * threshold:
            return

        # Mirror the chaser's "only consume cooldown on a landed hit"
        # rule: if i-frames absorb the swing, the tank stays in melee
        # and tries again next frame so the heavy hit lands the moment
        # i-frames lift. Without this, a player can buy a free 1 s of
        # melee uptime by bouncing one blow off i-frames.
        if player.take_contact_damage(TANK_BRUTE_CONTACT_DAMAGE):
            self._attack_cooldown = TANK_BRUTE_ATTACK_COOLDOWN_FRAMES


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------


def make_enemy(spawn: EnemySpawn, tile_size: int) -> Enemy:
    """Instantiate the correct :class:`Enemy` subclass for ``spawn``.

    Sub-AC 7.1 wired the demon (:class:`MeleeChaser`); sub-AC 7.2
    wired the imp (:class:`RangedAttacker`); sub-AC 7.3 (this
    revision) wires the grunt slot to the tank/brute
    (:class:`TankBrute`). With all three MVP archetypes mapped to
    real AI, the fallback :class:`Enemy` placeholder is now a
    defensive safety net — it catches any future archetype added to
    :class:`EnemyArchetype` before its AI ships, keeping the call
    site forward-compatible without hard-erroring.
    """
    cx, cy = spawn.pixel_center(tile_size)
    if spawn.archetype is EnemyArchetype.DEMON:
        return MeleeChaser(float(cx), float(cy))
    if spawn.archetype is EnemyArchetype.IMP:
        return RangedAttacker(float(cx), float(cy))
    if spawn.archetype is EnemyArchetype.GRUNT:
        return TankBrute(float(cx), float(cy))
    return Enemy(
        x=float(cx),
        y=float(cy),
        archetype=spawn.archetype,
        radius=_PLACEHOLDER_ENEMY_RADIUS,
        max_hp=1,
    )
