# Cards, pools and epochs

Relevant dumps: `cards/pool_*.il.txt`,
`cards/dump_Models_CardPoolModel.txt`, `progression/*`,
`cards/dump_CardMultiplayerConstraint.txt`.

## Pools

`CardPoolModel.GenerateAllCards()` returns a fixed array in a deliberate order.
The Python files under `data/pools/` preserve that order.  The reference
counts are:

* characters: Ironclad 90, Silent 91, Defect 91, Regent 91, Necrobinder 91
* auxiliary: Colorless 65, Curse 18, Status 12, Event 28, Token 14

`GetUnlockedCards(unlockState, multiplayerConstraint)` first calls
`FilterThroughEpochs` and then removes cards based on the multiplayer mode:

* mode 1 (singleplayer) removes MultiplayerOnly cards
* mode 2 (multiplayer) removes SingleplayerOnly cards

At the time of extraction no card carries `SingleplayerOnly`; 37 carry
`MultiplayerOnly`.

## Epoch filtering

Character pools filter epochs 2, 5 and 7 of their own character:

* `Ironclad2Epoch`, `Ironclad5Epoch`, `Ironclad7Epoch`
* etc.

The Colorless pool filters Colorless1..Colorless5.  Each epoch's card list is
extracted from its static `get_Cards` IL into `data/epochs/<EPOCH_ID>.txt`.
Lore/other epochs are not card-filter epochs.

The reference players illustrate the filter: p0 has all Necrobinder epochs, so
91 cards; p1 lacks Silent5 and Silent7 (and Silent6, which has no card list),
so 85 cards.

## Metadata

`data/cardinfo.tsv` is produced by the reflection helper, which instantiates
each card model and reads: id, rarity, type, multiplayer constraint,
upgradability, max upgrade level, tags, keywords, gains-block, removable, and
the same properties after one upgrade.  `data/card_names.txt` is the union
used as helper input.  Localized titles/descriptions are in
`data/localization/`; energy costs and numeric effects are still absent.

## Merchant / reward pool operations

* Merchant colored cards: `GetUnlockedCards`, then remove Basic, then select
  by type/rarity excluding duplicates.
* Standard card rewards: reward-eligible rarities Common/Uncommon/Rare,
  unlocked, multiplayer-filtered, excluding duplicate offers.
* Colorless merchant stock: Colorless pool, fixed Uncommon and Rare slots.

## Adding a card to the deck

`CardPileCmd.Add(card, PileType.Deck)` with no old pile runs:

1. All listeners' `TryModifyCardBeingAddedToDeck` (then a second pass for the
   Late variant).  In this build only Frozen Egg, Molten Egg, Toxic Egg and
   Fresnel Lens implement it on relics:
   * egg upgrades a matching Power/Attack/Skill if `CurrentUpgradeLevel <
     MaxUpgradeLevel`; it replaces the card with an upgraded clone;
   * Fresnel Lens replaces the card with a Nimble-enchanted clone when
     `Nimble.CanEnchant` succeeds (Attack/Skill/Power and `GainsBlock`, with
     no existing incompatible enchantment).  The check uses the card's
     current upgrade level, so egg upgrades that ran earlier are visible.
2. Add the resulting card to the deck.
3. `Hook.AfterCardChangedPiles(card, PileType.None, clonedBy)` iterates all
   listeners (cards, relics, potions, modifiers):
   * BingBong (relic): once per non-cloned added card, adds one clone with
     `clonedBy = BingBong`;
   * Hoarder (modifier): adds two clones with `clonedBy = Hoarder`;
   * the clones re-enter `CardPileCmd.Add`, so they run the egg/Fresnel checks
     and all AfterCardChangedPiles listeners again.  BingBong/Hoarder skip
     because `clonedBy != null`;
   * Book of Five Rings increments its `CardsAdded` saved property for every
     deck addition (including clones), healing 20 every fifth;
   * Darkstone Periapt gives +6 max HP for a Curse added to the deck;
   * Lucky Fysh gains 15 gold through `PlayerCmd.GainGold` for every deck
     addition (including clones), so its gold gain also runs Bowler Hat/
     Ectoplasm/Dragon Fruit hooks;
   * the card listener SovereignBlade overrides AfterCardChangedPiles, but
     its effect is combat VFX/state only.
4. The listener list is snapshotted before iteration; clones added during the
   outer pass are handled by their own nested passes, not appended to the
   outer pass.

`sts2.runops.RunOperations.add_card_to_deck` models this out-of-combat path.

## Relic and potion acquisition

`RelicCmd.Obtain` appends the relic, removes non-stackable relics from both
relic bags, sets `FloorAddedToDeck`, then awaits `AfterObtained`.  The current
library acquires relics with no `AfterObtained` override and 31 relic classes
with implemented direct AfterObtained effects (HP/gold/potion slots,
fixed-card grants, Cursed Pearl, Blood-Soaked Rose, Neow relics,
War Paint/Whetstone/Fragrant Mushroom Niche upgrades, Pael's Horn,
Sere Talon, and out-of-combat no-op combat relics); other AfterObtained
relics raise before mutation.

`PotionCmd.TryToProcure` first checks `ShouldProcurePotion` (Sozu), then finds
the first null potion slot, then runs `AfterPotionProcured`.  In this build
the only AfterPotionProcured relic is BeltBuckle; outside combat its effect
is status-only, while in combat it changes Dexterity powers.

Obtaining a relic also fires `Player.RelicObtained`, which lets pending
`CardReward` screens re-run relic reward-option/modification hooks.  That
cross-reward-screen update is not modeled.
