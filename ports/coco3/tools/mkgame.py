#!/usr/bin/env python3
"""mkgame.py: build the game of the CoCo port from the laid-out C of mkvm.py (step 8.5c). Runs in the toolchain.

  mkgame.py GEN_DIR OUT_DIR      GEN_DIR from scripts/vm_host.sh (build/gen-vm), OUT_DIR for objects, stubs and images

What it does:
  1. compiles every unit of the game with CMOC (-fomit-frame-pointer);
  2. a unit whose code and constants do not fit a 16 KB bank is split at routine borders and its parts compiled again
     (the routines of the generated C are top level and not static, nested helpers stay with the routine that uses them);
  3. assigns the units to banks and the small resident ones to the core;
  4. writes the far stubs (the resident entry for every routine of a bank that another bank or the core calls), the entry
     table at the head of every bank, and the bank table.
The core and the banks are linked by the Makefile rules that follow (build/game/Makefile.inc), because they need the core's map."""
import collections
import json
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hoist  # noqa: E402
import narrow  # noqa: E402
import qol  # noqa: E402

BANK_BYTES = int(os.environ.get("BANK_BYTES", "0x4000"), 0)   # slots 4 and 5 (BANK_BYTES=0x2000 only to count the banks of an 8 KB window: docs/HEAP-STUDY.md)
BANK_LIMIT = BANK_BYTES - 0x180          # room for the entry table (3 bytes an entry) and a margin
CORE_UNITS = ["pool", "res02", "res04", "res10", "res11"]   # resident
SKIP_UNITS = {"image", "poolvars", "vmlayout"}
BANK_GROUPS = json.loads((Path(__file__).resolve().parent.parent / "data/bank_groups.json").read_text()) if (Path(__file__).resolve().parent.parent / "data/bank_groups.json").exists() else []
RTL_BANK = ("rtl_heap", "rtl_file", "rtl_strx")                     # the runtime that has no variables lives in a bank of its own (the core is small)
# Replaced by the engine (step 8.5d): whole units, and routines of units that stay. The engine provides them under the same
# names; until a routine is written a stub stops the program and says which one was asked for.
ENGINE_UNITS = ["res07", "res08"]
CORE_ROUTINES = {"res06": ["GameClock"], "ovl34": ["Put8x8Symbol"],
                 "res05": ["LoadDaxBlock", "OpenDaxFile", "CloseDaxFile", "UnpackRle"]}   # cut out of the unit, written in src/game (the core, engapi.c)
ENGINE_ROUTINES = {
    "res06": ["SetEgaFillRegisters", "SetActivePage", "SetPageSegment", "FillPlaneRect", "LoadGameFont", "DrawGlyph"],   # GameClock: rtl_sys.c
    "ovl17": ["MergePictureData"],
}
ENGINE_EXTRA = ["ShowPictureItem", "DaxLoad", "DaxRead", "FileKnown", "DrawIconPic", "PictureCopy", "SaveRead", "SaveWrite", "SetPictureXY", "PictureBytes", "PicData", "DrawSpritePic", "PictureAppend", "PictureItemCopy", "SetIconBackground", "DrawWallTiles", "PutTileRun", "DrawTextRun", "DrawCellGrid"]                       # engine routines the original does not have (called by src/game/engapi.c)
WRAPPED = {"LoadPicture", "AllocatePicture", "ReleasePicture", "RemapPictureColors"}   # engine routines with a wrapper in src/game/engapi.c: the stub is _eng_<Name>
# Game routines that reach into a picture record (the PC's layout: Tail, Pixels, ByteSize) cannot: a picture is a handle and the
# pixels are the engine's. These are rewritten after the translation to say the same thing through the engine (step 8.5; the
# whitepaper's 4.2.3 and the routines' own comments name what each does). "fn" replaces a whole function, "between" the lines from
# one marker through another (inclusive) in one function.
PATCH_DECLS = ("void DrawIconPic(u16 h, s16 col, s16 row, u8 mirror);\nvoid PictureCopy(u16 src, u16 dst);\nvoid SetPictureXY(u16 h, u16 x, u16 y);\n"
               "u16 PictureBytes(u16 h);\nvoid DrawWallTiles(s16 Col, s16 Row, u8 W, u8 H, u8 Flags, s16 Ofs, const u8 *Tiles, const u16 *Banks, const u16 *Bases);\nvoid PutTileRun(s16 Col, s16 Row, u8 N, u8 Vert, u16 Sym, const u16 *Banks, const u16 *Bases);\nvoid DrawTextRun(u8 Col, u8 Row, u8 Color, const u8 *Text);\nvoid DrawCellGrid(const u8 *Codes, u16 Src1, u16 Src2);\nvoid PicData(u16 h, u16 rel, const u8 *buf, u8 n, u8 key);\nvoid DrawSpritePic(u16 h);\nvoid PictureAppend(u16 src, u16 dst, u8 index);\nvoid PictureItemCopy(u16 src, u16 dst, u8 item, u8 mirror);\nu16 DaxLoad(const u8 *name, u16 id);\nvoid DaxRead(u16 off, u8 *dst, u16 n);\n")
PATCHDIR = Path(__file__).resolve().parent.parent / "patches"       # the replacement texts of whole routines (step 8.9e)
PATCHES = {
    # ovl07 ScaleMoney and ovl03 LoseMoneyAndItemsCommand (ECL command 40, what paying off an encounter runs): the original scales each of the seven money
    # amounts by a Real, (100 - Percent) / 100, and truncates; CMOC has no floating point library here (five symbols were missing at link time and the
    # game stopped the first time a script paid or lost money). The truncated product of an integer and that Real is the integer product divided by 100
    # (the Real's rounding error, 2^-40, cannot move a product of 16 bit amounts across an integer), so the factor is the percentage kept.
    "ovl07": [
        ("fn", "ScaleMoney", """void ScaleMoney(s16 Keep, PCharacter Who)
{
  POOL_TRACE("ScaleMoney");
  u8 K;
  for (K = 0; K < 7; K++)
    (*FPB(TCharacter *, Who)).Money[K] = (u16)((s32)(*FPB(TCharacter *, Who)).Money[K] * Keep / 100);
}
"""),
    ],
    "ovl03": [
        ("all", "  double Factor = 0;\n", "  s16 Factor = 0;\n"),
        ("all", "  Factor = ((double)((s16)((s16)100 - Percent)) / (double)100);\n", "  Factor = (s16)((s16)100 - Percent);\n"),
    ],
    # ovl28 LoadSpriteList and Show3DSprite: the picture record's X and Y, ByteSize and pixels are the engine's (handles), and the PIC
    # block of the camp (7,787 bytes) does not fit a page of the banked heap: LoadSpriteList reads the block from the engine's stage
    # (DaxLoad, DaxRead) as it goes instead of copying it first; the sprite list is worked on as a local copy.
    "ovl28": [
        ("fn", "LoadSpriteList", """void LoadSpriteList(const u8 *Name_in, u8 Bank, u8 Mode, PSpriteList List)
{
  POOL_TRACE("LoadSpriteList");
  const u8 *Name = Name_in;
  TSpriteList L;
  u16 Size = 0, Offset, Height, WidthCols, Row, k, c, q, h;
  u8 I, Loaded = 0, Count, IsPicOrFinal, PrevAllocated = 0, Digit[2], tmp[128], tmp2[128], ts1[10];
  farptr Prev = 0;
  memset((struct PA_u8_2 *)Digit, 0, sizeof(Digit));
  if (((rtl_str_cmp(Name, LastSpriteFile) == 0)) && ((Bank == LastSpriteBank))) {
    return;
  }
  FreeSpriteList(rtl_far(&(*FPD(TSpriteList *, List))));
  rtl_str_assign(LastSpriteFile, 8, Name);
  LastSpriteBank = Bank;
  IsPicOrFinal = (((rtl_str_cmp(Name, S("\003PIC")) == 0)) || ((rtl_str_cmp(Name, S("\005FINAL")) == 0)));
  rtl_str_int(Digit, 1, TileSet, 0);
  Size = DaxLoad(rtl_str_cat_v(ts1, 2, Name, Digit), Bank);
  if (Size == 0) {
    return;
  }
  L = (*FPD(TSpriteList *, List));
  DaxRead(0, tmp, 1);
  Count = tmp[0];
  if ((rtl_str_cmp(Name, S("\003PIC")) == 0) && Bank == 1 && Count > PicBlock1Sprites)
    Count = PicBlock1Sprites;
  Offset = 1;
  L.Flag = 1;
  for (I = 1; I <= Count; I++) {
    DaxRead(Offset, tmp, 4);                             /* the delay of the frame: a longint in the file's byte order, the CoCo's in the list */
    L.Slots[I - 1].Data[0] = tmp[3];
    L.Slots[I - 1].Data[1] = tmp[2];
    L.Slots[I - 1].Data[2] = tmp[1];
    L.Slots[I - 1].Data[3] = tmp[0];
    DaxRead((u16)(Offset + 4), tmp, 4);
    Height = (u16)((u16)tmp[0] | ((u16)tmp[1] << 8));
    WidthCols = (u16)((u16)tmp[2] | ((u16)tmp[3] << 8));
    Offset = (u16)(Offset + 8);
    if ((s32)rtl_MaxAvail() >= FreeMemoryFloor) {
      Loaded++;
      AllocatePicture(Height, WidthCols, 1, Mode, (void *)&L.Slots[I - 1].Sprite);
      h = (u16)L.Slots[I - 1].Sprite;
      DaxRead(Offset, tmp, 4);
      SetPictureXY(h, (u16)((u16)tmp[0] | ((u16)tmp[1] << 8)), (u16)((u16)tmp[2] | ((u16)tmp[3] << 8)));
      Offset = (u16)(Offset + 13);                       /* X, Y, a skipped byte, the 8 palette bytes (not used here) */
      Row = (u16)(PictureBytes(h) - 1);
      if (IsPicOrFinal && I == 1) {                      /* PIC and FINAL are stored as differences from the first picture */
        Prev = rtl_getmem((u16)(Row + 1));
        for (k = 0; k <= Row; k = (u16)(k + c)) {
          c = (u16)(Row + 1 - k) < 128 ? (u16)(Row + 1 - k) : 128;
          DaxRead((u16)(Offset + k), tmp, c);
          rtl_Move(tmp, (void *)&FPD(struct PA_u8_1 *, Prev)->a[k], c);
        }
        PrevAllocated = 1;
      }
      for (k = 0; k <= Row; k = (u16)(k + c)) {
        c = (u16)(Row + 1 - k) < 128 ? (u16)(Row + 1 - k) : 128;
        DaxRead((u16)(Offset + k), tmp, c);
        if (IsPicOrFinal && I != 1) {
          rtl_Move((void *)&FPD(struct PA_u8_1 *, Prev)->a[k], tmp2, c);
          for (q = 0; q < c; q++)
            tmp[q] ^= tmp2[q];
        }
        PicData(h, k, tmp, (u8)c, 0);
      }
      if (((Mode & 1) > 0) && ((s16)VideoAdapter != AdapterCga)) {
        RemapPictureColors(rtl_far(&SpriteRemapFrom), rtl_far(&SpriteRemapTo), 0, 0, L.Slots[I - 1].Sprite);
      }
      Offset = (u16)(Offset + Row + 1);
    }
  }
  L.Count = Loaded;
  (*FPD(TSpriteList *, List)) = L;
  if (IsPicOrFinal && PrevAllocated)
    rtl_freemem(Prev, (u16)(Row + 1));
  FlushKeyboard();
}"""),
        ("between", "Show3DSprite", "    {\n      TSpritePicture *w1", "    }\n  } else {\n",
         "    DrawSpritePic((u16)List.Slots[Slot - 1].Sprite);\n  } else {\n"),
    ],
    # res12 CopyPictureItem (the combat icons: an item of a slot picture, mirrored or not, into the combat picture) and ovl13
    # ShowAttackAnimation (a byte size it works out and never reads): the picture records are the engine's
    "res12": [("fn", "CopyPictureItem", """void CopyPictureItem(u8 PicIndex, u8 Half, u8 ItemIndex, u8 Mirror)
{
  POOL_TRACE("CopyPictureItem");
  PictureItemCopy((u16)PictureSlots[PicIndex].u.a1.Pics[Half], (u16)CombatAnimationPicture, ItemIndex, Mirror);
}""")],
    # ovl29 DrawWallPiece (the 3D view draws about 200 tiles a step): the tile numbers of the piece come out of the banked heap once, not twice a tile through vm_bp
    "ovl29": [("fn", "DrawWallPiece", """void DrawWallPiece(s8 Col, s8 Row, u8 Wall, u8 Piece)
{
  POOL_TRACE("DrawWallPiece");
  s16 LastCol_ = 0;
  s16 LastRow_ = 0;
  s16 TileCol = 0;
  s16 TileRow = 0;
  u8 Tile = 0;
  u8 First = 0;
  u8 Sym = 0;
  u8 Tiles[156];
  Tile = WallPieceFirstTile[Piece];
  First = Tile;
  LastCol_ = (s16)((s16)WallPieceWidth[Piece] + Col) - 1;
  LastRow_ = (s16)((s16)WallPieceHeight[Piece] + Row) - 1;
  memcpy(Tiles, &FPBL(struct PA_u8_15_156 *, WallTiles)->a[Wall - 1][Tile], (u8)((u8)WallPieceWidth[Piece] * (u8)WallPieceHeight[Piece]));
  if (DrawDirect != 0) {
    u16 Banks_[5];
    u16 Bases_[5];
    u8 K = 0;
    for (K = 0; K < 5; K++) {
      Banks_[K] = (u16)TileBanks[K];
      Bases_[K] = SymbolBase[K];
    }
    DrawWallTiles(Col, Row, WallPieceWidth[Piece], WallPieceHeight[Piece], WallTileAttr, (s16)((s16)ViewLeft_OVL29 - 1), Tiles, Banks_, Bases_);
    return;
  }
  for (TileRow = Row; TileRow <= LastRow_; TileRow++) {
    for (TileCol = Col; TileCol <= LastCol_; TileCol++) {
      Sym = Tiles[(u8)(Tile - First)];
      if (TileRow >= 0 && TileRow <= ViewLast && TileCol >= 0 && TileCol <= ViewLast && Sym > 0)
        Put8x8Symbol((s16)((s16)((s16)TileCol + ViewLeft_OVL29) - 1), (s16)((s16)((s16)TileRow + ViewLeft_OVL29) - 1), Sym, DrawDirect, WallTileAttr);
      Tile++;
    }
  }
}
""")],
    # step 8.9e (combat): the target scan of the AI and its line walk (patches/*.c), the search of a combatant's number
    # step 8.9f (menus): the frame of a window, 8 runs of tiles instead of about 100 calls of Put8x8Symbol (the engine's PutTileRun)
    "res06": [("fn", "DrawTextAt", (PATCHDIR / "res06_drawtextat.c").read_text())],
    "res09": [("fn", "DrawWindowFrame", (PATCHDIR / "res09_windowframe.c").read_text())],
    "ovl30": [("fn", "SetupLine", (PATCHDIR / "ovl30_setupline.c").read_text()), ("fn", "StepLine", (PATCHDIR / "ovl30_stepline.c").read_text()),
              ("fn", "WalkLine", (PATCHDIR / "ovl30_walkline.c").read_text()), ("fn", "ScanTargets", (PATCHDIR / "ovl30_scantargets.c").read_text()),
              ("fn", "SortTable", (PATCHDIR / "ovl30_sorttable.c").read_text())],
    "ovl31": [("fn", "CombatantIndex", (PATCHDIR / "ovl31_combatantindex.c").read_text()), ("fn", "ScrollViewTo", (PATCHDIR / "ovl31_scrollviewto.c").read_text()),
              ("fn", "FootprintCell", (PATCHDIR / "ovl31_footprintcell.c").read_text())],   # (big-battle round 2026-11-14)
    "ovl13": [("between", "ShowAttackAnimation", "  PixelBytes = (*FPB(TPictureHeader *, CombatAnimationPicture)).ByteSize;\n",
               "    PixelBytes = ((u16)PixelBytes / 4);\n  }\n", ""),
              # CMOC 0.1.100 -O2 crashes (segmentation fault) compiling ResolveCombatantAttacks once its Attacker is a 16 bit handle (tools/narrow.py): the store through
              # a block named by a pointer read out of another block (PEEKP) as the first statement after the clearing ones. Through a local pointer it compiles.
              ("all", "  (*FPB(TCombatant *, PEEKP(TCharacter *, Attacker, .Combat))).Pad8 = 1;\n",
               "  { TCombatant *pc = FPB(TCombatant *, PEEKP(TCharacter *, Attacker, .Combat)); (*pc).Pad8 = 1; }\n")],
    # ovl17 LoadMonster: the monster record comes out of a DAX block as bytes (a Pointer argument, so the translation does not know its type): the words
    # in it turn from the file's order into the CoCo's, as BlockRead does for the records of a character file. The affect and item records are Move
    # destinations of a known type: the translator turns them round itself (p2c_expr move_swaps, step 8.7b); the patches that did it by hand swapped twice.
    "ovl17": [("all", "  rtl_Move((void *)&(*FPD(u8 *, Block)), (void *)&(*FPD(u8 *, Who)), 285);\n",
               "  rtl_Move((void *)&(*FPD(u8 *, Block)), (void *)&(*FPD(u8 *, Who)), 285);\n  rtl_swapdesc((void *)&(*FPB(TCharacter *, Who)), swd_ovl17_0);\n")],
    # res03 WaitHundredths: the time of day costs the 6809 about 30 ms a pass (32 bit divisions), and the sound pump runs once a pass: the
    # tune of a step (30 ms) was over between two passes. The wait counts the frames of the clock (the pump runs at every look at it).
    "res03": [("fn", "WaitHundredths", """void WaitHundredths(u16 Hundredths)
{
  POOL_TRACE("WaitHundredths");
  rtl_Delay((u16)(Hundredths * 10));
}"""),
              # PlaySound with the timer driver idle (the game's setting: every sound a brief one) starts the tune and waits BriefSoundTime (a tenth of a second) before it
              # silences it. Four of the twenty tunes are over long before (38, 42 and 72 ms of sound, and tune 21 makes none: measured on the host model of the driver,
              # build/snd/snd_ref ideal), and the Tandy device makes no sound on the CoCo at all: the wait is as long as the sound, a tick of margin. A step in the 3D view
              # plays two sounds. (Sounds that last longer than the wait are cut at it as before.)
              ("before", "PlaySound", """u16 BriefWait(u16 Sound_)
{
  if ((s16)SoundMode != SoundSpeaker) {
    return 0;
  }
  switch (Sound_) {
  case 9:
    return 5;
  case 10:
    return 4;
  case 20:
    return 8;
  case 21:
    return 1;
  }
  return BriefSoundTime;
}
"""),
              ("all", "    WaitHundredths(BriefSoundTime);\n    SetTandyTune(NoTune);", "    WaitHundredths(BriefWait(Sound_));\n    SetTandyTune(NoTune);")],
    "ovl32": [("between", "Load24x24Set", "  CopyBytes = (u16)(*FPB(TMemPic *, Loaded))", "Tail[DestOfs], CopyBytes);\n  }\n",
               "  if (SqrPaciBank1 != 0) {\n    PictureAppend((u16)Loaded, (u16)SqrPaciBank1, Index);\n  }\n"),
              ("fn", "DrawIcon", """void DrawIcon(s8 CellCol, s8 CellRow, u8 IconSet, u8 Mirror, u8 PicIndex)
{
  /* ovl32:04FC: the original copies the picture (mirrored above icon set 3) into a new one, blits it and frees it */
  farptr Pic = PictureSlots[PicIndex].u.a1.Pics[Mirror];
  if (Pic != 0)
    DrawIconPic((u16)Pic, (s16)((s16)CellCol * CellStep), (s16)((s16)CellRow * CellStep), (u8)((s16)IconSet > IconSetCopyLimit));
}""")],
    "ovl16": [("between", "EditCharacterIcon_CopyPictureSlot", "  PixelBytes = (*FPB(TMemPic_OVL16 *, PictureSlots[Dest]",
               "(*FPB(TMemPic_OVL16 *, PictureSlots[Dest].u.a0.SecondPic)).Pixels)), PixelBytes);\n",
               """  PictureCopy((u16)PictureSlots[Source].u.a0.FirstPic, (u16)PictureSlots[Dest].u.a0.FirstPic);
  PictureCopy((u16)PictureSlots[Source].u.a0.SecondPic, (u16)PictureSlots[Dest].u.a0.SecondPic);
"""),
              # A DEVIATION FROM THE ORIGINAL, for a soft lock the original has (found playing, 8.8b): at the icon editor's "Head Weapon Exit" prompt any key
              # that is not Exit (Enter, which ReadPromptChoice returns as 13, a stray letter) became the part, and the "Next Prev Keep Exit" prompt that
              # followed has no case for it: Next, Prev, Keep and Exit then did nothing, for ever, since only Exit in the main state leaves the editor.
              # Here only H and W are parts; any other key leaves the prompt where it is. The host C build and the PC original keep the lock.
              ("all", "              } else {\n                fr.PartKey = fr.Key;\n                fr.State = EditCharacterIcon_StateStep;\n              }\n",
               "              } else if (fr.Key == 'H' || fr.Key == 'W') {\n                fr.PartKey = fr.Key;\n                fr.State = EditCharacterIcon_StateStep;\n              }\n")],
}


# step 8.13, the quality of life changes (tools/qol.py; POOL_QOL=0 leaves them out: the sessions' goldens are the PC's screens): the credits, the prompts that name DOS
for _u, _ps in qol.patches().items():
    PATCHES.setdefault(_u, []).extend(_ps)


# the camp's Fix command (scripts/game_build.sh, POOL_CAMP_FIX; the DOS port's patches of OVL15.PAS and OVL20.PAS): the translation passes a spell list given by reference
# (TFixSpells, a record's Spells) on to another routine as a pointer to the array where the parameter is the array's wrapper (struct PA_u8_21 *): the same address, given
# the parameter's type here
CAMP_FIX_PATCHES = [
    ("all", "FixCount(&(Before->a), Spell)", "FixCount(Before, Spell)"),
    ("all", "FixCount(&((struct PA_u8_21 *)&(*FPB(TCharacter *, SelectedCharacter)).Spells)->a, Spell)",
     "FixCount((struct PA_u8_21 *)&(*FPB(TCharacter *, SelectedCharacter)).Spells, Spell)"),
    ("all", "FixPickSpell(&(Before->a), ", "FixPickSpell(Before, "),
    ("all", "FixFillSlots(&Before[Index - 1]);", "FixFillSlots((struct PA_u8_21 *)&Before[Index - 1]);"),
    ("all", "FixFillSlots(&((struct PA_u8_21 *)&(*FPB(TCharacter *, Who)).Spells)->a);", "FixFillSlots((struct PA_u8_21 *)&(*FPB(TCharacter *, Who)).Spells);"),
]
if os.environ.get("POOL_CAMP_FIX", "0") != "0":
    PATCHES.setdefault("ovl15", []).extend(CAMP_FIX_PATCHES)


# POOL_STRESS=n (a test build, never the game): every group an ECL script adds to an encounter is n times as large, up to MaxEncounterMembers (63).
# docs/HEAP-STUDY.md: the proof that the banked heap has no ceiling a big encounter can hit; scripts/stress_host.sh builds the same on the host.
STRESS_OLD = "  Count = OperandValue(2);\n  if ((s16)Count <= 0) {\n    Count = 1;\n  }\n"
STRESS_NEW = "  Count = (u8)((u16)OperandValue(2) * %d);\n  if ((s16)Count <= 0) {\n    Count = 1;\n  }\n"


STR_PUSH = re.compile(r"rtl_str_assign\(([^,()]+(?:\[[^\]]*\])?), (\d+), rtl_str_cat_v\(ts\d+, 2, \1, rtl_str_char\(ts\d+, ((?:[^()]|\([^()]*\))*)\)\)\)")


def str_push(text):
    """s := s + Chr(c) (a character appended to the string it comes from) made in place: rtl_str_push (the translation copies the string twice a character)"""
    return STR_PUSH.sub(lambda m: "rtl_str_push(%s, %s, %s)" % (m.group(1), m.group(2), m.group(3)), text)


def _patch_unit(u, text):
    text = str_push(text)
    stress = int(os.environ.get("POOL_STRESS", "0"))
    if stress and u == "ovl03":
        if text.count(STRESS_OLD) != 1:
            raise SystemExit("POOL_STRESS: the group count of AddEncounterGroupCommand is not where it was")
        text = text.replace(STRESS_OLD, STRESS_NEW % stress)
    if "memset(" in text:         # the library's byte loop is slow and the game clears its 256 byte strings with it: src/game/fillmem.asm fills by PSHU
        text = re.sub(r"\bmemset\(", "fill_mem(", text)
        text = text.replace('#include "game.h"\n', '#include "game.h"\nvoid *fill_mem(void *s, int c, unsigned n);\n', 1)
    if u not in PATCHES:
        return text
    text = text.replace('#include "game.h"\n', '#include "game.h"\n' + PATCH_DECLS, 1)
    for p in PATCHES[u]:
        if p[0] == "before":
            items = parse_items(text)
            hit = [i for i, it in enumerate(items) if it[0] == "fn" and it[1] == p[1]]
            if len(hit) != 1:
                raise SystemExit("patch %s: %s not found once" % (u, p[1]))
            items.insert(hit[0], ("other", p[2]))
            text = "\n".join(it[1] if it[0] == "other" else it[3] for it in items) + "\n"
        elif p[0] == "all":                                  # every occurrence of a text in the unit
            old, new = p[1], p[2]
            if old not in text and "FPM(TMenuLine" in old:   # placement.toml may put the type in the banked class (FPB)
                old, new = old.replace("FPM(TMenuLine", "FPB(TMenuLine"), new.replace("FPM(TMenuLine", "FPB(TMenuLine")
            if old not in text:
                raise SystemExit("patch %s: %r not found" % (u, p[1]))
            text = text.replace(old, new)
        elif p[0] == "fn":
            items = parse_items(text)
            hit = [i for i, it in enumerate(items) if it[0] == "fn" and it[1] == p[1]]
            if len(hit) != 1:
                raise SystemExit("patch %s: %s not found once" % (u, p[1]))
            items[hit[0]] = ("other", p[2])
            text = "\n".join(it[1] if it[0] == "other" else it[3] for it in items) + "\n"
        else:
            items = parse_items(text)
            hit = [i for i, it in enumerate(items) if it[0] == "fn" and it[1] == p[1]]
            if len(hit) != 1:
                raise SystemExit("patch %s: %s not found once" % (u, p[1]))
            body = items[hit[0]][3]
            a = body.find(p[2])
            b = body.find(p[3], a)
            if a < 0 or b < 0:
                raise SystemExit("patch %s: markers not found in %s" % (u, p[1]))
            body = body[:a] + p[4] + body[b + len(p[3]):]
            items[hit[0]] = ("fn", p[1], items[hit[0]][2], body)
            text = "\n".join(it[1] if it[0] == "other" else it[3] for it in items) + "\n"
    return text


HOIST_STATS = {"uses": 0, "calls": 0, "byref": 0}
NARROWING = None             # tools/narrow.py: the banked pointers held in registers as 16 bit handles (NARROW=0 in the environment turns it off)


def patch_unit(u, text):
    """the unit's source with its patches, the banked pointers of its locals, parameters and results as 16 bit values (tools/narrow.py), and the runs of statements that name
    one record of the banked heap more than once taking it by one call (tools/hoist.py)"""
    text = _patch_unit(u, text)
    if NARROWING is not None:
        text = NARROWING.unit(text)
        text, n16 = narrow.cmp16(text)
        NARROWING.stats["cmp16"] = NARROWING.stats.get("cmp16", 0) + n16
    text, st = hoist.hoist(text)
    HOIST_STATS["uses"] += st["uses"]
    HOIST_STATS["calls"] += st["calls"]
    text, bv = hoist.byref(text)
    HOIST_STATS["byref"] += bv["calls"]
    if NARROWING is not None:
        text, nl = narrow.lowword(text)
        NARROWING.stats["lowword"] = NARROWING.stats.get("lowword", 0) + nl
    return text


DEBUG_PATCH = json.loads(Path("build/run/debug_patch.json").read_text()) if Path("build/run/debug_patch.json").exists() else {}   # {unit: [[old, new], ...]}: a temporary probe (delete the file when done)
if DEBUG_PATCH:
    print("mkgame: DEBUG PATCH applied to", ", ".join(DEBUG_PATCH))
CMOC = ["cmoc", "-c", "--void-target", "--no-relocate", "-O2", "-fomit-frame-pointer", "-w",
        "--lwasm=" + str(Path(__file__).resolve().parent / "lwasm_peep.sh")]      # the assembler CMOC calls runs the peephole pass first (tools/peep.py)


def stub_sym(name):
    return ("_eng_" if name in WRAPPED else "_") + name


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def compile_c(src, obj, incs):
    p = run(CMOC + ["-I" + i for i in incs] + ["-o", obj, src])
    if p.returncode != 0 and ("free()" in p.stdout + p.stderr or "malloc" in p.stdout + p.stderr or p.returncode >= 128 or p.returncode < 0):
        # cmoc corrupts its heap on some files, depending on the layout of the text and the length of the paths (a part made of routines
        # picked by tools/rebank.py hit it): the same code is compiled under another file name, with blank lines in front
        text = Path(src).read_text()
        for k in range(1, 33):
            tmp = Path(src).with_name("_cc%d_%s" % (k, Path(src).name))
            tmp_o = Path(obj).with_name("_cc%d_%s" % (k, Path(obj).name))
            tmp.write_text("\n" * (k % 5) + text)
            p = run(CMOC + ["-I" + i for i in incs] + ["-o", str(tmp_o), str(tmp)])
            tmp.unlink()
            if p.returncode == 0 and tmp_o.exists():
                tmp_o.replace(obj)
                break
    if p.returncode != 0 or not os.path.exists(obj):
        errs = [l for l in (p.stdout + p.stderr).splitlines() if "error" in l.lower()] or (p.stdout + p.stderr).splitlines()[-3:]
        raise SystemExit("cmoc failed on %s: %s" % (src, "; ".join(errs[:3])))


def objinfo(obj):
    """-> dict(code=, rodata=, exports=set, imports=set, funcs={name: size}, order=[name])"""
    out = run(["lwobjdump", obj]).stdout
    sec, mode = None, None
    code = rodata = 0
    exports, imports, funcs, order = set(), set(), {}, []
    for line in out.splitlines():
        m = re.match(r"SECTION (\S+)", line)
        if m:
            sec, mode = m.group(1), None
            continue
        s = line.strip()
        if s == "Exported symbols":
            mode = "e"
            continue
        if s == "Local symbols:":
            mode = "l"
            continue
        if s == "Incomplete references":
            mode = "i"
            continue
        m = re.match(r"CODE ([0-9A-Fa-f]+) bytes", s)
        if m:
            n = int(m.group(1), 16)
            if sec == "code":
                code += n
            elif sec == "rodata":
                rodata += n
            elif sec in ("rwdata", "bss", "initgl") and n:
                raise SystemExit("%s has %d bytes in section %s: banks hold code and constants only" % (obj, n, sec))
            continue
        if mode == "e":
            m = re.match(r"(\S+)=", s)
            if m:
                exports.add(m.group(1))
        elif mode == "i":
            for m in re.finditer(r"ES=([^\s)]+)", s):
                imports.add(m.group(1))
        elif mode == "l" and sec == "code":
            m = re.match(r"funcsize_(\S+)=([0-9A-Fa-f]+)", s)
            if m:
                funcs[m.group(1)] = int(m.group(2), 16)
    return {"code": code, "rodata": rodata, "exports": exports, "imports": imports - exports, "funcs": funcs}


# ---------------------------------------------------------------------------- splitting
def parse_items(text):
    """The top level items of a generated unit: ('pre', text) for everything before the first routine, then
    ('fn', name, static, text), ('other', text) for frame structs and the like. Comments stay with what follows."""
    lines = text.split("\n")
    items, cur, i = [], [], 0
    pending = []                                            # comment or blank lines waiting for an item
    n = len(lines)
    while i < n:
        ln = lines[i]
        if ln.startswith("/*") and "*/" not in ln:         # a block comment
            j = i
            while "*/" not in lines[j]:
                j += 1
            pending += lines[i:j + 1]
            i = j + 1
            continue
        if ln.startswith("/*") or ln.strip() == "":
            pending.append(ln)
            i += 1
            continue
        m = re.match(r"^(static )?[A-Za-z_][\w ]*?[ *](\w+)\([^;{]*\)\s*$", ln)
        if m and i + 1 < n and lines[i + 1] == "{":
            j = i + 1
            while lines[j] != "}":
                j += 1
            items.append(("fn", m.group(2), bool(m.group(1)), "\n".join(pending + lines[i:j + 1])))
            pending = []
            i = j + 1
            continue
        # anything else at column 0: a directive, a typedef, a struct up to its closing line, a declaration
        j = i
        if re.match(r"^(struct|union|typedef struct|typedef union|enum)\b.*\{\s*$", ln) or ln.rstrip().endswith("{"):
            while not re.match(r"^\}.*;\s*$", lines[j]):
                j += 1
        items.append(("other", "\n".join(pending + lines[i:j + 1])))
        pending = []
        i = j + 1
    if pending:
        items.append(("other", "\n".join(pending)))
    return items


def routine_names(text):
    return [it[1] for it in parse_items(text) if it[0] == "fn" and not it[2]]


def strip_routines(text, names):
    """The unit text without the named routines (and the static helpers that precede them)."""
    items = parse_items(text)
    keep, pend = [], []
    for it in items:
        if it[0] == "fn":
            pend.append(it)
            if not it[2]:
                if it[1] not in names:
                    keep.extend(pend)
                pend = []
        else:
            keep.append(it)
    keep.extend(pend)
    return "\n".join(it[1] if it[0] == "other" else it[3] for it in keep) + "\n"


def c_string_len(body):
    """bytes a C string literal body (between the quotes, escapes unprocessed) stands for"""
    i = n = 0
    while i < len(body):
        if body[i] == "\\":
            i += 1
            if body[i] in "01234567":
                j = i
                while j < i + 3 and j < len(body) and body[j] in "01234567":
                    j += 1
                i = j
            elif body[i] == "x":
                j = i + 1
                while j < len(body) and body[j] in "0123456789abcdefABCDEF":
                    j += 1
                i = j
            else:
                i += 1
        else:
            i += 1
        n += 1
    return n


STRDEFS = {}                      # Pascal string constants of game.h written as #define NAME S("...") -> the literal's text


def string_forwarders(items, unit, fn_unit):
    """The routines of `unit` that pass one of their string value parameters (`const u8 *X = X_in;`) on to a routine of another unit (or
    of such a routine): a literal handed to them from this very unit points into this bank's rodata and the other bank would read
    the wrong bytes (the temple's "is not blind." reached ShowCharacterMessage through AskCastAnyway as junk), so the callers copy it too."""
    fns = {it[1]: it[3] for it in items if it[0] == "fn"}
    pars = {n: set(re.findall(r"const u8 \*(\w+) = \1_in;", b)) for n, b in fns.items()}
    fwd = set()
    changed = True
    while changed:
        changed = False
        for n, b in fns.items():
            if n in fwd or not pars[n]:
                continue
            for m in re.finditer(r"\b(\w+)\(([^;]*)\)", b):
                callee = m.group(1)
                if callee in fn_unit and (fn_unit[callee] != unit or callee in fwd) and any(
                        re.search(r"(?:^|[(,]\s*)%s\s*(?:,|\)|$)" % re.escape(p), m.group(2)) for p in pars[n]):
                    fwd.add(n)
                    changed = True
                    break
    return fwd


def copy_cross_literals(text, unit, fn_unit, same_unit=False):
    """A bank sees only its own rodata: a pointer to a string literal that reaches a routine of another bank would read the
    wrong bytes there. Every literal S("...") that is an argument of a call to a routine of another (non-core) unit becomes
    (memcpy(litK, "...", n), litK), a copy in a buffer of the caller's frame (K counts the literals of the statement)."""
    out = []
    items = parse_items(text)
    fwd = string_forwarders(items, unit, fn_unit)          # same-unit routines that hand their string parameter on to another bank
    for kind, *rest in items:
        if kind != "fn":
            out.append(rest[0] if kind == "other" else rest[2])
            continue
        body = rest[2]
        hits, stack, stmt = [], [], 0
        i = body.index("\n{\n") + 1
        L = len(body)
        while i < L:
            c = body[i]
            if body.startswith("/*", i):
                i = body.index("*/", i) + 2
            elif body.startswith("//", i):
                i = body.index("\n", i)
            elif c == '"':                                    # a string literal outside S(...): skip
                j = i + 1
                while body[j] != '"':
                    j += 2 if body[j] == "\\" else 1
                i = j + 1
            elif c == "'":
                j = i + 1
                while body[j] != "'":
                    j += 2 if body[j] == "\\" else 1
                i = j + 1
            elif c in ";{}":
                stmt = 0
                i += 1
            elif c == "(":
                k = i - 1
                while k >= 0 and body[k] == " ":
                    k -= 1
                e = k + 1
                while k >= 0 and (body[k].isalnum() or body[k] == "_"):
                    k -= 1
                name = body[k + 1:e]
                if name == "S" and body.startswith('"', i + 1):
                    j = i + 2
                    while body[j] != '"':
                        j += 2 if body[j] == "\\" else 1
                    callee = stack[-1] if stack else None
                    if body[j + 1] == ")" and callee and callee in fn_unit and (same_unit or fn_unit[callee] != unit or callee in fwd):
                        hits.append((k + 1, j + 2, body[i + 2:j], stmt))
                        stmt += 1
                    i = j + 2
                else:
                    stack.append(name)
                    i += 1
            elif c == ")":
                if stack:
                    stack.pop()
                i += 1
            elif (c.isalpha() or c == "_") and not (body[i - 1].isalnum() or body[i - 1] == "_"):
                j = i
                while j < L and (body[j].isalnum() or body[j] == "_"):
                    j += 1
                tok = body[i:j]
                p, q = i - 1, j
                while body[p] == " ":
                    p -= 1
                while body[q] == " ":
                    q += 1
                callee = stack[-1] if stack else None
                if tok in STRDEFS and body[p] in "(," and body[q] in ",)" and callee and callee in fn_unit and (same_unit or fn_unit[callee] != unit or callee in fwd):
                    hits.append((i, j, STRDEFS[tok], stmt))               # a string constant handed over: copied like a literal
                    stmt += 1
                i = j
            else:
                i += 1
        if not hits:
            out.append(rest[2])
            continue
        size = {}
        for a, b, lit, k in hits:
            size[k] = max(size.get(k, 0), c_string_len(lit) + 1)
        for a, b, lit, k in reversed(hits):
            body = body[:a] + '(memcpy(lit%d, "%s", %d), lit%d)' % (k, lit, c_string_len(lit), k) + body[b:]
        decl = "".join("  u8 lit%d[%d];\n" % (k, size[k]) for k in sorted(size))
        j = body.index("\n{\n") + 3
        out.append(body[:j] + decl + body[j:])
    return "\n".join(out) + "\n"


def split_unit(name, text, funcs, parts_wanted):
    """-> [text of part 1, ...]: the non-routine items go to every part, the routines are dealt out in order so that
    each part gets about the same size; static helpers stay with the routine after them."""
    items = parse_items(text)
    shared = [it[1] for it in items if it[0] == "other"]
    groups, cur = [], []
    for it in items:
        if it[0] != "fn":
            continue
        cur.append(it)
        if not it[2]:                                       # a non-static routine closes the group
            groups.append(cur)
            cur = []
    if cur:
        groups.append(cur)
    sizes = [sum(funcs.get(it[1], 0) for it in g) for g in groups]
    total = sum(sizes)
    target = total / parts_wanted
    parts, acc, part = [], 0, []
    for g, sz in zip(groups, sizes):
        if part and acc + sz > target * 1.02 and len(parts) < parts_wanted - 1:
            parts.append(part)
            part, acc = [], 0
        part.append(g)
        acc += sz
    parts.append(part)
    head = "\n".join(shared)
    return [head + "\n" + "\n".join(it[3] for g in p for it in g) + "\n" for p in parts]


def load_routine_banks():
    """data/routine_banks.json (tools/rebank.py): {routine: bank label}. The banks are then made of routines chosen by what the sessions run,
    not of units (step 8.11); REBANK=0 in the environment turns it off."""
    f = Path(__file__).resolve().parent.parent / "data/routine_banks.json"
    if os.environ.get("REBANK", "1") == "0" or not f.exists():
        return None
    return {r: label for label, rs in json.loads(f.read_text())["banks"].items() for r in rs}


def partition_unit(text, assign, unit):
    """-> {label: text}: the routines of a unit dealt out by `assign` (routine -> label); the non-routine items go to every part; a routine
    nobody assigned (one the data file does not know) goes to the label rest_<unit>. A static helper is copied into every part whose routines
    use it (one of them can be called by routines of several parts)."""
    items = parse_items(text)
    shared = [it[1] for it in items if it[0] == "other"]
    statics = collections.OrderedDict((it[1], it[3]) for it in items if it[0] == "fn" and it[2])
    words = lambda t: set(re.findall(r"[A-Za-z_]\w*", t))
    uses = {n: words(t) & set(statics) - {n} for n, t in statics.items()}
    parts = collections.OrderedDict()
    for it in items:
        if it[0] == "fn" and not it[2]:
            parts.setdefault(assign.get(it[1]) or "rest_" + unit, []).append(it)
    out = {}
    for label, fns in parts.items():
        need = set()
        todo = [n for it in fns for n in words(it[3]) & set(statics)]
        while todo:
            n = todo.pop()
            if n not in need:
                need.add(n)
                todo += uses[n]
        body = [statics[n] for n in statics if n in need] + [it[3] for it in fns]
        out[label] = "\n".join(shared) + "\n" + "\n".join(body) + "\n"
    return out


def engine_only(out, base, here):
    """Only the engine (POOL.BIN), into out, for the build that has another storage driver in it (IDE=1: make ide). Everything else of the game (the core, the banks,
    the image) is the one of `make game` (base); the engine's shared symbols, which the core was linked against, must come out as they are there."""
    for d in (out, out / "src", out / "obj"):
        d.mkdir(parents=True, exist_ok=True)
    (out / "engine_names.txt").write_text((base / "engine_names.txt").read_text())
    build_engine(out, here)
    a, b = (out / "obj/engsyms.asm").read_text(), (base / "obj/engsyms.asm").read_text()
    if a != b:
        raise SystemExit("mkgame --engine: the shared symbols of the engine in %s differ from those of %s, which the core was linked against: run the whole build (IDE=1 make game into another directory)" % (out, base))
    print("engine only: the shared symbols are those of %s" % base)
    return 0


def main(argv):
    if argv[1] == "--engine":
        return engine_only(Path(argv[2]), Path(argv[3]), Path(__file__).resolve().parent.parent)
    gen, out = Path(argv[1]).resolve(), Path(argv[2])
    inc = out / "inc"
    obj = out / "obj"
    for d in (inc, obj, out / "src"):
        d.mkdir(parents=True, exist_ok=True)
    here = Path(__file__).resolve().parent.parent
    for f in ("game.h", "vmlayout.h"):
        (inc / f).write_text((gen / f).read_text())
    gh_text = (inc / "game.h").read_text()                  # ScaleMoney takes the percentage kept, not a Real (PATCHES, ovl07)
    if "void ScaleMoney(double Factor, PCharacter Who);" not in gh_text:
        raise SystemExit("mkgame: the declaration of ScaleMoney is not where the patch expects it")
    (inc / "game.h").write_text(gh_text.replace("void ScaleMoney(double Factor, PCharacter Who);", "void ScaleMoney(s16 Keep, PCharacter Who);"))
    for f in ("pool.h", "coco_map.h"):
        (inc / f).write_text((here / "src/game" / f).read_text())
    incs = [str(here / "shim"), str(inc), str(gen)]
    # the table of procedure ids: CMOC cannot initialise from a 32-bit constant, so the id is two words
    gh = (gen / "game.h").read_text()
    ids = {m.group(1): int(m.group(2), 16) for m in re.finditer(r"^#define PROC_(\w+) (0x[0-9A-Fa-f]+)UL", gh, re.M)}
    pt = (gen / "proc_table.c").read_text()
    order = [m.group(1) for m in re.finditer(r"\{PROC_(\w+), \(void \(\*\)\(void\)\)(\w+)\}", pt)]
    fns = dict(re.findall(r"\{PROC_(\w+), \(void \(\*\)\(void\)\)(\w+)\}", pt))
    rows = sorted((ids[k], fns[k]) for k in fns)
    with open(out / "src/proc_table.asm", "w") as w:
        w.write("* generated by tools/mkgame.py: the table of procedure ids (the PC's far addresses of the routines the game stores in\n"
                "* its handler tables), sorted by id; rtl_proc looks an id up. Entry: high word, low word, the routine (its far stub).\n")
        w.write("        SECTION rodata\n        EXPORT  _pool_procs_c\n        EXPORT  _pool_procs_c_count\n")
        for i, f in rows:
            w.write("        IMPORT  _%s\n" % f)
        w.write("_pool_procs_c\n")
        for i, f in rows:
            w.write("        FDB     $%04X,$%04X,_%s\n" % (i >> 16, i & 0xFFFF, f))
        w.write("_pool_procs_c_count FDB %d\n        ENDSECTION\n" % len(rows))
    units = sorted(p.stem for p in gen.glob("*.c") if p.stem not in SKIP_UNITS and p.stem != "proc_table"
                   and p.stem not in ENGINE_UNITS)
    info = {}
    banks = []                                              # {name, objs[], units[]}
    engine_api = []                                         # routines the engine provides, in the order of the units
    for u in ENGINE_UNITS:
        engine_api += [n for n in routine_names((gen / (u + ".c")).read_text()) if not n.startswith("init_")]
    for u, names in ENGINE_ROUTINES.items():
        engine_api += names
    engine_api += ENGINE_EXTRA
    global NARROWING
    if os.environ.get("NARROW", "1") != "0":
        keep = set(fns.values()) | set(engine_api) | {n for v in CORE_ROUTINES.values() for n in v} | {n for v in ENGINE_ROUTINES.values() for n in v}
        NARROWING = narrow.analyse({u: (gen / (u + ".c")).read_text() for u in units}, (gen / "game.h").read_text(), keep)
        (inc / "game.h").write_text(NARROWING.header((inc / "game.h").read_text()))
        print("narrowed: %d routines with a 16 bit banked pointer in the signature" % len(NARROWING.sig))
    # the initialisation parts that do nothing (the translation only announces them) are not called: each call would bring its
    # bank in from the disk at start-up
    trivial = set()
    for u in units + ENGINE_UNITS:
        for m in re.finditer(r"void (init_\w+)\(void\)\s*\{(.*?)\n\}", (gen / (u + ".c")).read_text(), re.S):
            body = re.sub(r"/\*.*?\*/", "", m.group(2), flags=re.S).replace('POOL_TRACE("init");', "")
            if not body.strip():
                trivial.add(m.group(1))
    fn_unit = {}                                            # routine -> unit, for the routines that live in banks
    for u in units:
        if u not in CORE_UNITS:
            for n in routine_names((gen / (u + ".c")).read_text()):
                if n not in CORE_ROUTINES.get(u, []) and n not in ENGINE_ROUTINES.get(u, []):
                    fn_unit[n] = u
    for stem in RTL_BANK:                                   # the runtime bank is a bank too: its routines see only its constants
        for m in re.finditer(r"^[A-Za-z_][\w ]*?[ *](rtl_\w+)\(", (here / "src/game" / (stem + ".c")).read_text(), re.M):
            fn_unit[m.group(1)] = "rtl"
    for m in re.finditer(r'^#define (\w+) S\("(.*)"\)$', (gen / "game.h").read_text(), re.M):
        STRDEFS[m.group(1)] = m.group(2)
    core = []
    RB = load_routine_banks()
    rb_over = []
    rb_parts = collections.OrderedDict()                    # label -> [(object name, object path, objinfo, unit)]
    for u in units:
        src = gen / (u + ".c")
        if u not in CORE_UNITS:
            src = out / "src" / (u + ".c")
            t = (gen / (u + ".c")).read_text()
            if u in ENGINE_ROUTINES or u in CORE_ROUTINES:
                t = strip_routines(t, set(ENGINE_ROUTINES.get(u, [])) | set(CORE_ROUTINES.get(u, [])))
            t = patch_unit(u, t)
            for a, b in DEBUG_PATCH.get(u, []):                 # a temporary probe in a unit, from the environment (see the file)
                t = t.replace(a, b)
            src.write_text(copy_cross_literals(t, u, fn_unit))
        if u == "pool":
            src = out / "src" / "pool.c"
            t = (gen / "pool.c").read_text()
            for n in sorted(trivial):
                t = re.sub(r"^  %s\(\);\n" % n, "", t, flags=re.M)
            t = qol.drop_wheel(t)                       # step 8.13: no code wheel
            src.write_text(narrow.lowword(NARROWING.unit(t))[0] if NARROWING is not None else t)
        elif u in CORE_UNITS and NARROWING is not None and not (u in ENGINE_ROUTINES or u in CORE_ROUTINES):
            src = out / "src" / (u + ".c")
            src.write_text(narrow.lowword(NARROWING.unit((gen / (u + ".c")).read_text()))[0])
        if u in CORE_UNITS and (u in ENGINE_ROUTINES or u in CORE_ROUTINES):      # the routines the engine or the core take over are cut out of the unit
            src = out / "src" / (u + ".c")
            src.write_text(patch_unit(u, strip_routines((gen / (u + ".c")).read_text(), set(ENGINE_ROUTINES.get(u, [])) | set(CORE_ROUTINES.get(u, [])))))
        o = obj / (u + ".o")
        compile_c(str(src), str(o), incs)
        inf = objinfo(str(o))
        size = inf["code"] + inf["rodata"]
        if u in CORE_UNITS:
            core.append(u)
            info[u] = inf
            continue
        if RB:                                              # the banks are made of routines chosen by tools/rebank.py: one object per unit and label
            split_text = copy_cross_literals(t, u, fn_unit, True)
            for label, tx in partition_unit(split_text, RB, u).items():
                nm = "%s__%s" % (u, label)
                (out / "src" / (nm + ".c")).write_text(tx)
                o2 = obj / (nm + ".o")
                compile_c(str(out / "src" / (nm + ".c")), str(o2), incs)
                rb_parts.setdefault(label, []).append((nm, str(o2), objinfo(str(o2)), u))
            continue
        if size <= BANK_LIMIT:
            banks.append({"name": u, "objs": [str(o)], "size": size, "units": [u]})
            info[u] = inf
            continue
        n = -(-size // BANK_LIMIT)
        # a unit in several banks: its routines are in different banks, so a literal handed to one of them is copied as well
        split_text = copy_cross_literals(t, u, fn_unit, True)
        while True:
            texts = split_unit(u, split_text, inf["funcs"], n)
            names = ["%s_%d" % (u, k + 1) for k in range(len(texts))]
            objs, infs = [], []
            for nm, t in zip(names, texts):
                (out / "src" / (nm + ".c")).write_text(t)
                o2 = obj / (nm + ".o")
                compile_c(str(out / "src" / (nm + ".c")), str(o2), incs)
                objs.append(str(o2))
                infs.append(objinfo(str(o2)))
            if all(i["code"] + i["rodata"] <= BANK_LIMIT for i in infs) or n >= 6:
                break
            n += 1
        for nm, o2, i2 in zip(names, objs, infs):
            banks.append({"name": nm, "objs": [o2], "size": i2["code"] + i2["rodata"], "units": [u]})
            info[nm] = i2
        print("split %s (%d bytes) into %d parts: %s" % (u, size, len(names), ", ".join(str(i["code"] + i["rodata"]) for i in infs)))
    for label, parts in rb_parts.items():
        minfo = {"code": 0, "rodata": 0, "exports": set(), "imports": set(), "funcs": {}}
        for nm, o2, i2, u in parts:
            minfo["code"] += i2["code"]
            minfo["rodata"] += i2["rodata"]
            minfo["exports"] |= i2["exports"]
            minfo["imports"] |= i2["imports"]
            minfo["funcs"].update(i2["funcs"])
        minfo["imports"] -= minfo["exports"]
        size = minfo["code"] + minfo["rodata"]
        print("  %-8s code %5d rodata %4d in %2d objects%s" % (label, minfo["code"], minfo["rodata"], len(parts), "  OVER %d" % BANK_LIMIT if size > BANK_LIMIT else ""))
        if size > BANK_LIMIT:
            rb_over.append(label)
        banks.append({"name": label, "objs": [o2 for _, o2, _, _ in parts], "size": size, "units": sorted({u for *_, u in parts})})
        info[label] = minfo
    if rb_over:
        raise SystemExit("banks over the limit %d: %s (run tools/rebank.py again, with a lower --limit)" % (BANK_LIMIT, " ".join(rb_over)))
    if RB:
        print("routine banks (data/routine_banks.json): %d banks from %d routines" % (len(rb_parts), len(RB)))
    # the runtime bank
    robjs = []
    rincs = [str(here / "shim"), str(inc), str(here / "src/engine")]
    for stem in RTL_BANK:
        o2 = obj / (stem + ".o")
        compile_c(str(here / "src/game" / (stem + ".c")), str(o2), rincs)
        robjs.append(str(o2))
    rinfo = {"code": 0, "rodata": 0, "exports": set(), "imports": set(), "funcs": {}}
    for o2 in robjs:
        i2 = objinfo(o2)
        rinfo["code"] += i2["code"]
        rinfo["rodata"] += i2["rodata"]
        rinfo["exports"] |= i2["exports"]
        rinfo["imports"] |= i2["imports"]
    rinfo["imports"] -= rinfo["exports"]
    banks.append({"name": "rtl", "objs": robjs, "size": rinfo["code"] + rinfo["rodata"], "units": ["rtl"]})
    info["rtl"] = rinfo
    # the sound driver (step 8.8): the generated driver (tools/mksnd.py) and its backend, one bank. The tune data is its rodata; the driver's variables are a
    # block in the mapped heap (snd.h), the interrupt's are in the engine's shared data (src/engine/snd.asm).
    sobjs = []
    sincs = [str(here / "shim"), str(inc), str(here / "src/snd")]
    for stem in ("snd_driver", "snd_core"):
        o2 = obj / (stem + ".o")
        compile_c(str(here / "src/snd" / (stem + ".c")), str(o2), sincs)
        sobjs.append(str(o2))
    sinfo = {"code": 0, "rodata": 0, "exports": set(), "imports": set(), "funcs": {}}
    for o2 in sobjs:
        i2 = objinfo(o2)
        sinfo["code"] += i2["code"]
        sinfo["rodata"] += i2["rodata"]
        sinfo["exports"] |= i2["exports"]
        sinfo["imports"] |= i2["imports"]
    sinfo["imports"] -= sinfo["exports"]
    if sinfo["code"] + sinfo["rodata"] > BANK_LIMIT:
        raise SystemExit("the sound bank is %d bytes, over the bank limit %d" % (sinfo["code"] + sinfo["rodata"], BANK_LIMIT))
    banks.append({"name": "snd", "objs": sobjs, "size": sinfo["code"] + sinfo["rodata"], "units": ["snd"]})
    info["snd"] = sinfo
    if RB and os.environ.get("RTLSND", "1") != "0":
        # the runtime and the sound driver are both used all the time (the driver three times a second): one bank, one slot of the pool, not two
        # (step 8.11); together they just fit with their entry tables (tools/rebank.py counts the pool without them)
        mi = {"code": rinfo["code"] + sinfo["code"], "rodata": rinfo["rodata"] + sinfo["rodata"], "exports": rinfo["exports"] | sinfo["exports"],
              "imports": (rinfo["imports"] | sinfo["imports"]) - (rinfo["exports"] | sinfo["exports"]), "funcs": {}}
        banks[:] = [b for b in banks if b["name"] not in ("rtl", "snd")]
        banks.append({"name": "rtlsnd", "objs": robjs + sobjs, "size": mi["code"] + mi["rodata"], "units": ["rtl", "snd"]})
        info.pop("rtl")
        info.pop("snd")
        info["rtlsnd"] = mi
    # the C files of src/game (the core: they are not units, so nothing above sees what they import) call these routines of banks
    info["corec"] = {"code": 0, "rodata": 0, "exports": set(), "imports": {"_snd_run"}, "funcs": {}}
    p2 = run(["lwasm", "--6809", "-fobj", "-o", str(obj / "proc_table.o"), str(out / "src/proc_table.asm")])
    if p2.returncode:
        raise SystemExit("lwasm failed on proc_table.asm: " + p2.stderr[:300])
    info["proc_table"] = objinfo(str(obj / "proc_table.o"))
    core.append("proc_table")
    # banks that are used together share one bank (step 8.9: data/bank_groups.json, made by tools/bankgroup.py from the bank logs of the sessions)
    for grp in ([] if RB else BANK_GROUPS):
        ms = [b for b in banks if b["name"] in grp]
        if len(ms) != len(grp):
            print("bank group %s: %s not found, skipped" % (grp, sorted(set(grp) - {b["name"] for b in ms})))
            continue
        size = sum(b["size"] for b in ms)
        if size > BANK_LIMIT:                # the code changed since the group was chosen: the group is skipped, `make bank-groups` chooses again from new logs
            print("bank group %s is %d bytes, over the limit %d: skipped" % (grp, size, BANK_LIMIT))
            continue
        merged = {"name": "_".join(b["name"] for b in ms), "objs": [o for b in ms for o in b["objs"]], "size": size,
                  "units": [u for b in ms for u in b["units"]]}
        minfo = {"code": 0, "rodata": 0, "exports": set(), "imports": set(), "funcs": {}}
        for b in ms:
            i2 = info.pop(b["name"])
            minfo["code"] += i2["code"]
            minfo["rodata"] += i2["rodata"]
            minfo["exports"] |= i2["exports"]
            minfo["imports"] |= i2["imports"]
            minfo["funcs"].update(i2["funcs"])
        minfo["imports"] -= minfo["exports"]
        info[merged["name"]] = minfo
        at = banks.index(ms[0])
        banks = [b for b in banks if b not in ms]
        banks.insert(at, merged)
    # who defines what
    defined = {}
    for b in banks:
        for nm in (b["name"],):
            for sym in info[nm]["exports"]:
                defined[sym] = ("bank", b["name"])
    for u in core:
        for sym in info[u]["exports"]:
            defined[sym] = ("core", u)
    # the routines of a bank that anybody outside it names
    entries = {b["name"]: [] for b in banks}
    seen = {}
    for who, inf in info.items():
        for sym in inf["imports"]:
            d = defined.get(sym)
            if d and d[0] == "bank" and d[1] != who:
                if sym not in seen:
                    seen[sym] = d[1]
                    entries[d[1]].append(sym)
    for k in entries:
        entries[k].sort()
    ids = {b["name"]: i + 1 for i, b in enumerate(banks)}
    asm = lambda src, o: run(["lwasm", "--6809", "-fobj", "-I" + str(here / "src/engine"), "-o", str(o), str(src)])
    # the resident stub of every far entry, the entry table at the head of every bank
    with open(out / "src/farstubs.asm", "w") as w:
        w.write("* generated by tools/mkgame.py: the resident stubs of the far entries\n        INCLUDE banks.inc\n        SECTION code\n        IMPORT  __farcall\n")
        # A bank with few entries: a stub is `ldx #entry` and a branch to the bank's common tail (`ldb #bank` / `jmp __farcall`),
        # 5 bytes (6 when the tail is out of short range). A bank with many: a stub is a `bsr` (2 bytes) to a tail that
        # takes the return address back off the stack and turns its distance from the first stub into the entry's address.
        for b in banks:
            syms = entries[b["name"]]
            k, bid = len(syms), ids[b["name"]]
            if k >= 8 and k <= 60:
                for i, sym in enumerate(syms):
                    w.write("        EXPORT  %s\n%s bsr     fcb%d\n" % (sym, sym, bid))
                w.write("fcb%d    puls    x\n        tfr     x,d\n        subd    #%s+2\n        pshs    d\n        lsra\n        rorb\n"
                        "        addd    ,s++\n        addd    #BANK_WINDOW\n        tfr     d,x\n        ldb     #%d\n        jmp     __farcall\n"
                        % (bid, syms[0], bid))
                continue
            for i, sym in enumerate(syms):
                far = ((k - i) * 6) + 2 > 120                       # worst case distance to the tail
                w.write("        EXPORT  %s\n%s ldx     #BANK_WINDOW+BANK_ENTRY_SIZE*%d\n        %s    fcb%d\n" %
                        (sym, sym, i, "lbra" if far else "bra ", bid))
            if k:
                w.write("fcb%d    ldb     #%d\n        jmp     __farcall\n" % (bid, bid))
        w.write("        ENDSECTION\n")
    for b in banks:
        with open(out / "src" / (b["name"] + "_entries.asm"), "w") as w:
            w.write("* generated by tools/mkgame.py: the JMP table at the head of bank %d (%s)\n        SECTION entries\n" % (ids[b["name"]], b["name"]))
            for sym in entries[b["name"]]:
                w.write("        IMPORT  %s\n" % sym)
            for sym in entries[b["name"]]:
                w.write("        jmp     %s\n" % sym)
            w.write("        ENDSECTION\n")
    # the routines the engine provides: a stub that stops the program and says which one was asked for, until it is written
    with open(out / "src/engine_stubs.asm", "w") as w:
        w.write("* generated by tools/mkgame.py: the engine's routines, not written yet\n        INCLUDE mailbox.inc\n        SECTION code\n")
        w.write("        IMPORT  __engcall\n")
        for sym in engine_api:
            w.write("        EXPORT  %s\n" % stub_sym(sym))
        for i, sym in enumerate(engine_api):
            w.write("%s ldb     #%d\n        bra     et%d\n" % (stub_sym(sym), i + 1, i // 24))
            if i % 24 == 23 or i == len(engine_api) - 1:             # a tail every 24 stubs, within short branch range
                w.write("et%d     jmp     __engcall\n" % (i // 24))
        w.write("        ENDSECTION\n")
    (out / "engine_names.txt").write_text("\n".join("%d %s" % (i + 1, n) for i, n in enumerate(engine_api)) + "\n")
    # the init parts of the replaced units do nothing here (the engine sets itself up); res08's is written by hand
    with open(out / "src/init_stubs.asm", "w") as w:
        w.write("* generated by tools/mkgame.py: the initialisation parts of the units the engine replaced\n        SECTION code\n")
        for u in ENGINE_UNITS:
            if u != "res08":                                # the init of res08 is src/game/platform.c
                w.write("        EXPORT  _init_%s\n_init_%s rts\n" % (u.upper(), u.upper()))
        w.write("        ENDSECTION\n")
    # helpers of CMOC's library that banks use: pulled into the core, which the banks then call by address
    stubbed = {stub_sym(n) for n in engine_api} | {sym for v in entries.values() for sym in v}
    lib = set()
    for who, inf in info.items():
        for sym in inf["imports"]:
            if sym not in defined and sym not in stubbed and not sym.startswith("_init_"):
                lib.add(sym)
    lib = sorted(lib - {"_main"})
    with open(out / "src/libpull.asm", "w") as w:
        w.write("* generated by tools/mkgame.py: the library helpers the banks need, referenced so that the core carries them\n        SECTION code\n")
        for sym in lib:
            w.write("        IMPORT  %s\n" % sym)
        w.write("libpull\n")
        for sym in lib:
            w.write("        FDB     %s\n" % sym)
        w.write("        ENDSECTION\n")
    objs_asm = []
    for nm in ("farstubs", "engine_stubs", "init_stubs", "libpull"):
        r = asm(out / "src" / (nm + ".asm"), obj / (nm + ".o"))
        if r.returncode:
            raise SystemExit("lwasm %s: %s" % (nm, r.stderr[:400]))
    for b in banks:
        r = asm(out / "src" / (b["name"] + "_entries.asm"), obj / (b["name"] + "_entries.o"))
        if r.returncode:
            raise SystemExit("lwasm %s: %s" % (b["name"], r.stderr[:400]))
    (out / "banks.json").write_text(json.dumps({
        "banks": [{"name": b["name"], "id": ids[b["name"]], "objs": b["objs"], "entries": entries[b["name"]], "size": b["size"]} for b in banks],
        "core": core, "engine_api": engine_api}, indent=1))
    tot = sum(b["size"] for b in banks)
    print("hoisted: %(uses)d uses of FPB are %(calls)d calls; %(byref)d calls of vm_bp take the pointer by reference" % HOIST_STATS)
    if NARROWING is not None:
        print("narrowed: %(params)d parameters, %(locals)d locals, %(results)d results as 16 bit handles; %(kept)d kept four bytes; %(lowword)d FPB of a 32 bit value read by its low word; %(cmp16)d 32 bit compares made 16 bit" % dict(NARROWING.stats, lowword=NARROWING.stats.get("lowword", 0), cmp16=NARROWING.stats.get("cmp16", 0)))
    print("%d banks (%d bytes), core units %s; %d far entries; %d engine routines" %
          (len(banks), tot, " ".join(core), sum(len(v) for v in entries.values()), len(engine_api)))
    for b in banks:
        print("  %2d %-10s %6d bytes  %3d entries" % (ids[b["name"]], b["name"], b["size"], len(entries[b["name"]])))
    if "--link" in argv:
        return link_all(out, here, banks, ids, info, core, entries)
    return 0


ENGINE_C = ["api", "gameboot", "vol", "img", "dax", "gfx", "rsdos", "mailbox", "flop"]
ENGINE_ASM = ["boot", "mmu", "disk", "irq", "snd", "kernels", "rle", "engcall", "apitab", "nobanks", "sdc"]
# the IDE build (step 8.12, docs/PHASE-8.12.md, `make ide`): the engine has no room for three media, so the card's driver takes the place of the disks' and the SDC's.
# IDE_LBA_BASE (the card sector of the image's sector 0) and IDE_ADDR (the interface's base address) come from the Makefile
IDE = os.environ.get("IDE") == "1"
if IDE:
    ENGINE_C = [("ide" if c == "flop" else c) for c in ENGINE_C]
    ENGINE_ASM = [("ide_xfer" if a == "sdc" else a) for a in ENGINE_ASM]


def build_engine(out, here):
    """The engine's program (POOL.BIN, task 1): the engine objects, the table of the routines the game calls (api_tab.c,
    from engine_names.txt and the api_ functions of api.c) and gameboot.c's main. Its map gives the core the addresses of
    the shared section ($0600..$097D: the interrupt handler, the keyboard, __engcall, the bank table) as constants."""
    eobj = out / "eobj"
    eobj.mkdir(exist_ok=True)
    names = [l.split()[1] for l in (out / "engine_names.txt").read_text().split("\n") if l.strip()]
    have = set(re.findall(r"^\w[\w ]*\bapi_(\w+)\(", (here / "src/engine/api.c").read_text(), re.M))
    with open(out / "src/api_tab.c", "w") as w:
        w.write("/* generated by tools/mkgame.py: routine number -> api_ function (0 is the bank loader) */\nvoid api_bankload(void);\nvoid api_unimpl(void);\n")
        for n in names:
            if n in have:
                w.write("void api_%s(void);\n" % n)
        w.write("void (*api_tab[%d])(void) = {\n  api_bankload,\n" % (len(names) + 1))
        for n in names:
            w.write("  api_%s,\n" % (n if n in have else "unimpl"))
        w.write("};\n")
    objs = []
    ide_defs = []
    if IDE:
        lba = int(os.environ["IDE_LBA_BASE"])
        addr = int(os.environ.get("IDE_ADDR", "65360"))
        (out / "src").mkdir(exist_ok=True)
        (out / "src/ide_cfg.h").write_text("/* generated by tools/mkgame.py (IDE=1) from the Makefile's IDE_* variables */\n#define IDE_LBA_BASE %dUL\n#define IDE_ADDR 0x%04X\n" % (lba, addr))
        ide_defs = ["-DIDE_ADDR=%d" % addr] + (["-DIDE_SLOW=1"] if os.environ.get("IDE_SLOW") == "1" else [])
    ecinc = [str(here / "src/engine")] + ([str(out / "src")] if IDE else [])
    for c in ENGINE_C:
        compile_c(str(here / "src/engine" / (c + ".c")), str(eobj / (c + ".o")), ecinc)
        objs.append(str(eobj / (c + ".o")))
    compile_c(str(out / "src/api_tab.c"), str(eobj / "api_tab.o"), [str(here / "src/engine")])
    objs.append(str(eobj / "api_tab.o"))
    for a in ENGINE_ASM:
        r = run(["lwasm", "--6809", "-fobj"] + (ide_defs if a == "ide_xfer" else []) + ["-I" + str(here / "src/engine"), "-o", str(eobj / (a + ".o")), str(here / "src/engine" / (a + ".asm"))])
        if r.returncode:
            raise SystemExit("lwasm %s: %s" % (a, r.stderr[:400]))
        objs.append(str(eobj / (a + ".o")))
    libs = ["-L/usr/local/share/cmoc/lib", "-lcmoc-crt-void", "-lcmoc-std-void"]
    r = run(["lwlink", "--format=decb", "--script=" + str(here / "src/engine/core.link"), "--map=" + str(out / "pool.map"),
             "-o", str(out / "POOL.BIN")] + objs + libs)
    if r.returncode:
        raise SystemExit("lwlink engine: " + (r.stderr + r.stdout)[:800])
    strip_low_records(out / "POOL.BIN", splash=True)
    if IDE:                                               # the splash says what the storage is (the IDE driver adds the device and the width when it runs, ide.c)
        (out / "POOL.BIN").write_bytes(with_storage((out / "POOL.BIN").read_bytes(), "STORAGE: IDE, COMPACTFLASH"))
    text = (out / "pool.map").read_text()
    sec = [(m.group(1), int(m.group(3), 16), int(m.group(4), 16)) for m in
           re.finditer(r"^Section: (\S+) \((.*?)\) load at ([0-9A-Fa-f]+), length ([0-9A-Fa-f]+)", text, re.M)]
    end = max(a + n for nm, a, n in sec if a >= 0x2000 and nm not in ("hibss", "dskbss"))
    print("engine: %d routines of the game (%d written), ends at $%04X (%d bytes from $2000)" %
          (len(names), len(have & set(names)), end, end - 0x2000))
    if end > 0x7C90:
        raise SystemExit("the engine ends at $%04X, past the image of the shared data at $7C90" % end)
    sys.path.insert(0, str(here / "tools"))
    import symexport
    syms = symexport.read_map(str(out / "pool.map"))
    with open(obj_dir(out) / "engsyms.asm", "w") as f:
        f.write("* generated by tools/mkgame.py from pool.map: the engine's shared symbols (slot 0, both tasks see them)\n        SECTION _constants,constant\n")
        for n in sorted(syms):
            if n.startswith("_") and (0x0600 <= syms[n] < 0x0A00 or 0x1D80 <= syms[n] < 0x1F80):
                f.write("%s\tEQU\t$%04X\n\tEXPORT\t%s\n" % (n, syms[n], n))
        f.write("        ENDSECTION\n")
    r = run(["lwasm", "--6809", "-fobj", "-o", str(obj_dir(out) / "engsyms.o"), str(obj_dir(out) / "engsyms.asm")])
    if r.returncode:
        raise SystemExit("lwasm engsyms: " + r.stderr[:400])


from stripbin import strip_low_records, with_storage  # noqa: E402


def obj_dir(out):
    return out / "obj"


def link_all(out, here, banks, ids, info, core, entries):
    """core.bin and the bank images. The core's undefined symbols that are not written yet become stubs that stop the program
    (build/game/missing.txt lists them: that list is the work left)."""
    obj, src = out / "obj", out / "src"
    build_engine(out, here)
    r = run(["lwasm", "--6809", "-fobj", "-DGAME=1", "-I" + str(here / "src/engine"), "-o", str(obj / "farcallg.o"), str(here / "src/engine/farcall.asm")])
    if r.returncode:
        raise SystemExit("lwasm farcallg: " + r.stderr[:400])
    base = [obj / "farcallg.o", obj / "engsyms.o"]          # (the engine's shared symbols come from the engine's map)
    (obj / "rtl").mkdir(exist_ok=True)
    for stale in (obj / "rtl").glob("*.o"):
        stale.unlink()
    incs = [str(here / "shim"), str(out / "inc"), str(here / "src/engine")]
    for c in sorted((here / "src/game").glob("*.c")):          # the runtime and the platform layer of the CoCo
        if c.stem in RTL_BANK:
            continue                                            # in the runtime bank (below)
        compile_c(str(c), str(obj / "rtl" / (c.stem + ".o")), incs)
    for a in sorted((here / "src/game").glob("*.asm")):
        r = run(["lwasm", "--6809", "-fobj", "-I" + str(here / "src/engine"), "-o", str(obj / "rtl" / (a.stem + ".o")), str(a)])
        if r.returncode:
            raise SystemExit("lwasm %s: %s" % (a, r.stderr[:400]))
    rtl = sorted((obj / "rtl").glob("*.o"))
    libs = ["-L/usr/local/share/cmoc/lib", "-lcmoc-crt-void", "-lcmoc-std-void"]
    cobjs = [str(o) for o in base] + [str(obj / (n + ".o")) for n in ("farstubs", "engine_stubs", "init_stubs", "libpull")] + \
            [str(obj / (u + ".o")) for u in core] + [str(o) for o in rtl]
    missing = []
    for attempt in range(4):
        extra = []
        if missing:
            with open(src / "missing.asm", "w") as w:
                w.write("* generated by tools/mkgame.py: symbols nothing defines yet\n        INCLUDE mailbox.inc\n        SECTION code\n")
                for i, sym in enumerate(missing):
                    w.write("        EXPORT  %s\n%s ldd     #%d\n        lbra    __missing\n" % (sym, sym, 0x100 + i))
                w.write("__missing std   MB_BASE+$3C\n        lda     #2\n        sta     MB_STATUS\n        orcc    #$50\n@stop   bra     @stop\n        ENDSECTION\n")
            r = run(["lwasm", "--6809", "-fobj", "-I" + str(here / "src/engine"), "-o", str(obj / "missing.o"), str(src / "missing.asm")])
            if r.returncode:
                raise SystemExit("lwasm missing: " + r.stderr[:400])
            extra = [str(obj / "missing.o")]
            (out / "missing.txt").write_text("\n".join("%d %s" % (0x100 + i, m) for i, m in enumerate(missing)) + "\n")
        r = run(["lwlink", "--format=decb", "--script=" + str(here / "src/engine/gamecore.link"), "--map=" + str(out / "core.map"),
                 "-o", str(out / "core.bin")] + cobjs + extra + libs)
        if r.returncode == 0:
            break
        und = sorted(set(re.findall(r"External symbol (\S+) not found", r.stderr + r.stdout)))
        if not und:
            raise SystemExit("lwlink core: " + (r.stderr + r.stdout)[:800])
        missing = sorted(set(missing) | set(und))
    else:
        raise SystemExit("lwlink core: still failing: " + (r.stderr + r.stdout)[:800])
    top = max((int(m.group(2), 16) + int(m.group(3), 16) for m in
               re.finditer(r"^Section: (\S+) \((.*?)\) load at ([0-9A-Fa-f]+), length ([0-9A-Fa-f]+)", (out / "core.map").read_text(), re.M)
               if False), default=0)
    sec = [(m.group(1), int(m.group(3), 16), int(m.group(4), 16)) for m in
           re.finditer(r"^Section: (\S+) \((.*?)\) load at ([0-9A-Fa-f]+), length ([0-9A-Fa-f]+)", (out / "core.map").read_text(), re.M)]
    end = max(a + n for _, a, n in sec)
    if not missing:
        (out / "missing.txt").unlink(missing_ok=True)       # (play.lua names a stopped game's missing symbol from it)
    print("core: ends at $%04X (%d bytes from $2000); %d symbols still missing" % (end, end - 0x2000, len(missing)))
    if end > 0x4E80:
        raise SystemExit("the core ends at $%04X, past the heap tables at $4E80 (src/game/coco_map.h)" % end)
    for m in missing:
        print("   missing", m)
    # the banks
    sym = here / "tools/symexport.py"
    for b in banks:
        n = b["name"]
        objs = [str(obj / (n + "_entries.o"))] + b["objs"]
        r = run(["python3", str(sym), str(out / "core.map"), str(src / (n + "_syms.asm"))] + objs)
        if r.returncode:
            raise SystemExit("symexport %s: %s" % (n, r.stderr[:600]))
        r = run(["lwasm", "--6809", "-fobj", "-o", str(obj / (n + "_syms.o")), str(src / (n + "_syms.asm"))])
        if r.returncode:
            raise SystemExit("lwasm syms %s: %s" % (n, r.stderr[:300]))
        r = run(["lwlink", "--format=raw", "--script=" + str(here / "src/engine/bank.link"), "--map=" + str(out / (n + ".map")),
                 "-o", str(out / (n + ".raw"))] + objs + [str(obj / (n + "_syms.o"))])
        if r.returncode:
            raise SystemExit("lwlink bank %s: %s" % (n, (r.stderr + r.stdout)[:600]))
        r = run(["python3", str(here / "tools/bankcheck.py"), str(out / (n + ".map"))])
        if r.returncode:
            raise SystemExit(r.stderr or r.stdout)
    print("%d banks linked" % len(banks))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
