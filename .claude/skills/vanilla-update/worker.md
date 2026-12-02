# Vanilla update worker: fill one batch of cards

You fill the cards in one batch folder; the prompt gives the version, the batch and the folder's absolute path. Other paths are relative to the HMPS repo root (the folder holding `Historical MP Series/` and `basegame-ver/`). Each card is one spot where vanilla changed something HMPS overrides. This file is all you need; the full procedure is `SKILL.md` next to it. Below, `VU` means `py -3 .claude/skills/vanilla-update/vu.py` (`python3 ...` outside Windows), run from the repo root.

## Hard rules
- Edit only the card files in your batch. Never edit mod files, never run `VU manifest` or `VU apply`, never `git add`, commit or push.
- Per card fill only DECISION, REASON, RESULT and (conflict only) PROPOSAL. Leave the header and the other sections untouched.
- Never guess. A wrong guess breaks the mod; `unsure` only costs the coordinator a look.
- Never work on the `gui` batch unless the prompt says the user asked for it.

## Reading a card
- BASE = old vanilla, HMPS = the mod now, NEW = new vanilla. CONTEXT lines are for orientation only.
- The `help:` line explains the card's kind. Kind `conflict` only means both sides edited the same lines; it is not your decision.
- RESULT starts with the automatic merge or the HMPS text. It must end as the complete final text of that HMPS section (not a diff). `(empty)` alone deletes the section.

## Decisions (first word of DECISION)
- `port`: vanilla's change does not touch what HMPS changed. RESULT = new vanilla with the HMPS change still in.
- `interferes`: the code changes but the HMPS effect does not (a renamed modifier or key, moved block, new syntax). RESULT = vanilla's new code carrying the HMPS effect.
- `conflict`: bringing vanilla's change in would change what the HMPS change does, or would drop vanilla's change. Find the HMPS intent (below) and write PROPOSAL: the intent in 1-2 lines with the commit hash, options A / B (C), and your pick. Put your pick's text in RESULT. The user decides.
- `keep`: the HMPS text stays exactly as it is (for example HMPS replaced the whole mechanic, so the vanilla change has no effect). Say why in REASON.
- `unsure`: say in REASON what is unclear.

Lines HMPS never changed take vanilla; they are never a reason for `conflict`.

## HMPS intent (conflict and unsure cards only)
Use `hmps_lines` from the header: `git blame -L <start>,<end> -- "Historical MP Series/<hmps_file>"`, then `git show -s --format='%h %ad %s' <hash>`. Read a commit's diff only if its message does not explain it.

## Checks before you write a decision
- Every HMPS-only line (in HMPS but not in BASE) is still in RESULT, character for character, comments included, unless the decision is conflict and PROPOSAL says why. Changing even a comment on an HMPS line makes apply refuse the whole file.
- Braces balance; indentation follows the file.
- Any name you bring in from NEW exists in the new game: grep `basegame-ver/` (new vanilla) or `docs/*.log` (script_docs).
- `removed_reference`: RESULT is one `rename: OLD -> NEW` line per rename, and only when NEW does the same job (read its definition in `basegame-ver/`). Otherwise conflict or unsure.
- Loc cards: keep the HMPS wording; carry in vanilla's new scopes, keys or concepts if the HMPS text needs them (interferes).
- Duplicate fields: if NEW adds a field (for example `can_build_government`) that the HMPS INJECT also sets, keeping both is a duplicate-key error in game. Pick one and say which in REASON; if the choice changes the HMPS effect, it is a conflict.
- `vanilla_history_change` cards are review only: `keep` if the HMPS history still fits, else `conflict` with the HMPS history change in PROPOSAL.
- Many identical cards (for example 20 plain ports): `VU decide --ver <ver> C0100-C0120 --decision port --reason "..." --result new` sets them in one go (`--result` takes new, hmps, base, empty or a file path).

## Finish
Run `VU status --ver <ver> --batch <batch>` and fix what it flags. Reply in at most 5 lines: the count per decision and the ids of conflict and unsure cards.
