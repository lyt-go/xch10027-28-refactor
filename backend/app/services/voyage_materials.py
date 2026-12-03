"""航次归集的唯一职责：按原有航次号条件与字段归集调查材料。

历史上同一份“航次 → 浮游/底栖/沉积物”归集在三处各写了一遍：

* 调查航次列表 ``ResearchVoyageService.list_entries`` 的 ``_link_*`` 计数；
* 协作链路 ``CrossModule.chain_voyage_to_coop`` 的 ``survey_counts``；
* 航次汇总 ``GET /api/analysis/voyage-survey-report/{voyage_number}``。

三处都使用同一条件——航次号以子串形式出现在调查记录的 ``备注说明`` 中——
本模块把该条件、分类口径、字段和计数口径收拢到一处，并在单个只读快照内
完成全部类别读取，保证“一次航次的分项和总量属于同一份材料”，不会把
两笔更正落在不同时点的数量拼接成从未存在过的组合（例如浮游 1、底栖 0）。

对外保持原有输入输出字段不变；``collect_voyage_materials`` 额外返回
``signature`` / ``attributions`` / ``consistent`` 等审计字段供核对轮次使用。
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

from app.store import Store, store

#: 航次材料分类口径（科学调查分类不变）：key 同时是核对流程里的阶段键。
VOYAGE_CATEGORY_SPECS: list[dict[str, str]] = [
    {
        "key": "plankton",
        "module": "plankton_survey",
        "label": "浮游生物",
        "count_field": "plankton_surveys",
        "handler_field": "调查人",
    },
    {
        "key": "benthos",
        "module": "benthos_survey",
        "label": "底栖生物",
        "count_field": "benthos_surveys",
        "handler_field": "调查人",
    },
    {
        "key": "sediment",
        "module": "sediment_analysis",
        "label": "沉积物分析",
        "count_field": "sediment_analyses",
        "handler_field": "分析人",
    },
]

#: 原有航次号关联字段与匹配方式保持不变：航次号包含在备注说明文本中。
VOYAGE_LINK_FIELD = "备注说明"


def rows_for_voyage(rows: list[dict[str, Any]], voyage_number: str) -> list[dict[str, Any]]:
    """原有匹配条件：``voyage_number in 备注说明``（子串、大小写敏感，沿用旧口径）。"""
    if not voyage_number:
        return []
    return [
        row
        for row in rows
        if voyage_number in str(row.get(VOYAGE_LINK_FIELD, "") or "")
    ]


def build_attributions(bundle: dict[str, list[dict[str, Any]]], voyage_number: str) -> list[list[Any]]:
    """生成航次当前归属清单 ``[分类, 记录id, 备注说明]``，作为材料指纹的输入。"""
    attributions: list[list[Any]] = []
    for spec in VOYAGE_CATEGORY_SPECS:
        for row in rows_for_voyage(bundle.get(spec["module"], []), voyage_number):
            attributions.append([
                spec["key"],
                int(row.get("id", 0) or 0),
                str(row.get(VOYAGE_LINK_FIELD, "") or ""),
            ])
    attributions.sort(key=lambda item: (item[0], item[1]))
    return attributions


def signature_for_attributions(attributions: list[list[Any]]) -> str:
    """对归属清单取稳定摘要；新增/删除/改挂任何一条都会改变指纹。"""
    raw = json.dumps(attributions, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def primary_handler(rows: list[dict[str, Any]], handler_field: str) -> str:
    """取该分类关联记录上的经办人（用于“由谁续办”），去重后拼接。"""
    handlers: list[str] = []
    for row in rows:
        name = str(row.get(handler_field, "") or "").strip()
        if name and name not in handlers:
            handlers.append(name)
    return "、".join(handlers)


def collect_voyage_materials(
    target_store: Store | None = None,
    voyage_number: str = "",
    *,
    include_records: bool = True,
) -> dict[str, Any]:
    """在同一份一致性快照里归集一个航次的全部分项与总量。

    返回同时包含旧接口字段（``plankton_surveys`` 等）和结构化分类明细。
    """
    db_store = target_store or store
    specs = VOYAGE_CATEGORY_SPECS
    module_names = [spec["module"] for spec in specs]

    with db_store.snapshot(module_names) as bundle:
        categories: list[dict[str, Any]] = []
        counts: dict[str, int] = {}
        legacy_counts: dict[str, int] = {}
        total = 0
        for spec in specs:
            linked = rows_for_voyage(bundle[spec["module"]], voyage_number)
            count = len(linked)
            total += count
            counts[spec["key"]] = count
            counts[spec["label"]] = count
            legacy_counts[spec["count_field"]] = count
            category: dict[str, Any] = {
                "key": spec["key"],
                "module": spec["module"],
                "label": spec["label"],
                "count": count,
                "record_ids": [row.get("id") for row in linked],
                "handler": primary_handler(linked, spec["handler_field"]),
            }
            if include_records:
                category["records"] = linked
            categories.append(category)

        attributions = build_attributions(bundle, voyage_number)
        signature = signature_for_attributions(attributions)

    return {
        "voyage_number": voyage_number,
        "consistent": True,
        "snapshot_categories": [spec["key"] for spec in specs],
        "categories": categories,
        "counts": counts,
        "plankton_surveys": legacy_counts["plankton_surveys"],
        "benthos_surveys": legacy_counts["benthos_surveys"],
        "sediment_analyses": legacy_counts["sediment_analyses"],
        "total_surveys": total,
        "attributions": attributions,
        "signature": signature,
    }


def voyage_link_counts(target_store: Store | None, voyage_number: str) -> dict[str, int]:
    """供列表/链路复用的轻量计数：只取三个旧计数字段。"""
    material = collect_voyage_materials(
        target_store or store, voyage_number, include_records=False
    )
    return {
        "plankton": material["plankton_surveys"],
        "benthos": material["benthos_surveys"],
        "sediment": material["sediment_analyses"],
        "total": material["total_surveys"],
        "signature": material["signature"],
    }


def diff_attributions(
    old: list[list[Any]] | None, new: list[list[Any]] | None
) -> dict[str, list[dict[str, Any]]]:
    """对比两个时点的航次归属清单，给出可向船长说明的变更明细。"""
    old_map = {(item[0], item[1]): item[2] for item in (old or [])}
    new_map = {(item[0], item[1]): item[2] for item in (new or [])}
    added: list[dict[str, Any]] = []
    removed: list[dict[str, Any]] = []
    changed: list[dict[str, Any]] = []
    labels = {spec["key"]: spec["label"] for spec in VOYAGE_CATEGORY_SPECS}
    for key, note in new_map.items():
        category, record_id = key
        label = labels.get(category, category)
        if key not in old_map:
            added.append({
                "category": category, "category_label": label,
                "record_id": record_id, "note": note,
                "change": f"新增归入{label}",
            })
        elif old_map[key] != note:
            changed.append({
                "category": category, "category_label": label,
                "record_id": record_id, "from_note": old_map[key], "to_note": note,
                "change": f"{label}记录 {record_id} 的航次归属被更正",
            })
    for key, note in old_map.items():
        if key not in new_map:
            category, record_id = key
            label = labels.get(category, category)
            removed.append({
                "category": category, "category_label": label,
                "record_id": record_id, "note": note,
                "change": f"{label}记录 {record_id} 已移出本航次",
            })
    return {"added": added, "removed": removed, "changed": changed}


def find_voyage_row(
    target_store: Store | None = None,
    *,
    voyage_number: str | None = None,
    voyage_id: int | str | None = None,
) -> dict[str, Any] | None:
    """按航次编号（原条件）或档案 id 定位航次档案。"""
    db_store = target_store or store
    rows = db_store.rows("research_voyage")
    if voyage_id is not None and str(voyage_id) != "":
        try:
            wanted_id = int(voyage_id)
        except (TypeError, ValueError):
            wanted_id = None
        if wanted_id is not None:
            found = next((row for row in rows if int(row.get("id", 0) or 0) == wanted_id), None)
            if found is not None:
                return found
    if voyage_number:
        return next(
            (row for row in rows if str(row.get("航次编号", "") or "") == str(voyage_number)),
            None,
        )
    return None


def resolve_continuation_owner(
    target_store: Store | None,
    voyage_entry: dict[str, Any] | None,
    changes: dict[str, list[dict[str, Any]]] | None = None,
    fallback: str | None = None,
) -> dict[str, str]:
    """判定“由谁续办”。

    优先取发生归属更正的分类记录经办人（如底栖复查的调查人）；
    其次取航次参与人员中的首位；再退到轮次发起人/船长。
    """
    db_store = target_store or store
    changes = changes or {}
    handlers: list[str] = []
    roles: list[str] = []

    module_by_category = {spec["key"]: spec["module"] for spec in VOYAGE_CATEGORY_SPECS}
    handler_by_category = {spec["key"]: spec["handler_field"] for spec in VOYAGE_CATEGORY_SPECS}
    label_by_category = {spec["key"]: spec["label"] for spec in VOYAGE_CATEGORY_SPECS}

    for bucket in ("removed", "changed"):
        for change in changes.get(bucket, []):
            category = change.get("category", "")
            module = module_by_category.get(category)
            if not module:
                continue
            record = db_store.find(module, change.get("record_id")) if change.get("record_id") is not None else None
            if record:
                handler = str(record.get(handler_by_category[category], "") or "").strip()
                if handler and handler not in handlers:
                    handlers.append(handler)
                roles.append(f"{label_by_category.get(category, category)}复查经办人")

    if voyage_entry:
        participants = str(voyage_entry.get("参与人员", "") or "")
        for name in ("、", ",", "，", ";", "；"):
            participants = participants.replace(name, ",")
        for part in participants.split(","):
            part = part.strip()
            if part and part not in handlers:
                handlers.append(part)
        if not roles:
            roles.append("航次负责人")

    if not handlers and fallback:
        handlers.append(str(fallback).strip())

    owner = handlers[0] if handlers else (fallback or "船长")
    role = roles[0] if roles else "航次核对负责人"
    return {"owner": owner, "role": role, "next_action": "完成材料补办与重新核对签实"}
