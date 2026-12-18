# Orange Changes

Changes by Orange, kept apart from `Changelog.md` so they can be merged in later if it makes sense.

## Oriental Crisis (Ottomans, Egypt)

- **Truce:** the Egypt-Ottoman truce now lasts 20 years, until 1856 (vanilla 1840). It comes from a mod copy of vanilla's `common/history/diplomacy/00_truces.txt`.
- **Ottoman button, "Launch Attack on Syria"** (on the Reclaim Syria entry). A player can press it from January 1839 onwards. The AI presses it from June 1839 onwards, whenever it is at peace. In order, it:
  1. gives every European Great Power 2500 involvement in the Near East (unless at war with either side),
  2. ends the Egypt truce,
  3. starts a play against Egypt with a single primary Return State goal for Adana, or for Aleppo if Egypt no longer owns Adana (only if the state is Egyptian and still claimed), charged the normal maneuvers and infamy,
  4. adds Egypt's own primary Revoke Claim goals on the Syrian states the Ottomans claim, as the defender (free),
  5. fires the Egyptian Crisis event.
- **Egypt: new "Consolidate Syria" journal entry**, pinned at the top right from game start. Its button works from January 1839 and starts a play against the Ottomans with a primary Revoke Claim goal for every Syrian state Egypt holds that they claim, at no infamy (the Revoke Claim goals cost their normal maneuvers). It also ends the truce, gives the Great Powers the same Near East involvement and sends the European Great Powers a new event (`egyptian_crisis_events.5`, written for an Egyptian move on Syria) and sends the Ottomans the vanilla Reasserting Our Authority event (`egyptian_crisis_events.1`), the same one they get when they attack,. The AI never presses it. The entry completes if the Ottoman Tanzimat ends without them completing Reclaim Syria (or the Ottomans cease to exist), and fails if they complete it.

## Caucasian War (Russia, Circassia)

- **Truce:** the Russia-Circassia truce now lasts 40 years, until 1876 (vanilla 1856). It is set in `HMPS_global.txt`, which ends the vanilla truce and creates the longer one.
- **Russia, "Escalate the Caucasian War":** it can be pressed at any time until 1900, with the vanilla Great Power, Rifling and Logistics requirements, and needs Circassia to own part of Kuban or the North Caucasus. In order, it:
  1. gives every other Great Power 2500 involvement in the Russia region,
  2. ends the Circassian truce,
  3. starts a play against Circassia with a primary Conquer State goal on Circassian Kuban (Return State if Russia claims it) and a primary Return State goal on the Circassian North Caucasus, each charged the normal maneuvers and infamy,
  4. fires the Circassian Crisis event.
- **Circassia, "Strike at the Russians":** player only, the AI never presses it. It does the same involvement and truce steps, then starts a play with a primary Return State goal on Kuban and a primary Revoke Claim goal on the North Caucasus, at no infamy (the Revoke Claim goals cost their normal maneuvers). Russia gets its own primary goals as the defender, and the new Circassian Uprising event fires.

## Events

- Egyptian Crisis event `.4`, Circassian Crisis `.1` and the new Circassian Uprising `.2` have a single option and no longer add involvement themselves, since the buttons grant it up front and it would have doubled. Event `.4` comes from a mod copy of vanilla's `events/egyptian_crisis_events.txt`.
- When Circassia starts a play against Russia any other way, the Uprising event is sent to the other Great Powers (in `00_code_on_actions.txt`).

## Files

New: `common/diplomatic_plays/HMPS_crisis_plays.txt` (three play types that charge no infamy on their own), `common/scripted_buttons/HMPS_crisis_buttons.txt`, `common/scripted_effects/HMPS_crisis_button_effects.txt`, `common/scripted_triggers/HMPS_crisis_button_triggers.txt`, `common/journal_entries/HMPS_Egypt_consolidate_syria.txt`, `common/history/diplomacy/00_truces.txt`, `events/egyptian_crisis_events.txt`, `localization/english/0_HMPS_crisis_buttons_l_english.yml`.

Edited: `common/history/global/HMPS_global.txt`, `common/on_actions/00_code_on_actions.txt`, `common/journal_entries/REPLACE_HMPS_00_sick_man.txt`, `common/journal_entries/REPLACE_HMPS_03_caucasian_war.txt`, `events/HMPS_00_Circassian_Crisis.txt`, `localization/english/0_HMPS_circassian_crisis_l_english.yml`.

## Not yet confirmed in game

- Whether great powers can join the plays after the up-front involvement (involvement may only count at the next weekly update).
- Whether the game accepts the custom Revoke Claim play type used by Egypt's button and the Circassian Revoke Claim goal.
- Whether negative maneuvers are accepted for the normal-cost goals.

## One press per crisis

- Each crisis can be started by a button only once. The Ottoman and Egyptian buttons share one global flag (`hmps_oriental_crisis_pressed`), and the Russian and Circassian buttons share another (`hmps_caucasian_crisis_pressed`). Once either country presses its button, both buttons disappear. Russia's escalate button was previously repeatable until 1900, and that is now once only.
- The Caucasus involvement (both buttons) also goes to the Ottoman Empire when it is not a Great Power. It is not sent the Circassian Crisis event in that case.

## Ottomans

- The Sick Man of Europe modifier now cuts subject payments by 90% (was 80%), in `z_HMPS_content_3_modifiers.txt`.
- The same modifier now adds +0.05 weekly liberty desire to all of the country's subjects. Completing the Reclaim Egypt entry cancels that part (through the `hmps_sick_man_subjects_pacified` modifier).
- Egypt starts with a one-level, government-owned Artillery Foundry in Lower Egypt (`common/history/buildings/HMPS_buildings.txt`).
- Treaties at game start (mod copy of vanilla's `common/history/treaties/00_historical_treaties.txt`, so vanilla changes to that file do not carry over): the French Military Mission to Egypt and the Prussian Military Mission to Turkey are removed.
- Two more starting treaties, both non-binding: France-Egypt and Ottoman-Egypt trade privileges, granted in both directions.
- The France-Egypt trade treaty is named "French Mission to Egypt". A Prussia-Ottoman treaty, "Prussian Mission to the Ottoman Empire", gives trade privileges both ways, also non-binding.
