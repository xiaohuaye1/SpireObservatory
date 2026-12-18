"""Extract combat rewards and opening lineups. Pass exported monsters.json as argv[2] to refresh names."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from extract_model_metadata import slugify


def lineup(path, source):
    # AllPossibleMonsters also lists later summons. Only read GenerateMonsters.
    body = re.search(r"GenerateMonsters\(\)\s*\{(.*?)\n\t\}", source, re.S)[1]
    if "base.Rng.NextItem" in body or "base.Rng.NextBool" in body:
        return {"formation": slugify(path.stem)}
    ids = [slugify(n) for n in re.findall(r"ModelDb\.Monster<(\w+)>", body)]
    if path.stem == "DenseVegetationEventEncounter":
        ids *= 4  # One per wriggler slot.
    if not ids:
        raise ValueError(f"unknown starting enemies: {path}")
    return {"monsters": ids}


def monster_names(path):
    loc = json.loads(path.read_text(encoding="utf-8-sig"))
    names = {key[:-5]: title for key, title in loc.items() if key.endswith(".name")}
    for part in ("FRONT", "MIDDLE", "BACK"):
        names["DECIMILLIPEDE_SEGMENT_" + part] = names["DECIMILLIPEDE_SEGMENT"]
    # The serial number comes from profile progress, outside the run save.
    names["TEST_SUBJECT"] = names["TEST_SUBJECT"].split(" #")[0]
    return names


def extract(root: Path):
    result = {}
    for path in sorted((root / "MegaCrit.Sts2.Core.Models.Encounters").glob("*.cs")):
        source = path.read_text(encoding="utf-8-sig")
        if path.stem == "DeprecatedEncounter" or "abstract class" in source:
            continue
        room = re.search(r"RoomType => RoomType\.(\w+);", source)
        if not room:
            raise ValueError(f"unknown encounter room type: {path}")
        meta = {"room": room[1].lower(), **lineup(path, source)}
        if "MinGoldReward" in source or "MaxGoldReward" in source:
            meta["gold"] = [int(re.search(fr"{k}GoldReward => (\d+);", source)[1])
                            for k in ("Min", "Max")]
        if "ShouldGiveRewards => false" in source:
            meta["rewards"] = False
        if "CalculateGoldProportion" in source:
            if path.stem != "GremlinMercNormal":
                raise ValueError(f"new escape rule: {path}")
            meta["gremlin"] = True
        result["ENCOUNTER." + slugify(path.stem)] = meta
    if not result:
        raise ValueError("no encounter sources found")
    return result


if __name__ == "__main__":
    data = extract(Path(sys.argv[1]))
    path = Path(__file__).resolve().parents[1] / "data" / "encounters.json"
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    if len(sys.argv) > 2:
        names = monster_names(Path(sys.argv[2]))
        path.with_name("monster_names.json").write_text(
            json.dumps(names, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"{len(data)} encounters extracted")
