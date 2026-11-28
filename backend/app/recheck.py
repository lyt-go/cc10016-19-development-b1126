"""外队复勘授权、受理与交接引擎。

合作项目可以给外队（受托调查员）发放「外队复勘凭证」。凭证把项目、合作机构、
调查员和授权区块绑在一起。跨机构提交报告时依次校验：

1. 凭证存在且当前有效（有效撤权后原队不得再发起新的调查写入）；
2. 凭证的项目归属与提交记录一致（跨项目提交直接拒绝）；
3. 提交机构/调查员就是凭证上的受托方；
4. 区域代码属于凭证授权区块，同名地点不能代替授权区块。

受理结果决定报告能否进入下一轮复查：完整材料 → 受理通过并取得本轮唯一审阅签认；
半份材料 → 受理待补件，暂不进入下一轮复查，由补件接办人补完。

同一轮样线（项目 + 区域代码 + 样线编号 + 轮次）最多只有一份有效签认。换班时原队
已上传的在途成果挂在补件接办人名下；接办队补齐时直接接管该回执，签认机构和凭证写
接办队，原队、原凭证和原区块出处仍完整保留。撤权前已经正式签认的报告不受撤权影响。
"""
from __future__ import annotations

import threading
from datetime import datetime
from typing import Any

_LOCK = threading.RLock()

PROJECT = "项目编号"
REGION_CODE = "区域代码"
REGION_NAME = "调查区域"
TRANSECT = "样线编号"
ROUND = "轮次"
CREDENTIAL = "外队复勘凭证号"
INSTITUTION = "调查机构"
INVESTIGATOR = "调查人"
MATERIAL = "材料完整度"
RECEIPT = "回执号"
REVIEW_ROUND = "复查轮次"
ACCEPT = "受理结果"
SIGN_STATUS = "签认状态"
HANDLER = "补件接办人"
AUTH_SOURCE = "历史授权出处"

ACTIVE_STATUS = {"有效", "已发放"}
PARTIAL_MATERIALS = {"部分", "半份", "一半", "不全", "待补", "未完成", "partial", "half"}

ALIASES: dict[str, str] = {
    "project": PROJECT, "project_id": PROJECT, "project_code": PROJECT,
    "项目编号": PROJECT, "项目代码": PROJECT, "项目": PROJECT, "projectNo": PROJECT,
    "region_code": REGION_CODE, "block_code": REGION_CODE, "block": REGION_CODE, "block_id": REGION_CODE,
    "区域代码": REGION_CODE, "区块代码": REGION_CODE, "授权区块代码": REGION_CODE, "区块编号": REGION_CODE,
    "region_name": REGION_NAME, "region": REGION_NAME, "regionName": REGION_NAME,
    "区域名称": REGION_NAME, "调查区域": REGION_NAME, "区域": REGION_NAME,
    "transect_no": TRANSECT, "transect": TRANSECT, "line_no": TRANSECT, "transect_id": TRANSECT,
    "样线编号": TRANSECT, "样线": TRANSECT, "样线号": TRANSECT,
    "round": ROUND, "round_no": ROUND, "roundNo": ROUND,
    "轮次": ROUND, "复查轮次": ROUND, "调查轮次": ROUND,
    "credential_no": CREDENTIAL, "credential": CREDENTIAL, "credential_id": CREDENTIAL,
    "外队复勘凭证号": CREDENTIAL, "凭证号": CREDENTIAL, "复勘凭证": CREDENTIAL, "复勘凭证号": CREDENTIAL,
    "institution": INSTITUTION, "agency": INSTITUTION, "submitting_institution": INSTITUTION,
    "调查机构": INSTITUTION, "合作机构": INSTITUTION, "机构": INSTITUTION, "提交机构": INSTITUTION,
    "investigator": INVESTIGATOR, "surveyor": INVESTIGATOR, "submitter": INVESTIGATOR, "调查员": INVESTIGATOR,
    "调查人": INVESTIGATOR, "提交人": INVESTIGATOR,
    "material": MATERIAL, "material_status": MATERIAL, "completeness": MATERIAL,
    "材料完整度": MATERIAL, "材料": MATERIAL, "完整度": MATERIAL,
    "receipt_no": RECEIPT, "receipt": RECEIPT, "回执号": RECEIPT, "回执": RECEIPT,
    "review_round": REVIEW_ROUND,
}

_STATE: dict[str, list[dict[str, Any]]] = {"regions": [], "credentials": [], "receipts": []}
_SEEDED = False


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _today() -> str:
    return datetime.now().date().isoformat()


def _text(value: Any) -> str:
    return str(value or "").strip()


def _int_or(value: Any, default: int) -> int:
    try:
        return int(_text(value))
    except (TypeError, ValueError):
        return default


def normalize(values: dict[str, Any]) -> dict[str, Any]:
    """把英文/业务别名统一成规范字段名；原始键保持不变。"""
    result: dict[str, Any] = dict(values or {})
    for key, value in list(result.items()):
        canonical = ALIASES.get(str(key).strip())
        if canonical and not _text(result.get(canonical)):
            result[canonical] = value
    return result


def _region_key(project: str, code: str) -> tuple[str, str]:
    return (project, code)


def _find_region(project: str, code: str) -> dict[str, Any] | None:
    for row in _STATE["regions"]:
        if (row.get(PROJECT), row.get(REGION_CODE)) == _region_key(project, code):
            return row
    return None


def _same_name_regions(project: str, code: str, name: str) -> list[dict[str, Any]]:
    if not name:
        return []
    return [
        row for row in _STATE["regions"]
        if row.get(REGION_NAME) == name
        and (row.get(PROJECT), row.get(REGION_CODE)) != _region_key(project, code)
    ]


def _find_region_by_code(code: str) -> dict[str, Any] | None:
    for row in _STATE["regions"]:
        if row.get(REGION_CODE) == code:
            return row
    return None


def _register_region(project: str, code: str, name: str) -> tuple[dict[str, Any] | None, str | None]:
    """区域代码全局唯一；同名地点在不同项目里必须使用不同代码。"""
    existing = _find_region_by_code(code)
    if existing:
        if existing.get(PROJECT) != project:
            return None, (
                f"区域代码 {code} 已归属项目 {existing.get(PROJECT)}，"
                f"不能再登记到项目 {project}；同名「{name or existing.get(REGION_NAME)}」"
                "地点不是同一授权区块"
            )
        if name and existing.get(REGION_NAME) and existing.get(REGION_NAME) != name:
            return None, (
                f"项目 {project} 的区域代码 {code} 已登记为「{existing.get(REGION_NAME)}」，"
                f"不能用「{name}」覆盖"
            )
        existing[REGION_NAME] = name or existing.get(REGION_NAME, "")
        return existing, None
    entry = {
        "id": len(_STATE["regions"]) + 1,
        PROJECT: project,
        REGION_CODE: code,
        REGION_NAME: name,
        "登记时间": _now(),
    }
    _STATE["regions"].append(entry)
    return entry, None


def _credential_rows() -> list[dict[str, Any]]:
    return _STATE["credentials"]


def _receipt_rows() -> list[dict[str, Any]]:
    return _STATE["receipts"]


def _find_credential(no: str) -> dict[str, Any] | None:
    for row in _credential_rows():
        if _text(row.get("凭证号")) == no:
            return row
    return None


def _credential_active(row: dict[str, Any] | None) -> bool:
    return bool(row) and _text(row.get("status")) in ACTIVE_STATUS


def _find_receipt(no: str) -> dict[str, Any] | None:
    for row in _receipt_rows():
        if _text(row.get("回执号")) == no:
            return row
    return None


def _round_key(project: str, region_code: str, transect: str, round_no: Any) -> tuple[str, str, str, int]:
    return (project, region_code, transect, _int_or(round_no, 1))


def _receipt_round_key(row: dict[str, Any]) -> tuple[str, str, str, int]:
    return _round_key(
        _text(row.get(PROJECT)),
        _text(row.get(REGION_CODE)),
        _text(row.get(TRANSECT)),
        row.get(ROUND),
    )


def _round_receipts(project: str, region_code: str, transect: str, round_no: Any) -> list[dict[str, Any]]:
    key = _round_key(project, region_code, transect, round_no)
    return [row for row in _receipt_rows() if _receipt_round_key(row) == key]


def _valid_signoff(project: str, region_code: str, transect: str, round_no: Any) -> dict[str, Any] | None:
    for row in _round_receipts(project, region_code, transect, round_no):
        if _text(row.get(SIGN_STATUS)) == "有效":
            return row
    return None


def _unique(base: str, existing: set[str]) -> str:
    if base not in existing:
        return base
    suffix = 2
    while f"{base}-{suffix}" in existing:
        suffix += 1
    return f"{base}-{suffix}"


def _next_receipt_no(project: str, region_code: str, transect: str, round_no: Any) -> str:
    existing = {_text(row.get("回执号")) for row in _receipt_rows()}
    return _unique(f"RC-{project}-{region_code}-{transect}-R{_int_or(round_no, 1)}", existing)


def _next_credential_no(project: str, region_code: str) -> str:
    existing = {_text(row.get("凭证号")) for row in _credential_rows()}
    return _unique(f"CQ-{project}-{region_code}", existing)


def _material_status(value: Any) -> str:
    """材料完整度只区分「部分」和其它；未填视作完整提交。"""
    return "部分" if _text(value).casefold() in PARTIAL_MATERIALS else "完整"


def _successor_for(row: dict[str, Any]) -> dict[str, Any] | None:
    """同一项目、同一授权区块里另一家机构的当前有效凭证。"""
    for other in _credential_rows():
        if (
            _credential_active(other)
            and other.get("凭证号") != row.get("凭证号")
            and other.get(PROJECT) == row.get(PROJECT)
            and other.get(REGION_CODE) == row.get(REGION_CODE)
            and other.get("合作机构") != row.get("合作机构")
        ):
            return other
    return None


DEMO_REGIONS = [
    ("DEMO-P-01", "DEMO-NR-01", "北区"),
    ("DEMO-P-01", "DEMO-SR-01", "南区"),
    ("DEMO-P-02", "DEMO-NB-01", "北区"),
    ("DEMO-P-02", "DEMO-SR-02", "南区"),
]

DEMO_CREDENTIALS = [
    ("DEMO-P-01", "DEMO-NR-01", "北区", "甲队", "甲调查员"),
    ("DEMO-P-01", "DEMO-NR-01", "北区", "乙队", "乙调查员"),
    ("DEMO-P-01", "DEMO-SR-01", "南区", "甲队", "甲调查员"),
    ("DEMO-P-02", "DEMO-NB-01", "北区", "丙队", "丙调查员"),
]


def _seed() -> None:
    global _SEEDED, _INITIALIZED
    _INITIALIZED = True
    if _SEEDED:
        return
    _SEEDED = True
    for project, code, name in DEMO_REGIONS:
        _register_region(project, code, name)
    for project, code, name, institution, investigator in DEMO_CREDENTIALS:
        _issue_credential({
            PROJECT: project,
            REGION_CODE: code,
            REGION_NAME: name,
            INSTITUTION: institution,
            INVESTIGATOR: investigator,
            "备注说明": "演示用外队复勘凭证",
        }, allow_seed=True)


def reset_recheck_state(*, seed: bool = False) -> None:
    """清空凭证、区域和回执；需要演示数据时重新写入样例。"""
    global _SEEDED, _INITIALIZED
    with _LOCK:
        _INITIALIZED = True
        for rows in _STATE.values():
            rows.clear()
        _SEEDED = False
        if seed:
            _seed()


# ---------------------------------------------------------------------------
# 凭证发放 / 撤回
# ---------------------------------------------------------------------------

def issue_credential(values: dict[str, Any]) -> dict[str, Any]:
    return _issue_credential(values)


def _issue_credential(values: dict[str, Any], *, allow_seed: bool = False) -> dict[str, Any]:
    """发放外队复勘凭证：绑定项目、机构、调查员和授权区块。"""
    with _LOCK:
        values = normalize(values)
        project = _text(values.get(PROJECT))
        region_code = _text(values.get(REGION_CODE))
        region_name = _text(values.get(REGION_NAME))
        institution = _text(values.get(INSTITUTION))
        investigator = _text(values.get(INVESTIGATOR))
        missing = [
            label for label, value in (
                (PROJECT, project), (REGION_CODE, region_code),
                (INSTITUTION, institution), (INVESTIGATOR, investigator),
            ) if not value
        ]
        if missing:
            return {"ok": False, "error": f"缺少必填字段：{'、'.join(missing)}"}

        region, region_error = _register_region(project, region_code, region_name)
        if region_error:
            return {"ok": False, "error": region_error}
        if not region_name and region:
            region_name = _text(region.get(REGION_NAME))

        no = _text(values.get("凭证号")) or _next_credential_no(project, region_code)
        existing = _find_credential(no)
        if existing:
            return {
                "ok": False,
                "error": f"复勘凭证 {no} 已存在，当前状态：{existing.get('status')}",
                "credential": existing,
            }
        for other in _credential_rows():
            if (
                _credential_active(other)
                and other.get(PROJECT) == project
                and other.get(REGION_CODE) == region_code
                and other.get("合作机构") == institution
                and other.get(INVESTIGATOR) == investigator
            ):
                return {
                    "ok": False,
                    "error": f"{institution}/{investigator} 已持有该区块的有效复勘凭证 {other.get('凭证号')}",
                    "credential": other,
                }

        credential = {
            "id": len(_credential_rows()) + 1,
            "凭证号": no,
            PROJECT: project,
            "合作机构": institution,
            INVESTIGATOR: investigator,
            REGION_CODE: region_code,
            REGION_NAME: region_name,
            "授权区块": f"{region_code}｜{region_name}" if region_name else region_code,
            "授权范围": [region_code],
            "发证机构": _text(values.get("发证机构")) or "合作项目管理组",
            "发放日期": _text(values.get("发放日期")) or _today(),
            "撤回日期": "",
            "撤回原因": "",
            "status": "有效",
            "pending": False,
            "abnormal": False,
            "来源": "演示样例" if allow_seed else "业务发放",
            "备注说明": _text(values.get("备注说明")) or "合作项目外队复勘授权",
        }
        _credential_rows().append(credential)
        region_detail = _find_region_by_code(region_code)
        return {
            "ok": True,
            "credential": credential,
            "region": region_detail,
            "message": f"已发放外队复勘凭证 {no}（{credential['授权区块']}）",
        }


def revoke_credential(credential_no: str, *, successor_credential_no: str | None = None,
                      reason: str = "换班撤权", effective_now: bool = True) -> dict[str, Any]:
    """有效撤回凭证；未签认的在途成果移交补件接办人。"""
    with _LOCK:
        credential = _find_credential(_text(credential_no))
        if not credential:
            return {"ok": False, "error": f"复勘凭证 {credential_no} 不存在"}
        if not _credential_active(credential):
            return {
                "ok": False,
                "error": f"复勘凭证 {credential_no} 当前状态为 {credential.get('status')}，撤权无效",
                "credential": credential,
            }

        successor = _find_credential(_text(successor_credential_no)) if successor_credential_no else None
        if successor_credential_no and not _credential_active(successor):
            successor = None
        if successor is None:
            successor = _successor_for(credential)

        credential["status"] = "已撤回"
        credential["撤回日期"] = _now() if effective_now else _text(credential.get("撤回日期"))
        credential["撤回原因"] = _text(reason) or "换班撤权"
        credential["pending"] = False
        credential["abnormal"] = True

        affected: list[dict[str, Any]] = []
        for receipt in _receipt_rows():
            if (
                receipt.get(CREDENTIAL) == credential.get("凭证号")
                and _text(receipt.get(SIGN_STATUS)) != "有效"
                and receipt.get("status") in ("部分在途", "待补件", "已受理")
            ):
                if successor:
                    receipt[HANDLER] = _text(successor.get("合作机构"))
                    receipt["补件接办调查人"] = _text(successor.get(INVESTIGATOR))
                    receipt["接办凭证号"] = _text(successor.get("凭证号"))
                    receipt["接办授权区块"] = successor.get("授权区块")
                    receipt["status"] = "已转办"
                    receipt["pending"] = True
                    receipt["转办说明"] = (
                        f"原队 {credential.get('合作机构')} 撤权，在途成果转由 "
                        f"{successor.get('合作机构')}/{successor.get(INVESTIGATOR)} 补完"
                    )
                else:
                    receipt["status"] = "待补件"
                    receipt["pending"] = True
                    receipt["转办说明"] = "原队已撤权，等待接办队确认"
                affected.append(receipt)

        if affected and successor:
            handover_note = (
                f"，{len(affected)} 份在途成果由 "
                f"{successor.get('合作机构')}/{successor.get(INVESTIGATOR)} 补完"
            )
        elif affected:
            handover_note = f"，{len(affected)} 份在途成果待指定接办队"
        else:
            handover_note = "，暂无在途成果需要移交"
        return {
            "ok": True,
            "credential": credential,
            "successor": successor if affected else None,
            "handover_receipts": affected,
            "message": f"复勘凭证 {credential_no} 已撤回{handover_note}",
        }


def list_credentials() -> list[dict[str, Any]]:
    with _LOCK:
        return [dict(row) for row in _credential_rows()]


def list_receipts() -> list[dict[str, Any]]:
    with _LOCK:
        return [dict(row) for row in _receipt_rows()]


# ---------------------------------------------------------------------------
# 外队复勘报告提交 / 受理 / 签认
# ---------------------------------------------------------------------------

def _common_receipt(**fields: Any) -> dict[str, Any]:
    """统一回执字段，避免不同分支漏字段。"""
    project = _text(fields.get(PROJECT))
    region_code = _text(fields.get(REGION_CODE))
    transect = _text(fields.get(TRANSECT))
    round_no = _int_or(fields.get(ROUND), 1)
    row: dict[str, Any] = {
        "id": len(_receipt_rows()) + 1,
        "回执号": _next_receipt_no(project, region_code, transect, round_no),
        PROJECT: project,
        REGION_CODE: region_code,
        REGION_NAME: _text(fields.get(REGION_NAME)),
        TRANSECT: transect,
        ROUND: round_no,
        INSTITUTION: _text(fields.get(INSTITUTION)),
        INVESTIGATOR: _text(fields.get(INVESTIGATOR)),
        CREDENTIAL: _text(fields.get(CREDENTIAL)),
        MATERIAL: _text(fields.get(MATERIAL)),
        ACCEPT: "待受理",
        SIGN_STATUS: "未签认",
        HANDLER: "",
        "补件接办调查人": "",
        "接办凭证号": "",
        "接办授权区块": "",
        REVIEW_ROUND: round_no,
        "可进入下一轮复查": False,
        "驳回原因": "",
        "转办说明": "",
        "提交时间": _now(),
        "签认时间": "",
        "签认机构": "",
        "签认调查人": "",
        "签认凭证号": "",
        "签认时授权区块": "",
        AUTH_SOURCE: "",
        "status": "已受理",
        "pending": False,
        "abnormal": False,
    }
    return row


def _record(row: dict[str, Any]) -> dict[str, Any]:
    _receipt_rows().append(row)
    return row


def _reject(**fields: Any) -> dict[str, Any]:
    reason = _text(fields.pop("reason", ""))
    code = _text(fields.pop("code", "拒绝受理")) or "拒绝受理"
    row = _common_receipt(**fields)
    row.update({
        ACCEPT: code,
        SIGN_STATUS: "未签认",
        "驳回原因": reason,
        "status": "未受理",
        "abnormal": True,
    })
    _record(row)
    return _result(row, ok=False, error=reason)


REJECT_ACCEPTANCE = {
    "拒绝受理", "区域外拒绝", "项目归属拒绝", "受托方拒绝", "撤权拒绝", "重复提交",
}


def _result(row: dict[str, Any], *, ok: bool, error: str = "",
            extra: dict[str, Any] | None = None) -> dict[str, Any]:
    acceptance = _text(row.get(ACCEPT))
    reviewed = acceptance in {"受理通过", "受理待补件"}
    can_enter = bool(row.get("可进入下一轮复查"))
    result: dict[str, Any] = {
        "ok": ok,
        "accepted": acceptance == "受理通过",
        "received": acceptance not in REJECT_ACCEPTANCE,
        "reviewed": reviewed,
        "message": error or "",
        "receipt": row,
        "receipt_no": row.get("回执号"),
        "acceptance": acceptance,
        "sign_status": row.get(SIGN_STATUS),
        "can_enter_next_review": can_enter,
        "can_enter_next_round": can_enter,
        "enter_next_round": can_enter,
        "review_round": row.get(REVIEW_ROUND),
        "next_review_round": _int_or(row.get(REVIEW_ROUND), 0) if can_enter else None, 
        "partial": _text(row.get(MATERIAL)) == "部分",
        "handler": row.get(HANDLER) or None,
        "error": error or None,
    }
    if extra:
        result.update(extra)
    return result


def _close_out_in_transit(new_row: dict[str, Any]) -> None:
    """本轮出现有效签认后，把先前的半份在途回执标记为由接办队接办。"""
    for other in _round_receipts(
        _text(new_row.get(PROJECT)),
        _text(new_row.get(REGION_CODE)),
        _text(new_row.get(TRANSECT)),
        new_row.get(ROUND),
    ):
        if other is new_row or _text(other.get(SIGN_STATUS)) == "有效":
            continue
        if other.get("status") not in ("部分在途", "已转办", "待补件"):
            continue
        signer = _text(new_row.get("签认机构"))
        if signer and signer != _text(other.get(INSTITUTION)):
            other[HANDLER] = signer
            other["补件接办调查人"] = _text(new_row.get("签认调查人"))
            other["接办凭证号"] = _text(new_row.get("签认凭证号"))
            other["接办授权区块"] = _text(new_row.get("签认时授权区块"))
        other["status"] = "已接办签认"
        other["pending"] = False
        other["接办签认回执"] = _text(new_row.get("回执号"))
        other["可进入下一轮复查"] = False
        other["转办说明"] = (
            f"{other.get(INSTITUTION)} 的半份在途成果由 {signer or other.get(HANDLER)} "
            f"补齐，本轮签认为 {new_row.get('回执号')}"
        )


def submit_recheck_report(values: dict[str, Any]) -> dict[str, Any]:
    """外队提交复勘报告：凭证、项目归属、受托方、授权区块全部校验后才受理。"""
    with _LOCK:
        values = normalize(values)
        credential_no = _text(values.get(CREDENTIAL))
        credential = _find_credential(credential_no) if credential_no else None

        project = _text(values.get(PROJECT)) or _text((credential or {}).get(PROJECT))
        region_code = _text(values.get(REGION_CODE)) or _text((credential or {}).get(REGION_CODE))
        region_name = _text(values.get(REGION_NAME))
        if not region_name and region_code:
            region = _find_region(project, region_code) or _find_region_by_code(region_code)
            region_name = _text(region.get(REGION_NAME)) if region else ""
        transect = _text(values.get(TRANSECT))
        round_no = _int_or(values.get(ROUND), 1)
        institution = _text(values.get(INSTITUTION))
        investigator = _text(values.get(INVESTIGATOR))
        material_raw = _text(values.get(MATERIAL))
        material = _material_status(material_raw)

        common = {
            PROJECT: project, REGION_CODE: region_code, REGION_NAME: region_name,
            TRANSECT: transect, ROUND: round_no, INSTITUTION: institution,
            INVESTIGATOR: investigator, CREDENTIAL: credential_no, MATERIAL: material,
        }

        missing = [
            label for label, value in (
                (PROJECT, project), (REGION_CODE, region_code), (TRANSECT, transect),
                (INSTITUTION, institution), (INVESTIGATOR, investigator), (CREDENTIAL, credential_no),
            ) if not value
        ]
        if missing:
            message = f"缺少必填字段：{'、'.join(missing)}"
            return {"ok": False, "accepted": False, "received": False, "error": message,
                    "message": message, "can_enter_next_review": False, "receipt": None,
                    "receipt_no": None}

        if credential is None:
            message = f"外队复勘凭证 {credential_no} 不存在，不能受理跨机构提交"
            return {"ok": False, "accepted": False, "received": False, "error": message,
                    "message": message, "can_enter_next_review": False, "receipt": None,
                    "receipt_no": None}

        if not _credential_active(credential):
            return _reject(
                **common, code="撤权拒绝",
                reason=(
                    f"外队复勘凭证 {credential_no} 已撤回（{credential.get('撤回日期')}），"
                    "原队不得再发起新的调查写入"
                ),
            )

        if _text(credential.get(PROJECT)) != project:
            return _reject(
                **common, code="项目归属拒绝",
                reason=(
                    f"凭证 {credential_no} 归属项目 {credential.get(PROJECT)}，"
                    f"与提交项目 {project} 不一致，跨机构提交必须按项目归属拒绝"
                ),
            )

        if (
            _text(credential.get("合作机构")) != institution
            or _text(credential.get(INVESTIGATOR)) != investigator
        ):
            return _reject(
                **common, code="受托方拒绝",
                reason=(
                    f"提交机构/调查人 {institution}/{investigator} 不是凭证 {credential_no} "
                    f"上的受托方 {credential.get('合作机构')}/{credential.get(INVESTIGATOR)}"
                ),
            )

        if region_code not in (credential.get("授权范围") or []):
            confused = _same_name_regions(project, region_code, region_name)
            if confused:
                codes = "、".join(sorted({_text(row.get(REGION_CODE)) for row in confused}))
                projects = "、".join(sorted({_text(row.get(PROJECT)) for row in confused}))
                reason = (
                    f"提交的区域代码 {region_code} 不在凭证 {credential_no} 的授权区块内；"
                    f"调查区域「{region_name}」同名地点实际归属区块 {codes}"
                    f"（项目 {projects}），同名地点不构成授权，区域外调查按项目归属拒绝"
                )
            else:
                reason = (
                    f"区域代码 {region_code} 不在凭证 {credential_no} 的授权区块"
                    f"（{(credential.get('授权区块'))}）内，区域外调查按项目归属拒绝"
                )
            return _reject(**common, code="区域外拒绝", reason=reason)

        prior = _valid_signoff(project, region_code, transect, round_no)
        if prior is not None:
            row = _common_receipt(**common)
            row.update({
                ACCEPT: "重复提交",
                SIGN_STATUS: "未签认",
                "有效签认主体": _text(prior.get("签认机构")),
                "有效签认回执": _text(prior.get("回执号")),
                "驳回原因": (
                    f"本轮样线已有有效审阅签认：{prior.get('签认机构')}（{prior.get('回执号')}）"
                ),
                "status": "重复驳回",
                "abnormal": True,
            })
            _record(row)
            return _result(row, ok=False, error=(
                f"同一轮样线报告只能得到一份审阅签认，本轮有效签认为 "
                f"{prior.get('签认机构')}（回执 {prior.get('回执号')}）"
            ), extra={"effective_signoff_receipt": prior.get("回执号")})

        row = _common_receipt(**common)
        if material == "部分":
            # 半份材料先挂在原队名下；接办人在撤权（换班）时确定。
            row.update({
                ACCEPT: "受理待补件",
                SIGN_STATUS: "未签认",
                "可进入下一轮复查": False,
                "status": "部分在途",
                "pending": True,
                "转办说明": (
                    "仅收到半份复勘材料，暂不进入下一轮复查；"
                    "撤权换班后由接办队补完"
                ),
            })
            _record(row)
            return _result(row, ok=True, error=(
                f"外队复勘报告已收到半份材料，回执 {row.get('回执号')}，"
                "受理结果：受理待补件，暂不进入下一轮复查"
            ))

        row.update({
            ACCEPT: "受理通过",
            SIGN_STATUS: "有效",
            "可进入下一轮复查": True,
            "status": "已签认",
            "pending": False,
            REVIEW_ROUND: round_no + 1,
            "签认时间": _now(),
            "签认机构": institution,
            "签认调查人": investigator,
            "签认凭证号": credential_no,
            "签认时授权区块": credential.get("授权区块"),
            AUTH_SOURCE: f"{credential_no}｜{credential.get('授权区块')}｜{institution}/{investigator}",
            "原提交机构": institution,
        })
        _record(row)
        _close_out_in_transit(row)
        return _result(row, ok=True, error=(
            f"外队复勘报告已受理，回执 {row.get('回执号')} 取得本轮唯一审阅签认，"
            f"可进入第 {round_no + 1} 轮复查"
        ))


def complete_handover(receipt_no: str, values: dict[str, Any] | None = None) -> dict[str, Any]:
    """接办队补齐同一条样线的半份复勘，取得本轮唯一有效签认。"""
    with _LOCK:
        values = normalize(values or {})
        receipt = _find_receipt(_text(receipt_no))
        if receipt is None:
            return {"ok": False, "error": f"复勘回执 {receipt_no} 不存在"}
        handler = _text(receipt.get(HANDLER))
        if not handler:
            return {"ok": False, "error": f"回执 {receipt_no} 没有补件接办人，无需接办"}

        credential_no = _text(values.get(CREDENTIAL)) or _text(receipt.get("接办凭证号"))
        credential = _find_credential(credential_no)
        if not _credential_active(credential):
            return {"ok": False, "error": f"接办凭证 {credential_no} 无效，不能补件"}
        if _text(credential.get("合作机构")) != handler:
            return {
                "ok": False,
                "error": f"接办凭证机构 {credential.get('合作机构')} 与补件接办人 {handler} 不一致",
            }

        project = _text(receipt.get(PROJECT))
        region_code = _text(receipt.get(REGION_CODE))
        transect = _text(receipt.get(TRANSECT))
        round_no = _int_or(receipt.get(ROUND), 1)
        prior = _valid_signoff(project, region_code, transect, round_no)
        if prior is not None and prior is not receipt:
            return {
                "ok": False,
                "error": f"本轮样线已有有效签认：{prior.get('签认机构')}（{prior.get('回执号')}）",
                "effective_signoff_receipt": prior.get("回执号"),
            }

        origin = _text(receipt.get(INSTITUTION))
        origin_credential = _text(receipt.get(CREDENTIAL))
        receipt.update({
            MATERIAL: "完整",
            ACCEPT: "受理通过",
            SIGN_STATUS: "有效",
            "可进入下一轮复查": True,
            "status": "已签认",
            "pending": False,
            "abnormal": False,
            REVIEW_ROUND: round_no + 1,
            "签认时间": _now(),
            "签认机构": handler,
            "签认调查人": _text(credential.get(INVESTIGATOR)),
            "签认凭证号": credential_no,
            "签认时授权区块": credential.get("授权区块"),
            AUTH_SOURCE: (
                f"接办自 {origin}（{origin_credential}）；"
                f"现队 {handler}/{_text(credential.get(INVESTIGATOR))}（{credential_no}）"
                f"｜{credential.get('授权区块')}"
            ),
            "转办说明": (
                f"{origin} 上传的半份成果由 {handler} 补齐；"
                f"本轮唯一有效签认为 {receipt.get('回执号')}（{handler}）"
            ),
        })
        _close_out_in_transit(receipt)
        return _result(receipt, ok=True, error=(
            f"{handler} 已补齐回执 {receipt.get('回执号')}，取得本轮唯一有效签认，"
            f"可进入第 {round_no + 1} 轮复查"
        ), extra={"handler": handler, "handled": True})


def round_status(project: str, region_code: str, transect: str, round_no: Any = 1) -> dict[str, Any]:
    """项目负责人视角：在途成果由谁补完，哪一份能进入签认。"""
    with _LOCK:
        receipts = _round_receipts(project, region_code, transect, round_no)
        valid = [row for row in receipts if _text(row.get(SIGN_STATUS)) == "有效"]
        in_transit = [
            row for row in receipts
            if _text(row.get(SIGN_STATUS)) != "有效"
            and row.get("status") in ("部分在途", "已转办", "待补件")
        ]
        return {
            "project": project,
            "region_code": region_code,
            "transect": transect,
            "round": _int_or(round_no, 1),
            "receipts": receipts,
            "effective_signoff": valid[0] if valid else None,
            "effective_signoff_count": len(valid),
            "can_enter_signoff_receipt": _text(valid[0].get("回执号")) if valid else None,
            "in_transit": in_transit,
            "in_transit_handlers": [
                {
                    "receipt_no": row.get("回执号"),
                    "origin_institution": row.get(INSTITUTION),
                    "origin_credential": row.get(CREDENTIAL),
                    "handler": row.get(HANDLER) or None,
                    "handler_investigator": row.get("补件接办调查人") or None,
                    "material": row.get(MATERIAL),
                    "status": row.get("status"),
                    "note": row.get("转办说明"),
                }
                for row in in_transit
            ],
            "next_round_ready": bool(valid),
        }


def receipt_provenance(receipt_no: str) -> dict[str, Any]:
    """回执出处：撤权后仍保留原队、原凭证和签认时的历史区块。"""
    with _LOCK:
        receipt = _find_receipt(_text(receipt_no))
        if receipt is None:
            return {"ok": False, "error": f"复勘回执 {receipt_no} 不存在"}
        signing_credential = _find_credential(
            _text(receipt.get("签认凭证号")) or _text(receipt.get(CREDENTIAL))
        )
        return {
            "ok": True,
            "receipt_no": receipt.get("回执号"),
            "sign_status": receipt.get(SIGN_STATUS),
            "origin_institution": receipt.get(INSTITUTION),
            "origin_investigator": receipt.get(INVESTIGATOR),
            "origin_credential": receipt.get(CREDENTIAL),
            "signing_institution": receipt.get("签认机构") or receipt.get(INSTITUTION),
            "signing_credential": receipt.get("签认凭证号") or receipt.get(CREDENTIAL),
            "block": receipt.get("签认时授权区块") or (signing_credential or {}).get("授权区块"),
            "provenance": receipt.get(AUTH_SOURCE) or "",
            "credential_status_now": (signing_credential or {}).get("status"),
            "historical_block_preserved": bool(receipt.get("签认时授权区块")),
        }


_INITIALIZED = False


def ensure_seeded() -> None:
    """进程内首次访问时写入演示区块和凭证；显式 reset 后不再自动回填。"""
    global _INITIALIZED
    with _LOCK:
        if _INITIALIZED:
            return
        _INITIALIZED = True
        if not _credential_rows() and not _receipt_rows() and not _STATE["regions"]:
            _seed()


def check_credential_scope(values: dict[str, Any], *, require_credential: bool = True) -> dict[str, Any]:
    """只校验凭证与授权范围，不写回执；用于发起调查写入前的拦截。"""
    with _LOCK:
        values = normalize(values)
        credential_no = _text(values.get(CREDENTIAL))
        credential = _find_credential(credential_no) if credential_no else None
        project = _text(values.get(PROJECT)) or _text((credential or {}).get(PROJECT))
        region_code = _text(values.get(REGION_CODE)) or _text((credential or {}).get(REGION_CODE))
        region_name = _text(values.get(REGION_NAME))
        institution = _text(values.get(INSTITUTION))
        investigator = _text(values.get(INVESTIGATOR))
        material = _material_status(values.get(MATERIAL))

        if credential is None:
            return {
                "ok": False,
                "error": (
                    f"外队复勘凭证 {credential_no or '（未填）'} 不存在，不能受理跨机构调查写入"
                    if require_credential else ""
                ),
                "required": require_credential,
            }
        if not _credential_active(credential):
            return {
                "ok": False,
                "code": "撤权拒绝",
                "error": (
                    f"外队复勘凭证 {credential_no} 已撤回，原队不得从头发起新的调查写入"
                ),
                "credential": credential,
            }
        if project and _text(credential.get(PROJECT)) != project:
            return {
                "ok": False,
                "code": "项目归属拒绝",
                "error": f"凭证 {credential_no} 归属项目 {credential.get(PROJECT)}，与提交项目 {project} 不一致",
                "credential": credential,
            }
        if institution and _text(credential.get("合作机构")) != institution:
            return {
                "ok": False,
                "code": "受托方拒绝",
                "error": f"机构 {institution} 不是凭证 {credential_no} 上的受托方",
                "credential": credential,
            }
        if investigator and _text(credential.get(INVESTIGATOR)) != investigator:
            return {
                "ok": False,
                "code": "受托方拒绝",
                "error": f"调查人 {investigator} 不是凭证 {credential_no} 上的受托调查员",
                "credential": credential,
            }
        if region_code and region_code not in (credential.get("授权范围") or []):
            confused = _same_name_regions(project or _text(credential.get(PROJECT)), region_code, region_name)
            if confused:
                codes = "、".join(sorted({_text(row.get(REGION_CODE)) for row in confused}))
                error = (
                    f"区域代码 {region_code} 不在凭证 {credential_no} 的授权区块内；"
                    f"调查区域「{region_name}」同名地点实际归属区块 {codes}，"
                    "同名地点不构成授权"
                )
            else:
                error = f"区域代码 {region_code} 不在凭证 {credential_no} 的授权区块内"
            return {"ok": False, "code": "区域外拒绝", "error": error, "credential": credential}

        return {
            "ok": True,
            "credential": credential,
            "project": project,
            "region_code": region_code,
            "region_name": region_name or _text(credential.get(REGION_NAME)),
            "material": material,
        }


def list_regions() -> list[dict[str, Any]]:
    with _LOCK:
        return [dict(row) for row in _STATE["regions"]]


def find_receipt(receipt_no: str) -> dict[str, Any] | None:
    """按回执号取回执（供其他模块读取受理结果）。"""
    with _LOCK:
        row = _find_receipt(_text(receipt_no))
        return dict(row) if row else None
