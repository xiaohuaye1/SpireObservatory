"""Saved RoomSet cursors, encounter gold rules and explicit escape scenarios."""
from __future__ import annotations

import copy
import json
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache

from .data import data_dir
from .rewards import combat_gold_range
from .rng import f32

COMBAT_ROOMS = ("monster", "elite", "boss")


@lru_cache(maxsize=1)
def encounter_table():
    return json.loads((data_dir() / "encounters.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def monster_names():
    return json.loads((data_dir() / "monster_names.json").read_text(encoding="utf-8"))


def opening_monsters(run, encounter_id, total_floor=None):
    """GenerateMonsters uses its own seed. Never draw from a player's reward stream."""
    meta = encounter_table().get(encounter_id, {})
    kind = meta.get("formation")
    if not kind:
        return tuple(meta.get("monsters", ()))
    rng = run.encounter_rng(encounter_id, total_floor)

    def distinct(pool, count):
        candidates = list(pool)
        return tuple(candidates.pop(rng.next_int(0, len(candidates))) for _ in range(count))

    small = ("LEAF_SLIME_S", "TWIG_SLIME_S")
    medium = ("LEAF_SLIME_M", "TWIG_SLIME_M")
    if kind == "BOWLBUGS_NORMAL":
        return ("BOWLBUG_ROCK", *distinct(("BOWLBUG_EGG", "BOWLBUG_SILK", "BOWLBUG_NECTAR"), 2))
    if kind == "BOWLBUGS_WEAK":
        return ("BOWLBUG_ROCK", rng.next_item(("BOWLBUG_EGG", "BOWLBUG_NECTAR")))
    if kind == "RUBY_RAIDERS_NORMAL":
        return distinct(("AXE_RUBY_RAIDER", "ASSASSIN_RUBY_RAIDER", "BRUTE_RUBY_RAIDER",
                         "CROSSBOW_RUBY_RAIDER", "TRACKER_RUBY_RAIDER"), 3)
    if kind == "FLYCONID_NORMAL":
        return (rng.next_item(medium), "FLYCONID")
    if kind == "SLIMES_NORMAL":
        return ("TWIG_SLIME_M", "LEAF_SLIME_M", *(small if rng.next_bool() else small[::-1]))
    if kind == "SLIMES_WEAK":
        first, last = distinct(small, 2)
        return (first, rng.next_item(medium), last)
    if kind == "SLITHERING_STRANGLER_NORMAL":
        roll = rng.next_int(0, 3)
        if roll == 0:
            allies = ("SNAPPING_JAXFRUIT",)
        elif roll == 1:
            allies = (rng.next_item(medium),)
        else:
            allies = (rng.next_item(small), rng.next_item(small))
        return (*allies, "SLITHERING_STRANGLER")
    raise ValueError(f"未知敌人组合：{kind}")


def enemy_label(monster_ids):
    names = monster_names()
    entries = (mid.removeprefix("MONSTER.") for mid in monster_ids if isinstance(mid, str) and mid)
    counts = Counter(names.get(entry, entry) for entry in entries)
    return "、".join(f"{name} ×{n}" if n > 1 else name for name, n in counts.items())


def describe_encounter(step, run, encounter_id, saved=None):
    recorded = (saved or {}).get("monster_ids")
    step["encounterId"] = encounter_id
    step["enemies"] = enemy_label(recorded or opening_monsters(run, encounter_id)) or "敌人未知"


def gold_proportion(escaped: int, spawned: int) -> float:
    """EncounterModel counts all spawned enemies, including reinforcements."""
    if (type(escaped) is not int or type(spawned) is not int
            or not 0 <= escaped <= spawned or not 1 <= spawned <= 2**31 - 1):
        raise ValueError("敌人总数须为正整数，逃跑数须在 0 和总数之间。")
    return f32(1.0 - f32(f32(escaped) / f32(spawned)))


def saved_combat(save):
    room = save.raw.get("pre_finished_room") or {}
    if room.get("room_type") not in COMBAT_ROOMS or room.get("is_pre_finished") is False:
        return None
    result = copy.deepcopy(room)
    if len(save.history) > save.current_act_index:
        history = save.history[save.current_act_index]
        if history:
            rooms = history[-1].get("rooms") or []
            if rooms and rooms[-1].get("room_type") == room["room_type"]:
                last = rooms[-1]
                if not result.get("encounter_id"):
                    result["encounter_id"] = last.get("model_id")
                if result["encounter_id"] == last.get("model_id") and last.get("monster_ids"):
                    result["monster_ids"] = list(last["monster_ids"])
    return result


@dataclass
class EncounterQueue:
    normal: tuple[str, ...] = ()
    elite: tuple[str, ...] = ()
    boss: str | None = None
    second_boss: str | None = None
    normals_seen: int = 0
    elites_seen: int = 0
    bosses_seen: int = 0
    current: dict | None = None

    @classmethod
    def from_save(cls, save):
        rooms = save.act().raw.get("rooms") or {}
        table = encounter_table()

        def queue(kind, room):
            # RoomSet.FromSave drops deprecated and mismatched encounters.
            return tuple(e for e in rooms.get(kind + "_encounter_ids") or ()
                         if table.get(e, {}).get("room") == room)

        def seen(kind):
            value = rooms.get(kind + "_encounters_visited", 0)
            if type(value) is not int or value < 0:
                raise ValueError("遭遇队列计数无效。")
            return value

        return cls(queue("normal", "monster"), queue("elite", "elite"),
                   rooms.get("boss_id"), rooms.get("second_boss_id"),
                   seen("normal"), seen("elite"), seen("boss"), saved_combat(save))

    def take(self, room):
        if room == "monster":
            index = self.normals_seen
            self.normals_seen += 1
            return self.normal[index % len(self.normal)] if self.normal else None
        if room == "elite":
            index = self.elites_seen
            self.elites_seen += 1
            return self.elite[index % len(self.elite)] if self.elite else None
        if room == "boss":
            result = self.second_boss if self.bosses_seen and self.second_boss else self.boss
            self.bosses_seen += 1
            return result
        raise ValueError("非战斗房间没有遭遇队列。")


def encounter_rewards(encounter_id, room, ascension, *, saved=None, escape=None):
    """Return the inclusive bounds before scaling, proportion and reward eligibility."""
    meta = encounter_table().get(encounter_id, {})
    if meta.get("room", room) != room:
        raise ValueError("存档中的遭遇类型与房间不匹配。")
    bounds = tuple(meta["gold"]) if "gold" in meta else combat_gold_range(room, ascension)
    ratio = 1.0
    if saved is not None:
        if escape is not None:
            raise ValueError("当前战斗已保存结算比例，无法再修改逃跑数。")
        if room == "monster":
            value = saved.get("reward_proportion", saved.get("gold_proportion", 1.0))
            if type(value) not in (int, float) or not 0 <= value <= 1:
                raise ValueError("存档中的金币比例无效。")
            ratio = f32(value)
    elif escape is not None:
        if room != "monster" or not isinstance(escape, dict):
            raise ValueError("只有普通战斗可试算敌人逃跑。")
        if meta.get("gremlin"):
            # GremlinMercNormal ignores the escape count except for Fat Gremlin.
            escaped = escape.get("fatGremlinEscaped")
            stolen = escape.get("goldStolen", False)
            if type(escaped) is not bool or type(stolen) is not bool:
                raise ValueError("请指定胖地精是否逃跑及金币是否被偷。")
            ratio = (0.0 if stolen else 0.5) if escaped else 1.0
        else:
            ratio = gold_proportion(escape.get("escaped"), escape.get("spawned"))
    return bounds, ratio, meta.get("rewards", True)
