# Tools

* `extract_game_data.py` — rebuild the card/pool/epoch tables from `sts2.dll`
  with `Dumper.dll` and (optionally) `CardInfo.dll`.
  * `pools` writes `data/pools/` and `data/card_names.txt` (including the five
    non-pool event/quest card classes).
  * `epochs` additionally writes the epoch card lists.
  * `cardinfo` writes `data/cardinfo.tsv` from the reflection helper.  The
    helper now also emits tags, keywords, gains-block, removable and upgrade
    level metadata.
* `extract_model_metadata.py` — rebuild `data/relicinfo.json`,
  `data/eventinfo.json`, `data/modifierinfo.json` and `data/potioninfo.json`
  from an ilspycmd decompilation of `sts2.dll` plus the bundled localization
  tables.  Potion pool membership/order comes from the decompiled
  `*PotionPool`/`*Epoch` classes.  Event records include localized page
  descriptions in addition to the option title/description tables.
  * Requires the decompiled source tree (not shipped in this methods
    repository).
  * Extracts local method override inventories; the Python implementations of
    the modeled hooks/event conditions live in `sts2/`.
* `index_il_dumps.py` — regenerate the categorized IL-dump index.

The C# dumper is a compiled helper; its source lives under
`reverse_engineering/dumper/`.  The tools here only orchestrate it and parse
its text output.

Requirements:

* .NET 9 runtime for the prebuilt helpers.
* Supply the path to `sts2.dll` with `--dll` or `STS2_DLL`. The reflection
  tools load dependencies from the directory containing that DLL.
* For localization extraction, use `--pck` or `STS2_PCK` to specify the
  local game package. Keep installation paths in your shell environment.
