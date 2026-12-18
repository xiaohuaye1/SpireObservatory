# Cards and combat rewards

Relevant dumps: `rewards/dump_Odds_CardRarityOdds.txt`,
`rewards/dump_Factories_CardFactory.txt`,
`rewards/dump_Runs_CardCreationOptions.txt`,
`rewards/dump_Rewards_CardReward.txt`, `rewards/dump_Odds_PotionRewardOdds.txt`,
`rewards/dump_Rewards_GoldReward.txt`, `rewards/dump_GlassEye.txt`,
`events/dump_event_ColorfulPhilosophers.txt`,
`events/dump_event_RoomFullOfCheese.txt`.

## Card rarity

`CardRarityOdds` has A7 branches selected by `AscensionHelper.GetValueIfAscension(7,
ascensionValue, baseValue)`.  At A10:

| Source | Common | Uncommon | Rare |
|---|---:|---:|---:|
| Monster / regular | 0.615 | 0.37 | 0.0149 |
| Elite | 0.549 | 0.40 | 0.05 |
| Boss | 0 | 0 | 1 |
| Shop | 0.585 | 0.37 | 0.045 |

For ascension <7 the values are Monster .6/.37/.03, Elite .5/.4/.1, Shop
.54/.37/.09.

`RollWithoutChangingFutureOdds(type, offset)` uses:

1. `rareChance = rareBase + offset`
2. `uncommonChance = uncommonBase`
3. roll < rareChance => Rare
4. roll < uncommonChance + rareChance => Uncommon
5. else Common

For Boss the offset is treated as 0.  A rare resets the offset to -0.05; other
rarities add `RarityGrowth` capped at 0.4.  `RarityGrowth` is 0.01 below A7 and
0.005 at A7+.

`RollWithBaseOdds(type)` ignores the accumulated offset entirely (it is not
the same as `RollWithoutChangingFutureOdds`, which uses the offset without
updating it).

Shop rolls use `RollWithoutChangingFutureOdds(Shop)` and do not mutate the
offset.  The `CardFactory.CreateForMerchant` path calls that directly.

## Card factory flags

`CardCreationFlags`: NoRarityModification=1, NoUpgradeRoll=2,
NoHookUpgrades=4, NoModifyHooks=8, NoCardPoolModifications=16,
NoCardModelModifications=32, ForceRarityOddsChange=64, IsCardReward=128,
IsFromCombat=256.

The RNG-relevant standard-reward behavior (rarity roll, picks, upgrade roll)
corresponds to flags without the NoRarityModification or NoUpgradeRoll bits;
the exploratory model used `0x180` (IsCardReward | IsFromCombat).  Colorful
Philosophers uses flags `0x11` (NoRarityModification, NoCardPoolModifications)
with Uniform rarity.  Glass Eye and Gorge use flags `0x3`
(NoRarityModification, NoUpgradeRoll) with Uniform rarity.

`ForNonCombatWithUniformOdds` itself adds NoUpgradeRoll (2).  Therefore:

* Colorful Philosophers: 3 screens x 3 cards x (pick + upgrade) = 18 draws.
* Glass Eye: 5 screens x 3 picks, no upgrades = 15 draws.
* Gorge: 8 cards, no rarity/upgrade rolls = 8 draws.

Do not confuse a missing rarity roll with a missing upgrade roll.

## `CreateForReward`

For a standard card reward, each option:

1. Chooses a rarity with `CardRarityOdds.Roll` (which advances the offset)
   using the current pool of not-yet-offered cards.
2. Picks uniformly with `Rewards.NextInt(0, count)`.
3. If it is not a `NoUpgradeRoll` screen, rolls one Rewards NextFloat for the
   upgrade.  The base passed by standard card rewards is 0; non-rares get
   `CurrentActIndex * UpgradedCardOddScaling`.  At A7+ scaling is 0.125; below
   A7 it is 0.25.  Rare cards do not get the act scaling.

The roll is consumed even for an unupgradable card.

`GetNextAllowedRarity` cycles Common -> Uncommon -> Rare -> Common, after the
offset has already been updated from the originally rolled rarity.

Duplicates within one screen are excluded by class.

## Post-combat order

`CardReward` and combat reward generation consume:

1. Potion-drop roll (one Reward draw; elite bonus = 0.25 * 0.5; win -> -0.1,
   loss -> +0.1).  White Beast Statue forces a drop without drawing or changing
   the odds.
2. Gold reward (one Reward `NextInt` over the encounter's inclusive range).
3. If potion dropped: one Reward NextFloat for potion rarity and one `NextInt`
   for the pick (out-of-combat potion pool).
4. Card reward: as above.
5. If elite: one Reward NextFloat for elite relic rarity, then one pull from
   the player's saved relic grab bag.

The elite relic rarity thresholds are .5/.83: <.5 common, <.83 uncommon, else
rare.

## Full reward-set hooks

`RewardsSet.GenerateWithoutOffering` then:

1. populates all initial rewards (including room extra rewards),
2. calls `Hook.ModifyRewards` (extra/replacement rewards),
3. populates only the newly added/replaced, previously unpopulated rewards,
4. calls `Hook.AfterModifyingRewards`,
5. sorts by `RewardsSetIndex` (gold 1, potion 2, relic 3, card 5), then
   `BeforeCombatRewardOffered` is called by CombatRoom.

`sts2.rewardengine.CombatRewardBuilder` implements this sequence with
`CardFactory`, `PotionFactory` and `RelicFactory`.

Final-act boss rooms short-circuit `WithRewardsFromRoom`: there are no base
gold/potion/card rewards, no potion-drop roll and no `ExtraRewards`, but the
empty set still goes through `ModifyRewards` and `BeforeCombatRewardOffered`.
Rewards can therefore still be added by hooks.  The builder models this.

The first-run Ironclad tutorial branch replaces normal rewards with
hand-authored cards/potions/relics; it is not modeled and the builder raises
instead.

## Relic glass eye

`GlassEye.AfterObtained` builds 5 `CardReward` objects with fixed rarity list
`[Common, Common, Uncommon, Uncommon, Rare]`, 3 cards each, flags 3.  It
consumes 15 Reward draws.  This is history when the reference save is loaded;
see `docs/CORRECTIONS.md`.

## Gold

`EncounterModel.MinGoldReward/MaxGoldReward` are 10/20 (monster), 35/45
(elite), and 100/100 (boss), multiplied by 0.75 from ascension 3 onward with
integer truncation.  `GoldReward.Populate` rolls `NextInt(min, max+1)`.
`sts2.rewards.combat_gold_range` exposes the resulting inclusive ranges.
Event encounters can override these ranges (for example
`FakeMerchantEventEncounter` uses 300/300); the builder accepts the final
encounter range explicitly.

Treasure gold uses `NextInt(42,53)` from the player's Rewards RNG, then the
A3+ 0.75 multiplier; see `sts2.rewards.treasure_gold`.

Reward-generation modifiers from relics/modifiers (for example Midas, Vintage,
Prayer Wheel, Black Star, Lava Rock, Wongo) are modeled by `HookEngine`.
Gold *gain* modifiers (Bowler Hat, Ectoplasm, Dragon Fruit) are applied by
`CombatRewardBuilder.claim_gold`; event-choice gold effects are still
unmodeled.
