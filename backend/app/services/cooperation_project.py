"""合作项目领域服务：项目流转之外，负责向外队发放和撤回复勘权限。

复勘凭证本身由 `app.recheck` 引擎保管；这里只把「合作项目」作为发放入口，
保证项目档案和授权区块能对上，避免绕过项目归属直接发凭证。
"""
from __future__ import annotations

from typing import Any

from app import recheck
from app.services.base import BaseModuleService, ServiceRejected

ISSUE_ACTIONS = {"发放复勘凭证", "发放外队复勘凭证", "发放复勘权限"}
REVOKE_ACTIONS = {"撤回复勘凭证", "撤回外队复勘凭证", "撤回复勘权限"}


class CooperationProjectService(BaseModuleService):
    MODULE = "cooperation_project"
    ENTITY = "项目档案"
    OPERATION_TERM = "确认立项"
    LIST_FIELDS = ["项目编号", "项目名称", "合作机构", "项目周期", "参与人员", "项目目标", "负责人", "项目状态", "备注说明"]
    REQUIRED_FIELDS = ["项目名称", "合作机构", "项目周期"]
    STATUS_ORDER = ["待立项", "已立项", "进行中", "已结题"]
    ACTION_RULES = {"确认立项": "已立项", "启动项目": "进行中", "结题归档": "已结题"}
    NEGATIVE_ACTIONS = []

    def run_action(self, entry_id: int, action: str, values: dict[str, Any] | None = None
                   ) -> tuple[dict[str, Any] | None, str]:
        action = action.strip()
        if action not in ISSUE_ACTIONS and action not in REVOKE_ACTIONS:
            return super().run_action(entry_id, action, values)

        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        recheck.ensure_seeded()
        values = dict(values or {})

        if action in ISSUE_ACTIONS:
            owner = _text(entry.get("项目编号"))
            requested = _text(values.get("项目编号"))
            if owner and requested and owner != requested:
                raise ServiceRejected(
                    f"项目档案编号为 {owner}，不能为项目 {requested} 发放复勘凭证"
                )
            if not requested:
                values["项目编号"] = owner or _text(entry.get("项目名称"))
            values.setdefault("合作机构", _text(entry.get("合作机构")))
            result = recheck.issue_credential(values)
            if not result.get("ok"):
                raise ServiceRejected(str(result.get("error")))
            credential = result["credential"]
            note = f"外队复勘凭证 {credential['凭证号']}（{credential['授权区块']}）"
            entry["备注说明"] = f"{_text(entry.get('备注说明'))}｜{note}".strip("｜")
            return entry, f"{self.ENTITY}已发放{note}"

        credential_no = _text(values.get("凭证号") or values.get("外队复勘凭证号"))
        if not credential_no:
            raise ServiceRejected("撤回复勘凭证需要提供「凭证号」")
        owner = _text(entry.get("项目编号"))
        if owner:
            credential = next(
                (row for row in recheck.list_credentials() if row.get("凭证号") == credential_no),
                None,
            )
            if credential is None:
                raise ServiceRejected(f"复勘凭证 {credential_no} 不存在")
            if _text(credential.get("项目编号")) != owner:
                raise ServiceRejected(
                    f"复勘凭证 {credential_no} 归属项目 {credential.get('项目编号')}，"
                    f"不能从项目 {owner} 撤回"
                )
        result = recheck.revoke_credential(
            credential_no,
            successor_credential_no=_text(values.get("接办凭证号")) or None,
            reason=_text(values.get("撤回原因")) or "合作项目换班撤权",
        )
        if not result.get("ok"):
            raise ServiceRejected(str(result.get("error")))
        return entry, str(result.get("message"))


def _text(value: Any) -> str:
    return str(value or "").strip()
