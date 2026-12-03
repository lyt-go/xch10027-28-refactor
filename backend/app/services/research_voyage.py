"""调查航次领域服务：链接各调查模块和协作单位，并收拢航次核对准入。

航次归集职责统一在 :mod:`app.services.voyage_materials`：列表链接计数、
协作链路、航次汇总与航次核对共用同一航次号条件、字段与一致性快照。

“完成航次”不再无条件把状态改为已完成：只有当该航次存在一轮**已签实且
材料指纹与当前归属一致**的核对轮次时才允许结航；否则航次留在「待补」，
返回可说明的核对结论与续办责任人，补办（用原核对号刷新/重新核对并签实）
后可再次办理完成航次。
"""
from __future__ import annotations

from app.services.base import BaseModuleService
from app.services.voyage_check import (
    STATUS_PENDING_SUPPLEMENT,
    VoyageCheckError,
    voyage_check_service,
)
from app.services.voyage_materials import voyage_link_counts
from app.store import store


class ResearchVoyageService(BaseModuleService):
    MODULE = "research_voyage"
    ENTITY = "航次档案"
    OPERATION_TERM = "确认出航"
    ACTION_HOLD = None
    LIST_FIELDS = ["航次编号", "调查海域", "起止日期", "调查目标", "参与人员", "船舶名称", "航次状态", "备注说明"]
    REQUIRED_FIELDS = ["航次编号", "调查海域", "起止日期"]
    STATUS_ORDER = ["策划中", "已确认", "执行中", "已完成"]
    ACTION_RULES = {"确认出航": "已确认", "开始执行": "执行中", "完成航次": "已完成"}
    NEGATIVE_ACTIONS = []

    #: 通用动作接口额外识别的核对类动作（不改变既有三个状态动作）。
    CHECK_ACTIONS = {"发起核对", "发出核对", "航次核对", "开始核对"}
    #: 可在航次动作接口上直接办理的核对生命周期动作；remark 可携带原核对号。
    CHECK_LIFECYCLE_ACTIONS = {
        "恢复核对", "恢复", "用原核对号恢复", "原核对号恢复", "刷新", "刷新汇总",
        "重新归集", "重新读取", "重新核对", "续办核对",
        "签实", "签实核对", "确认签实", "签字确认", "确认核对", "核对签实", "签署",
    }

    def list_entries(self, *, filters=None, keyword=None, status=None, page=1, size=20):
        items, total = super().list_entries(filters=filters, keyword=keyword, status=status, page=page, size=size)
        for item in items:
            voyage = item.get("航次编号", "")
            # 与协作链路、航次汇总同一归集入口：原航次号子串条件、同一快照口径。
            links = voyage_link_counts(store, voyage) if voyage else {
                "plankton": 0, "benthos": 0, "sediment": 0, "total": 0, "signature": ""
            }
            item["_link_plankton"] = links["plankton"]
            item["_link_benthos"] = links["benthos"]
            item["_link_sediment"] = links["sediment"]
            cooperation = store.rows("cooperation_unit")
            item["_link_cooperation"] = len(cooperation)
            latest_check = voyage_check_service.latest_for_voyage(voyage) if voyage else None
            if latest_check:
                item["_latest_check_no"] = latest_check.get("check_no")
                item["_latest_check_status"] = latest_check.get("status")
        return items, total

    def run_action(self, entry_id: int, action: str, remark: str | None = None):
        """完成航次走核对准入；核对发起/生命周期动作落到核对服务；其余沿用状态机。"""
        if action == "完成航次":
            return self._complete_voyage(entry_id)
        if action in self.CHECK_ACTIONS:
            return self._issue_check_for_voyage(entry_id, action)
        if action in self.CHECK_LIFECYCLE_ACTIONS:
            return self._check_lifecycle_for_voyage(entry_id, action, remark)
        return super().run_action(entry_id, action, remark)

    def _check_lifecycle_for_voyage(self, entry_id: int, action: str, remark: str | None):
        """在航次动作接口上办理核对恢复/刷新/签实；未给核对号时取该航次最近一轮。"""
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档", None
        vn = str(entry.get("航次编号", "") or "")
        target_no = (remark or "").strip() or None
        if target_no is not None:
            existing = voyage_check_service.get(target_no)
            if existing is None or existing.get("voyage_number") != vn:
                target_no = None
        if target_no is None:
            latest = voyage_check_service.latest_for_voyage(vn)
            target_no = latest.get("check_no") if latest else None
        if not target_no:
            return None, f"航次 {vn} 尚无核对轮次，请先发起本轮航次核对", {"assessment": None}
        try:
            updated, message = voyage_check_service.dispatch_action(target_no, action)
        except VoyageCheckError as exc:
            return None, str(exc), None
        entry["_latest_check_no"] = target_no
        entry["_latest_check_status"] = updated.get("status") if isinstance(updated, dict) else None
        return entry, message, {"check": updated}

    def _issue_check_for_voyage(self, entry_id: int, action: str):
        # 核对轮次是独立聚合，由 VoyageCheckService 自行持久化；这里只读航次
        # 档案并把核对号附在返回条目上，避免跨表写事务的锁竞争。
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档", None
        try:
            check = voyage_check_service.issue(
                voyage_number=entry.get("航次编号", ""),
                operator=entry.get("参与人员", "").split(",")[0] or "船长",
            )
        except VoyageCheckError as exc:
            return None, str(exc), None
        entry["_latest_check_no"] = check["check_no"]
        entry["_latest_check_status"] = check["status"]
        return (
            entry,
            f"已发出航次核对，核对号 {check['check_no']}（整份材料已归集，待签实）",
            {"check": check},
        )

    def _complete_voyage(self, entry_id: int):
        with store.edit(self.MODULE):
            entry = store.find(self.MODULE, entry_id)
            if entry is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档", {
                    "assessment": None,
                }

            assessment = voyage_check_service.assess_closure(entry)

            # 该航次从未发起过核对轮次时，保持原有状态机行为，不新增准入限制；
            # 一旦进入本轮核对流程，结航就必须满足“整份材料 + 已签实 + 指纹一致”。
            if not assessment["has_checks"]:
                updated, message = self._run_action(entry_id, "完成航次")
                return updated, message, {"assessment": assessment}

            if assessment["can_close"]:
                updated, message = self._run_action(entry_id, "完成航次")
                snapshot = assessment.get("closure_snapshot") or {}
                check = assessment.get("closure_check") or {}
                counts = snapshot.get("counts", {})
                # 航次记录只引用这一份签实整份材料的数量，杜绝跨时点拼接。
                closure_material = {
                    "check_no": check.get("check_no"),
                    "核对号": check.get("check_no"),
                    "plankton": snapshot.get("plankton_surveys", counts.get("plankton", 0)),
                    "benthos": snapshot.get("benthos_surveys", counts.get("benthos", 0)),
                    "sediment": snapshot.get("sediment_analyses", counts.get("sediment", 0)),
                    "total_surveys": snapshot.get("total_surveys", assessment.get("live_total", 0)),
                    "counts": counts,
                    "signature": snapshot.get("signature"),
                    "signed_at": check.get("signed_at"),
                    "signer": check.get("signer"),
                }
                if updated is not None:
                    updated["结航核对号"] = check.get("check_no")
                    updated["closure_check_no"] = check.get("check_no")
                    updated["结航材料"] = closure_material
                    updated["待补"] = False
                return (
                    updated,
                    f"航次已凭核对号 {check.get('check_no')} 签实的整份材料完成结航"
                    f"（浮游{closure_material['plankton']}、底栖{closure_material['benthos']}、"
                    f"沉积物{closure_material['sediment']}，总量{closure_material['total_surveys']}）",
                    {"assessment": assessment},
                )

            # 准入不通过：不执行 已完成 流转，把航次留在「待补」并落原因与续办人。
            owner = assessment.get("continuation_owner") or {}
            entry["status"] = STATUS_PENDING_SUPPLEMENT
            entry["pending"] = True
            entry["abnormal"] = False
            entry["航次状态"] = STATUS_PENDING_SUPPLEMENT
            entry["待补"] = True
            entry["待补原因"] = "；".join(assessment.get("reasons", []))
            entry["待补核对号"] = assessment.get("check_no")
            entry["续办人"] = owner.get("owner", "")
            entry["续办职责"] = owner.get("role", "")
            message = voyage_check_service.block_message(assessment)
            # entry 已在 edit 事务的 records 中被就地修改，退出 with 时持久化；
            # 返回 None 让统一动作接口表达 ok=False，assessment 携带完整核对结论。
            return None, message, {"assessment": assessment, "hold_entry": entry}

    def _on_status_change(self, entry_id: int, action: str, target: str) -> None:
        if target == "执行中":
            entry = store.find(self.MODULE, entry_id)
            if entry:
                voyage = entry.get("航次编号", "")
                for r in store.rows("cooperation_unit"):
                    if r.get("status") == "待确认" and voyage in r.get("协作内容", ""):
                        r["status"] = "已确认"
                        r["pending"] = False
