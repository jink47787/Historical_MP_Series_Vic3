---
name: history-update
description: Procedure and rules for any change to the HMPS starting history (Historical MP Series/common/history/: starting buildings, their methods and owners, states, pops). Use whenever a change needs history edits, when history refers to a renamed or removed building or production method, or when the user asks about starting buildings, starting prices or 1836 placement. Every history edit goes through this skill.
---

# Starting history (HMPS)

Starting history is edited by hand. The old generator is gone; its read-only tools remain.

## Gate (absolute)
- History is the **last** step. Finish and apply every other part of the work first, because history depends on buildings, methods, techs and states.
- History edits need their **own explicit OK**. An OK for the wider work, or the usual propose-then-apply OK, does not cover them. Settings also ask before every Edit/Write in `common/history/`.
- If a non-history change leaves history pointing at something gone (a renamed method, a removed building), say so in the history proposal. Never patch it silently.
- Scripts never write into the mod (`hlib.safe_out` refuses). Drafts go in `Documents\Claude\Proposals\<name>\`.

## Files
- `common/history/buildings/HMPS_generated_buildings.txt`: HMPS starting buildings (quarries, Builders' Yards, Hardwood Forestries, canals). The name is old; it is edited by hand.
- `common/history/buildings/HMPS_buildings.txt`: changes to vanilla starting buildings, as `remove_building` + `create_building` per state. It must load after the vanilla files it changes (`split_draft.py` checks this).
- Vanilla `00_`-`15_` history loads from the game. Change it through HMPS_buildings.txt, never by copying a whole vanilla file.
- Format: UTF-8 with BOM, CRLF, tabs, everything inside `BUILDINGS = { ... }`.

## Tools
Folder: `C:\Users\Dylan\Documents\Claude\Scripts\history_tools\`. Run from there with `py -3.14`. Full usage: its `README.md` (read only the part you need).

| Need | Command |
|---|---|
| Every block of a building, or of one method | `history_blocks.py BUILDING [--pm PM] [--tag T] [--state S] [--text]` |
| Starting supply and demand of goods, before vs after | `goods_balance.py GOOD ... [--scenario F] [--tags T ...] [--by-building] [--jobs]` |
| Building materials and stone per market | `market_check.py TAG ...` |
| Wood per market | `wood_check.py` |
| Draft for splitting a line out of a building | `split_draft.py SOURCE NEW --pm PM ... --scenario F --out DRAFT.txt` |

- Short output first. Add `--detail` only for a line that looks wrong.
- A **scenario file** (`history_scenario.py` in the proposal folder, made with `hlib.pm()`) holds definitions not yet in the mod plus the draft. Example: `Documents\Claude\Proposals\distillery_split\history_scenario.py`.
- Definitions already in the working tree: pass `--before HEAD` (or `HEAD~1` once committed) so "today" is the old state. Draft already in the mod: run without `--scenario`, or the draft is counted twice.

## Procedure
1. **Find what is affected.** `history_blocks.py` for each changed building or method; Grep `common/history/` for removed keys. Note every block that must change.
2. **Draft** in the proposal folder: `split_draft.py` for splits, otherwise by hand (copy blocks with `--text`).
3. **Check the balance** of every good the change touches with `goods_balance.py` (plus `market_check.py` for building materials and stone, `wood_check.py` for wood). Apply the sizing rules below.
4. **Propose** (proposal skill, as its own step): blocks added, removed or changed per state and owner; per-market levels and estimated starting prices for markets that move; markets out of band; the 1836 sources or assumptions behind placement.
5. **After the OK**, edit the history files by hand. Keep the BOM and CRLF.
6. **Verify**: rerun the step-3 tools on the mod without `--scenario` and compare with the proposal; `goods_balance.py` shows no new warnings (undefined or ungrouped methods); braces balance; quarries within state caps. Report in two or three sentences, including anything that differs from the proposal. Never commit unless told.

## Sizing rules (user decisions)
- **Markets, not countries.** Size each real starting market as a whole: customs unions (the Zollverein) and every subject except tributaries and subjects with their own market.
- **Never assume imports.** Each market supplies its own inputs at the start (many have no trade access). If an input is missing, place a domestic producer within state caps or flag it. "Imported" is never the answer.
- **1836 distribution.** Place buildings where the good was really produced in 1836, scaled to how much, not spread evenly or by resource cap alone. Name the sources or assumptions.
- **Price.** price = base x (1 + 0.75 x (D - S) / min(D, S)), capped at +/-75%. Report any market at the cap.
- **Building materials.** Supply = peasants (staffed subsistence levels x rate x 0.5) + 10 from the market capital + yards. Yards fill to 72% of demand (about +30%). A market with yards stays at or below +50% (supply at least 60%). Small markets may start below the band when one level overshoots; don't swap methods to chase it.
- **Builders' Yards** only where the market already has a logging camp or quarry; never add camps or quarries for yards. None in countries under 1M pops, except Haiti and South America (every South American country has at least 1). VNZ, ECU and HAI use Local Practice only. No Timber line without wood; Masonry wherever the market has a quarry.
- **Quarries.** Stone demand (steel, glass, railways, yard masonry) sets how many levels; the 1836 district table (`history_1836.py` `QUARRIES`) sets only where. Starting stone-price classes (`history_proc.py` `STONE_CLASS`, with reasons): stone-rich aim 0%, mixed +15%, stone-poor get the fewest levels that cover demand (at least 1 wherever there is demand) and may sit at the floor. When the target falls between two counts, take the higher. Location: documented districts with cap > 0, demand hubs first, then coastal or river districts that shipped to hubs, then inland; max 3 levels per state. A market missing from the table gets a researched entry.
- **Fittings:** the best method the country's tech and domestic inputs allow. No extra glassworks or lead mines for it.
- **Congo (CON):** leave out of balance checks and reports.

## Known, don't report
- `pm_hardwood`, `pm_no_hardwood`, `pm_increased_hardwood` in vanilla history (user closed it 2026-10-09).
- `pm_no_luxury_clothes` on vanilla luxury clothing mills: history can't fix it.
- Wood starts at +75% in NET and EGY: reported, left as is.
