"""Validate the saved DAG before walking it. Never enumerate past prefixes."""
from __future__ import annotations

from dataclasses import dataclass

from .encounters import COMBAT_ROOMS, enemy_label, opening_monsters, saved_combat
from .mapgen import FIXED_MAP_TYPES, MapGraph, MapNode
from .save import SaveFile

Coord = tuple[int, int]
Path = tuple[MapNode, ...]
MAX_PATHS = 1024


def _coord(raw: dict) -> Coord:
    if not isinstance(raw, dict):
        raise ValueError("地图缺少坐标。")
    col, row = raw.get("col"), raw.get("row")
    if not (type(col) is int and type(row) is int and 0 <= col < 32 and 0 <= row <= 64):
        raise ValueError("地图坐标越界或不完整。")
    return col, row


@dataclass
class RemainingMap:
    graph: MapGraph
    current: Coord | None
    pending: bool
    previous: str
    paths: list[Path]
    notes: list[str]
    display: dict


def _display_map(save, graph, start, starts, visited, history):
    """Keep the original graph and recorded trail separate from simulated paths."""
    coords = dict.fromkeys([*graph.points, graph.boss, graph.last_boss])
    nodes = [[*c, graph.node_type(c)] for c in coords]
    edges = [(c, child) for c in coords for child in graph.children(c)]
    if start is not None and start not in graph.points:
        nodes.append([*start, "ancient"])
        edges.extend((start, child) for child in starts)

    trail = []
    prior_floors = sum(len(act) for act in save.history[:save.current_act_index])
    for index, coord in enumerate(visited):
        item = {"coord": coord}
        if index < len(history):
            rooms = history[index].get("rooms") or []
            if rooms:
                item["room"] = rooms[-1].get("room_type")
                fight = next((r for r in reversed(rooms) if r.get("room_type") in COMBAT_ROOMS), None)
                if fight:
                    monsters = fight.get("monster_ids") or opening_monsters(
                        save, fight.get("model_id"), prior_floors + index + 1)
                    item["enemies"] = enemy_label(monsters)
        trail.append(item)
    return dict(nodes=nodes, edges=edges, trail=trail)


def remaining_map(save: SaveFile, position: str = "auto") -> RemainingMap:
    if position not in ("auto", "after", "include"):
        raise ValueError("起算位置无效。")
    if not 0 <= save.current_act_index < len(save.acts):
        raise ValueError("存档缺少当前幕。请选择进行中的对局存档。")
    raw = save.act().map_data
    if not raw or not raw.get("boss") or not raw.get("points"):
        raise ValueError("当前幕没有已生成的地图。请在进入地图后重新存档。")
    if len(raw["points"]) > 512:
        raise ValueError("地图节点过多。")
    boss = _coord(raw["boss"]["coord"])
    if raw.get("second_boss") and _coord(raw["second_boss"]["coord"])[1] <= boss[1]:
        raise ValueError("第二个首领的位置须在首个首领之后。")
    points = {_coord(p["coord"]) for p in raw["points"]}
    if len(points) != len(raw["points"]):
        raise ValueError("存档地图含重复坐标。")
    for p in raw["points"]:
        if p.get("type") not in (*FIXED_MAP_TYPES, "unknown"):
            raise ValueError(f"暂不支持这种地图节点：{p.get('type')}")
        parent = _coord(p["coord"])
        children = [_coord(c) for c in p.get("children", [])] or [boss]
        if len(children) != len(set(children)):
            raise ValueError("地图有重复连线。")
        for child in children:
            if child != boss and child not in points:
                raise ValueError("地图连线指向不存在的房间。")
            if child[1] <= parent[1] and parent != boss:
                raise ValueError("地图连线没有前进，无法推演。")
    start = raw.get("start") or {}
    start_coord = _coord(start["coord"]) if start else None
    starts = [_coord(c) for c in raw.get("start_coords", []) or start.get("children", [])]
    if not starts or not set(starts).issubset(points | {boss}):
        raise ValueError("当前幕缺少有效起点。")
    graph = MapGraph(raw)
    visited = [_coord(c) for c in save.raw.get("visited_map_coords", [])]
    current = visited[-1] if visited else None
    history = save.history[save.current_act_index] if len(save.history) > save.current_act_index else []
    pre = save.raw.get("pre_finished_room") or {}
    notes = []
    if not current and history:
        raise ValueError("已有本幕历史，但存档缺少当前位置，无法确定起点。")
    if current and current not in (start_coord, boss, graph.last_boss) and current not in points and current[1]:
        raise ValueError("当前位置不在已保存的地图上。")
    # EnterMapPointInternal saves before RollRoomTypeFor / AppendToMapPointHistory.
    # CombatManager saves after AfterCombatEnd but before generating rewards.
    pending = position == "include" or (position == "auto" and (
        saved_combat(save) is not None or (not pre and len(visited) == len(history) + 1)))
    opening = ()
    if not current or current == start_coord or not current[1]:
        roots = sorted(set(starts))
        pending = False
        if not history and not pre and position != "after":
            if start.get("type") == "ancient" and save.act().raw.get("rooms", {}).get("ancient_id"):
                opening = (MapNode(*start_coord, "ancient"),)
                pending = True
            else:
                notes.append("尚无本幕开场结算记录，按现有牌组和随机状态从第一层推演。")
    else:
        roots = [current] if pending else graph.children(current)
        if position == "auto" and not pre and len(visited) not in (len(history), len(history) + 1):
            notes.append("地图坐标与历史长度不一致，已从下一层开始推演。")
    last = history[-1] if history else {}
    rooms = [r.get("room_type") for r in last.get("rooms", [])]
    previous = "shop" if "shop" in rooms else (
        pre.get("room_type") or (rooms[-1] if rooms else "event")
    )
    if not rooms and not pre and current in graph.points and not pending:
        previous = graph.node_type(current)
    if not raw.get("second_boss") and save.act().raw.get("rooms", {}).get("second_boss_id"):
        notes.append("存档缺少第二个首领的地图坐标，仅计算到首个首领。")
    paths = []

    def walk(coord: Coord, prefix: Path) -> None:
        path = prefix + (MapNode(*coord, graph.node_type(coord)),)
        if coord == graph.last_boss:
            if len(paths) >= MAX_PATHS:
                raise ValueError(f"剩余路线超过 {MAX_PATHS} 条，请推进几层后再试。")
            paths.append(path)
        else:
            for child in sorted(graph.children(coord)):
                walk(child, path)

    for root in sorted(roots):
        walk(root, opening)
    display = _display_map(save, graph, start_coord, starts, visited, history)
    return RemainingMap(graph, current, pending, previous, paths, notes, display)
