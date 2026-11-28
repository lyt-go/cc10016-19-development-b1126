"""栖息地调查服务：在通用流转骨架上叠加外队复勘凭证校验。

跨机构（带项目编号/凭证）的调查记录，登记和提交报告前都必须通过复勘凭证校验；
受理结果决定报告能否进入下一轮复查。没有项目归属的本地调查保持原有流转。
"""
from __future__ import annotations

from typing import Any

from app import recheck
from app.services.base import BaseModuleService


class HabitatSurveyService(BaseModuleService):
    MODULE = "habitat_survey"
    ENTITY = "调查数据"
    OPERATION_TERM = "开始调查"
    LIST_FIELDS = [
        "调查区域", "植被类型", "水源距离", "人为干扰", "食物丰富度", "调查人", "调查日期", "备注说明",
        "项目编号", "区域代码", "样线编号", "轮次", "调查机构", "外队复勘凭证号", "材料完整度",
        "回执号", "受理结果", "复查轮次", "可进入下一轮复查",
    ]
    REQUIRED_FIELDS = ["调查区域", "植被类型", "水源距离"]
    STATUS_ORDER = ["待调查", "调查中", "已报告", "需复查"]
    ACTION_RULES = {"开始调查": "调查中", "提交报告": "已报告", "申请复查": "需复查"}
    NEGATIVE_ACTIONS = []

    EXTERNAL_FIELDS = ("项目编号", "区域代码", "样线编号", "外队复勘凭证号", "调查机构")

    def _is_external(self, values: dict[str, Any]) -> bool:
        return any(str(values.get(field) or "").strip() for field in self.EXTERNAL_FIELDS)

    def _recheck_values(self, values: dict[str, Any]) -> dict[str, Any]:
        """把调查记录字段映射成复勘引擎的输入。"""
        return {
            recheck.PROJECT: values.get("项目编号"),
            recheck.REGION_CODE: values.get("区域代码"),
            recheck.REGION_NAME: values.get("调查区域"),
            recheck.TRANSECT: values.get("样线编号"),
            recheck.ROUND: values.get("轮次") or 1,
            recheck.CREDENTIAL: values.get("外队复勘凭证号"),
            recheck.INSTITUTION: values.get("调查机构"),
            recheck.INVESTIGATOR: values.get("调查人"),
            recheck.MATERIAL: values.get("材料完整度"),
        }

    def normalize_values(self, values: dict[str, Any]) -> dict[str, Any]:
        if self._is_external(values) and not str(values.get("轮次") or "").strip():
            values = dict(values)
            values["轮次"] = 1
        return values

    def precheck_create(self, values: dict[str, Any]) -> str | None:
        if not self._is_external(values):
            return None
        recheck.ensure_seeded()
        check = recheck.check_credential_scope(self._recheck_values(values))
        return None if check.get("ok") else str(check.get("error"))

    def precheck_action(self, entry: dict[str, Any], action: str,
                        values: dict[str, Any] | None = None) -> str | None:
        if action != "提交报告":
            return None
        merged = {**entry, **(values or {})}
        if not self._is_external(merged):
            return None
        recheck.ensure_seeded()

        payload = self._recheck_values(merged)
        if not str(payload.get(recheck.CREDENTIAL) or "").strip():
            return "跨机构提交必须提供外队复勘凭证，未授权报告不能受理"

        result = recheck.submit_recheck_report(payload)
        receipt = result.get("receipt") or {}
        entry["外队复勘凭证号"] = payload[recheck.CREDENTIAL]
        entry["回执号"] = result.get("receipt_no")
        entry["受理结果"] = result.get("acceptance")
        entry["可进入下一轮复查"] = bool(result.get("can_enter_next_review"))

        entry["签认机构"] = receipt.get("签认机构") or ""
        entry["有效签认主体"] = receipt.get("有效签认主体") or ""
        if not result.get("received"):
            return str(result.get("error") or "外队复勘凭证校验未通过")

        # 半份材料仍然算“已收到”，报告照常提交；受理结果决定能否进入下一轮复查。
        if result.get("can_enter_next_review"):
            self._stamp_signoff(entry, receipt)
        return None

    def run_action(self, entry_id: int, action: str, values: dict[str, Any] | None = None
                   ) -> tuple[dict[str, Any] | None, str]:
        entry, message = super().run_action(entry_id, action, values)
        if entry is None or action != "提交报告":
            return entry, message
        receipt_no = str(entry.get("回执号") or "")
        receipt = recheck.find_receipt(receipt_no) if receipt_no else None
        if receipt is None:
            return entry, message
        if receipt.get("可进入下一轮复查"):
            return entry, (
                f"{message}；受理结果：受理通过，取得本轮唯一审阅签认"
                f"（{receipt.get('签认机构')}），可进入第 {receipt.get('复查轮次')} 轮复查"
            )
        if str(receipt.get("受理结果") or "") == "受理待补件":
            handler = receipt.get("补件接办人")
            tail = (
                f"在途成果由补件接办人 {handler} 补完"
                if handler else "在途成果待换班撤权时指定接办队补完"
            )
            return entry, (
                f"{message}；受理结果：受理待补件，暂不能进入下一轮复查；{tail}"
            )
        return entry, f"{message}；受理结果：{receipt.get('受理结果')}，未取得审阅签认"

    def _stamp_signoff(self, entry: dict[str, Any], receipt: dict[str, Any]) -> None:
        entry["复查轮次"] = receipt.get("复查轮次")
        entry["签认机构"] = receipt.get("签认机构")
        entry["签认凭证号"] = receipt.get("签认凭证号")
        entry["历史授权出处"] = receipt.get("历史授权出处")
        entry["受理结果"] = receipt.get("受理结果")
        entry["可进入下一轮复查"] = True
