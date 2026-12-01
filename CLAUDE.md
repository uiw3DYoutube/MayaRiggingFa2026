# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Overview

Autodesk Maya rigging tools written in Python 3.12 + PySide6. Code only runs inside Maya — there is no build system, test suite, or linter configured.

## Running / installing

- **Install into Maya:** drag `install.mel` into the Maya viewport (or `source` it). It adds a shelf button per tool to the currently selected shelf via `AddPluginToShelf("<scriptName>", "<label>")`. To register a new tool, add another `AddPluginToShelf` call at the bottom of `install.mel`; an icon at `assets/icons/<scriptName>.png` is picked up automatically (falls back to `pythonFamily.png`).
- **How a tool runs:** the shelf button appends `src/` to `sys.path` and then `exec(open(".../src/mayaRiggingTools/tools/<scriptName>.py").read())`. So each tool file is a script, not just a module — it must end by instantiating and `.show()`-ing its widget (e.g. `LimbRiggerWidget().show()`).
- **Hot reload:** because tools are `exec`'d each click but `mayaRiggingTools.core.*` is imported normally, edits to core modules won't take effect without reloading. Tools call `importlib.reload(...)` on core modules at the top for this reason; keep that pattern when adding imports from core.
- **Editor setup:** `vendor/mayaSDK/` contains stub/copies of `maya`, `pymel`, `PySide6`, etc. for autocomplete only — they are not runtime dependencies. `.env` sets `PYTHONPATH=./src;./vendor/mayaSDK` (used by VS Code via `python.terminal.useEnvFile`). Don't edit anything under `vendor/`.

## Architecture

- `src/mayaRiggingTools/core/mayaWidget.py` — `QMayaWidget`, the base class for every tool window. It parents to Maya's main window (via `MQtUtil.mainWindow()` + `shiboken6.wrapInstance`) and enforces a single instance: on construction it deletes any existing child widget whose objectName equals `GetWidgetHash()`. **Each tool subclass must override `GetWidgetHash()` with its own unique string**, otherwise tools will close each other.
- `src/mayaRiggingTools/core/mayaUtilities.py` — shared `maya.cmds` helpers: controller creation (FK circle, IK box, plus-shaped curves built via `mel.eval` curve commands, scaled then frozen), parent lookup, and world-space position get/set as `maya.OpenMaya.MVector`.
- `src/mayaRiggingTools/tools/<tool>.py` — one file per tool, split into a logic class (e.g. `LimbRigger`) and a UI class (e.g. `LimbRiggerWidget(QMayaWidget)`). Validation errors are raised as a tool-specific exception (`LimbRiggerException`) and surfaced by the UI with `QMessageBox.critical`.

### Limb Rigger (`tools/limbRigger.py`)

User selects root → mid → end joints of a chain (validated as a 3-joint parent chain) and enters a name base. `RigLimb()` builds:
- FK: `ac_fk_<jnt>` circle controls in `_grp` offset groups, orient-constrained to joints and parented into a hierarchy.
- IK: `ikRPsolver` handle `ikHandle_<nameBase>` parented under an `ac_ik_<endJnt>` box; a pole-vector locator `ac_ik_<midJnt>` placed along the solver's default pole vector at limb-length distance.
- IK/FK switch: `<nameBase>_ikfk_blend` plus control with a locked transform and an `ikfk_blend` (0–1) attribute that drives `ikBlend`, control visibilities, and end-joint orient-constraint weights through `mc.expression`.
- Everything is grouped under `<nameBase>_rig_grp`.

Naming conventions: controls prefixed `ac_fk_` / `ac_ik_`, offset groups suffixed `_grp`. Code style uses PascalCase for functions/methods and camelCase for variables.
