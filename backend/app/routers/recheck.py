"""外队复勘凭证与交接 API：发放、撤回、提交报告、补件接办、回执核对。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app import recheck

router = APIRouter(prefix="/api/recheck", tags=["外队复勘"])


class CredentialPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)


class RevokePayload(BaseModel):
    successor_credential_no: str | None = None
    successor: str | None = None
    reason: str = "换班撤权"


class ReportPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    # 允许直接以项目、区域等字段平铺提交，便于脚本和外部系统对接。
    project: str | None = None
    region_code: str | None = None
    region_name: str | None = None
    transect: str | None = None
    round: int | None = None
    institution: str | None = None
    investigator: str | None = None
    credential_no: str | None = None
    material: str | None = None

    def merged(self) -> dict[str, Any]:
        data = dict(self.values)
        for key, value in {
            "project": self.project,
            "region_code": self.region_code,
            "region_name": self.region_name,
            "transect": self.transect,
            "round": self.round,
            "institution": self.institution,
            "investigator": self.investigator,
            "credential_no": self.credential_no,
            "material": self.material,
        }.items():
            if value not in (None, ""):
                data.setdefault(key, value)
        return data


class HandoverPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    credential_no: str | None = None


@router.get("/credentials")
def list_credentials() -> dict[str, Any]:
    """全部外队复勘凭证，含撤回状态。"""
    recheck.ensure_seeded()
    items = recheck.list_credentials()
    return {
        "items": items,
        "total": len(items),
        "active": sum(1 for row in items if row.get("status") in recheck.ACTIVE_STATUS),
        "revoked": sum(1 for row in items if row.get("status") == "已撤回"),
    }


@router.post("/credentials")
def issue_credential(payload: CredentialPayload) -> dict[str, Any]:
    """给受托调查员发放指定区块的外队复勘凭证。"""
    recheck.ensure_seeded()
    return recheck.issue_credential(payload.values)


@router.get("/credentials/{credential_no}")
def get_credential(credential_no: str) -> dict[str, Any]:
    recheck.ensure_seeded()
    for row in recheck.list_credentials():
        if row.get("凭证号") == credential_no:
            return {"ok": True, "credential": row}
    raise HTTPException(status_code=404, detail=f"复勘凭证 {credential_no} 不存在")


@router.post("/credentials/{credential_no}/revoke")
def revoke_credential(credential_no: str, payload: RevokePayload | None = None) -> dict[str, Any]:
    """有效撤回凭证；在途未签认成果移交接办队。"""
    recheck.ensure_seeded()
    payload = payload or RevokePayload()
    return recheck.revoke_credential(
        credential_no,
        successor_credential_no=payload.successor_credential_no or payload.successor,
        reason=payload.reason,
    )


@router.get("/regions")
def list_regions() -> dict[str, Any]:
    """项目登记区块：区域代码是授权的唯一依据，同名地点不等于同一区块。"""
    recheck.ensure_seeded()
    items = recheck.list_regions()
    return {"items": items, "total": len(items)}


@router.post("/scope-check")
def scope_check(payload: ReportPayload) -> dict[str, Any]:
    """只校验凭证、项目归属和授权区块，不写回执。"""
    recheck.ensure_seeded()
    result = recheck.check_credential_scope(payload.merged())
    return result


@router.post("/reports")
def submit_report(payload: ReportPayload) -> dict[str, Any]:
    """外队提交复勘报告：受理结果决定能否进入下一轮复查。"""
    recheck.ensure_seeded()
    result = recheck.submit_recheck_report(payload.merged())
    return result


@router.get("/receipts")
def list_receipts() -> dict[str, Any]:
    recheck.ensure_seeded()
    items = recheck.list_receipts()
    return {"items": items, "total": len(items)}


@router.get("/receipts/{receipt_no}")
def get_receipt(receipt_no: str) -> dict[str, Any]:
    recheck.ensure_seeded()
    for row in recheck.list_receipts():
        if row.get("回执号") == receipt_no:
            return {"ok": True, "receipt": row}
    raise HTTPException(status_code=404, detail=f"复勘回执 {receipt_no} 不存在")


@router.post("/receipts/{receipt_no}/complete")
def complete_handover(receipt_no: str, payload: HandoverPayload | None = None) -> dict[str, Any]:
    """接办队补齐半份复勘，取得本轮唯一有效签认。"""
    recheck.ensure_seeded()
    payload = payload or HandoverPayload()
    values = dict(payload.values)
    if payload.credential_no:
        values.setdefault("credential_no", payload.credential_no)
    return recheck.complete_handover(receipt_no, values)


@router.get("/receipts/{receipt_no}/provenance")
def get_provenance(receipt_no: str) -> dict[str, Any]:
    """回执出处：撤权后仍保留原队、原凭证和历史区块授权。"""
    recheck.ensure_seeded()
    result = recheck.receipt_provenance(receipt_no)
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("error"))
    return result


@router.get("/rounds")
def get_round_status(project: str, region_code: str, transect: str, round: int = 1) -> dict[str, Any]:
    """项目负责人视角：本轮谁的有效签认能进入下一轮复查，在途成果由谁补完。"""
    recheck.ensure_seeded()
    return recheck.round_status(project, region_code, transect, round)


@router.post("/reset")
def reset(seed: bool = False) -> dict[str, Any]:
    """清空复勘状态；seed=true 时恢复演示区块和凭证。"""
    recheck.reset_recheck_state(seed=seed)
    return {"ok": True, "message": "复勘状态已重置"}
