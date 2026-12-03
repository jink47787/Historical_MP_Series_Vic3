---
name: vanilla-update
description: Procedure for bringing a new vanilla Victoria 3 version into HMPS (three-way merge with cards, worker agents per batch, coordinator review, apply, test). Use when vanilla updates, when the user asks to update the mod to a new game version, or when working on a vanilla-update batch.
---

# Vanilla update procedure (HMPS)

A new vanilla version lands in the repo's `basegame-ver/`. For every HMPS override of a vanilla file or object that changed, bring the new vanilla code over without breaking the HMPS change.

## Setup (anyone can run this)
- The repo must be cloned as the game's mod folder, `Documents/Paradox Interactive/Victoria 3/mod`, so that `Historical MP Series/` loads as a local mod. The tool reads the game's `../logs/` and writes its work files to `../HMPS_backups/`, both relative to the repo root.
- Python 3.9 or newer (standard library only), git, and `tar` (Git for Windows has it). Below, `VU` means `py -3 .claude/skills/vanilla-update/vu.py` on Windows (`python3 ...` elsewhere), run from the repo root. `VU -h` lists the commands. Relative paths are read from the repo root.
- Kit for version X: `../HMPS_backups/vanilla_update_kits/X/` holds `cards/<batch>/`, `tracker.md` (the board), `hmps_only.md`, `sweep.md` and, at the end, `changes.md`. Set the environment variable `HMPS_VU_KIT` to keep kits somewhere else, and `HMPS_REPO` to work on another checkout.
- Also in `../HMPS_backups/`: the old vanilla copy (`vanilla_OLD/`), staged data (`vanilla_update_X/`: items.json, applied.json, preview/) and saved error logs.
- Worker rules: `worker.md` next to this file. Log checker: `.claude/agents/vic3-log-checker.md`.
- The maintainer's drift audit (outside the repo) imports `vu.py`: keep the tool's function names.

## Definitions (the user's)
- **Interferes:** the code changes but the effect of the HMPS change does not (for example a modifier was renamed). Bring the vanilla change over and keep the HMPS effect.
- **Conflicts:** bringing the vanilla change over changes the effect of the HMPS change. Find the HMPS intent in its git commits, then ask the user. Nothing that conflicts is applied without the user's decision.
- Original HMPS files with no vanilla equivalent are not merged (listed in `hmps_only.md`), but `docs` and `sweep` check the names and keys they use.

## Who does what

| Work | Who |
|---|---|
| Find overrides, three-way merge, write cards, apply, safety checks | `VU` |
| Code batches | one worker agent per batch (sonnet), following `worker.md` |
| `loc` batches | the same, with `model: haiku` |
| `coordinator`, `docs-references`, `unsure` cards, sweep rows, sample audit, conflict list, apply | the main session |
| Conflict decisions, OK to write mod files, commits and pushes | the user |

## Standing rules
- No mod file changes without the user's OK: `apply --write`, each "At apply" hand step and each log fix. Once the user OKs a set of changes, make all of them without asking again.
- Commits and pushes only when the user says. `basegame-ver/` goes in as one commit of its own.
- Mod files are UTF-8 with BOM and CRLF. Keep both on every edit: use Python byte edits, not sed (sed strips CRLF).
- Bringing a vanilla file or block into `Historical MP Series/` that HMPS did not have before (step 1.7, or a new override file at apply): copy it verbatim from `basegame-ver/` to its final path and name, commit that untouched copy alone first (`Bring over vanilla <file> (unchanged)`), then make the HMPS edits. This keeps every HMPS change a clean diff against the vanilla it started from. This baseline commit needs no separate OK.
- No GUI work unless the user asks for it explicitly: never start the `gui` batch or fill its cards on your own (tracker Status: `skipped by user`). If the user asks, do only what they asked for.
- Starting history (`common/history/`) is edited by hand and last, after every other change, and only with the user's explicit OK.
- On long stretches (batches, worker replies), give one short progress line after each step: done / running / left.
- Touching edits (HMPS and vanilla changed neighbouring lines) stay conflict cards. Auto-merging them was tried on 1.15.2 and rejected: it turned 90 conflicts into wrong RESULTs (vanilla lines outside HMPS wrappers, broken braces).

## Big or small update
- **Big update** (a new major version such as 1.16, or about 30 cards or more): run the full checklist below. Nothing in it is optional.
- **Small update** (a patch such as 1.15.1 under about 30 cards, or any patch the user asks to run this way; 1.15.2 ran this way at the user's request with 198 cards, 71 of them `vanilla_history_change`): run the same checklist with these changes.
  - 1.3 Regenerating the script_docs logs is optional. A patch rarely removes keys, and step 1.6 `sweep` still catches keys vanilla stopped using. Skip 1.5 `docs` with it. Regenerate them if the patch notes mention script changes. (`git log -1 -- docs` shows which version they come from.)
  - 2 The main session fills every card itself by the rules in `worker.md`. No workers.
  - 3.4 No sample audit.
  - 5.3 Leave `supported_game_version` as it is if it already ends in `.*` (for example `1.15.*` covers 1.15.1).
  - Everything else stays, including the baseline log, the sweep, the conflict message, the dry run, the test games and the log check.

## Checklist

Replace OLD and NEW with the versions (for example 1.15.2 and 1.16). Use the full number with the patch (1.15.1, not 1.15): the kit folder is named after NEW, and a folder that already exists belongs to an earlier update and is never reused. Tick the steps off in the tracker's Coordinator state section, with dates, so a new session can pick up.

### 0. Baseline log
1. `../HMPS_backups/error_OLD.log` is saved at the end of the previous update (step 5.2). If it is missing, copy `../logs/error.log` from a run on OLD before the game is started on NEW. If it is too late, the game keeps the last five runs as `error.1.log` to `error.5.log`; pick one from before the update. Steam cannot roll the game back to OLD.

### 1. Prepare
1. The user first commits all open HMPS work, so `git status` shows no changed mod files: the update's diff is then only the update, and git can undo it. Then the user puts the NEW game files in `basegame-ver/` as one commit. The commit before it is OLD.
2. Old vanilla from git (Steam replaces the game files): `mkdir ../HMPS_backups/vanilla_OLD`, then `git archive <OLD commit> basegame-ver | tar -x -C ../HMPS_backups/vanilla_OLD`. Git does not track `gfx/`, so text files there get `no_base` cards.
3. Regenerate the script_docs logs on NEW (console `script_docs`) into `docs/`; the user commits them.
4. `VU manifest --old ../HMPS_backups/vanilla_OLD/basegame-ver --new basegame-ver --old-ver OLD --ver NEW`. It writes the cards (including `vanilla_history_change` cards for vanilla history files HMPS layers its own history on) and the tracker.
5. `VU docs --ver NEW --docs-old <the docs update commit>^` (the `^` means the commit before it): removed effects, triggers and modifiers HMPS uses (batch `docs-references`).
6. `VU sweep --ver NEW --old ../HMPS_backups/vanilla_OLD/basegame-ver`: keys the game stopped using that HMPS still uses (fields, removed on_actions, scripted triggers and effects, doc keys). Read `sweep.md`. Each real break (for example 1.15's new JE `outcome` format or the removed `double_sided_bad`) is either a few hand fixes listed under "At apply" or, if many HMPS files use it, `format_change` cards in a `format-N` batch.
7. Look for new vanilla objects HMPS should cover. Examples from 1.15: new cultures with no HMPS secondary-culture entries, new copies of objects HMPS changed (the seven `_tsarpoints` decrees, which got the HMPS decree changes by hand), and states vanilla split (Tula and Kostroma got no HMPS quarry or hardwood caps). Grep the new names against HMPS lists; ask the user per group.
8. Read the tracker's info lists (rebased files, removed files, binary files).

Never rerun `manifest` once any card has a decision (it refuses). If HMPS files change during the update, `apply` holds the changed items; merge those few by hand.

### 2. Batches
Small update: the main session fills every card itself by the rules in `worker.md` and skips steps 2.1 to 2.3.

1. Start the workers right away, several at once, without asking (user's rule). Agent tool, `subagent_type: general-purpose`, `model: sonnet` (`haiku` for `loc` batches), prompt: "Read `<repo>/.claude/skills/vanilla-update/worker.md` and follow it. Version NEW, batch <batch>, card folder `<kit>/cards/<batch>/`." with both paths absolute. Never start the `gui` batch unless the user asks for GUI work.
2. Workers edit files outside the repo; if permission prompts get in the way, the user can add the kit folder as a session folder.
3. Check each reply and `VU status --ver NEW --batch <batch>`; set the batch's Status in the tracker to `done`.

### 3. Review (coordinator)
1. `VU status --ver NEW`: decision counts per batch and every flagged card.
2. Do the `coordinator` and `docs-references` batches, every `unsure` card and the sweep rows yourself. Set many like cards at once with `VU decide --ver NEW C0100-C0120 --decision keep --reason "..." [--result new|hmps|base|empty|FILE]`.
3. `vanilla_history_change` cards: apply ignores them. Any HMPS history change they need is a hand edit, made last and only with the user's explicit OK (see Standing rules).
4. Audit: `VU sample --ver NEW --pct 10`. Recheck each card. If one is wrong, redo its whole batch; one wrong card means the agent misread a rule.
5. Conflicts: one message to the user, with everything needed to decide in it (user's rule):
   - Say first whether vanilla changed the part HMPS touched. Do not ask about interferes cards (vanilla only moved the code: carry HMPS over) or about lines HMPS never changed (they take vanilla).
   - Per card: id, object, the HMPS intent with its commit, and a small table of the real data in BASE, HMPS and NEW (the actual lists, triggers and values, not one-line summaries).
   - Options A / B (C), each with what it comes out to (net values or other effect), then your pick and why.
   - After the answer, `decide` them as `approved` with the chosen RESULT. Only the coordinator sets `approved`. Record each answer with its date under Coordinator state.

### 4. Apply (after the user's OK)
1. Dry run: `VU apply --ver NEW`. It lists held cards and problems, prints a "Check by hand" list (HMPS lines missing from a result, by card) and writes a preview to `../HMPS_backups/vanilla_update_NEW/preview/`. Review with `git diff --no-index "Historical MP Series/<file>" "<preview>/<file>"`.
2. Every "Check by hand" line is either a deliberate drop (say so in the card's REASON) or a hand step: write it under "At apply (by hand)" in the tracker. This happens when the merge lines a block up wrongly (three cards in 1.15).
3. To delete a file, set the card's RESULT to `(delete file)`. `(empty)` only empties an object.
4. With the user's OK: `VU apply --ver NEW --write`. It writes only items whose cards are all ready (port, interferes, keep, approved), keeps BOM and line endings, checks braces and loc syntax, and records what it applied, so it can be rerun as more cards are decided.
5. Do the "At apply" steps (Python byte edits that keep BOM and CRLF). A new HMPS file with the same path as a vanilla file is an override, so later updates merge it on their own.

### 5. Finish
1. The game must be on NEW. The user starts two new games with the mod and closes the game: one with every HMPS game rule (`common/game_rules/HMPS_game_rules.txt`, shown with the "HMPS:" prefix) on its default, one with each of them flipped from its default. Code behind a rule only runs, and only logs errors, when the rule is on. Both games can be in one launch. For a small update, if `git diff` shows no changed file that checks `has_game_rule` for an HMPS rule, one game on defaults is enough.
2. `VU logdiff --before error_OLD.log` writes the error lines that are new since the update to `<kit root>/logdiff.txt`. Give it to the `vic3-log-checker` agent (if Claude was started outside the repo and that agent is not loaded, use a general-purpose agent told to follow `.claude/agents/vic3-log-checker.md`). Fix what HMPS caused, with the user's OK per change. The game seems to cut `error.log` off at about 512 KB (inferred from file sizes, 2026-11-11), so errors past that point are in neither log and `logdiff` cannot see them. After the last test run, copy `../logs/error.log` to `../HMPS_backups/error_NEW.log`: it is the baseline for the next update.
3. Set `supported_game_version` in `Historical MP Series/.metadata/metadata.json`.
4. Changelog: only if the user asks for it. Then one entry for the whole update (the maintainer has a changelog agent for this).
5. `VU changes --ver NEW` writes `changes.md`, every card in one table (the lasting record).
6. Maintainer only: rerun the drift audit (it finds overrides still holding text from an older vanilla). Others skip this step.
7. Start a new session for the tracker's Follow-ups (in-game tests, revisits, old HMPS bugs found on the way), with every item written out in its brief. They are not update work.
8. The user commits and pushes.
9. Clean up: delete `../HMPS_backups/vanilla_OLD`, `../HMPS_backups/vanilla_update_NEW`, `../HMPS_backups/error_OLD.log` (keep `error_NEW.log`), and the kit's `cards/` and other files except `changes.md`. Delete one-off scripts in the session scratchpad. If something in this checklist was missing or wrong, fix this file, `worker.md` and `vu.py` now, while it is fresh, and have the user commit them.
