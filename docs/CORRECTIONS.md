# Corrections and pitfalls

## 1. The saved reward RNG is after OROBAS's Glass Eye gifts

`GlassEye.AfterObtained` creates five `CardReward` screens with fixed rarity
list:

```
Common, Common, Uncommon, Uncommon, Rare
```

and flags 3 (`NoRarityModification | NoUpgradeRoll`).  Each screen draws three
cards with no rarity or upgrade roll, for **15 Reward RNG draws** in total.

In the reference save, `p0.rewards_rng.counter == 104`.  Rewinding 15 draws to
counter 89 and generating those five screens produces the same 15 cards that
are recorded on the OROBAS floor.  After 15 forward draws the state is exactly
the saved state again.  Header/order note: the history's screen and option
ordering is a presentation ordering, so compare the offered cards as
multisets, not as an ordered list.

The earlier `state_after_glass_eye()` helper did the rewind but then used that
state to predict **future** rewards.  That is the wrong direction.  Future
simulation must start from the saved state.  Any prediction computed from the
rewound state belongs to pre-OROBAS history, not to the future.

## 2. Gorge consumes 8 Reward draws, not 16

`RoomFullOfCheese.Gorge` uses
`CardCreationOptions.ForNonCombatWithUniformOdds(pool, rarity == Common)`
which already sets `NoUpgradeRoll`, then adds `NoRarityModification`.
`CardFactory.CreateForReward(player, 8, options)` therefore makes eight uniform
picks and no rarity/upgrade rolls: **8 draws**, not 16.

This affected the earlier route simulations that assumed 16 for Gorge.

## 3. On-sale prices use a second price roll

`MerchantCardEntry.SetOnSale()` calls `CalcCost()` again.  The initial
`Populate()` already paid one Shops-RNG price draw, and the sale recalculates
the price with a second draw before integer-halving it.  The displayed price is
the halved **second** calc, not the halved first calc.

## 4. Shop rare odds at A7+ are 0.045

`CardRarityOdds.GetBaseOdds(Shop, Rare)` calls
`AscensionHelper.GetValueIfAscension(7, 0.045, 0.09)`.  At ascension 10 the
value is 0.045.  The older script used 0.046.

## 5. Card option ordering

The game's history order is not generation order.  For Glass Eye, the 15
offered cards match as a multiset, not as the same ordered list of screens.
For route/card-pool simulation, only the generated set and RNG consumption
count are needed.

## 6. RNG branches must use copies

`resolve_path` and the reward/shop functions advance the RNG objects you pass
them.  When comparing alternative routes, start each route from a copy of the
same state (`resolve_all_paths` already does this for unknown nodes).  This is
intentional: it mirrors the game's sequential state and lets callers carry a
simulated path forward.

## 7. Current-point children decide the unknown-room Shop blacklist

The Shop blacklist uses the **current** map point's children, not the previous
point's children:

```
Shop blacklisted = previous room is a shop
                   OR all children of the current map point are shops
```

The old exploratory script used the previous point's children.  That changes
unknown-room outcomes on maps where the previous and current points have
different children; the corrected rule is what the game uses.

## 8. Route assembly and known limits

The older base reward/shop simulators still run without the hook layer.
`CombatRewardBuilder` now covers full post-combat reward-set generation, and
`generate_shop_card_stock(..., hooks=...)` covers hooked merchant card
entries; `ShopInventoryBuilder` covers full initial merchant inventory
(cards, relic/potion identities and card removal), and `ShopSession` covers
purchases, card removal, The Courier restocking and purchase hooks.
The saved-act route layer is implemented in `route_map.py` and `routes.py`.
It connects 66/68 event definitions, including 54 `EventPlan` handlers,
10 `EventRuntime` initial pages and 2 dedicated reward handlers. Some
outcomes are partial. The automatic limits are 48 variants per route and
2304 across the request. Later events can fork after the same initial choice.
Use the event's choice key to locate its alternatives.

The reference P1 snapshot produces 63 routes, 1098 variants and 4810 stored
steps. The first 5 floors were once the only unflagged prefix of route 1.
Self Help Book and Symbiote now have handlers, so that cutoff no longer
applies. A synthetic queue with a disabled handler tests the fallback independently.

The saved opening has already resolved. In the fixture both players' Neow
and Orobas options match their recorded choices. For the first player,
rewinding a private copy of Rewards by 15 reproduces all five Glass Eye
triples. History groups cards in the player's claim order, so the test
checks each triple as a set and checks rarity order separately. Normal
forecasting starts at the saved RNG state and never rewinds it.

### Corrected rules and combat boundary

* Relic Trader offers `PROCEED` only when there are no tradable relics.
  Leaving in that case consumes no relic draws. An actual trade draws three
  replacements and gives the player the one at the selected index.
* Doll Room uses the original list for `RANDOM`. Both paid menus start
  from the same shuffle of the list sorted by relic model ID. The shorter
  menu shows the first two candidates.
* Normal monster gold uses the same scaling for default and custom bounds.
  Round the product to float32 before rounding to the nearest even integer
  on ties. At A10, three escapes out of fourteen turn a lower bound of 7
  into 5.5, which rounds to 6. Zero proportion skips the gold reward.
  Elite and boss gold ignore this proportion. Routes use the act's saved
  queues and the encounter overrides in `data/encounters.json`. In auto
  mode a saved victory uses `pre_finished_room.reward_proportion` without
  advancing the encounter queue or replaying the room entrance. For future
  fights the replay can supply escape counts or Fat Gremlin's theft state.
* Dense Vegetation applies the mimicked rest heal before combat.
  Its rest option, all three Battleworn Dummy settings and the combat
  options in Fake Merchant, Punch Off and The Lantern Key end that branch
  with `incomplete` and `stop`. Damage and victory rewards remain unknown.

All 84 `AfterObtained` overrides can be dispatched. The shared pickup path
includes 31 direct handlers, 45 ancient effects and 8 more selectable or
automatic effects. Coverage includes partial results. Outstanding work
includes purchase history, pending reward-screen updates, room and combat
phases, generating future acts and post-death continuation.

## 9. Visited events are skipped by the event queue

`RunState.FromSerializable` unions the save's `events_seen` IDs into
`RunState.VisitedEventIds`.  `RoomSet.EnsureNextEventIsValid` checks both
`IsAllowed` and that set, advancing `eventsVisited` past any invalid or
already-seen event.

Thus an event can pass `IsAllowed` and still be skipped if it was seen in a
previous act or earlier in the same run.  Check the visited set before using a
queued event ID.

Evidence: `misc/dump_RunState.txt` (events_seen union),
`map/dump_RoomSet.txt` (visited-event skip), and
`events/dump_event_SpiritGrafter.txt` (no Reward draws).

## 10. Additional RNG/odds fixes from the audit

* `CardRarityOdds.RarityGrowth` is `GetValueIfAscension(7, 0.005f, 0.01f)`.
  Below A7 a non-rare roll adds 0.01 to the rare-gold offset, not 0.005.
* `Rng.NextBool` is `MegaRandom.Next(2) == 0`: true when the raw top bit is 0.
* `PotionRewardOdds.Roll` uses a float32 `0.1f` for the +/-0.1 update.
  Rounding with a double 0.1 first can differ by 1 ulp.
* `Rng.NextFloat(min,max)` takes float32 bounds and computes the width in
  float32 before widening to double; shop price factors use the same rule.
* `CardRarityOdds.RollWithBaseOdds` ignores the current offset.  The library
  exposes that separately from `RollWithoutChangingFutureOdds`.

Regression tests cover these rules.

## 11. Model-id slugify splits runs of capitals

`StringHelper.Slugify` inserts a separator before an uppercase letter that
follows an alphanumeric character, including another uppercase letter.  The
result for `FairyInABottle` is `FAIRY_IN_A_BOTTLE`, not `FAIRY_IN_ABOTTLE`.
The metadata extractor used a non-overlapping regex and missed the second
boundary in runs like `AB`; it now matches the game and validates the
localization IDs (`data/potioninfo.json` includes the three affected potion
classes).

## 12. Final-act boss rewards and after-hook order

`RewardsSet.WithRewardsFromRoom` returns early for a boss room on the final
act: there is no room gold/potion/card reward, no potion-drop roll, and no
`CombatRoom.ExtraRewards`.  `GenerateWithoutOffering` still runs
`ModifyRewards` on the empty set and then `BeforeCombatRewardOffered`, so
reward hooks can still append rewards.  `CombatRewardBuilder` models that
path.

The game also populates initial rewards, applies `ModifyRewards`, populates
only newly added/replaced unpopulated rewards, runs `AfterModifyingRewards`,
and only then sorts.  `HookEngine.modify_rewards` applies after-hooks
immediately for old callers; pass `defer_after=True` and call
`after_modifying_rewards()` after populating new rewards for the exact order.
`CombatRewardBuilder` uses the deferred form.

## 13. CharacterCards appends its character pool after merchant exclusion

`MerchantCardEntry.Populate` passes the player's character pool minus already
chosen cards to `CardFactory.CreateForMerchant`.  Inside that call,
`CharacterCards.ModifyMerchantCardPool` appends the modifier character's full
unlocked pool **after** the used-card exclusion.  Cards from that appended
pool are therefore not filtered by the player's used-card set and can repeat
in the shop.  Our `generate_shop_card_stock` keeps the base and bonus pools
separate for exactly this reason.

For card rewards, `CharacterCards.ModifyCardRewardCreationOptions` only adds
its pool when `IsCardReward` is set and `NoCardPoolModifications` is not.
`BigGameHunter` switches elite encounter options to Uniform/Rare (and retries
with the player's character pool if no Rare card is possible) unless
`NoCardPoolModifications` or `NoRarityModification` is set.
