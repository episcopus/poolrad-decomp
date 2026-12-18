# ports/dos: the PC game, rebuilt from the decompiled Pascal

The original DOS game, linked by the pinned Turbo Pascal 6.0 from `src/` plus this port's patches, for the
machines the original ran on (8088 and up; EGA, CGA or Tandy video; PC speaker or Tandy sound). The first
patch removes the code wheel question; the speed patches (`patches/speed/`) make the game faster on a Tandy 1000 EX
without changing what it does (below).

## Why the Pascal tree and not the C translation

- `make rebuild` already turns `src/` into the original program, byte for byte, so a patch to `src/` gives
  a real DOS program with the original's memory map, overlay manager, video and sound drivers. Nothing new
  has to run on the old machine.
- The C translation (`c/`, Phase 7) targets SDL hosts and the CoCo 3. A DOS build from it would need a 16-bit
  DOS C compiler, new video, sound, keyboard and overlay layers, and would not fit the EX's memory as easily
  as the original's overlay scheme does.
- For speed work on an 8088, the Pascal tree is the right base too: a slow routine is rewritten with Turbo
  Pascal 6.0's built-in assembler (`procedure X(...); assembler; asm ... end;`, compiled by the same pinned
  compiler, with the unit's globals by name), one routine at a time, with the rest of the game unchanged and
  proven so.

## How it is built

`src/` is never edited. `tools/build.py` copies `src/*.PAS` and `*.ASM` to `build/stage`, applies the fixes of
the original's bugs that every port takes (`fixes/series` at the repository root), then the patches of
`patches/series` in order (`patch --fuzz=0`: when `src/` changes under a patch, the build fails and says
which patch to refresh), and links the stage with `tools/match/rebuild.py`'s recipe.

| Path | What |
|---|---|
| `patches/series` | the patches, in order, with a comment each |
| `patches/*.patch` | unified diffs against `src/` (paths `a/<FILE>`, `b/<FILE>`) |
| `build/link/` | `POOL.EXE`, `POOL.OVR`, `POOL.MAP`: what the oracle runs |
| `build/ref/` | `make ref`: the same without the speed patches, the reference their behaviour is compared with |
| `build/game/` | `START.EXE`, `GAME.OVR`: the files for the machine |
| `build/game.json` | patches applied, sizes, hashes, units whose code differs from the original |
| `build/dist/` | `make dist`: the two files, `INSTALL.TXT`, `SHA256.TXT` (DOS line endings) |

To write a patch: copy the file from `src/` (or from `build/stage` when an earlier patch already changes it), edit the
copy, `diff -u --label a/X.PAS --label b/X.PAS before copy > patches/name.patch` (one patch may hold several files),
add the name to `patches/series`. A speed patch lives in `patches/speed/` and must not change behaviour (`make func`).

## Version

`VERSION` holds the port's version (MAJOR.MINOR.PATCH, the rules of `../coco3/docs/VERSIONING.md`); it started at
1.3.0, the CoCo 3 port's number when the DOS port first showed one. `credits.patch` puts the port on the credits screen
where the PC's version line was, as the CoCo 3 port does: `REMASTERED BY: EPISCOPUS - V1.3.0`, then `FROM PC V1.3`, the
programming block one row down. The patch holds the mark `@PORT_VERSION@`, which `tools/build.py` replaces with `VERSION`
in the stage, and `make dist` does the same in `INSTALL.TXT`. Raise the number when a build for players changes.

## Patches

| Patch | Change | Code that differs |
|---|---|---|
| `no-code-wheel.patch` | `CheckCodeWheel` (ovl02) asks nothing: the title screens go straight to the character menu. It still draws the one `Random(13)` the original's first question draws, so the random stream after it is the original's (and a session recorded on the original replays on the port). | ovl02 only |
| `fixes/quick-combat-hang.patch` (repository root) | A bug of the original that every port fixes (`fixes/README.md`; `tools/build.py` applies `fixes/series` before this series): a quick character whose readied weapon is darts hung the game when an enemy stood next to it and its remembered target was out of reach. Now it throws the darts, and a computer turn ends after 50 `AiTurn` passes. The game changes only where the original would hang | ovl09 |
| `tandy-sound.patch` | The Tandy sound of the listening pass (`sound/`, README there; `sound/port.py` writes this patch from `sound/designs.py` and `sound/picks.json`). The driver (`RES03.ASM`) writes the noise control only when it changes: the original wrote it every tick and every write restarts the chip's noise register (a 237 Hz buzz in fast noise, near silence in slow noise). And it plays a register script instead of the voices for each tune the pass picked as designed: one frame every second timer tick (118.3 Hz), 2,925 bytes of scripts for 8 sounds. `sound/check.py` proves in the oracle that every tune writes what the page played. | res03 |
| `tandy-strike.patch` | `SoundAttackArrives` is silenced at once by the `SetSoundDriverIdle(10)` after it (`src/OVL13.PAS:1497`); with the strike designed, a Tandy game waits `WaitHundredths(10)` first so it sounds. The only change of timing | ovl13 |
| `fix-command.patch`, `fix-menu.patch` | A Fix command in the Camp menu ("Save View Magic Rest Alter Fix Exit"), after the FIX of the later Gold Box games, but repeated until it is done: the party ends fully healed with its spells memorized (below). `fix-command` is the code, `fix-menu` the menu entry; without `fix-menu` the F key is not offered and the game is the original's (`make sessions` replays that way) | ovl15, ovl20 |
| `credits.patch` | The credits screen (`ShowCredits`, ovl01) names the port and its version where the PC's version line was, as the CoCo 3 port does: `REMASTERED BY: EPISCOPUS - V` and `VERSION`, then `FROM PC V1.3`; the programming block moves one row down into the empty row before graphic arts. `make sessions` leaves it out (every title sequence shows it) | ovl01 |
| `scroll-spells.patch`, `scroll-cast.patch` | The Scrolls view: the Choose Spell line of Cast offers Scrolls ("Choose Spell: Cast Scrolls Exit"), which lists every spell on the character's scrolls in one list, by level from the 1st to the 7th, and casts the chosen one as the scroll's Use would (below). `scroll-spells` is the view (an implementation routine of ovl22 and a mode of `ChooseSpellFromList`), `scroll-cast` its callers: the Cast of the camp's Magic menu and of the adventure menu (`CastSpells`), the Cast of combat (`CastCombatSpell`, and `CombatMenu` offers Cast to a character with scrolls only). Without `scroll-cast` nothing reaches the view and the game is the original's (`make sessions` replays that way) | ovl08, ovl13, ovl15, ovl19, ovl22 |
| `effects-code.patch`, `effects-display.patch` | The effects display: the combat card and the character sheet (View) list every effect on a character or monster with its time left, in light magenta when it helps and light red when it harms, and a number an effect changes takes that colour; the camp's Display shows the time left too (below). `effects-code` is the code (`DrawEffects`, `EffectTimeText` and `EffectAttackBonus` in ovl30, `EffectStatColor` in ovl24), `effects-display` its callers: the card (`DrawCharacterPanel`), the AC of the roster and the card, the sheet (`ShowCharacterSheet`, `ShowCombatStats`, `ShowAbilityScore`) and the Display (`DisplaySpellEffects`). Without `effects-display` nothing reaches the code and the game is the original's (`make sessions` replays that way) | res12, ovl15, ovl19, ovl24, ovl30 |
| `speed/unpack-rle.patch` | `UnpackRle` (res05), through which every DAX block passes, in assembler: a literal run is one `REP MOVSW`, a repeat run one `REP STOSB` | res05 |
| `speed/tandy-glyph.patch` | `DrawGlyph`'s Tandy branch (res06), all text: a new `DrawTandyGlyph` shifts each font row out two bits at a time into the four banks, where the Pascal tested every bit with the font pointer reloaded | res06 |
| `speed/tandy-blit.patch` | the Tandy row loop of `DrawPictureItem` and `DrawPictureItemClipped` (res07): the 3D view's tiles, sprites, icons. `TandyRows` does the trackers, the save-under and the copy (the masked one in an AND pass and an OR pass) each over all rows, with the original's quirks (the masked loop's `ShortInt` count, `SharedLoopIndex`), and falls back to the exact row-by-row order when rows could overlap | res07 |
| `speed/tandy-pictures.patch` | the Tandy branches of `MirrorPicture` (sprites facing left: `TandyMirrorRows`) and of `UnpackPicturePixels` (the transparent colour's mask of every picture loaded: `TandyColorMask`) | res07 |
| `speed/tandy-fill.patch` | window clears (`ClearRect`, res06; `ClearWindow`, res09), the screen flush (`FlushPictureChanges`' Tandy branch and its tracker resets) and new pictures (`AllocatePicture`) by words: TP 6's `FillChar` and `Move` go a byte at a time (`0AF8:16B7`, `0AF8:16A1`) | res06, res07, res09 |
| `speed/tandy-show.patch` | `ShowPicture`'s Tandy branch (res07), pictures straight to the screen: `TandyShowRows` copies the rows by words | res07 |
| `speed/walk-line.patch` | `WalkLine` (ovl30), the line-of-sight walk of combat targeting and the AI, in assembler: the `Bound` line it stepped beside the real one never moves in Y (its D1 starts at -N and D3 is 0), so its height is the start tile's for the whole walk; the walked line is `SetupLine`'s and `StepLine`'s arithmetic inline | ovl30 |
| `speed/sort-table.patch` | `SortTable` (ovl30), the exchange sort of every target scan, in assembler, same order and same test | ovl30 |
| `speed/scan-targets.patch` | `ScanTargets` (ovl30), the combat scan behind every AI target search, in assembler, with `FootprintCell` read inline. With the omni direction every caller passes, `InDirArc` is only "both points on the map", tested once per cell; `WalkLine` is not called for a pair it must refuse on its step limit (its step count ends at exactly 2 max(\|DX\|, \|DY\|) + min(\|DX\|, \|DY\|) and never decreases: checked for every displacement on the map), so a range-1 scan walks only the neighbours; a hit's direction (the first `InDirArc` that holds from 0) comes from a closed form of the displacement, checked against `InDirArc` for all 1,562,500 pairs of map cells | ovl30 |
| `speed/in-dir-arc.patch` | `InDirArc` (ovl30), the arc test of facing and aiming, in assembler (a Dir of 9 to 254, which the Pascal leaves unassigned, is False; no caller reaches it on the map) | ovl30 |
| `speed/walk-line-regs.patch` | `WalkLine`'s walk in registers for lines up to 84 steps: the map cell is an offset moved by 1 or 50 a step instead of a multiply, the end found by counting the major steps, the stop point rebuilt from the step count | ovl30 |
| `speed/sort-table-regs.patch` | `SortTable` with record I's key and value held in registers across the inner loop | ovl30 |
| `speed/mirror-xlat.patch` | `TandyMirrorRows` (res07): each sprite facing left is mirrored a word at a time through a 256-byte nibble-swap table in res07's code (XLAT), when source and destination do not overlap; a picture mirrored onto itself keeps the byte loop | res07 |
| `speed/masked-rows.patch` | `TandyRows` (res07): 24-pixel rows (the combat map's ground and icons) unrolled, and the per-row change trackers in a register loop with the dirty flags set by one `REP STOSB` | res07 |
| `speed/combatant-index.patch` | `CombatantIndex` (ovl31), the search behind `CombatantX`, `CombatantY` and `CombatantKind`, as a `REPNE SCASW` over the table (the count-0 quirk keeps the loop) | ovl31 |

### The Fix command

F in the Camp menu runs cycles until nothing is left to do (the menu line `Save View Magic Rest Alter Fix Exit` has no
`Camp:` title, as the adventure menu has none: with it the line would be 41 characters on a screen of 40):

1. Every member who has Cure Light Wounds memorized casts it on the member missing the most hit points, as long
   as someone is wounded (the spell's own handler: 1d8, "is fully healed" or "is partially healed"; nothing is
   cast where the area forbids magic).
2. Empty spell slots get a spell to memorize, as the Memorize command would set it, only where the Fix knows
   which spell: the Cure Light Wounds the Fix cast in step 1 go back in their slots, and a cleric's empty level 1
   slots get Cure Light Wounds. Every other empty slot stays empty: the game keeps no trace of a spell once it is
   cast (the slot is cleared), so the Fix does not guess. Spells chosen with Memorize before the Fix are studied
   during its rests, so a player memorizes what he wants in the other slots first and then fixes.
3. The party rests, without the rest menu, for the time the study needs; when nothing is studied but someone is
   still wounded, it rests until the rest's next heal of the whole party (one hit point a day).

The cycles stop when no member is wounded and nothing is being memorized or scribed: "The party is healed and
its spells are memorized." A member the game cannot heal is not counted as wounded: dead, stoned or gone, or
with the mummy disease, which no cure and no rest heals. The rest is the game's own, with its interruptions: a
wandering monster ends the Fix and the camp, as it ends a Rest, and pressing a key asks "Stop Resting?" (Yes ends
the Fix and leaves what is still being memorized pending; a Rest finishes it).

### The Scrolls view

Cast shows the spells in memory with the line `Choose Spell: Cast Scrolls Exit` when the character has a scroll
spell it can cast (S or Enter on Scrolls opens the view); with no spell in memory, Cast opens the view directly. The
view, `<name>'s Spells on Scrolls`, has one line per spell on each scroll, under level headings from the 1st to the
7th (Restoration, a cleric's 7th level spell, exists only on scrolls), in the spell table's order within a level, so
two scrolls with Prayer show Prayer twice. A spell on a scroll the character cannot use is not listed, by the rules of the
original's Ready and Use: the scroll's class must be the character's ("Wrong Class" at Ready), and a magic-user scroll
must have been read (Read Magic, or the character's Read Magic affect); a cleric reads clerical scrolls at once. Listing
a scroll's spells marks the scroll as read. A spell chosen for scribing has `*` before its name, as in the scribe
view.

Choosing a spell casts it as Use would cast it from that scroll, without readying the scroll: the spell's own targeting
("Cast Spell on Whom", aiming in combat), then the spell leaves the scroll (a scroll
with no spell left is gone). In combat the cast ends the character's turn, as Use does, and a character must be
able to use a magic item that turn. Exit returns to the spells in memory (or out of Cast when the view opened
directly). The original's Use of a scroll still works as before.

`make sessions` replays the reference without `scroll-cast`, and the two patches change no segment of the
reference: `scroll-spells` alone is unreachable code inside ovl19 and ovl22. The overlays grow (ovl22 to 15,899 bytes,
ovl13 to 16,209) but ovl16 stays the largest (18,028), so the overlay buffer and the heap start where they did.
These patches too need the `/L` link of `tools/build.py` (the effects display, below).

### The effects display

The combat card (the panel right of the combat map) shows the name, hit points, AC and weapon as before, then the
status line only when the combatant is out of the fight, then its effects, one a row, down to the row above the
combat messages; the original's "(Helpless)" line gives way to the effect that makes it so (Held, Asleep, Charmed,
Helpless are listed first). The character sheet lists them in a column right of the name, from the top when there is
no portrait and under it when there is, up to 12 rows. Each row is a short name (at most 8 letters: `Bless`,
`Pro Evil`, `Images 3`, `Held`) and the time left, right-aligned: the rounds up to 99 (a round is a game minute,
`EndCombatRound` advances the clock one), then whole hours (`2h`) and days (`3d`), rounded up; nothing for a permanent
effect. When the effects do not fit, the last row says `+n more` in white. An effect that helps its bearer is light
magenta (13), one that harms it light red (12); Prayer helps the side its caster was on and harms the other. Prayer
and the 10' radius protections and Silence also show on everyone they act on: outside combat every party member,
in combat whoever the original's own reach test reaches (`RunAffectHook`, ovl24:0160: `ScanTargets` 6 steps for
Prayer, 1 for the others). Innate traits the camp's Display does not name either (racial bonuses, immunities, a
monster's attack riders) are left out.

A number an effect changes is drawn in the effect's colour: THAC0, lowered by what Bless, Curse, Cause Blindness,
Bestow Curse and Prayer add to every attack roll (the attacker hooks that do not depend on the target), plus the
to-hit part of Enlarge or Strength; Strength under Enlarge or Strength (magenta) or the disease's drain (red); damage
under Enlarge or Strength; Charisma under Friends; Movement under Haste and Slow (the sheet's Movement swap is fixed
in `fixes/sheet-haste-slow.patch`); and the AC Shield holds a character at (at least AC 3) on the roster, the card
and the sheet. The camp's Display adds the time left after each effect's name when it fits the line. The design,
with what was left out and why: `docs/EFFECTS-DISPLAY.md`.

The code is in ovl30, beside `ScanTargets`, because res12 draws the card and res12 already uses ovl30 (ovl24, the
affect unit, uses res12; the CoCo 3 translator cannot follow units that use each other). It is display only: it
writes locals, saves and restores the whole `ScanTargets` table around its reach test, and the sheet's strength
bonus lends the old strength for two calls and puts it back. Checked by playing the 13 sessions on the reference with
and without `effects-display`: every checkpoint has the same random draws, clock, DGROUP and heap (relocated), and the
same files written and sounds, only the screens differ. The card leaves the text cursor where the original's left it,
for the messages that go on from it. `make sessions` replays the reference without `effects-display`, and
`effects-code` alone links to nothing (the linker drops routines nobody calls: the program is byte for byte the one
without either patch). With both, ovl30 grows to 6,437 bytes and ovl24 to 7,320 (from 10,923 when the code was all
in ovl24); ovl16 stays the largest (18,028). `tools/build.py` links with `/L` (the link buffer on disk): with these
patches TPC ran out of memory linking in 640 KB; the linked program is the same (`build.py --faithful` still gives the
original's bytes).

The speed patches change resident code, so every segment after res05 moves (the build lists every unit as different:
their far calls point elsewhere). DGROUP's layout does not change: no patch adds a global or a typed constant, or an overlay stub entry (except `effects-display`, whose new cross-unit calls add stub entries to ovl30 and ovl24; `make sessions` leaves it out) (an overlay unit's stub has one per routine called from another unit, so the Fix command adds no interface routine and calls nothing across units that was not called across before; a stub that grows moves DGROUP, and `make sessions` then differs from boot on) (the sound patch's variables and scripts live in res03's code segment, beside the driver's own).

The original has its own way past the wheel, `START STING`, but it also skips the title screens and arms
developer keys (Ctrl-D debug mode, Ctrl-C quits: whitepaper, `ReadGameKey`). The patch changes only the wheel.

## Tests

Two questions, two methods. Is the reference (the behaviour patches: the wheel) the original game, apart from what
they change on purpose? `make sessions`, a replay of recordings of the original. Do the speed patches keep the
reference's behaviour exactly? `make func`, which does not care how fast either build runs.

| Target | Proves | Time |
|---|---|---|
| `make faithful` | with no patch, the pipeline links the original program (load image, relocations, overlay file) | 2 s |
| `make game`, `make ref` | the game, and the reference without speed patches; `game` lists the units whose code differs from the original | 2 s |
| `make func` | the speed patches change nothing the game does: the suite on both builds, compared (below) | about 3 min |
| `make tandy` | DOSBox-X `machine=tandy`, headless, POOL.CFG `T`/`T`: the game shows every title screen of the original pixel for pixel (the credits but for the rows `credits.patch` changes), then the original's character menu (the original's `STING` run), and never the wheel question | 80 s |
| `make tandy-deep` | DOSBox-X `machine=tandy` again, the reference and the game typing the same keys (`AUTOTYPE`): saved game A, the 3D view turning, a character sheet, the area map. No dice are drawn, so every screen the reference holds for 2 s must appear in the game's video pixel for pixel (12 screens): the speed patches on a real Tandy BIOS, DOS and video emulation | 2.5 min |
| `make sound-check` | the Tandy driver of the game plays what the listening page played (`sound/check.py`): every tune captured in the oracle; a designed one writes its script byte for byte, a frame every second tick, then quiet; every other one the original's writes with the noise fix, tick for tick | 10 s |
| `make sessions` | every session of `tests/sessions`, by the replay method of `tools/oracle/replay.py`: the original plays the key script and every read of the outside world is recorded; the wheel's reads are cut out; the reference replays the rest and must ask for the same reads in the same order and match the original's game state, screen and random count at every key read, every shot and every 20,000 reads; then the same random draws (kind, range, result, and the routine they return into: the link maps name it, since a fix moves code inside its unit), the same files written, the same sound requests. Where a fix of the original changes a screen or the game on purpose, `fixes/expected.toml` says where (README there). The reference it replays leaves out `fix-menu` and `credits` (on screen in camps and title sequences), `scroll-cast` (a word on the Cast list) and `effects-display` (the combat card and the sheet) and the two sound patches, which the method cannot follow: `tandy-sound` grows res03 by 3.1 KB, which moves DGROUP and so every pointer in the state, and `tandy-strike` waits a tenth of a second, which changes the clock readings (the five sessions with missile attacks part at their first strike). `sound-check` and `func` cover them | about 15 min |
| `make prof` | not a test: the 8088 profile of both builds and the gain, per session (below) | about 5 min |

`make test` runs faithful, game, ref, func, sound-check and tandy.

### `make func`: behaviour without timing (`tools/func.py`)

A replay of a recording made on the slow game cannot drive the fast one: the fast game asks for the time and polls
the keyboard a different number of times while it draws, and an emulator's timer interrupts land wherever an
instruction count says. `func.py` gives the emulated machine (the oracle, `tools/oracle`, in Tandy video and sound)
a clock that belongs to the program instead:

- **Virtual time moves only when the game waits**: a keyboard poll is 2 ms, a time-of-day read 10 ms (the hundredth
  the game reads), a read of the BIOS tick count 50 us, a blocked keyboard read runs to the next timer interrupt.
  Drawing, unpacking and game logic take no time at all, so a game that draws faster sees exactly the same times.
- **Timer interrupts arrive at the same instruction in every build**: right after the call that made virtual time
  pass the period (the service's IRET is done by the harness and IRQ 0 taken at the instruction it returns to; a
  further owed period is taken at the first instruction boundary that allows it, stepping one instruction at a time).
- **Keys are released at polls only**, by the script's rules (`tools/oracle/keys.py`: `key` when the game is idle,
  `press` at the next poll, `wait` in virtual time; a `key` waiting 10 s of virtual time on a screen that never goes
  idle goes in anyway); shots and `quit` happen at a poll too.

The suite (`sessions/suite.txt`) is played on both builds and compared, reference against game:

- at every key the game reads and every `shot`: DGROUP's data (the overlay manager's own variables masked), the heap,
  the Tandy screen (B800h, 32 KB) and the video mode, and the virtual time. Words that differ by exactly the distance a
  segment moved (a patch that changes a resident unit's size moves DGROUP, the heap and the code after it) count as
  the same pointer;
- every `Random` call (kind, range, result, the routine that asked), the files opened, the files written (saved
  games; the stale stack bytes of `tools/c/known_differences.toml` masked);
- every byte written to the Tandy sound chip, with its virtual time, and every call of `PlaySound` and
  `SetSoundDriverIdle`;
- how the run ended.

A difference prints the first checkpoint where the builds part and what differs there (`DGROUP 70C7: 04 / 00`). Two
checks that the method sees what it should: two identical builds agree everywhere (the clock is deterministic), and
planted bugs are found at once: a wrong pixel mask in the glyph routine at the first key, one byte of DGROUP not
written (`SharedLoopIndex`) at the first masked blit. It also caught a real one: a helper that did not clear the
direction flag wrote a sprite's rows backwards over its header (TP 6's `Move` leaves the flag set after a backward
copy), which hung `council-guards`.

The suite is the scripts of `tests/sessions` that still reach what they were written for in Tandy video (their dice
differ: the EGA title screen draws about 33,000 random numbers for its palette flicker, Tandy's draws one), plus
`sessions/maze-battle.keys`, written for the port: the 3D view walking the city, an ambush, a battle won with quick
combat, the treasure, a character sheet, a flight; and `sessions/bane-battle.keys`, the big battle: a player's saved
game (slot F, in `sessions/saves/`, which `func.py` serves as the game's `SAVE` files) in the Temple of Bane, the third
trapdoor opened and its treasure taken, then High Priest Mace and 55 orcs against the party with quick combat. A
session may run 3 billion instructions (the reference needs 1.5 billion for this one). `tools/sheet.py
build/func/ref/<session>` lays the shots of a `func.py --shots` run side by side, to see what a script does.

`make play` opens a DOSBox-X window with the same Tandy machine at about the EX's speed, for trying the game by
hand. It is the only target that opens a window.

What the emulators do not cover: the oracle's Tandy video is the B800h memory only (no CRTC, no palette registers),
and neither emulator times an 8088. The real machine stays the final check: copy `build/dist` to it (`INSTALL.TXT`).

## The speed work (Tandy 1000 EX)

The EX: 8088 at 7.16 MHz, Tandy video in system RAM (CPU and video share the bus), Tandy sound. Each optimization
is one patch of `patches/speed/`, so it can be left out (`ONLY=`) and measured alone.

**Measuring.** `tools/prof.py` plays the suite like `func.py` and charges every executed basic block an estimated
8088 cost: the larger of the 8086 execution time (plus 4 clocks per word moved over the 8-bit bus) and 4 clocks per
byte of instruction and data, `REP` string instructions per repetition. It is a model (no wait states, no prefetch
queue state, branches half taken): it ranks routines and shows what a change saves; the machine gives the verdict.
Waiting is kept apart from work (a stretch between two polls or clock reads that is short and draws nothing, and
Crt's `Delay`), and the work is cut per key: what each key press costs until the game reads the next key. Routines
are named from the build's link map (helpers of the patches are in the units' interfaces so they get their own row),
with the number of calls (blocks run at a routine's public address). `--stacks` also walks the BP frame chain every
4,000 cycles, and `--callers NAME` then prints the routines by inclusive time and NAME's callers and callees (a
routine without a frame hides its direct caller; on the reference every Pascal routine has one).

**Where the time went** (the reference over the suite): `System.Move` 25 % (TP 6 copies a byte at a time),
`DrawPictureItemClipped` 20 % (a masked byte took two far-pointer loads), `DrawGlyph` 14 %, Crt's `Delay` 10 %
(waiting), `FlushPictureChanges` 9 %, `FillChar` 3 %, `DrawPictureItem` 3 %, then unpacking (`UnpackRle`,
`UnpackPicturePixels`) and the mirrors. A step in the 3D view was mostly the tile blits (8 rows of 4 bytes per 8x8
tile, about 250 tiles a step) and the status text; a combat turn the text panels, sprite mirroring and window clears.

**What it gives** (model, 8088 at 7.16 MHz, work per key of `maze-battle`, reference -> game):

| Action | Reference | Game | |
|---|---|---|---|
| start-up to the menu | 10.0 s | 3.6 s | 2.8x |
| load a saved game | 8.2 s | 4.2 s | 1.9x |
| step forward in the 3D view | 1.2 s | 0.55 s | 2.2x |
| turn | 0.7 to 1.0 s | 0.27 to 0.39 s | 2.6x |
| the first round of a battle (`maze-battle`, goblins) | 21.2 s | 8.6 s | 2.5x |
| combat, a quick turn (with the monsters' moves) | 2.5 to 10.3 s | 0.8 to 3.7 s | 2.8 to 3.2x |
| the City Hall guards' battle (`council-guards`: the key that starts it, all their turns) | 95.4 s | 24.5 s | 3.9x |
| the Temple of Bane horde (`bane-battle`: Mace and 55 orcs, ten quick party turns with every enemy turn between) | 1,792 s | 403 s | 4.4x |
| the same, one round of the horde's turns (the heaviest key) | 327 s | 73 s | 4.5x |
| character sheet | 1.6 s | 0.4 s | 3.9x |
| a menu key (median: `character-menu`, `create-character`) | 0.5 s | 0.11 s | 5x |
| a key in the shop, the temple (median) | 0.9 to 1.0 s | 0.4 s | 2.4x |

Over whole sessions the work falls by 52 to 76 % (`make prof`; `bane-battle` 1,931 s to 469 s). The rest of a screen that animates while it waits
(the camp fire, a portrait, the treasure) is redrawn on every pass of its wait loop; that is faster too, which makes
the animation smoother and the key reach the game sooner, but it is not time the player waits for.

**The big battle** (`bane-battle`, 2026-11-14). With 56 enemies the reference spent its time in two places. The
view: at the start of each combatant's turn and along each missile's flight the view re-centres
(`MoveCombatCursor`), which redraws the 49 ground cells and every sprite in view (each one facing left mirrored into
a new picture first) and flushes the window: 40 % of the battle. And the AI's target scans (`ScanTargets`, from
`CollectEnemiesInRange` and `DistanceToTarget`): every scan walks a line of sight to each of the 63 combatants, its
own side included, and sorts them all: 27 %. The earlier patches had made the drawing about 3x faster; this round
took the scans' cost out of reach-limited scans (no walk past the step limit), the per-step multiply out of the
walk, and the call overhead out of the arc tests and the combatant search, and unrolled the 24-pixel rows of the
combat map. The battle went from 641 s to 403 s on the model (the reference: 1,792 s).

**Next candidates** (from the current profile of `bane-battle`, 469 s): the screen flush (`TandyFlushRows`, 45 s,
at bus speed except about 10 s of per-row set-up), the masked sprite blit's two passes (the temporary mirrored
picture and its mask are separate heap blocks, often more than 64 KB apart, so one pass cannot address both), the
mirrors (39 s), `ScanTargets`' per-combatant loop (41 s for 2,238 scans of 63 combatants), `CombatantIndex` (23 s:
its callers search the whole table), the window clears and text panels (already at bus speed: fewer of them would
mean changing what is drawn in between, which the game shows). Drawing less (skipping a sprite redraw the next
redraw covers) would change the heap bytes func.py compares (the mirrored copies stay in freed blocks) and what the
player sees between keys. In the 3D view, the per-call overhead of the tile path (`DrawCellPicture` and
`DrawPictureItem`'s Pascal set-up, about 250 calls a step) and the string copies of the status text; loading.
MAME's `t1000hx` (same CPU, clock and video as the EX; needs a ROM dump of the HX) would give real timings headless,
the way the CoCo port's tests drive MAME.

**Checking a speed patch beyond the suite.** A routine with no side effects can be compared with the Pascal it
replaces on many more inputs than the suite reaches: compile both into one test program with the pinned compiler
(`make tpc`) and run it in the oracle (`oracle.machine.Machine` on the program, the exit code and `m.dos.console`
give the verdict). This round did that for `InDirArc` (2.79 million inputs, every direction), `ScanTargets`
(6,000 random tables, maps and ranges), `WalkLine` (20,000 random walks, off-map and long ones included),
`SortTable` (4,000 sorts with many ties) and `CombatantIndex` (20,000 searches with duplicate pointers and every
count); the closed forms were checked exhaustively in Python first. The programs are not kept in the repository.

**Disk and memory.** The rebuilt `START.EXE` is not EXEPACK packed (about 5.5 KB larger on disk). A packer (the
inverse of `tools/re/unexepack.py`) is a small task if disk space on the EX's floppies matters.
