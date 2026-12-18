# Events verified in this pass

Game-side event selection/choice RNG is separate from the player's reward RNG.
`sts2.events` records the verified reward/card-generation draw evidence; the
general event metadata, eligibility and queue layers live in
`sts2/eventdb.py`, `sts2/event_conditions.py` and `sts2/event_queue.py`.
The first executable initial-page handlers live in
`sts2/event_runtime.py`.

## Colorful Philosophers

Relevant dump: `events/dump_event_ColorfulPhilosophers.txt`.

For a chosen other-character pool, `OfferRewards` creates three card reward
screens:

* fixed rarities Common, Uncommon, Rare
* 3 cards per screen
* flags 0x11 = NoRarityModification | NoCardPoolModifications
* Uniform rarity selection, but **not** NoUpgradeRoll

Each card consumes one pick and one upgrade roll: 3 screens * 3 cards * 2 =
**18 Rewards draws**.  The chosen pool excludes the owner's own character pool.

The helper `sts2.events.colorful_philosophers_screens` implements the three
screens for a supplied other-class pool.  Option-color selection uses the
event's own RNG and is not modeled.

## Glass Eye (relic)

Relevant dump: `rewards/dump_GlassEye.txt`.

AfterObtained creates 5 `CardReward` screens with fixed rarities
Common, Common, Uncommon, Uncommon, Rare.  `ForNonCombatWithUniformOdds`
already adds NoUpgradeRoll, then `.WithFlags(1)` makes the final flags 3
(NoRarityModification | NoUpgradeRoll).  Each screen has 3 picks, so the total
is **15 Reward draws**.  In the reference save these draws are already in the
past.

## Room Full of Cheese

Relevant dump: `events/dump_event_RoomFullOfCheese.txt`.

* Gorge uses `ForNonCombatWithUniformOdds(pool, rarity == Common).WithFlags(1)`
  -> flags 3.  `CreateForReward(player, 8, ...)` yields **8 Common card picks**
  and consumes 8 draws.  The player chooses 2 of 8.
* Search grants a relic and consumes **0 Reward draws**.

Earlier notes that listed Gorge as 16 draws were wrong.

## Other events

The exploratory work found that SelfHelpBook, Symbiote and TeaMaster do not
consume the player's reward RNG.  Event choice effects and event-generated
reward screens are not all executable yet.

## Initial option runtime

`sts2.event_runtime.EventRuntime` ports the initial page of ten events:
Bugslayer, Byrdonis Nest, Drowning Beacon, Hungry for Mushrooms, Lost Wisp,
Potion Courier, Sunken Treasury, The Legends Were True, This or That and
Unrest Site.  The source option order is kept explicitly because
`eventinfo.json` sorts option keys alphabetically.

Verified event-RNG `CalculateVars` draws in this batch:

* This or That: `Rng.NextInt(41, 69)`.
* Sunken Treasury: `Rng.NextInt(16)` then `Rng.NextInt(61)`.
* Lost Wisp: `Rng.NextInt(-15, 16)`.

Drowning Beacon, Potion Courier and The Legends Were True choose potion
rewards through the player Rewards RNG exactly where `PlayerRng.Rewards` is
used in the source.  Their custom reward screens are returned as populated
`PotionRewardSpec` values in `EventOutcome.pending_rewards`; the caller can
claim or skip them.  Base-game reward-list hooks do not modify potion-only
custom reward lists.  This batch has no card-selection options, multi-page
transitions, event combats or generated card-reward screens; those event
classes still fail loudly.

## Event database, eligibility and queue

All 68 event classes and their 36 custom `IsAllowed` overrides are extracted
and implemented.  The queue logic follows `RoomSet.EnsureNextEventIsValid` and
`ActModel.PullNextEvent`: skip visited and disallowed events, apply
`ModifyNextEvent` after selection, add the chosen event to the visited set,
and advance the pointer when the room is marked visited.  See
`docs/HOOKS_EVENTS.md` and `sts2/event_queue.py`.

The event RNG is not stored in saves.  `EventModel.BeginEvent` constructs it
as:

```
seed = RunState.Rng.Seed
     + (IsShared ? 0 : OwnerSlotIndex)
     + StringHelper.GetDeterministicHashCode(Event.Id.Entry)
```

`StringHelper.GetDeterministicHashCode` is XXH64 of the UTF-8 entry text with
seed zero.  `sts2.hashing` and `sts2.runview.RunView.event_rng` implement this.
The event runtime consumes that RNG in the handlers whose `CalculateVars`
does.  The remaining events, dynamic options, card-selection prompts, card
reward screens and choice-history state remain open.
