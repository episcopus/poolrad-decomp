# fixes/: bugs of the original, fixed for every port

`src/` is the original program: `make match` and `make rebuild` prove it byte for byte, so a bug of SSI's code stays in
it. A fix lives here instead, as a unified diff against `src/` (paths `a/<FILE>`, `b/<FILE>`), named in `series`. Every
port applies the series to a copy of `src/` (`apply.py`) and builds from the copy:

| Port | Where | Without the fixes |
|---|---|---|
| DOS (`ports/dos`) | `tools/build.py` applies them before the port's own `patches/series` | `make FAITHFUL=1` (no patch at all) |
| C translation (`c/game`, the SDL host) | `tools/c/pas2c.py` translates the fixed copy | `pas2c.py --faithful` |
| CoCo 3 (`ports/coco3`) | the same translator, `scripts/game_build.sh` | `make QOL=0` (the PC's game, which the goldens are) |

A fix changes the game only where the original goes wrong, so the recorded sessions of `tests/sessions` still play
the same on a fixed build (the DOS port's `make sessions`, `make c-golden`). Where the original's mistake is on screen
in a recording, the fixed build shows something else at that checkpoint: `expected.toml` lists each such checkpoint
with its fix (`[[screen]]`), and `make c-golden` requires the screen to differ there and DGROUP and the heap to stay the
original's (`poolrad_replay --expect`). A fix that changes the game itself, not only a screen, is a `[[state]]` entry:
from its checkpoint on the state may differ (and the screen and the files it names), the reads and the Random calls may
not (`--differ-from`): the elf's racial abilities in `create-elf-mage`, the menus freed in `shop-buy`. The DOS port's
`make sessions` follows both, and compares the Random callers by routine, since a fix moves code inside its unit. Any
other difference still fails, and so does an entry whose difference no longer shows. Each patch's comments say what the
original did, how it was found and reproduced, and what the fix changes.

| Fix | Bug |
|---|---|
| `quick-combat-hang.patch` | A computer-run (Quick) character whose readied weapon is missile-only (darts) hangs the game when an enemy stands next to it and the target it remembers is out of reach: `AiTurn` (ovl09) asks `UseBestItem` for a melee weapon and gives the pass back to `QuickTurn`; darts carry `FlagSlotItem` without `FlagAttack` (ITEMS row 9), so `UseBestItem` picks them again as its melee choice, nothing changes, and `QuickTurn` calls `AiTurn` forever (the character panel redrawn, no key read). Seen on a real Tandy 1000 EX (2026-11-01); reproduced in the oracle. Now `AiTurn` attacks its target with the darts when they are still readied, and `QuickTurn` ends the turn (`EndOrGuardTurn`) after 50 `AiTurn` passes, where a normal turn takes one or two. |
| `stale-location-line.patch` | After a script moves the party to another map (the boat from New Phlan, walking from the Slums through the gate) the location line under the roster (position, facing, time) still shows the old map's values until the first turn or step: `RunAreaStep` (ovl03) draws the new area but not the line, and `HandleWildernessKeys` (ovl14) draws it only after a key. Reported from play (2026-11-11), reproduced on the C translation (saved game A, turn to face east, step into New Phlan: the line says `15,4 E` at (0,4)). Now `RunAreaStep` draws the line together with the area, as ECL command 45 already does. |
| `racial-ability-adjustments.patch` | The race's changes to the rolled abilities (dwarf +1 Con -1 Cha, elf +1 Dex -1 Con, halfling -1 Str +1 Dex, half-orc +1 Str +1 Con -2 Cha) never applied: `CreateCharacter` (ovl16:1236) tested `RaceIndex`, the race menu's loop variable (7 after the loop), not the chosen race. Now it tests `NewCharacter^.Race`. |
| `mirror-image-weapon-hits.patch` | Mirror Image never absorbed a weapon hit: `ImageAbsorbsHit` (ovl12:09C0) runs on both damage hooks but took a hit only while a spell was being cast, so the images soaked single-target damage spells and never a melee or missile hit. Now any hit except an area spell's (Champions of Krynn's test, its ovl12:0A2F). |
| `protection-from-evil-to-hit.patch` | Protection from Evil and from Good lost their -2 to the attacker's roll: their affects ($08, $09, $2D, $2E) changed the roll on hook $B, and `RollToHit` rolls anew after it (ovl13:1406), so only the +2 to saves worked. `RunAffectHooks` (ovl24) now runs them on the target hook $10 too, after the roll. |
| `diagonal-step-parting-shots.patch` | `MoveCharacter` (ovl08:09DF) tested only the ground's cost against the moves left, but a diagonal step costs three half squares (`StepCombatant`, ovl13:0712): with two left, the step drew the parting shots of the enemies next to the character, then did not move it and ended its moves. Now such a step says "Blocked", so a straight step can still be taken. |
| `dwarf-gnome-giant-bonus.patch` | The dwarf and gnome AC bonus against ogres, trolls and giants (ovl12:11F9) tested the name of the dwarf's own last target, not the attacker's, and read three rows past the five names: any large attacker got the -4 while that target happened to be a giant. Now it tests the attacker against the five names, as the gnoll and bugbear twin does (Curse of the Azure Bonds, its ovl12:1153). |
| `magic-resistance-sign.patch` | `RollMagicResistance` (ovl12:2915) wrapped `Chance + 5 * (11 - Level)` in a Byte, so a caster above level 11 made the resistance near 100 percent: the final boss shrugged off every spell. Now a signed sum clamped to 0..100, as Curse of the Azure Bonds (its ovl12:20EE). |
| `magic-missile-count.patch` | Magic Missile (ovl22:1439) fired `Level div 2` missiles: none at level 1. Now `(Level + 1) div 2`: one at levels 1 and 2, two at 3 and 4, and so on. |
| `dispel-magic-targets.patch` | Dispel Magic (ovl22:2385) dispelled only its first target. Now every target of the spell. |
| `train-mage-no-spell.patch` | Training a magic-user with no spell left to learn wrote `KnownSpells[0]`, the byte before the table: `HpMax` became 1 (ovl16:2F95). Now no spell is marked when none was chosen. |
| `train-xp-after-confirm.patch` | Training took the experience (`Experience := NewExperience`, ovl16:2C9D) before the "Yes" and kept it on "No". Now after the "Yes". |
| `add-character-menu-locals.patch` | The Add Character menu (ovl16:30E8, 3263) used `WithExit` and `Count` without setting them: Exit could show twice, and the menu could close or stay open by a stale count. Now `WithExit` is 0 and `Count` starts at 0; an add still counts the party before it decides. |
| `scribe-several-scrolls.patch` | Scribing from more than one scroll stalled: `ProcessPendingScribedSpell` (ovl20:09E7, 0B0A) went on from the scroll it had just used up and freed. Now it scans again from the first item. |
| `sheet-haste-slow.patch` | The character sheet showed a hasted character as slowed and a slowed one as hasted (`ShowCombatStats`, ovl19:0608, affects $27 and $2A). |
| `appraise-enter-keeps.patch` | At "You can : Sell Keep" after an appraisal, Enter sold the gem with Keep highlighted (ovl21). Now Enter takes the highlighted word. |
| `appraise-keep-first-item.patch` | A character with no items lost the gem or jewel he kept (ovl21:1E74): it was stored only in a local. Now it becomes his first item. |
| `sell-stack-price.patch` | Selling a stack paid one item's price (ovl19:1D1A); arrows and quarrels, priced per bundle of 20 and copied whole by Halve, could be split and sold for money from nothing. Now a stack sells for its count (ammunition for its share of the bundle). |
| `overloaded-coin-room.patch` | `WouldOverload` (ovl21:0054) and `ShareMoney`'s leftover loop (ovl21:063A) computed `CarryLimit - CarriedWeight` as a Word: for a character already over his limit it wrapped to about 65,000, so coins were created. Now the room is 0 (Champions of Krynn's guard, its ovl21:006D). |
| `trade-coin-weight.patch` | Trading coins (`TransferMoney`, ovl21:04DB) added their weight back to the giver. Now to the taker (Curse of the Azure Bonds, its ovl21:046B). |
| `bash-giant-strength.patch` | Strength 19 or more could never bash an ordinary lock: `DoBash` (ovl14:0294) had no arm above 18. Now 19 to 23 succeed on 7 in 8 and 24 and 25 always. |
| `findspell.patch` | FINDSPELL (ECL command 59, ovl03:2C03), used only by the Kovel Mansion cabinet's CAST KNOCK, kept its result addresses in bytes, read `Found` before setting it and searched one member past his 21 slots: the lock opened whether anyone had Knock or not, and one of the first member's spell bytes was wiped. Now it searches every member and returns the slot and member the script expects. |
| `passtime-operand.patch` | PASSTIME (ECL command 52, ovl03:2AC1) read the operand numbered by an unset local. Now operand 1. |
| `rob-item-chance.patch` | ROB (ECL command 40, ovl03:1DB1) took items at the money's percentage (operand 2 twice). Now at operand 3's, as the scripts give it (`ROB 1, 50, 0` takes half the money and no item). Curse of the Azure Bonds reads operand 3 (its ovl02:1F76). |
| `treasure-rolls.patch` | Random treasure (ovl21:10D5, 1753, 17A6; ovl03:1BB7): a wand rolled 2..4, so the Wand of Lightning never dropped and a 4 gave a blank item; a potion rolled d11 and 11 gave a blank item; a javelin's 5 took row $90 (an item called "of"), meant as $69, the Javelin of Lightning; a second d100 of 48 or 49 repeated the previous item. Now d3, d10, row $69 and the item 45 gives. Every die is rolled as before. |
| `extra-healing-name.patch` | The random Extra Healing potion read "Potion of Extra": its row in the data segment names the words Extra, of, Potion. `BuildTreasureItem` now names it "Potion Extra Healing", as the placed potions read. |
| `ecl-rand-damage.patch` | RAND 255 (ovl03:024D) rolled 0 to 254. DAMAGE (ovl03:2775) without bit 7 counted bits 6 and 5 as 64 and 32 hits, and a save kind past the five saving throws read past them. Now RAND 255 rolls up to 255, those bits mean what they mean in the saving-throw mode and the kind is clamped. No shipped script reaches the DAMAGE cases. |
| `clock-minutes.patch` | `GameClock` (res06 0709:0C75) and `TimeInHundredths` (res03 08AE:0033) multiplied the minutes as a Word: from minute 11 of each hour the clock fell back, so prompt animations froze or a wait ended at once. Now a LongInt product (Curse of the Azure Bonds, its 04CE:0988). Neither unit's segment moves. |
| `body-table-bound.patch` | `RemoveCombatant` (ovl31:0E11) and `PlaceAllCombatants` (ovl10) added a body record past `BodyTable[1..8]` once eight were in use, overwriting `BodyCount` and the `CombatMap` pointer; the duplicate test read `BodyTable[SharedLoopIndex]` and its exit skipped `SetSoundDriverIdle`. Now the test reads slot I, a full table reuses a slot a revived combatant cleared, and with none the body gets no record. |
| `menu-leaks.patch` | Memory leaks: ECL's list menu freed from the chosen line (ovl03:0F08), Take Money left its list when left without a choice (ovl21:0EA3), and Escape in character creation (ovl16:0783) left the record, its race affects and the menu; a created character's race affects were never freed either, nor the items and affects of a saved character the Add menu loaded and then refused (ovl16:3263). Now each is freed. |
| `bracers-ac2.patch` | The shaman's Bracers AC 2 (`MON7ITM.DAX` block 43, 24,000 gp) carry +6 and give AC 4. `LoadMonster` (ovl17) now gives a pair named "AC 2" its +8 as it loads it; the data files stay as they are, so a pair already carried in a saved game keeps its +6. |

Left as they are, on purpose:

- The Efreeti Bottle: carried, it works. The scripts test for the item (CMPITEM 82) and add the efreeti to the party.
- The roulette (`ECL3.DAX` block 0, A58D..A609) pays nothing on blue: green (8 and 9 of RAND 9) wins the wager, red
  (0 to 2) loses it, blue (3 to 7) says "IT'S BLUE. YOU WIN." and pays nothing. What blue should pay is a design
  question, not a fix: paying the wager would make every spin worth 0.4 wagers on average, a money machine.

A fix must keep the program's memory where the original has it, or every recorded session differs from the start:

- DGROUP: no new global or typed constant, and no change that moves a segment (a new interface routine or a new call
  between units grows an overlay stub; a resident unit that grows past a paragraph moves every segment after it).
  Compare the segment lines of `POOL.MAP` with and without the fix.
- The largest overlay: Turbo Pascal's overlay manager starts with a buffer the size of the largest overlay (code
  and fixups, in paragraphs) and puts the heap above it, until the game sets its own size (`OvrSetBuf`). OVL16 is
  the largest: its code and fixups must stay within the original's 18,032 bytes (17,497 + 526). With every fix it
  holds 18,028, so `menu-leaks.patch` shares one exit between the four Escapes of `CreateCharacter` and drops the
  dead store at the end of `FreeCharacter`, and `add-character-menu-locals.patch` passes 0 for `WithExit` instead of
  storing it. The overlay stubs in the program image (code size at +8, fixups at +10) give every overlay's size.

To write one: `python3 fixes/apply.py /tmp/stage` (the current fixes applied), copy the file you change, edit it, and
`diff -u --label a/X.PAS --label b/X.PAS before after > fixes/name.patch`; add the name to `series`.
