# Architecture and solver extension points

## Design

The library is split into pure state/RNG primitives and thin game-rule modules:

```
save.py
  ├─ PlayerState.rng("rewards") ──► rng.Rng
  ├─ PlayerState.rng("shops")   ──► rng.Rng
  └─ SaveFile.run_rng("unknown_map_point")

rng.py
  └─ exact xoshiro256** stream + counter + rewind

cards.py / pools.py
  ├─ all-card metadata (596 in data/cardinfo.tsv)
  └─ ordered unlocked pools (epoch + multiplayer filtering)

rewards.py
  └─ card reward, upgrade, potion drop, elite relic rarity

cardfactory.py
  └─ pool resolution, rarity/upgrade rolls, creation-option hooks and
     reward-option hooks (including Lasting Candy)

potions.py / potionfactory.py
  └─ potion metadata+pools, epoch gating, out-of-combat/in-combat selection

relicfactory.py
  └─ reward rarity roll and player/shared grab-bag pulls

rewardengine.py
  └─ ordered combat RewardSet creation, population, ModifyRewards and
     BeforeCombatRewardOffered

runops.py
  └─ out-of-combat card-add/deck, HP/max-HP, Niche-RNG upgrades, potion
     procurement and guarded relic acquisition used by claims and events

eventdb.py / event_conditions.py / event_queue.py
  ├─ extracted event definitions and custom IsAllowed implementations
  ├─ current-act event queue pointer semantics
  ├─ event_runtime.py — 10 initial-page handlers
  ├─ event_effects.py + ancients.py — 54 EventPlan handlers, including partial effects
  └─ route_events.py — Colorful Philosophers and Room Full of Cheese

route_map.py / routes.py
  ├─ remaining_map crops the saved act to the current position
  └─ RoutePredictor enumerates paths and choices or replays one action plan

relics.py / modifiers.py / hooks.py
  ├─ extracted model metadata and override inventories
  └─ cloneable hook engine over RunView

shops.py
  └─ merchant card entries and prices

shopengine.py
  └─ full merchant inventory (cards, relic/potion identities, card removal)

shop_session.py
  └─ stateful purchases, card removal, The Courier restocking, live prices
     and post-purchase card-entry updates

mapgen.py
  └─ paths + unknown-map resolution

events.py
  └─ known event card-generation rules
```

Every simulation function mutates the RNG object it is given.  That is normal
for a sequential simulator.  A branch search should clone the RNG (and unknown
odds) for each branch, or use `mapgen.resolve_all_paths`.

## Minimal API example

```python
from sts2 import CardDatabase, CardPools, load_save
from sts2.rewards import simulate_combat_reward

save = load_save("C:/.../current_run_mp.save")
db = CardDatabase.load()
pools = CardPools()
player = save.player(0)

pool = pools.for_player(player, save, db)
reward_rng = player.rewards_rng       # clone of the saved next state
result = simulate_combat_reward(
    reward_rng,
    pool,
    "monster",
    player.card_rarity_offset,
    player.potion_reward_odds,
    ascension=save.ascension,
    act_index=save.current_act_index,
)
print([db.title(o.card) for o in result.cards])
```

After this call, use `result.rarity_offset` and `reward_rng` for the next
combat.  Do **not** call `player.rewards_rng` again in a loop unless you intend
to restart from the saved state.

## Route/search loop

1. `predict_route_cards(save)` builds a `RoutePredictor` from the saved
   `RunView`, current position and remaining paths returned by `remaining_map`.
2. Shared prefixes execute once. The predictor clones the run, unknown-room
   odds and previous room when paths or event outcomes diverge. It calls
   `resolve_path` one node at a time so earlier choices can affect later rooms.
3. Combat uses `CombatRewardBuilder`, shops use `ShopSession`, treasure uses
   the shared relic bag and the player's gold roll. Rest sites currently
   leave the reward stream unchanged.
4. `pull_next_event` checks eligibility and advances past invalid entries.
   The route layer handles 66/68 event definitions through 54 `EventPlan`
   handlers, 10 `EventRuntime` initial pages and 2 dedicated reward handlers.
   `EventPlan` reconstructs its local RNG when applying each alternative.
   Listing choices must leave the player's reward, shop and transformation
   streams intact. `mark_event_room_completed` advances the event pointer
   only after leaving the event. A pending event fight keeps it in place.
   An unvisited ancient start uses `rooms.ancient_id` directly. It bypasses
   random selection and advances the same event counter once. A recorded
   start or a pre-finished room skips this step. The Architect closes the
   final victory on the boss step without adding a map floor.
5. Each entry of `routes[i].variants` contains indices into `steps`. Several
   variants may share the same first choice. Identify branches by event IDs,
   rows and choice keys. For a single route, passing `actions` selects one
   alternative per event and replays purchases, picks and supported targets.

The saved map may have up to 1024 remaining paths. Automatic enumeration
allows 48 variants per route and 2304 in total. A request for N routes gets
`min(48, 2304 // N)` per route, divided among successive choices. A route
sets `limited` when a choice is omitted. A stopped branch has a `stop`
message on its last step. Event fights also set `incomplete` on that step.
The engine retains pre-combat changes, including the Dense Vegetation heal,
and stops before applying any combat results. A reward RNG offset cannot
resume that branch. Other choices can still reach the end of the route.
Unmodeled outcomes such as the Crystal Sphere minigame can continue with
`estimated` set from the first uncertain step onward.

## Encounter state and relic choices

`RunView.encounters` holds independent normal, elite and boss cursors for
each branch. Resolve unknown rooms first. Combat consumes one encounter
from the matching queue. A pre-finished fight already consumed that entry,
the map roll and the end-of-combat effects. Auto mode resumes the pending
rewards using the stored encounter, proportion and selected player's extras.
Explicit `after` mode skips that screen.

The response includes the saved graph and an ordered `map.trail` for display.
Only the remaining paths feed the predictor. A pending room can be both
the locked current node and the first predicted step. On double-boss maps
the first boss leads to the second, and only the last victory ends the run.

Enemy labels use the opening lineup from `GenerateMonsters`. Seven formations
use an independent encounter RNG seeded by encounter ID, run seed and total
floor. Saved monster IDs take precedence when available. The display groups
identical Chinese names and does not predict later summons.

`tools/extract_encounters.py` records 89 active encounters in
`data/encounters.json`. Standard ranges are 10–20, 35–45 and 100–100,
scaled by 0.75 from A3 onward. Fake Merchant has fixed bounds of 300.
The three Battleworn Dummy encounters disable regular rewards. Future
normal fights assume zero escapes unless a replay supplies `escape`.
`CombatRewardBuilder` applies the float32 proportion before rolling. The
gold claim updates the same player used for event eligibility and purchases.

All 84 extracted `AfterObtained` overrides have an acquisition path.
`HookEngine` executes 31 direct handlers. `PickupPlan` reuses 45 ancient
effects and supplies 8 more handlers. Nested rewards use the same run and
their own selection namespace under `pickups`. Each key contains the
acquisition ordinal and relic entry. Only replay a selection for its own
key. Counters, target lists and offers are returned to the client.

## What a full solver needs next

1. **Reward claiming and remaining stock generation**: full combat reward-set
generation (including new rewards after `ModifyRewards`, potion identities
and relic identities) is in place, along with out-of-combat gold/card/potion
   claims and relic claims. Some acquisitions are partial. Refreshing other
   pending reward screens after a claim remains incomplete.
2. **Event option effects.** All 36 custom eligibility rules are implemented.
   The 66 connected handlers include partial outcomes. Event fights, minigames,
   some dynamic choices and post-death continuation remain incomplete.
   Only the two deprecated definitions lack handlers. Golden Compass stops
   the current branch because its regenerated map is unavailable.
3. **Relic phases after pickup** include `AfterRoomEntered`, `AfterCombatEnd`
   and combat hooks. Many effects in those phases remain unimplemented.
   `RunOperations` handles the noncombat add-to-deck phases. The engine raises
   `UnsupportedHookError` when an unsupported relic overrides an invoked
   phase.
4. **Merchant purchases**: initial relic/potion/removal stock is generated and
   `ShopSession` implements purchases, The Courier restocking, live price
   hooks and post-purchase card-entry updates.  The shop-removal chooser UI,
   map purchase-history lists and `SpoilsMap.BeforeCardRemoved` map-quest
   removal remain unmodeled.
5. **Future battle outcomes** still require assumptions about escapes, damage
   and extra rewards. A saved fight that returns to its parent event stops
   the branch until the event can be resumed.
6. **New act map generation**: current code consumes `saved_map`; generating a
   future act's map requires the map RNG/algorithm, which is not included.
7. **Combat model**: card values, energy, enemy intent/AI.  Nothing in this
   package solves combat; it is reward/economy/route infrastructure.
8. **Tutorial and future pools**: `number_of_runs == 0` tutorial rules and
   event-epoch unlock filtering when generating a new act's event pool remain.

## Tests

`tests/test_encounters.py` checks queue isolation, saved fights, escape
rounding and propagation to event thresholds and shop affordability.
`tests/test_pickups.py` dispatches all 84 overrides and checks selected
deck transformations, reward draws, optional targets and shop replays.

`tests/test_event_effects.py` checks the handler inventory and exercises
each plan with explicit choices, state changes and RNG assertions.
`tests/test_routes.py` checks complete combinations for the reference
snapshot, bounded enumeration, manual replay and the uncertainty fallback.
The Glass Eye test intentionally
rewinds to verify history and then returns to the saved state; it is the one
place where the 15-draw reversal is correct.
