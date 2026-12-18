# Reverse-engineering toolkit

This directory is the evidence and tooling side of the project.  The Python
library under `sts2/` is the consumer-facing side.

## Dumper

`dumper/Dumper.cs` is a small metadata + IL disassembler that needs no
third-party libraries.  The prebuilt `Dumper.dll` targets .NET 9.

```powershell
dotnet reverse_engineering/dumper/Dumper.dll ./sts2.dll types Rng
dotnet reverse_engineering/dumper/Dumper.dll ./sts2.dll dump MegaCrit.Sts2.Core.Odds.CardRarityOdds --il
dotnet reverse_engineering/dumper/Dumper.dll ./sts2.dll method MegaCrit.Sts2.Core.Factories.CardFactory CreateForReward --il
dotnet reverse_engineering/dumper/Dumper.dll ./sts2.dll decls CardReward
dotnet reverse_engineering/dumper/Dumper.dll ./sts2.dll xref get_ShopRareOdds
dotnet reverse_engineering/dumper/Dumper.dll ./sts2.dll fld 18B1B068D9CB714C588836DA72E4BB059519DA941DA1C9A4F76348BD7F6F49F6
```

Modes in the current binary: `types`, `dump`, `method`, `const`, `fld`,
`decls`, `xref`; `--il` is accepted with `dump`.

The source is under `dumper/Dumper.cs` with a project file.  The prebuilt
binary is retained; the project files can be rebuilt in an SDK-equipped
environment.

`reflection/` contains four older reflection helpers and their prebuilt DLLs:

* `CardInfo` — instantiates card classes and prints metadata and per-upgrade
  card properties (tags, keywords, gains block, removable, max upgrade level).
* `PoolTest` — prints pool counts/samples.
* `ReflectTest` — arbitrary property inspection helper.
* `TypeList` — metadata type listing.

Pass the path to `sts2.dll` as the first argument to the reflection helpers.
`CardInfo`, `PoolTest` and `ReflectTest` look for dependencies beside that DLL.

## PCK localization extraction

Set `STS2_PCK` to the path of your local `SlayTheSpire2.pck` file or use
`--pck` with either PCK script. The command-line argument takes precedence.

```powershell
python reverse_engineering/pck/extract_pck_json.py `
  --pck .\SlayTheSpire2.pck `
  --out-dir data/localization `
  localization/zhs/cards.json localization/zhs/events.json `
  localization/zhs/relics.json localization/zhs/potions.json `
  localization/zhs/ancients.json localization/zhs/modifiers.json `
  localization/zhs/enchantments.json localization/zhs/powers.json `
  localization/zhs/afflictions.json `
  localization/eng/cards.json
```

`tools/extract_model_metadata.py` additionally scans the decompiled event and
relic model classes for override inventories.  The decompiled source tree is
kept outside this methods repository; only the generated JSON tables are
checked in.

The script searches the Godot PCK file table for the path, reads the
offset/size fields, and pretty-prints JSON.  `find_pck_text.py` is a small
search helper for locating raw localization keys.

## IL dumps

`il_dumps/` is categorized by subsystem; see `il_dumps/INDEX.md`.  The files
are raw metadata/IL text produced by Dumper.  Key categories:

* `rng/` — `Rng`, `MegaRandom`, RNG-set plumbing.
* `rewards/` — card creation, rarity odds, Reward* classes, Glass Eye.
* `shops/` — merchant inventory/entry classes and CardFactory.
* `map/` — map point, room creation, unknown-room selection.
* `events/` — selected events plus event model helpers.
* `cards/` — card/pool definitions, including extracted pool IL.
* `encounters/`, `relics/`, `progression/`, `misc/`.

`metadata/` contains whole-type and method-use helper dumps (`alltypes.txt`,
`decls_reward_hooks.txt`, `xref_rewards_rng.txt`).

## Notes

The subsystem notes under `notes/` record the exact facts used by the Python
library:

* `RNG.md`
* `CARD_REWARDS.md`
* `POTIONS.md`
* `SHOPS.md`
* `MAP.md`
* `EVENTS.md`
* `CARDS.md`

See `../docs/CORRECTIONS.md` for the RNG-state and Gorge pitfalls discovered
while turning the exploratory scripts into this package.
