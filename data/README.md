# Data tables

All files here were extracted from the local Slay the Spire 2 installation.
They are data, not executable code.

## Files

* `cardinfo.tsv` — metadata for all 596 card classes, including the 5
  non-pool event/quest cards.  Columns: class name, `CARD.*` id, rarity, type,
  multiplayer constraint, upgradable, max upgrade level, tags, keywords,
  gains-block, removable, and the same fields after one upgrade.
* `relicinfo.json` — 299 relics: id, class name, rarity, localized title and
  description, merchant base cost, override method inventory, saved
  properties, shop/pickup/pet flags.
* `eventinfo.json` — 68 events (9 ancient), act membership and order, shared
  pool/order, `IsShared`/localization table, custom-`IsAllowed` marker, and
  localized static page descriptions and option pages (227 pages including
  result pages; 87 pages with 202 options).
* `modifierinfo.json` — 17 run modifiers with titles, descriptions and
  override inventories.
* `potioninfo.json` — 65 potions with rarity, localized title/description and
  combat-generation flag, plus the ordered shared potion pool (45) and each
  character's unlocked potion bucket (3).  Shared-pool epoch gates and the
  character-pool unlock epochs are included so reward generation respects the
  player's unlock state.
* `pools/` — ordered card-class lists.
  * `pools/characters/{Ironclad,Silent,Defect,Regent,Necrobinder}.txt`
  * `pools/auxiliary/{Colorless,Curse,Status,Event,Token}.txt`
  * `pools/index.json` records the pool class, count, and epoch-filter IDs.
* `epochs/` — text files of cards gated by each card epoch, plus `index.json`.
* `localization/` — extracted localization JSONs for cards, events, relics,
  potions, ancients, modifiers, enchantments, powers and afflictions.
* `saves/current_run_mp.save` — a sanitized two-player test fixture.
  Player references use IDs 1 and 2 throughout. Timestamps and map drawings
  have been cleared. Keep live saves outside this repository.
* `card_names.txt` — union of pool cards plus the non-pool event/quest cards,
  used as input to the CardInfo helper.

## Regenerating

The primary data-extraction tool is:

```powershell
python tools/extract_game_data.py --dll ./sts2.dll pools epochs cardinfo
python tools/extract_model_metadata.py --decompiled-dir ./decompiled
```

The `pools` step calls the metadata dumper for every card pool; `epochs` also
extracts the card lists referenced by each pool's `FilterThroughEpochs`.
`cardinfo` reuses the prebuilt reflection helper
`reverse_engineering/reflection/CardInfo/CardInfo.dll`.

`CardInfo` resolves dependencies beside the supplied `sts2.dll`.
See `reverse_engineering/README.md` for details.

`extract_model_metadata.py` reads an ilspycmd-decompiled game tree (it does not
execute the game) and writes the relic/event/modifier/potion JSON tables.  The
decompiled tree itself is analysis-side evidence and is not shipped here.
The potion pool files are derived from the decompiled epoch/pool classes so
the `GetUnlockedPotions` ordering and gating match `PotionFactory`.

The `.txt`/`.json` files preserve the order used by the game's
`GenerateAllCards` and `get_Cards` methods.  Do not sort them: reward selection
depends on this order.

The localization JSONs are direct PCK extracts.  They can be refreshed with
`reverse_engineering/pck/extract_pck_json.py`; see
`reverse_engineering/README.md`.
