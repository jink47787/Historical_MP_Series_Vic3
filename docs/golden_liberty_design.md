# Golden Liberty rework (Eilmer's HMPS DoD): design

Poland's journal entry `je_eilmer_golden_liberty` is a balancing act between the Upper Szlachta (Landowners) and the Lower Szlachta (Petty Bourgeoisie) under Landed Voting. Nothing forces Poland to keep Landed Voting, but the system makes changing it very hard, and forcing it through costs years of Concord. The reward for completing it is the Polish-Lithuanian Commonwealth. Difficulty comes from the estates' approval and a single-estate veto, not flat penalties or locks. The goal is to keep the estates balanced as well as possible over five years, not to hold a perfect balance at one moment, so Poland cannot soft-lock itself.

Status: built (2026-12-14). First playtest: bar, status, button and amendments work. Changed after it: the second estate is the Petty Bourgeoisie only; the estates are renamed; Poland gets a Petty Bourgeoisie king; the goal is 60 cumulative Months of Concord, with a button that repeals the veto; a Months of Concord bar. Not yet tested in game: the veto, the toast, the demand events, the repeal button, completion, the AI.

## The estates (locked)
- **Upper Szlachta** = Poland's Landowners; **Lower Szlachta** = Poland's Petty Bourgeoisie. Renamed with `set_interest_group_name` once, by the first weekly update (after HMPS's own renaming of Polish Landowners in `00_landowners.txt`). All loc names them through `GetInterestGroupVariant(...,GetPlayer).GetName`.
- Industrialists are not an estate.
- A **marginalized** IG is not counted (no seats in the Sejm); the gap is then 0. Poland's king, Maximilian Jagiełło, and his heir Stanisław are of the Petty Bourgeoisie (from Victoria 2 DoD, via `mapping/characters.csv`), and a ruler's IG cannot be marginalized, so the Lower Szlachta stay in the Sejm while the dynasty does.

## The Appeasement of the Estates (locked)
A scripted progress bar from -100 to +100: whose interests the Sejm serves. -100: the Upper Szlachta are appeased and the Lower Szlachta aggrieved; +100: the reverse.

- **Monthly:** gap = Upper Szlachta approval - Lower Szlachta approval. The bar moves gap / 3 towards the Upper Szlachta end (negative), capped at 3 a month, then is pulled 3% of its distance back towards 0.
- Settling points: gap ±2 → about ±22, ±4 → ±44, ±7 → ±78, ±9 or more → the end.
- No direct drivers. Laws act through approval already; vanilla's law-change approval (5 for a step, 10 radical, 20 extreme, lasting 60 months) is what rewards incremental reform.

## The Liberum Veto (locked)
Checked weekly while the Liberum Veto amendment is on the books. If either counted estate is **Angry** (approval <= -10) **and** disapproves of the law being enacted (`currently_enacting_law`, `law_stance`), the veto is invoked on that enactment: more stalls, one fewer setback allowed, -10% success (`add_enactment_modifier`, so it belongs to the enactment, not the country). A toast names the estate. Laws the angry estate supports are not vetoed.

The Liberum Veto amendment belongs to Landed Voting, so it ends when the voting law changes.

## Zones (locked)
| Zone | Condition | Effect |
|---|---|---|
| Concord | bar within ±25 and neither counted estate Unhappy (<= -5) | +10% enactment success, fewer stalls; +1 Month of Concord a month |
| Leaning to the Upper / Lower Szlachta | 25 to 60 | none |
| Upper Szlachta Appeased | below -60 | Golden Liberty paralysis (slower laws, less legitimacy); the Lower Szlachta's demand |
| Lower Szlachta Appeased | above +60 | the Upper Szlachta's demand |

Zone effects never change approval by themselves, so the bar cannot run away.

## The estates' demands (locked)
After 6 months in an Appeased zone, a 10% monthly chance of the aggrieved estate's demand. Cooldown 5 years per estate.
- **The Lower Szlachta's demand** (in Upper Szlachta Appeased): lower taxes on manufacturing.
  - *Grant:* `building_group_bg_manufacturing_tax_mult = -0.10` for 5 years; that IG +3 approval for 5 years. This pulls the bar back towards Concord at the cost of revenue.
  - *Refuse:* that IG -3 approval for 2 years.
- **The Upper Szlachta's demand** (in Lower Szlachta Appeased): lower taxes on agriculture and ranching, with the same options.

## The laws (locked)
- **No lock:** Poland may enact any Distribution of Power law. While the Liberum Veto is on the books, every other one is much harder to enact, so repealing it comes first. Forcing a change through anyway also brings the Landowners' law-change disapproval (10 or 20 for 60 months), which throws the bar out of Concord for years.
- **Amendment `amendment_eilmer_liberum_veto`** on Landed Voting only, `parent = law_landed_voting` (Landowners like it). Poland starts with it (extra_country_history). It switches the veto on and carries the old Golden Liberty modifier (Aristocrats +10 voting power, +10% political strength), plus an enactment success penalty (`country_enactment_success_chance_law_X_add`): -30% for Wealth Voting, Census Voting and Universal Suffrage (Tradition of Free Elections gives them +10%, so -20% net), -20% for Autocracy, Technocracy, Oligarchy, Anarchy, Single Party State and Labour Suffrage. Labour Suffrage has no such modifier type in HMPS, so DoD defines one. It can only be repealed after 60 Months of Concord.
- **Amendment `amendment_eilmer_royal_cities`** (Law on Royal Cities), Landed Voting only, `parent = law_wealth_voting` (the Petty Bourgeoisie like it, Landowners don't). Shopkeepers +25 voting power, and it ties up 100 authority while it stands (the button needs 100 available). **Added by a button on the journal entry**, "Charter the Royal Cities", once; sponsored by the Petty Bourgeoisie. It is the gradual lever within Landed Voting.

## Months of Concord (locked; 60 needed, bar starts at -40)
A variable: +1 a month in Concord. Never lost: they need not be in a row.

At 60, the journal entry's button "Abolish the Liberum Veto" repeals it (shown while the veto stands; no legitimacy requirement). It can also be repealed from the law from then on.

## Completion (locked)
- 60 Months of Concord
- Liberum Veto gone (repealed, or ended by a change of voting law)
- Serfdom (or Manorialism) abolished

Effects: annex PRU, LIT, SMO and KHK if still subjects; `change_tag = PLC`; Lithuanian added as a primary culture; Ruthenian (`byelorussian`) gets `tradition_plc` (Balter does not). Clean-up of variables and modifiers.

**Acceptance** comes only from `tradition_plc`, no extra modifiers and no loc for it on the entry. In DoD it is held by Polish, Lithuanian and Ashkenazi; Ruthenian gets it on completion, Cossack and Latvian through the decisions.

## Display
The journal entry shows two bars, the Appeasement of the Estates and the Months of Concord (0 to 60, set from the variable each month), and status text with both estates' approvals and the zone. No custom GUI widget.

## AI
The AI Poland should complete the entry and form the Commonwealth.
- **Royal Cities button:** `ai_chance` 100 while the bar is at -25 or below.
- **Demands:** the AI grants unless its debt is above a quarter of its limit.
- **Liberum Veto:** the AI presses the repeal button as soon as it can (`ai_will_revoke` is also set).
- **Serfdom:** fallback: `enact_law` Tenant Farmers after 2 years with everything else met.
- To verify in game: that AI Poland reaches Concord often enough; if not, AI-only help on the bar.
