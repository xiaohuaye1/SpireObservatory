# Relic hooks and event data layers

This page describes the generated tables and the executable hook/event layers
that sit on top of the original RNG/reward modules.  It also lists what is
deliberately not modeled yet.

## Generated tables

| Table | Entries | Contents |
|---|---:|---|
| `data/relicinfo.json` | 299 | `RELIC.*` id, class, rarity, merchant base cost, localized title/description, top-level override methods, saved properties, shop/pickup/pet flags |
| `data/eventinfo.json` | 68 (9 ancient) | id, class, `IsShared`, shared-pool order, act membership/order, localization table, custom-`IsAllowed` marker, localized static page descriptions and options |
| `data/modifierinfo.json` | 17 | id, class, localized title/description, override inventory |
| `data/potioninfo.json` | 65 | id, class, rarity, localized title/description, combat-generation flag, character/shared pool order and epoch gates |
| `data/cardinfo.tsv` | 596 | id, rarity, type, multiplayer, upgradable, max upgrade level, tags, keywords, block/removable flags, and the post-upgrade keyword/tag/flag set |

The 596 cards include the five classes that are not in any normal card pool
(`ByrdonisEgg`, `Dowsing`, `LanternKey`, `SpoilsMap`, `DeprecatedCard`) because
they can still occur in saves.  The event option data covers 87 pages and 202
localized options for regular/ancient events.  Including result-only pages,
`eventinfo.json` now carries 227 localized pages for 59 events.  The nine
ancient classes have no static localized pages, and `FakeMerchant` has only a
placeholder `INITIAL` description without options; dynamic option generation
for those classes remains outside the table.

`tools/extract_model_metadata.py` builds the relic/event/modifier/potion JSON
from an ilspycmd decompilation and the bundled localization tables.  The
potion pools contain 45 shared potions plus three character-specific potions
for each of the five characters; shared-pool entries gated by
`POTION1_EPOCH`/`POTION2_EPOCH` (three each) are removed when those epochs are
not revealed.  The decompiled source is analysis-side material and is not
included in this repository.

## Hook engine

`sts2.hooks.HookEngine` operates on a cloneable `sts2.runview.RunView`.  Listener
order follows `RunState.IterateHookListeners` for the implemented listener
kinds: deck cards, relics, potions, then run modifiers.  The engine never
silently skips an unsupported override in a phase it is asked to run: it
raises `UnsupportedHookError`.  Unknown relic/modifier models are rejected in
the same way.

Implemented phases and models:

| Phase | Models |
|---|---|
| `ModifyCardRewardCreationOptions` | Dingy Rug, Prismatic Gem, CharacterCards (saved `CharacterModel`), BigGameHunter (elite Rare cardinality/fallback) |
| `ModifyMerchantCardPool` | CharacterCards (bonus character card pool appended to character-card entries) |
| `TryModifyCardRewardOptions` (early) | Lasting Candy: no-op when inactive, otherwise appends its extra Power card via CardFactory |
| `TryModifyCardRewardOptionsLate` | Frozen Egg, Molten Egg, Toxic Egg, Fresnel Lens, Glitter, Lava Lamp, Silken Tress, Silver Crucible, Wing Charm |
| `AfterModifyingCardRewardOptions` side effects | Silken Tress, Silver Crucible |
| `TryModifyRewards` | Amethyst Aubergine, Black Star, Lava Rock, Prayer Wheel, White Star, Wongo's Mystery Ticket |
| `TryModifyRewardsLate` | Driftwood, Midas, Vintage |
| `AfterModifyingRewards` side effects | Wongo's Mystery Ticket |
| `BeforeCombatRewardOffered` | Lasting Candy counter |
| `ModifyGoldGained` | Bowler Hat, Ectoplasm |
| `AfterGoldGained` | Dragon Fruit |
| `AfterItemPurchased` | Maw Bank |
| `ModifyMerchantPrice` | Membership Card (local player only), The Courier |
| `ShouldRefillMerchantEntry` | The Courier |
| `ModifyMerchantCardCreationResults` | Frozen Egg, Molten Egg, Toxic Egg, Fresnel Lens |
| `ShouldAllowMerchantCardRemoval` | Hoarder |
| `ShouldForcePotionReward` | White Beast Statue |
| `ShouldProcurePotion` | Sozu |
| `AfterPotionProcured` | BeltBuckle (out-of-combat status-only; in-combat power updates raise) |
| `AfterObtained` (acquired relic only) | Strawberry, Mango, Pear, Lees Waffle, Big Mushroom, Fake Mango, Fake Lees Waffle, Nutritious Oyster, Looming Fruit, Potion Belt, Old Coin, Signet Ring, Golden Pearl, Cursed Pearl, Silken Tress, Blood-Soaked Rose, Jewelry Box, Storybook, Tanx's Whistle, Neow's Torment, Dowsing Rod, Neow's Sacrifice, Neow's Talisman, War Paint, Whetstone, Fragrant Mushroom, Pael's Horn, Sere Talon, plus out-of-combat no-ops for BeltBuckle, Fake Snecko Eye and Snecko Eye |
| `TryModifyCardBeingAddedToDeck` | Frozen Egg, Molten Egg, Toxic Egg, Fresnel Lens |
| `AfterCardChangedPiles` | BingBong, Book of Five Rings, Darkstone Periapt, Lucky Fysh, Hoarder (deck adds) |
| `ShouldGenerateTreasure` | Silver Crucible |
| `ModifyUnknownMapPointRoomTypes` | Golden Compass, Juzu Bracelet, card Lantern Key |
| `ModifyOddsIncreaseForUnrolledRoomType` | Deadly Events |
| `ModifyNextEvent` | card Lantern Key |

`modify_rewards` changes the descriptor list (`RewardSpec` classes in
`sts2.rewardspec`); it intentionally does not populate new card/relic rewards.
The caller must follow the game order: populate initial rewards, apply hooks,
populate newly appended rewards, then run before-offer side effects.  The
reward descriptors mark whether population has already happened.  Passing
`defer_after=True` leaves `AfterModifyingRewards` pending until
`HookEngine.after_modifying_rewards()` is called, so the exact game order
(populate new rewards, then run the after-hooks) can be reproduced.

`CardFactory.create_for_reward` follows `CardFactory.CreateForReward` rather
than the older single-step `generate_card_reward`: it resolves card pools from
the run's unlocked epochs, invokes `ModifyCardRewardCreationOptions` for every
card, applies the PlayerOdds rarity offset (including RollWithBaseOdds vs Roll
selection), honors `NoUpgradeRoll`, and calls the reward option hooks after all
cards.  Rarity rolls always use the player's Rewards RNG; `RngOverride` only
affects card picks and upgrade rolls.  Lasting Candy's nested one-card creation
uses source `Other`, the same rarity-odds type, `NoModifyHooks` and
`NoCardPoolModifications`, the original filter plus Power/duplicate filtering,
and its own upgrade roll.

The map resolver (`sts2.mapgen.UnknownOdds.roll` / `resolve_path`) accepts a
`hook_engine` for the unknown-room hooks.  `sts2.cardfactory.CardFactory`
implements per-card creation, rarity/upgrade rolls, creation-option hooks and
reward-option hooks; Lasting Candy's nested card is handled through it.

`sts2.rewardengine.CombatRewardBuilder` ties the layers together for a
post-combat reward set:

1. roll the potion drop (or apply White Beast Statue's forced drop without an
   RNG draw),
2. create the initial gold/potion/card/relic descriptors,
3. populate them in list order with `CardFactory`, `PotionFactory` and
   `RelicFactory`,
4. run `ModifyRewards` (including extra/replacement rewards), populate the new
   rewards, then run the deferred `AfterModifyingRewards`,
5. sort by `RewardsSetIndex` and run `BeforeCombatRewardOffered`.

The builder models the final-act boss empty initial reward set (hooks can
still add rewards) and lets callers supply the encounter-specific gold range
and `CombatRoom.ExtraRewards`.  It fails loudly for the Ironclad tutorial
context, and `should_give_rewards=False` returns an empty set without running
the reward-screen hooks (matching the UI's ProceedWithoutRewards path).
`CombatRewardBuilder.claim_gold` selects a populated gold reward through
`HookEngine.gain_gold`, including ModifyGoldGained and AfterGoldGained.
`claim_card`, `claim_potion` and `claim_relic` connect to
`sts2.runops.RunOperations` for out-of-combat selection:

* `add_card_to_deck` applies `TryModifyCardBeingAddedToDeck` (egg upgrades and
  Fresnel Lens Nimble) and `AfterCardChangedPiles`.  BingBong adds one clone
  and Hoarder adds two; each recursive add re-enters the same hook list, so
  Book of Five Rings/Lucky Fysh/Darkstone Periapt observe the clones too.  The
  outer listener list is snapshotted before hooks run, matching
  `RunState.IterateHookListeners`.
* `procure_potion` checks Sozu, finds the first free saved potion slot, adds
  the potion, and runs the out-of-combat `AfterPotionProcured` phase.
* `obtain_relic` adds the relic and removes non-stackable relics from the
  player/shared bags, then runs the acquired relic's own `AfterObtained`.
  The 31 direct handlers cover stat/gold/potion-slot
  effects, fixed-card grants, Cursed Pearl, Blood-Soaked Rose, Potion Belt,
  the Neow card relics, War Paint/Whetstone/Fragrant Mushroom's Niche-RNG
  upgrades, Pael's Horn, Sere Talon, and the out-of-combat no-op relics whose
  AfterObtained only applies a combat power. `PickupPlan` handles the other
  53 overrides, including 45 shared with ancient events. Orrery generates
  five separate card screens, Cauldron offers five potions, Dolly's Mirror
  copies a non-quest card and Byrdpip transforms eggs. Gnarled Hammer,
  Kifuda, Punch Dagger and Royal Stamp apply eligible enchantments. Royal
  Stamp shuffles the eligible list using Niche. Unknown acquisition hooks
  raise before registration.

Card-add and potion-procurement APIs are out-of-combat operations; combat
pile operations and in-combat BeltBuckle power updates are not modeled.

`sts2.shops.generate_shop_card_stock` accepts `hooks=` and applies egg/Fresnel
Lens results to card entries and Membership Card/Courier prices to the
post-sale prices (without consuming extra RNG).

CharacterCards is the only modifier implementing `ModifyMerchantCardPool`:
it appends the modifier character's unlocked card pool to character-card
entries only.  The append happens after the player's base pool has had
already-picked cards excluded, and the bonus cards are not excluded by that
base-pool used-card set.  The stock function therefore takes the precomputed
bonus pool separately; a caller with CharacterCards active but no bonus pool
raises before RNG use.

`sts2.shopengine.ShopInventoryBuilder` generates the full initial merchant
inventory in game order: cards, two Rewards-rarity relic rolls plus a Shop
slot (pulled from the back of the save's grab bag with the
`IsAllowedInShops` filter), three potions generated from the Shops RNG and
priced, then the card-removal entry (Inflation pricing and the Hoarder
availability hook).  The total is 14 Rewards and 28 Shops draws.

`sts2.shopengine.ShopInventoryBuilder.generate_session` wraps that initial
stock in `sts2.shop_session.ShopSession`.  Purchases follow
`MerchantEntry.OnTryPurchaseWrapper`: stock/gold checks, the entry-specific
acquisition order, `ShouldRefillMerchantEntry` restocking (The Courier) or
slot clearing, `AfterItemPurchased` (Maw Bank), and then
`ModifyMerchantCardCreationResults` on all still-stocked card entries.
Membership Card/The Courier price hooks are recomputed on every stock
snapshot.  Buying The Courier can itself enable restocking in the same
transaction.  Restocking consumes the same draws as the game: colored card
2 Rewards/2 Shops, colorless card 1 Rewards/2 Shops, relic 1 Rewards/1 Shops,
potion 0 Rewards/3 Shops.  Card restock exclusion uses the current inventory
(including the sold slot) and applies CharacterCards after the base-pool
exclusion.  Shop removal takes a caller-selected card; a purchase of
Membership Card/The Courier exposes the source quirk where a relic purchase
reports the post-acquisition price to `AfterItemPurchased` while losing the
pre-acquisition price.

Known unimplemented hook phases include:

* `BigGameHunter.ModifyGeneratedMap` (future act-map generation is not
  modeled); its elite card-reward effect is implemented.
* `ModifyCardRewardAlternatives` (PaelsWing), `ModifyGeneratedMap`, some
  map effects of acquired relics, `AfterRoomEntered`,
  `AfterCombatEnd`/combat hook phases, rest-site hooks, and potion use hooks.
  These exist in the extracted override inventory but are not executable
  here.
* Unhandled events, event combat transitions and incomplete multi-page
  choices or choice history. See the route-level coverage below.
* Updates to other pending card-reward screens when a relic is obtained.
* Card-reward reroll alternatives, multi-select hooks, some event card
  selections and the shop card-removal chooser UI.
* Card listeners in the new `AfterCardChangedPiles` path are not exhaustively
  guarded; the base game's SovereignBlade override is visual-only outside
  combat and is ignored.
* Map-point purchase histories (`BoughtRelics`, `BoughtPotions`,
  `BoughtColorless`, `CardsRemoved`) and the `SpoilsMap.BeforeCardRemoved`
  map-quest removal.  Removing a SpoilsMap raises instead.
* Per-relic `IsAllowed` pruning of the saved grab bag, the non-serialized
  multiplayer fallback deque, and new-run bag refresh.

## Event eligibility and queue

Every one of the 36 `EventModel.IsAllowed` overrides in the current build has
an executable implementation in `sts2/event_conditions.py`.  The eligibility
check uses live run/player state plus card metadata and relic tradability/pet
metadata.  If a future build adds a new custom condition, or a save contains an
event missing from the extracted table, evaluation fails loudly.

Known approximations in eligibility:

* Relic grab-bag availability checks whether any saved rarity deque
  (common/uncommon/rare/shop) is non-empty.  It does not re-run per-relic
  `RelicModel.IsAllowed` filtering.
* The four dynamic thresholds used by conditions (Dense Vegetation HP loss 8,
  Jungle Maze solo HP 18, Luminous Choir gold 149, Zen Weaver emotional cost
  125) are constants copied from the decompiled classes.
* Card metadata covers levels 0 and 1 and known permanent keyword changes from
  Goopy, Royally Approved, Steady, Tezcataras Ember and Souls Power.  It does
  not model other lasting card modifications outside upgrades/enchantments.

`sts2.event_queue.pull_next_event` mirrors
`RoomSet.EnsureNextEventIsValid` followed by `ActModel.PullNextEvent`:

1. Walk the saved current-act event pool from `events_visited`, skipping
   visited IDs and events whose `IsAllowed` is false.  Each skipped event
   advances the pointer.
2. Do not advance the pointer for the accepted event at pull time.
3. Apply `ModifyNextEvent` after selection (e.g. Lantern Key in act 3).
4. Add the resulting event ID to the visited list.
5. `mark_event_room_completed` advances the pointer for the completed room.

If no unique valid event remains, the game logs and repeats the next entry;
the resolver mirrors that fallback.  The functions mutate `RunView`; callers
should deep-copy it per branch.

Event RNG is not stored in the save.  `RunView.event_rng(event_id, owner_index,
is_shared)` derives it from the run seed, owner slot (zero for shared events)
and the game's XXH64 string hash.  The event-option runtime uses that stream
for the events whose `CalculateVars` consumes it; see the next section.

## Initial event-option runtime

`sts2.event_runtime.EventRuntime` executes the initial page for ten events:
Bugslayer, Byrdonis Nest, Drowning Beacon, Hungry for Mushrooms, Lost Wisp,
Potion Courier, Sunken Treasury, The Legends Were True, This or That, and
Unrest Site.

Choices keep the source-defined option order even where `eventinfo.json` sorts
option keys alphabetically.  Effects go through `RunOperations`: cards use the
card-add hook path, relics go through `AfterObtained`, and curses are added as
normal deck cards.  `ThisOrThat`, `SunkenTreasury` and `LostWisp` consume the
event RNG for their `CalculateVars` rolls with the source draw order.
`PotionCourier` and `TheLegendsWereTrue` use the player Rewards RNG where the
source calls `PlayerRng.Rewards`; random relic rewards use `RelicFactory`.
Drowning Beacon's climb loss, Unrest Site's max-HP loss and the relic and card
effects are applied in source order.

`EventRuntime.choose` returns an `EventOutcome`.  When the source event calls
`RewardsCmd.OfferCustom` with potion-only rewards, the outcome carries already
populated `PotionRewardSpec`s in `pending_rewards`; the caller decides whether
to claim or skip them through `RunOperations.procure_potion`.  This covers
Drowning Beacon's bottle, Potion Courier's potions and The Legends Were True's
slow-exit potion.  The game's `TryModifyRewards` hooks do not alter potion-only
lists, so no additional reward-population step is needed for those outcomes.

The runtime marks `player_dead` when HP reaches zero, but post-death event
continuation is not modeled.  All ten events are single-page; the batch has no
card-selection prompt, card-reward screen, combat transition, dynamic option or
choice-history state.  Random-relic options (This or That's ornate choice and
Unrest Site's kill choice) use `RelicFactory` first; if the pulled relic has an
unsupported `AfterObtained`, the call fails after the pull and player-RNG state
have already changed, so callers should discard that cloned branch.

## Route-level event coverage

The ten initial pages above, 54 `EventPlan` handlers and 2 special reward
handlers together cover 66/68 event definitions at least partially.
`event_effects.py` models selected multi-stage outcomes, deck targets,
card offers and Fake Merchant purchases. `route_events.py` handles
Colorful Philosophers and Room Full of Cheese. The route budget allows
up to 48 variants per route and 2304 per request.

`ancients.py` adds Neow, Orobas, Pael, Tanx, Tezcatara, Vakuu, Darv
and Nonupeipe. The eight pools contain 102 distinct relic options across
single-player and multiplayer. The route-specific pickup methods cover
45 effects at least partially and also serve generic pickups through
`PickupPlan`. Darv previews Dusty Tome on a copied Rewards
stream and consumes the draw on every executed choice when the tome is
offered. Glass Eye uses five independent 3-card offers. Sea Glass uses a
single 15-card grid from the chosen character.

Endless Conveyor rolls its first dish even for Observe Chef. Each meal
prefix includes the roll after the last purchase. Transformation and
upgrade draws share the dish RNG. Free golden fish still require enough
gold to enable the button. Every fifth dish skips the weighted roll.

When an event option starts combat, the route stops on that option with
`incomplete` set. Dense Vegetation applies its mimicked rest heal before
stopping, including Regal Pillow, Night Terrors and Stone Humidifier.
The other options remain available for independent replays.

Remaining gaps include the following.

* The two deprecated definitions lack route handlers. Map regeneration,
  wax relic expiration and complex nested reward choices remain limited.
* Event combat and minigame rewards, some dynamic choices and choice history.
* Event-epoch unlock gating and shuffled event-pool generation for a future act.
* Tutorial (`number_of_runs == 0`) special cases and future acts' ancient selection.

## Card/relic semantics

`sts2.modelrules` contains the card keyword/enchantment/removable rules used by
both the hook engine and event conditions.  `sts2.runview` provides cloneable
player/run state, flat saved-property access and the model RNG derivations.
`RunView.modifier_instances` preserves each modifier's saved properties (for
example CharacterCards' `CharacterModel`), while `RunView.modifiers` remains
the ordered id list used by hook discovery.

Use the test suite as the executable coverage map:

```powershell
python -m unittest discover -s tests -t . -v
```

New hook overrides or new custom event conditions should be added to the
support tables/condition class first, then covered by a test; the fail-loud
guards are intentional.
