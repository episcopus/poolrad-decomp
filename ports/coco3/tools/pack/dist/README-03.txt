03-coco-sdc: one file on the SD card
=====================================

What this is
  POOL.DSK, one file of 1.6 MB: a bootable 35 track disk at its start (it holds POOL.BIN) and the whole game behind it. The game reads its data through the CoCo SDC's own commands, so there is nothing to swap.

You need
  A CoCo 3 with 512 KB and a CoCo SDC (Darren Atkinson's SD card interface) with its SDC-DOS.

Playing it
  1. Copy POOL.DSK to the SD card.
  2. On the CoCo, mount it as drive 0:   DRIVE 0,"POOL.DSK"
     To have it mounted at every start instead, put the line   0=POOL.DSK   in a file named STARTUP.CFG at the top of the card. STARTUP.CFG.example in this folder is that
     file; copy it only if the card has no STARTUP.CFG of its own (it would replace yours), otherwise add its line to yours.
  3. Start the game. POOL.DSK holds an AUTOEXEC.BAS, so a Disk BASIC that runs one at start-up loads the game by itself. If yours does not, type:
     LOADM"POOL":EXEC     and press ENTER.
  The game loads in about a minute and plays without disk prompts. Saved games are written into POOL.DSK itself: keep a copy to start over.

Playing it on VCC
  VCC 2.1.9.3 for Windows loads the game, plays it and saves it. There the SD card is a folder on the PC, and nothing is mounted until you say so:
  1. Put the CoCo SDC cartridge in a slot of the Multi-Pak (MPI), set the Multi-Pak's switch to that slot, and give the machine 512 KB.
  2. In the SDC's configuration (SDC Config), choose a folder as the SD card, and copy POOL.DSK into it.
  3. Copy STARTUP.CFG.example into the same folder as STARTUP.CFG (if the folder has a STARTUP.CFG, add its line to it instead). Without it drive 0 is
     empty and nothing loads.
  4. Start VCC (or restart it, if it was running): the SDC mounts POOL.DSK as drive 0, its AUTOEXEC.BAS runs and the game loads by itself.

Known limits
  The SDC driver was written from the SDC User Guide and proven against a model of the registers in MAME, not (yet) a report from every hardware version. If the game stops on boot with an error text, send the text.
  VCC simulates the SDC, but not everything of it. This build is proven on VCC 2.1.9.3 for Windows (loading and saving) and reported to start on VCC for Android. If it does not start on another VCC, send what the screen says, or use the XRoar or MAME builds.
