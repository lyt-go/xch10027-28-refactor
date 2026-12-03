"""航次核对轮次（航次核对号）领域服务。

核对轮次把“按原航次号归集材料”变成可持久化、可按核对号恢复、可签实的
业务对象，解决两类问题：

1. 汇总读取中途断包（例如读完第一类浮游后回包中断）后，半成品读数被
   当成整份结果，随后两笔更正（新增浮游、底栖改挂 V6）把不同时点的
   数量拼成从未存在过的“浮游 1、底栖 0”；
2. 船长用原核对号恢复并提交“完成航次”时，系统必须能说清：原轮是否
   完整、材料关联是否已变更、能否凭留存材料结航、是否需要重新核对、
   由谁续办；未签实的轮次不得结案，航次留在“待补”并可继续补办。

所有归集都经由 :mod:`app.services.voyage_materials` 的单一快照入口，
核对号一旦发出即长期可查；``refresh`` 在同一核对号下重新归集整份材料，
历史事件与旧读数保留在轮次审计轨迹中。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.services.voyage_materials import (
    VOYAGE_CATEGORY_SPECS,
    collect_voyage_materials,
    diff_attributions,
    find_voyage_row,
    resolve_continuation_owner,
)
from app.store import store


# 核对轮次状态（中文业务口径）
STATUS_INTERRUPTED = "核对中断"   # 读取中途断包，只有部分分类
STATUS_ISSUED = "核对中"          # 已发出，逐类读取进行中
STATUS_COLLECTED = "核对完成"     # 整份材料已在同一快照归集，待签实
STATUS_SIGNED = "已签实"          # 船长/负责人确认整份材料，可支撑结航
STATUS_PENDING_SUPPLEMENT = "待补"

CATEGORY_KEYS = [spec["key"] for spec in VOYAGE_CATEGORY_SPECS]
CATEGORY_LABELS = {spec["key"]: spec["label"] for spec in VOYAGE_CATEGORY_SPECS}

#: 动作别名 → 工作流动作
ACTION_ALIASES = {
    "恢复": "refresh",
    "恢复核对": "refresh",
    "用原核对号恢复": "refresh",
    "原核对号恢复": "refresh",
    "刷新": "refresh",
    "刷新汇总": "refresh",
    "重新归集": "refresh",
    "重新读取": "refresh",
    "重新核对": "refresh",
    "续办核对": "refresh",
    "refresh": "refresh",
    "resume": "refresh",
    "recover": "refresh",
    "签实": "sign",
    "签实核对": "sign",
    "确认签实": "sign",
    "签字确认": "sign",
    "确认核对": "sign",
    "核对签实": "sign",
    "签署": "sign",
    "sign": "sign",
    "confirm": "sign",
}

STAGE_ALIASES = {
    "plankton": "plankton", "浮游": "plankton", "浮游生物": "plankton",
    "浮游类": "plankton", "第一类": "plankton", "first": "plankton", "1": "plankton",
    "benthos": "benthos", "底栖": "benthos", "底栖生物": "benthos",
    "底栖类": "benthos", "第二类": "benthos", "second": "benthos", "2": "benthos",
    "sediment": "sediment", "沉积": "sediment", "沉积物": "sediment",
    "沉积物分析": "sediment", "第三类": "sediment", "third": "sediment", "3": "sediment",
}


class VoyageCheckError(ValueError):
    """核对流程的业务校验错误（路由层映射为 400/409）。"""


def now_text() -> str:
    return datetime.now().isoformat(timespec="seconds")


def normalize_stage(stage: str | None) -> str | None:
    if stage is None:
        return None
    text = str(stage).strip()
    return STAGE_ALIASES.get(text) or STAGE_ALIASES.get(text.lower())


class VoyageCheckService:
    """核对轮次的发起、恢复、刷新、签实与结航准入判断。"""

    # ── 编号与存取 ──────────────────────────────────────────

    def _next_check_no(self, voyage_number: str) -> str:
        today = datetime.now().strftime("%Y%m%d")
        total = len(store.list_checks())
        return f"HD-{today}-{total + 1:04d}"

    def _persist(self, check: dict[str, Any]) -> dict[str, Any]:
        check["updated_at"] = now_text()
        store.save_check(check)
        return check

    def get(self, check_no: str) -> dict[str, Any] | None:
        return store.get_check(str(check_no or "").strip())

    def list(
        self,
        voyage_number: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        checks = store.list_checks(voyage_number=voyage_number or None)
        if status:
            checks = [c for c in checks if c.get("status") == status]
        return checks

    def latest_for_voyage(self, voyage_number: str) -> dict[str, Any] | None:
        checks = self.list(voyage_number=voyage_number)
        return checks[-1] if checks else None

    # ── 发起核对 ───────────────────────────────────────────

    def issue(
        self,
        *,
        voyage_number: str | None = None,
        voyage_id: int | str | None = None,
        operator: str | None = None,
        owner: str | None = None,
        stage: str | None = None,
        interrupted: bool | None = None,
        remark: str | None = None,
    ) -> dict[str, Any]:
        voyage = find_voyage_row(
            store, voyage_number=voyage_number, voyage_id=voyage_id
        )
        if voyage is None:
            key = voyage_number or voyage_id
            raise VoyageCheckError(f"未找到航次档案：{key}，请仍按原航次号办理")
        vn = str(voyage.get("航次编号", "") or voyage_number or "")
        stage_key = normalize_stage(stage)
        # 指定了读取阶段即模拟“逐类读取、读毕第一类后回包中断”的现场；
        # 显式 interrupted=False 时保留为进行中的部分轮次。
        if interrupted is None:
            interrupted = stage_key is not None

        check_no = self._next_check_no(vn)
        ts = now_text()
        initiator = operator or owner or str(voyage.get("参与人员", "").split(",")[0] or "船长")
        check: dict[str, Any] = {
            "id": len(store.list_checks()) + 1,
            "check_no": check_no,
            "核对号": check_no,
            "voyage_id": voyage.get("id"),
            "voyage_number": vn,
            "航次编号": vn,
            "status": STATUS_INTERRUPTED if interrupted else STATUS_ISSUED,
            "状态": STATUS_INTERRUPTED if interrupted else STATUS_ISSUED,
            "operator": initiator,
            "initiator": initiator,
            "发起人": initiator,
            "owner": owner or initiator,
            "续办人": owner or initiator,
            "remark": remark or "",
            "created_at": ts,
            "updated_at": ts,
            "interrupted": bool(interrupted),
            "complete": False,
            "categories_read": [],
            "stage_checkpoints": {},
            "snapshot": None,
            "baseline": None,
            "history": [],
            "signed_at": None,
            "signer": None,
        }
        check["history"].append({
            "at": ts,
            "event": "船长发出本轮航次核对",
            "operator": initiator,
            "remark": remark or "",
        })

        # 发起时在同一快照内留下该时点的完整归属指纹（审计基线），
        # 但对外交付的可读结果严格按已读阶段记录，绝不用基线拼分项。
        baseline_material = collect_voyage_materials(store, vn, include_records=False)
        check["baseline"] = {
            "at": ts,
            "signature": baseline_material["signature"],
            "counts": baseline_material["counts"],
            "total_surveys": baseline_material["total_surveys"],
            "attributions": baseline_material["attributions"],
        }

        if stage_key is not None:
            material = collect_voyage_materials(store, vn, include_records=True)
            category = next(c for c in material["categories"] if c["key"] == stage_key)
            stage_attributions = [
                att for att in material["attributions"] if att[0] == stage_key
            ]
            from app.services.voyage_materials import signature_for_attributions

            checkpoint = {
                "at": now_text(),
                "category": stage_key,
                "category_label": CATEGORY_LABELS[stage_key],
                "count": category["count"],
                "record_ids": category["record_ids"],
                "handler": category["handler"],
                "signature": signature_for_attributions(stage_attributions),
                # 仅保留该阶段自己的记录明细，作为“已读第一类”的留存材料
                "records": category["records"],
            }
            check["stage_checkpoints"][stage_key] = checkpoint
            check["categories_read"] = [stage_key]
            check["history"].append({
                "at": checkpoint["at"],
                "event": (
                    f"读完{CATEGORY_LABELS[stage_key]}类（{category['count']}条）后回包中断"
                    if interrupted else f"已读取{CATEGORY_LABELS[stage_key]}类（{category['count']}条）"
                ),
                "category": stage_key,
                "count": category["count"],
                "interrupted": bool(interrupted),
            })
            if interrupted:
                check["status"] = STATUS_INTERRUPTED
                check["状态"] = STATUS_INTERRUPTED
        else:
            # 整轮一次归集完成：分项与总量来自同一份快照，作为留存的整份材料。
            material = collect_voyage_materials(store, vn, include_records=True)
            check["snapshot"] = material
            check["complete"] = True
            check["categories_read"] = CATEGORY_KEYS
            check["status"] = STATUS_COLLECTED
            check["状态"] = STATUS_COLLECTED
            check["history"].append({
                "at": now_text(),
                "event": "航次汇总归集完成（浮游/底栖/沉积物同一快照）",
                "counts": material["counts"],
                "total_surveys": material["total_surveys"],
                "signature": material["signature"],
            })

        return self._persist(check)

    # ── 恢复与判定 ──────────────────────────────────────────

    def _verdict(self, check: dict[str, Any], live: dict[str, Any]) -> dict[str, Any]:
        vn = check.get("voyage_number", "")
        voyage = find_voyage_row(store, voyage_number=vn)
        reasons: list[str] = []
        can_close = False
        need_recheck = True

        snapshot = check.get("snapshot") or None
        baseline = check.get("baseline") or {}
        drift = diff_attributions(baseline.get("attributions"), live["attributions"])
        # 若轮次已有完整快照，漂移以最近一次整份快照为准（刷新后基线即当前）。
        if snapshot is not None:
            drift = diff_attributions(snapshot.get("attributions"), live["attributions"])

        is_signed = check.get("status") == STATUS_SIGNED
        is_complete = bool(check.get("complete")) and snapshot is not None

        if is_signed and is_complete and snapshot.get("signature") == live["signature"]:
            can_close = True
            need_recheck = False
            reasons.append(
                f"核对号 {check['check_no']} 已签实，签实的整份材料与航次 {vn} 当前归属完全一致，"
                "可凭该套留存材料办理完成航次"
            )
        elif is_signed and is_complete:
            reasons.append(
                f"核对号 {check['check_no']} 虽已签实，但签实后航次材料关联发生变更，"
                "原签实材料已不能覆盖当前整套材料"
            )
        elif not is_complete:
            read_labels = "、".join(
                CATEGORY_LABELS.get(k, k) for k in check.get("categories_read", [])
            ) or "无"
            first = check.get("categories_read", ["plankton"])[0]
            first_label = CATEGORY_LABELS.get(first, first)
            reasons.append(
                f"原核对号 {check['check_no']} 的回包在读完{first_label}类后中断，"
                f"仅留存已读分类（{read_labels}）的部分读数，未形成整份材料，"
                "不能用半份汇总结案"
            )
            if baseline.get("signature") and baseline["signature"] != live["signature"]:
                changes = len(drift["added"]) + len(drift["removed"]) + len(drift["changed"])
                reasons.append(
                    f"中断后材料关联已发生 {changes} 处更正（新增登记或改挂其他航次），"
                    "中断时点的部分数量与当前数量不属于同一份材料"
                )
        else:
            if snapshot is not None and snapshot.get("signature") != live["signature"]:
                reasons.append(
                    f"核对号 {check['check_no']} 已归集整份材料，但归集后关联又有变更，"
                    "需用原核对号刷新为当前一致快照后再签实"
                )
            else:
                reasons.append(
                    f"核对号 {check['check_no']} 的整份材料已归集，但该轮尚未签实，"
                    "完成航次须留在待补，签实后方可结航"
                )

        owner_info = resolve_continuation_owner(
            store, voyage, drift,
            fallback=check.get("owner") or check.get("operator") or check.get("initiator"),
        )

        return {
            "check_no": check["check_no"],
            "voyage_number": vn,
            "status": check.get("status"),
            "complete": is_complete,
            "signed": is_signed,
            "can_close": can_close,
            "need_recheck": need_recheck,
            "reasons": reasons,
            "drift": drift,
            "live_counts": live["counts"],
            "live_total": live["total_surveys"],
            "live_signature": live["signature"],
            "continuation_owner": owner_info,
            "next_action": (
                "可直接办理完成航次" if can_close
                else f"由{owner_info['role']}（{owner_info['owner']}）续办："
                     "用原核对号刷新航次汇总，补齐并核对全部分项后签实，再办理完成航次"
            ),
        }

    def recover(self, check_no: str) -> dict[str, Any]:
        check = self.get(check_no)
        if check is None:
            raise VoyageCheckError(f"核对号不存在：{check_no}")
        live = collect_voyage_materials(store, check["voyage_number"], include_records=True)
        verdict = self._verdict(check, live)
        return {"check": check, "live": live, "verdict": verdict}

    # ── 同一核对号刷新（恢复后重新归集整份） ────────────────

    def refresh(
        self,
        check_no: str,
        *,
        operator: str | None = None,
        remark: str | None = None,
    ) -> dict[str, Any]:
        check = self.get(check_no)
        if check is None:
            raise VoyageCheckError(f"核对号不存在：{check_no}")
        live = collect_voyage_materials(store, check["voyage_number"], include_records=True)
        ts = now_text()

        previous_status = check.get("status")
        check["snapshot"] = live
        check["complete"] = True
        check["interrupted"] = False
        check["categories_read"] = CATEGORY_KEYS
        check["status"] = STATUS_COLLECTED
        check["状态"] = STATUS_COLLECTED
        if operator:
            check["operator"] = operator
            check["发起人"] = operator
        check.setdefault("history", []).append({
            "at": ts,
            "event": "船长用原核对号恢复，刷新航次汇总并在同一快照重新归集全部类别",
            "operator": operator or check.get("operator"),
            "previous_status": previous_status,
            "counts": live["counts"],
            "total_surveys": live["total_surveys"],
            "signature": live["signature"],
            "remark": remark or "",
        })
        self._persist(check)
        return self.recover(check_no)

    # ── 签实 ────────────────────────────────────────────────

    def sign(
        self,
        check_no: str,
        *,
        operator: str | None = None,
        remark: str | None = None,
    ) -> dict[str, Any]:
        check = self.get(check_no)
        if check is None:
            raise VoyageCheckError(f"核对号不存在：{check_no}")
        if check.get("status") == STATUS_SIGNED and check.get("snapshot"):
            return self.recover(check_no)

        snapshot = check.get("snapshot")
        if not check.get("complete") or snapshot is None:
            raise VoyageCheckError(
                f"核对号 {check_no} 仅有部分分类读数（{ '、'.join(check.get('categories_read', [])) }），"
                "整份材料未归集完成，不能签实；请先用原核对号刷新汇总"
            )
        live = collect_voyage_materials(store, check["voyage_number"], include_records=False)
        if snapshot.get("signature") != live["signature"]:
            raise VoyageCheckError(
                "签实前检测到航次材料关联再次变更，请先用原核对号刷新核对结果，再行签实"
            )

        ts = now_text()
        signer = operator or check.get("operator") or check.get("发起人") or "船长"
        check["status"] = STATUS_SIGNED
        check["状态"] = STATUS_SIGNED
        check["signed_at"] = ts
        check["signer"] = signer
        check["history"].append({
            "at": ts,
            "event": "整份航次核对材料签实确认，可支撑本次结航",
            "signer": signer,
            "signature": snapshot.get("signature"),
            "remark": remark or "",
        })
        self._persist(check)
        return self.recover(check_no)

    # ── 通用动作分派（供 /actions 与通用模块接口使用） ────────

    def dispatch_action(
        self,
        check_no: str,
        action: str,
        *,
        operator: str | None = None,
        remark: str | None = None,
    ) -> tuple[dict[str, Any], str]:
        mapped = ACTION_ALIASES.get(str(action or "").strip())
        if mapped == "refresh":
            result = self.refresh(check_no, operator=operator, remark=remark)
            v = result["verdict"]
            return result["check"], (
                f"核对号 {check_no} 已用原号刷新为整份一致材料："
                f"浮游{v['live_counts'].get('浮游生物', 0)}、"
                f"底栖{v['live_counts'].get('底栖生物', 0)}、"
                f"沉积物{v['live_counts'].get('沉积物分析', 0)}，"
                f"总量{v['live_total']}；"
                + ("已可签实结航" if not v["signed"] else "已签实")
            )
        if mapped == "sign":
            result = self.sign(check_no, operator=operator, remark=remark)
            return result["check"], f"核对号 {check_no} 已签实，整份材料可支撑结航"
        raise VoyageCheckError(f"核对动作「{action}」不属于航次核对可执行范围")

    # ── 完成航次准入判断（研究航次服务调用） ────────────────

    def assess_closure(self, voyage_entry: dict[str, Any]) -> dict[str, Any]:
        vn = str(voyage_entry.get("航次编号", "") or "")
        checks = self.list(voyage_number=vn)
        live = collect_voyage_materials(store, vn, include_records=False)
        assessment: dict[str, Any] = {
            "has_checks": bool(checks),
            "voyage_number": vn,
            "can_close": False,
            "need_recheck": True,
            "reasons": [],
            "check_no": None,
            "status": None,
            "drift": {"added": [], "removed": [], "changed": []},
            "live_counts": live["counts"],
            "live_total": live["total_surveys"],
            "live_signature": live["signature"],
            "continuation_owner": resolve_continuation_owner(store, voyage_entry, None),
            "closure_check": None,
            "closure_snapshot": None,
        }
        if not checks:
            assessment["reasons"].append("该航次尚未发出航次核对轮次，没有留存的整份核对材料")
            return assessment

        latest = checks[-1]
        verdict = self._verdict(latest, live)
        assessment.update({
            "check_no": latest.get("check_no"),
            "status": latest.get("status"),
            "can_close": verdict["can_close"],
            "need_recheck": verdict["need_recheck"],
            "reasons": verdict["reasons"],
            "drift": verdict["drift"],
            "continuation_owner": verdict["continuation_owner"],
        })
        if verdict["can_close"]:
            assessment["closure_check"] = latest
            assessment["closure_snapshot"] = latest.get("snapshot")
        return assessment

    def block_message(self, assessment: dict[str, Any]) -> str:
        owner = assessment.get("continuation_owner") or {}
        reasons = "；".join(assessment.get("reasons") or [])
        return (
            f"航次 {assessment.get('voyage_number', '')} 的完成航次未通过核对准入：{reasons}。"
            f"本航次留在「{STATUS_PENDING_SUPPLEMENT}」，不得凭半份汇总结案；"
            f"请由{owner.get('role', '航次核对负责人')}（{owner.get('owner', '船长')}）续办，"
            "用原核对号刷新或重新发起航次汇总，整份材料签实后再办理完成航次。"
        )


voyage_check_service = VoyageCheckService()


class VoyageCheckModuleService(BaseModuleService):
    """把核对轮次挂到统一资源路由 ``/api/voyage_check`` 的适配服务。

    便于沿用通用“列表/登记/动作”契约的工作台或脚本驱动核对流程；
    持久化由 :class:`VoyageCheckService` 自行管理，不走 modules 文档事务。
    """

    MODULE = "voyage_check"
    ENTITY = "航次核对轮次"
    LIST_FIELDS = ["核对号", "航次编号", "状态", "发起人", "续办人", "备注说明"]
    REQUIRED_FIELDS = ["航次编号"]
    STATUS_ORDER = [STATUS_INTERRUPTED, STATUS_ISSUED, STATUS_COLLECTED, STATUS_SIGNED]
    ACTION_RULES = {
        "恢复核对": STATUS_COLLECTED,
        "刷新汇总": STATUS_COLLECTED,
        "签实核对": STATUS_SIGNED,
        "确认签实": STATUS_SIGNED,
    }
    NEGATIVE_ACTIONS = []

    def _row(self, check: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": check.get("id"),
            "check_no": check.get("check_no"),
            "核对号": check.get("check_no"),
            "航次编号": check.get("voyage_number"),
            "voyage_number": check.get("voyage_number"),
            "status": check.get("status"),
            "状态": check.get("status"),
            "发起人": check.get("operator"),
            "续办人": check.get("owner"),
            "备注说明": check.get("remark", ""),
            "complete": check.get("complete"),
            "interrupted": check.get("interrupted"),
            "categories_read": check.get("categories_read", []),
            "signed_at": check.get("signed_at"),
            "signer": check.get("signer"),
            "updated_at": check.get("updated_at"),
        }

    def list_entries(self, *, filters=None, keyword=None, status=None, page=1, size=20):
        rows = [self._row(c) for c in voyage_check_service.list()]
        for field, expected in (filters or {}).items():
            if field in self.LIST_FIELDS and str(expected).strip():
                rows = [
                    row for row in rows
                    if str(expected).casefold() in str(row.get(field, "")).casefold()
                ]
        if keyword and self.LIST_FIELDS:
            field = self.LIST_FIELDS[0]
            rows = [row for row in rows if keyword.casefold() in str(row.get(field, "")).casefold()]
        if status:
            rows = [row for row in rows if row.get("status") == status]
        total = len(rows)
        start = (page - 1) * size
        return rows[start:start + size], total

    def get_entry(self, entry_id: int) -> dict[str, Any] | None:
        for check in voyage_check_service.list():
            if int(check.get("id", -1)) == int(entry_id):
                return self._row(check)
        return None

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        vn = str(values.get("航次编号") or values.get("voyage_number") or "").strip()
        if not vn:
            return None, ["航次编号"]
        try:
            check = voyage_check_service.issue(
                voyage_number=vn,
                voyage_id=values.get("voyage_id"),
                operator=values.get("发起人") or values.get("operator"),
                owner=values.get("续办人") or values.get("owner"),
                stage=values.get("读取阶段") or values.get("stage"),
                interrupted=values.get("interrupted"),
                remark=values.get("备注说明") or values.get("remark"),
            )
        except VoyageCheckError as exc:
            return None, [str(exc)]
        return self._row(check), []

    def run_action(self, entry_id: int, action: str, remark: str | None = None) -> tuple[dict[str, Any] | None, str]:
        check = None
        for candidate in voyage_check_service.list():
            if int(candidate.get("id", -1)) == int(entry_id):
                check = candidate
                break
        if check is None:
            return None, f"{self.ENTITY} {entry_id} 不存在"
        try:
            updated, message = voyage_check_service.dispatch_action(
                check["check_no"], action
            )
        except VoyageCheckError as exc:
            return None, str(exc)
        return self._row(updated), message
