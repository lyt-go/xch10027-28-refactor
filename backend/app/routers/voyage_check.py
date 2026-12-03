"""航次核对轮次接口：发起、按核对号恢复、同号刷新、签实与动作分派。

路由本身不带前缀，由 ``app.main`` 分别挂载到：

* ``/api/voyage-checks``（主契约）
* ``/api/analysis/voyage-checks``（与“航次调查汇总”同一分析族，便于工作台复用）

同一路由表挂载两次，路径为相对路径 ``/voyage-checks...``。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.services.voyage_check import VoyageCheckError, voyage_check_service

router = APIRouter(tags=["航次核对"])


class CheckCreateRequest(BaseModel):
    voyage_number: str | None = Field(default=None, description="原航次号，按备注说明子串归集")
    voyage_id: int | str | None = None
    operator: str | None = Field(default=None, description="发起人/船长")
    owner: str | None = Field(default=None, description="续办责任人")
    stage: str | None = Field(default=None, description="只读取的分类：plankton/benthos/sediment 或 浮游/底栖/沉积")
    interrupted: bool | None = Field(default=None, description="读取该阶段后是否断包；给了 stage 默认 True")
    interrupt: bool | None = None
    simulate_interrupt: bool | None = None
    remark: str | None = None
    action: str | None = None


class CheckActionRequest(BaseModel):
    # /actions 分派时必填；refresh/sign 端点只传 operator/remark，故可空。
    action: str | None = None
    operator: str | None = None
    remark: str | None = None


def _error(exc: VoyageCheckError) -> HTTPException:
    return HTTPException(status_code=409 if "变更" in str(exc) or "不能" in str(exc) else 400, detail=str(exc))


@router.get("/voyage-checks")
def list_voyage_checks(
    voyage_number: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> dict[str, Any]:
    """列出核对轮次；工作台可只按原航次号重新打开该航次的核对结果。"""
    checks = voyage_check_service.list(voyage_number=voyage_number, status=status)
    return {"items": checks, "total": len(checks), "voyage_number": voyage_number}


@router.get("/voyage-checks/by-voyage/{voyage_number}")
def latest_voyage_check(voyage_number: str) -> dict[str, Any]:
    """按航次号取最近一轮核对及其当前材料判定（重新打开核对结果的入口）。"""
    check = voyage_check_service.latest_for_voyage(voyage_number)
    if check is None:
        return {"voyage_number": voyage_number, "check": None, "verdict": None}
    return voyage_check_service.recover(check["check_no"])


@router.get("/voyage-checks/latest")
def latest_voyage_check_query(voyage_number: str = Query(..., description="航次编号")) -> dict[str, Any]:
    return latest_voyage_check(voyage_number)


@router.post("/voyage-checks")
def create_voyage_check(payload: CheckCreateRequest) -> dict[str, Any]:
    """船长发出本轮航次核对，返回稳定核对号。

    不带 ``stage`` 时一次性完成三类材料的一致快照归集；带 ``stage`` 时
    只留存该阶段读数并把轮次标记为核对中断，复现“读完第一类回包断在”
    的现场，且部分读数永远不会被当作整份汇总。
    """
    interrupted = payload.interrupted
    if payload.interrupt is not None:
        interrupted = payload.interrupt
    if payload.simulate_interrupt is not None and interrupted is None:
        interrupted = payload.simulate_interrupt
    try:
        check = voyage_check_service.issue(
            voyage_number=payload.voyage_number,
            voyage_id=payload.voyage_id,
            operator=payload.operator,
            owner=payload.owner,
            stage=payload.stage,
            interrupted=interrupted,
            remark=payload.remark,
        )
    except VoyageCheckError as exc:
        raise _error(exc)
    return {"ok": True, "message": f"航次核对已发出，核对号 {check['check_no']}", "check": check}


@router.get("/voyage-checks/{check_no}")
def recover_voyage_check(check_no: str) -> dict[str, Any]:
    """用原核对号恢复核对结果：返回轮次留存、当前一致材料与可结航判定。"""
    try:
        return voyage_check_service.recover(check_no)
    except VoyageCheckError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/voyage-checks/{check_no}/refresh")
def refresh_voyage_check(check_no: str, payload: CheckActionRequest | None = None) -> dict[str, Any]:
    """用原核对号刷新/恢复：在同一核对号下重新归集整份一致材料。"""
    operator = payload.operator if payload else None
    remark = payload.remark if payload else None
    try:
        result = voyage_check_service.refresh(check_no, operator=operator, remark=remark)
    except VoyageCheckError as exc:
        raise _error(exc)
    return {"ok": True, "message": f"核对号 {check_no} 已刷新为当前整份材料", **result}


@router.post("/voyage-checks/{check_no}/sign")
def sign_voyage_check(check_no: str, payload: CheckActionRequest | None = None) -> dict[str, Any]:
    """签实整份核对材料；签实且指纹一致后才可支撑完成航次。"""
    operator = payload.operator if payload else None
    remark = payload.remark if payload else None
    try:
        result = voyage_check_service.sign(check_no, operator=operator, remark=remark)
    except VoyageCheckError as exc:
        raise _error(exc)
    return {"ok": True, "message": f"核对号 {check_no} 已签实", **result}


@router.post("/voyage-checks/{check_no}/actions")
def voyage_check_action(check_no: str, payload: CheckActionRequest) -> dict[str, Any]:
    """核对轮次统一动作：恢复/刷新/重新核对 → refresh；签实/确认 → sign。"""
    try:
        check, message = voyage_check_service.dispatch_action(
            check_no, payload.action, operator=payload.operator, remark=payload.remark
        )
    except VoyageCheckError as exc:
        raise _error(exc)
    return {"ok": True, "message": message, "check": check}


# ── 单数别名族：/api/.../voyage-check/... 与 /api/.../voyage-checks/... 同义 ──

router_single = APIRouter(tags=["航次核对"])


@router_single.get("/voyage-check")
def list_voyage_checks_single(
    voyage_number: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> dict[str, Any]:
    return list_voyage_checks(voyage_number=voyage_number, status=status)


@router_single.get("/voyage-check/by-voyage/{voyage_number}")
def latest_voyage_check_single(voyage_number: str) -> dict[str, Any]:
    return latest_voyage_check(voyage_number)


@router_single.post("/voyage-check")
def create_voyage_check_single(payload: CheckCreateRequest) -> dict[str, Any]:
    return create_voyage_check(payload)


@router_single.get("/voyage-check/{check_no}")
def recover_voyage_check_single(check_no: str) -> dict[str, Any]:
    return recover_voyage_check(check_no)


@router_single.post("/voyage-check/{check_no}/refresh")
def refresh_voyage_check_single(check_no: str, payload: CheckActionRequest | None = None) -> dict[str, Any]:
    return refresh_voyage_check(check_no, payload)


@router_single.post("/voyage-check/{check_no}/sign")
def sign_voyage_check_single(check_no: str, payload: CheckActionRequest | None = None) -> dict[str, Any]:
    return sign_voyage_check(check_no, payload)


@router_single.post("/voyage-check/{check_no}/actions")
def voyage_check_action_single(check_no: str, payload: CheckActionRequest) -> dict[str, Any]:
    return voyage_check_action(check_no, payload)
