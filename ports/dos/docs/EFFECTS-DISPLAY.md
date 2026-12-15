# Design: effects on the side card and the character sheet

Status: built, 2026-12-14 (`patches/effects-code.patch`, `patches/effects-display.patch`; the player's view:
`ports/dos/README.md`, "The effects display"). A quality of life patch for both ports (`ports/dos/patches`,
translated for the CoCo 3 by `tools/c/pas2c.py --patch`, as the Fix command and the Scrolls view are). Sections 1 to
8 are the design as proposed, with notes where the build differs; section 11 records the decisions, section 13 what
was built and checked.

## 1. The goal

A player should see, at a glance and during a fight, who is affected by what (Bless, Prayer, Protection from
Evil, Hold Person, Sleep, Poison...), how long each effect has left, and which numbers on the screen an effect
has changed. Today the only list is the camp's Magic, Display, which a fight cannot reach and which shows no
time left.

Three changes:

1. The combat side card lists the combatant's effects, each with its time left, in an effect colour.
2. The character sheet (View) lists the same, beside the stats.
3. A stat on either screen whose number an effect changes is drawn in the same effect colour, with the number
   the rules will really use.

Plus one fix of the original's sheet that this work touches (section 6, Movement). Built: that fix was already
in the repository's `fixes/sheet-haste-slow.patch`, which every port takes, so this patch does not carry it.

## 2. What the game does today (evidence)

- Effects are "affects": a list of 9-byte records on every character and monster, `TCharacter.Affects` (+$7F),
  each with `Id`, `Duration` (a word, 0 is permanent), `Data` and a removal flag (`src/POOLVARS.PAS:161`,
  whitepaper 5.21). Monsters carry the same list.
- The camp's Display (`DisplaySpellEffects`, `src/OVL15.PAS:513`) names an affect either by the first spell that
  leaves it (`SpellTable.AffectId`, `SpellNames`) or by a fixed name (Prayer, Poisoned, Displaced...), and skips
  every other id. That skip is what hides the innate ones: racial save bonuses ($5A, $6B, $7C), undead and
  poison immunities ($6F, $7D), the monsters' attack riders ($40..$57) and so on.
- Time unit: one unit of `Duration` is one game minute, which is one combat round. `EndCombatRound` advances
  the clock by one minute (`AdvanceGameClock(1, 1)`, whitepaper 5.22.1) and `AdvanceAffectDurations` spends it on
  every timed affect. The spell table agrees with AD&D in rounds: Bless 6, Protection from Evil 3 per level,
  Shield 5 per level, Haste 3 + 1 per level, Strength 60 (one hour) per level (dumped from the data image).
- The side card is `DrawCharacterPanel` (`src/RES12.PAS`, 00BA:09E3), columns $17..$26 (16 wide): the name on
  row 1, Hitpoints row 3, AC row 5, the readied weapon from row 7, the status after it. Row 10 is the top of
  the combat message window (`CombatMessageRow`), so the card has rows 1 to 9 only.
- The sheet is `ShowCharacterSheet` and `ShowCombatStats` (`src/OVL19.PAS`): window 1..38 by 1..22; abilities
  rows 7..12, money columns 12..26 rows 7..14, level and experience row 15, AC/THAC0/Encumbrance row 17,
  HP/Damage/Movement row 18, weapon, armor and status rows 20..22. The portrait (`ShowHeadBodyWindow`, ovl28)
  takes columns $1C..$26 rows 1..11, and only when the tile set is 3 (the training hall); in the field the
  right side of the sheet is empty.
- Rolls do not read the stats with effects folded in. Most effects change the roll in progress through the
  hooks (`RunAffectHooks`, `src/OVL24.PAS:145`): on the attacker (kind $A) Bless $01 +1, Curse $02 -1, Blind $21
  -4, Bestow Curse $24 -4, Prayer $31 +1 for the caster's side and -1 for the other; on the target (kind $10)
  Shield $11 raises the armour value to at least AC 3, Protection from Evil and Good shift 2 between attack and
  save when the attacker's alignment matches. A few change a stored stat: Enlarge $0C and Strength $26 set
  `Strength` (`ApplyStrengthAffect`), Friends $0E sets `Charisma`, the disease drain $2B takes Strength one point
  at a time. Haste $27 and Slow $2A double and halve the moves and attacks of the round.
- QUIRK of the original sheet (`src/OVL19.PAS`, `ShowCombatStats`): it doubles the shown Movement for $2A and
  halves it for $27, but $27 is Haste and $2A is Slow, so a hasted character shows half its movement.

## 3. Which effects are shown

The rule: an effect is shown when the camp's Display would name it, plus four harmful conditions the Display
skips: Coughing $1E (Stinking Cloud), Weakened $2B (strength drain), Rotting $39, Held $3A. Innate traits stay
hidden, as they are in the Display. This keeps the game's own idea of a "spell effect", and it still shows the
monster traits a player wants to know (a displacer beast's Displaced, a troll's Regenerating).

One short name table serves both screens: at most 8 characters, upper case as the screen draws it.

| Id | Short name | Source | Good or bad | Number it changes |
|---|---|---|---|---|
| $01 | BLESS | Bless | good | THAC0 one better |
| $02 | CURSE | Curse | bad | THAC0 one worse |
| $04 | STUDYING | Manual of Bodily Health | good | |
| $05 | DET MAG | Detect Magic | good | |
| $07 | TRAINING | Manual of Bodily Health | good | |
| $08, $2D | PRO EVIL | Protection from Evil (and 10' radius) | good | (only against evil attackers: not a number) |
| $09, $2E | PRO GOOD | Protection from Good (and 10' radius) | good | (same) |
| $0A | RES COLD | Resist Cold | good | |
| $0B, $33 | CHARMED | Charm Person, Snake Charm | bad | |
| $0C | ENLARGED | Enlarge | good | STR, and THAC0 and Damage when the strength bonus changes |
| $0D | REDUCED | Reduce | bad | |
| $0E | FRIENDS | Friends | good | CHA |
| $10 | RD MAGIC | Read Magic | good | |
| $11 | SHIELD | Shield | good | AC (at least 3) |
| $13 | FND TRAP | Find Traps | good | |
| $14, $3D | RES FIRE | Resist Fire, fire resistance | good | |
| $15 | SILENCED | Silence 15' Radius | bad | |
| $16 | SLOW PSN | Slow Poison | good | |
| $17 | HAMMER | Spiritual Hammer | good | |
| $18 | DET INVS | Detect Invisibility | good | |
| $19, $47 | INVIS | Invisibility, Invisible | good | |
| $1B | FEATHER | Feather Fall | good | |
| $1C | IMAGES n | Mirror Image (n from Data, the images left) | good | |
| $1D | ENFEEBLD | Ray of Enfeeblement (a quarter off its damage) | bad | (a share of the roll: not a number) |
| $1E | COUGHING | Stinking Cloud | bad | |
| $1F | HELPLESS | | bad | |
| $20 | ANIMATED | Animate Dead | | |
| $21 | BLIND | Cause Blindness | bad | THAC0 four worse |
| $22, $2C | DISEASED | Cause Disease | bad | |
| $23, $31 | PRAYER | Prayer | good for the caster's side, bad for the other | THAC0 one better or worse |
| $24 | CURSED | Bestow Curse | bad | THAC0 four worse |
| $25 | BLINKING | Blink | good | |
| $26 | STRENGTH | Strength | good | STR, THAC0 and Damage as Enlarge |
| $27 | HASTED | Haste | good | Movement doubled |
| $29 | PRO MSL | Protection from Normal Missiles | good | |
| $2A | SLOWED | Slow | bad | Movement halved |
| $2B | WEAKENED | the disease's strength drain | bad | STR |
| $32 | MUMMYROT | Dreaded Mummy Disease | bad | |
| $34, $3A | HELD | Hold Person, held fast | bad | |
| $35 | ASLEEP | Sleep | bad | |
| $36 | REPULSED | | bad | |
| $37 | POISONED | | bad | |
| $39 | ROTTING | | bad | |
| $3B | REGEN | Regenerating | good | |
| $48 | HIDDEN | Camouflaged | good | |
| $59 | DISPLACD | Displaced | good | |

Order on screen: the ones that take a turn away first (HELD, ASLEEP, CHARMED, HELPLESS, in that order), then
the rest in the order they were applied (the list order).

## 4. Time left

`Duration` in rounds (one round is one game minute). Right aligned, at most 3 characters:

| Duration | Shown |
|---|---|
| 0 (permanent: Poisoned, Displaced, a monster's trait) | nothing |
| 1..99 | the number: `6` |
| 100..1439 | whole hours, rounded up: `2h` |
| 1440 and up | whole days, rounded up: `30d` |

In a fight that is the count of rounds left. A Bless cast this round shows 6, then 5 at the bearer's next turn,
and the line goes when it ends.

## 5. The combat side card

Rows 1..9, 16 columns. The original spends rows 2, 4 and 6 on blank spacers; the card closes them up so three
effect lines fit before the message window. With effects (a mockup in the screen's characters):

```
col 23           38
 1  THRENDER GRONE        name, as now (cyan, yellow for a monster)
 2  HITPOINTS 11          as now
 3  AC 1                  green, or the effect colour when an effect changed it (Shield)
 4  FLAIL                 the weapon, up to 2 rows (was 3)
 5
 6  (HELPLESS)            status, only when there is one; otherwise effects start here
 7  BLESS           5     effect colour, time right aligned
 8  PRO EVIL       12
 9  +2 MORE               when more than fit: the last row says how many are left out
```

A combatant with no effects gets the same rows with 6 to 9 empty. Two layouts were weighed: closing the
spacers always (above) or only when the combatant has an effect. Always is proposed, so the eye learns one
place for each line and the card does not jump between turns.

Built: the spacers are closed up always; the weapon keeps up to 3 rows, the status line shows only when the
combatant is out of the fight (`Flag10D`), and the "(Helpless)" line is gone: the effect that makes a combatant
helpless (Held, Asleep, Charmed, Helpless) is listed first instead. The effects then run to row 9.

When it shows: the card is drawn at the start of each combatant's turn and when the player aims at a target
(`DrawCharacterPanel` from ovl08, ovl09, ovl12, ovl13), so the list is current at every turn and on every aimed
monster. That is the "real time" the request asks for; nothing new has to hook the round.

## 6. The character sheet

An effects column at columns 27..38 (12 wide: name, a space, time). In the field it runs from row 3 to row 14
(12 lines). When the portrait is shown (the training hall) it starts under it at row 12 (3 lines). Overflow
ends with `+n MORE`, as on the card; the camp's Display still lists everything.

```
col 1                       27        38
 1  THRENDER GRONE
 3  MALE DWARF AGE 52         BLESS      5
 4  LAWFUL GOOD               PRAYER     8
 5  FIGHTER                   ENLARGED  41
 6                            HASTED     4
 7  STR 18(76)   PLATINUM 2              STR in the effect colour (Enlarge)
 8  INT 12       SILVER 36
 ...
15  LEVEL 1      EXP 32
17  AC 1   THAC0 17   ENCUMBRANCE 538    THAC0 in the effect colour: 19, less 1 for Bless and 1 for the
18  HP 11  DAMAGE 1D6+5  MOVEMENT 18     strength bonus; Damage and Movement in the effect colour too
20  WEAPON FLAIL
21   ARMOR BANDED MAIL
22  STATUS OKAY
```

Movement: the original's swap (section 2) is fixed by `fixes/sheet-haste-slow.patch`, already in the repository
(Haste doubles the shown movement and Slow halves it, as the handlers do); this patch only colours the number.

## 7. The stats drawn in the effect colour

The rule: a number is coloured only when the number shown is the one the rules use with the effect in place.
An effect that changes a roll in a way one number cannot say (Protection from Evil, only against evil
attackers; Ray of Enfeeblement, a quarter of each hit) is shown by its name alone.

| Stat | Where | Coloured when | Number shown |
|---|---|---|---|
| STR | sheet | Enlarge, Strength, Weakened ($0C, $26, $2B) | the stored Strength (the effect already wrote it) |
| CHA | sheet | Friends ($0E) | the stored Charisma (already written) |
| AC | card, sheet, the roster of the area and camp views | Shield ($11) makes it better | at most AC 3 (armour value at least $39) |
| THAC0 | sheet | Bless, Curse, Prayer, Blind, Bestow Curse; a strength effect that changes the strength to-hit bonus | 60 - HitAdjust, less the sum of the attacker hooks above (+1, -1, +/-1, -4, -4) |
| Damage | sheet | a strength effect that changes the strength damage bonus | as now (the strength is already in it) |
| Movement | sheet | Haste, Slow | doubled or halved (the corrected sheet) |
| HP | | never: no effect in this game changes the maximum; the yellow of hurt hit points stays | |

The AC on the roster comes for free: the roster and the card both draw through `DrawArmourClass`.

## 8. The colour

Proposed: one effect colour, light magenta (EGA 13), for the effect names and the changed stats.

- It is the one bright colour the card and the sheet do not use for something else: green is a value, white
  a label, light cyan a party name, yellow a monster's name or hurt hit points, light red a combatant out of the
  fight.
- On CGA (four colours, `TextColorMap4`) it maps to magenta while values map to cyan and labels to white, so it
  still stands out. The Tandy and the CoCo 3 show the full 16.
- Its one other use is the highlight of the ability being changed in the training hall's Modify; a character
  there rarely carries an effect, and the clash is only a shared colour.

The alternative is two colours: good effects light magenta, bad ones light red (HELD, POISONED, BLIND and a
stat an effect made worse). Easier to read in a fight, but light red already means "out of the fight" on a
name, and on CGA both map to magenta, so CGA could not tell them apart. This is the choice left for the human
(section 11).

Decided: two colours, light magenta (13) for an effect that helps and light red (12) for one that harms, and for a
number an effect made better or worse. A white `+n more` line ends an overflow. CGA (both map to magenta) was not
checked on screen.

## 9. How it would be built (as proposed; section 13 has what was built)

One patch, `ports/dos/patches/effects-display.patch`, after `scroll-cast.patch` in `patches/series`.

| Unit | Change |
|---|---|
| ovl24 (affects, rolls) | new routines: `EffectShortName(Affect)` (the table of section 3 as a `case`; empty for a hidden id), `EffectTimeText(Duration)`, `DrawEffectLines(Who, Col, Row, Width, Rows)` (order, overflow line, colour), `EffectiveThac0(Who)`, `EffectArmourValue(Who)` and `StatHasEffect(Who, Stat)` |
| res12 | `DrawCharacterPanel`: the closed-up rows and the effect lines; `DrawArmourClass`: the effective value and its colour |
| ovl19 | `ShowCharacterSheet`: the effects column; `ShowCombatStats`: THAC0, Damage and Movement (with the fix); `ShowAbilityScore`: STR and CHA colour |
| ovl15 (optional) | the camp's Display adds the time left after each name, the same `EffectTimeText` |

Why ovl24: it is the affects unit, small (under the size of ovl09's 6,736 bytes, so about 11 KB below the
largest overlay), and the combat and the camp already call it, so the card does not load an overlay that a
fight does not hold anyway. The resident res12 only gains the calls.

Constraints learned on earlier patches (memory and `ports/dos/README.md`):

- Display only. No routine of the patch writes game state: no affect, no stat, no global the rules read, no
  `Random`. A game with the patch makes the same moves and rolls as one without it.
- No typed constants: the names are string literals inside the code (Turbo Pascal keeps them in the code
  segment), so DGROUP does not move.
- No overlay may grow past OVL16 (18,028 bytes of code and fixups): the largest overlay sets the overlay buffer
  and so `HeapOrg`. Measure with the stub words (+8 code size, +10 fixup size) as for the Fix command.
- New calls into ovl24 from res12 and ovl19 grow ovl24's stub segment (5 bytes an entry) and shift the
  segments after it. That is allowed for a patch `make sessions` leaves out (below), as `fix-menu` and
  `scroll-cast` are.
- CoCo 3: a knob `EFFECTS` (default the `QOL` value; `0` leaves the patch out) in `ports/coco3/Makefile` and
  `scripts/game_build.sh`; the new routines need a bank in the code residency placement (step 8.11); check that
  colour 13 is light magenta in the port's palette.

## 10. Tests

- Faithful builds unchanged: `make FAITHFUL=1` still links the original; `make sessions` builds without the
  patch (add it to the list `fix-menu` and `scroll-cast` are in); CoCo `QOL=0` goals still match.
- Display only, proven: play the `make func` suite on the game with and without the patch and compare
  everything but the screen (DGROUP and heap after the segment move, the random log, the files, the sound). That
  needs a "no screen" option in `tools/func.py`, a tooling change.
- Seen on screen, from save F (Svengali's party, `ports/dos/sessions/saves`): in camp cast Bless, Prayer,
  Enlarge, Shield and Haste and open View (the column, STR, AC, THAC0, Movement in colour); start a fight and
  watch the card count down each turn; aim at a held or sleeping monster; let an effect run out. EGA, CGA and
  Tandy in DOSBox-X, then the CoCo 3 in MAME.
- Speed: the card is drawn every turn; walking a short list and one `case` is small, but `make prof` on the
  battle sessions should show no visible cost on the 8088.

## 11. Decisions for the human

1. The colour: one effect colour (light magenta, proposed) or two (light magenta for good, light red for bad).
   Decided by the human, 2026-12-14: two colours.
2. The card: close up the spacer rows always (proposed) or only when the combatant has an effect. Built: always.
3. Whether the camp's Display also shows the time left (proposed: yes, it is a few bytes). Built: yes, when the
   line has room (38 columns).
4. Whether the Movement swap fix goes into this patch (proposed) or into the repository's `fixes/` that every
   port takes. Moot: `fixes/sheet-haste-slow.patch` already fixed it.

## 12. To verify while building

- Whether the armour value on the card can hold a value a hook left behind (Shield raises `ArmourClassValue`
  when the bearer is attacked; Blind and Coughing lower it) until the next `RecalcCombatValues`. If so the card
  computes its AC from a scratch `RecalcCombatValues` on a copy (saving and restoring `ReadiedItemWeight`), so
  it shows the item value plus Shield and never a stale one.
- What `Data` holds for Enlarge and Strength (the strength given or the strength before), to compare the
  strength bonuses for the THAC0 and Damage colour.
- The short names against the play: that each id in the table is reached by the spell it names (several were
  read from the code and `SpellTable`, not seen in a fight).
- That monsters' durations tick in a fight as the party's do (`AdvanceAffectDurations` marks "every member"
  outside the camp).

## 13. As built (2026-12-14)

Two patches, after `scroll-cast.patch` in `patches/series`:

| Patch | Unit | Change |
|---|---|---|
| `effects-code` | ovl30 | `DrawEffects`, `EffectTimeText`, `EffectAttackBonus` in the interface; `EffectName` (the table of section 3), `EffectReaches` (the reach test of `RunAffectHook`), and two stand-ins for res12's `HasAffect` and `ByteToText` |
| `effects-code` | ovl24 | `EffectStatColor` in the interface; `ActiveStrengthEffect`, `StrengthEffectBonus` (res12's strength adjustments with the old strength lent for the two calls) |
| `effects-display` | res12 | `DrawCharacterPanel` (section 5), `ShownArmourValue` for the roster and `DrawArmourClass` (Shield) |
| `effects-display` | ovl19 | the sheet's column (columns 27 to 38, rows 3 or 12 to 14), THAC0 less `EffectAttackBonus`, the colours of THAC0, Damage, Movement, STR and CHA |
| `effects-display` | ovl15 | `DisplaySpellEffects` adds the time left |

Why ovl30 and not ovl24 as proposed: res12 draws the card, and ovl24 uses res12. Turbo Pascal accepts two units
that use each other from their implementation parts, but the CoCo 3 translator (`tools/c/pas2c.py`) translates a
unit whole and refuses the cycle. res12 already uses ovl30 (`ScanTargets`), and ovl30 uses nothing that uses res12,
so the drawing code went there; only the strength part, which needs res12, stayed in ovl24.

Sizes (the game build, speed patches in): ovl30 6,437 bytes, ovl24 7,320, ovl19 12,175, ovl15 10,681; ovl16 stays
the largest (18,028). Without `effects-display` the linker drops the code: the program is byte for byte the one
without either patch, so `make sessions` (which leaves `effects-display` out) replays the original's game.

Checked:

- Display only: the 13 sessions of `make func`'s suite played on the reference with and without `effects-display`
  (a scratch script over `tools/func.py`'s `compare`, the screens set equal first so that every checkpoint is
  compared): the same random draws, clock, DGROUP and heap (relocated), files written and sound requests. The first
  run found the card left the text cursor (`GlyphRow`) lower than the original, which a message after the card reads;
  the card now puts it back where the original left it.
- On screen (Tandy, the oracle; save F with effects written into the party's `.SPC` files): every party member's
  sheet, the roster, the camp's Display, the card of each party member and of monsters while aiming, Held listed
  first, a `+3 more` on the sheet and a `+6 more` on the card, Prayer in red on the orcs (the party's Prayer, cast
  on the other side), THAC0 in red under Curse and Blind, Movement in magenta under Haste and in red under Slow, STR,
  Damage and CHA in magenta. A weapon text that fills its row (FormatItemLine ends it with a space) no longer leaves
  a blank row on the card.
- The countdown: by the code (`EndCombatRound` advances the clock a minute, `AdvanceAffectDurations` spends it on
  every member of the party list, monsters included in a fight); in play only across the 10 game minutes between
  the sheet and the fight (Det Mag 20 on the sheet, 10 on the card). The test party falls in about ten turns of the
  Bane fight, before a round ends.
- The CoCo 3 (`EFFECTS` knob, default the `QOL` value): built and played in MAME on an image with the same saves:
  the sheet and the card as on the PC.

Not checked: EGA and CGA in DOSBox-X; an effect running out on screen; each short name against the spell that sets
it in play (several ids were read from the code only); `make prof` on the battle sessions.

Section 12, settled by the code: the card shows the stored armour value, so a Blind or Coughing hook that lowered it
shows until the next `RecalcCombatValues` (as the original's card did), and Shield's floor is applied when drawing;
the strength affect whose `Data` is below `StrengthKept` holds the encoded strength from before (EncodeStrength).
