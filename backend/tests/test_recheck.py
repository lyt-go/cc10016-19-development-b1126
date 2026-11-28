"""外队复勘授权、受理、交接与签认测试。

覆盖题面要求的关键场景：
  - 凭证发放后受托调查员在指定区块提交报告；
  - 跨机构提交按项目归属拒绝区域外调查，同名地点不放行；
  - 栖息地调查受理结果决定能否进入下一轮复查；
  - 换班：原队半份在途 + 新队同一样线，只有一份有效签认，接办人可核对；
  - 撤权前已签认的报告保留原队和历史区块授权；
  - 有效撤权后原队不得再发起新的调查写入；
  - 同轮并发提交只得到一份签认。

直接用内嵌 unittest 运行：
    python3 backend/tests/test_recheck.py
"""
from __future__ import annotations

import sys
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import recheck

NORTH = "DEMO-NR-01"
SOUTH = "DEMO-SR-01"
NORTH_OTHER_PROJECT = "DEMO-NB-01"
PROJECT = "DEMO-P-01"
JIA = "CQ-DEMO-P-01-DEMO-NR-01"
YI = "CQ-DEMO-P-01-DEMO-NR-01-2"
JIA_SOUTH = "CQ-DEMO-P-01-DEMO-SR-01"


def submit(**overrides):
    values = {
        "project": PROJECT,
        "region_code": NORTH,
        "transect": "T-01",
        "round": 1,
        "institution": "甲队",
        "investigator": "甲调查员",
        "credential_no": JIA,
        "material": "完整",
    }
    values.update(overrides)
    return recheck.submit_recheck_report(values)


class RecheckTestBase(unittest.TestCase):
    def setUp(self):
        recheck.reset_recheck_state(seed=True)


class TestCredentialIssue(RecheckTestBase):
    def test_issue_credential_binds_block_and_investigator(self):
        result = recheck.issue_credential({
            "project": PROJECT, "region_code": NORTH, "region_name": "北区",
            "institution": "丁队", "investigator": "丁调查员",
        })
        self.assertTrue(result["ok"], result)
        credential = result["credential"]
        self.assertEqual(credential["区域代码"], NORTH)
        self.assertIn(NORTH, credential["授权范围"])
        self.assertEqual(credential["status"], "有效")

    def test_missing_investigator_rejected(self):
        result = recheck.issue_credential({
            "project": PROJECT, "region_code": NORTH, "institution": "丁队",
        })
        self.assertFalse(result["ok"])
        self.assertIn("调查人", result["error"])

    def test_other_projects_block_code_cannot_be_reused(self):
        result = recheck.issue_credential({
            "project": PROJECT, "region_code": NORTH_OTHER_PROJECT,
            "region_name": "北区", "institution": "丁队", "investigator": "丁调查员",
        })
        self.assertFalse(result["ok"])
        self.assertIn("已归属项目 DEMO-P-02", result["error"])
        regions = {row["区域代码"]: row["项目编号"] for row in recheck.list_regions()}
        self.assertEqual(regions[NORTH_OTHER_PROJECT], "DEMO-P-02")
        self.assertEqual(regions[NORTH], PROJECT)


class TestAuthorizedSubmission(RecheckTestBase):
    def test_full_report_accepted_and_enters_next_round(self):
        result = submit()
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["acceptance"], "受理通过")
        self.assertTrue(result["can_enter_next_review"])
        self.assertEqual(result["next_review_round"], 2)
        self.assertEqual(result["sign_status"], "有效")

    def test_same_name_other_block_rejected(self):
        result = submit(region_code=NORTH_OTHER_PROJECT, region_name="北区")
        self.assertFalse(result["received"])
        self.assertEqual(result["acceptance"], "区域外拒绝")
        self.assertIn("同名地点", result["error"])
        self.assertIn(NORTH_OTHER_PROJECT, result["error"])

    def test_region_outside_authorized_block_rejected(self):
        result = submit(region_code=SOUTH, region_name="南区")
        self.assertEqual(result["acceptance"], "区域外拒绝")
        self.assertFalse(result["can_enter_next_review"])

    def test_cross_project_submission_rejected_by_project_ownership(self):
        result = submit(project="DEMO-P-02", region_code=NORTH_OTHER_PROJECT,
                        region_name="北区", institution="丙队", investigator="丙调查员",
                        credential_no=JIA)
        self.assertEqual(result["acceptance"], "项目归属拒绝")
        self.assertIn("DEMO-P-01", result["error"])

    def test_submitting_institution_must_match_credential(self):
        result = submit(institution="乙队", investigator="乙调查员")
        self.assertEqual(result["acceptance"], "受托方拒绝")

    def test_missing_credential_not_accepted(self):
        result = recheck.submit_recheck_report({
            "project": PROJECT, "region_code": NORTH, "transect": "T-01",
            "institution": "甲队", "investigator": "甲调查员",
        })
        self.assertFalse(result["ok"])
        self.assertIn("凭证", result["message"])

    def test_partial_report_does_not_enter_next_round(self):
        result = submit(material="半份")
        self.assertTrue(result["received"])
        self.assertEqual(result["acceptance"], "受理待补件")
        self.assertFalse(result["can_enter_next_review"])
        self.assertIsNone(result["next_review_round"])

    def test_half_and_full_same_round_only_one_signoff(self):
        half = submit(material="半份")
        full = submit(material="完整")
        self.assertTrue(full["ok"], full)
        round_info = recheck.round_status(PROJECT, NORTH, "T-01", 1)
        self.assertEqual(round_info["effective_signoff_count"], 1)
        self.assertEqual(round_info["can_enter_signoff_receipt"], full["receipt_no"])


class TestHandover(RecheckTestBase):
    def test_old_team_half_then_revoke_then_new_team_same_transect(self):
        half = submit(material="半份")
        self.assertEqual(half["acceptance"], "受理待补件")

        revoke = recheck.revoke_credential(JIA, successor_credential_no=YI)
        self.assertTrue(revoke["ok"], revoke)
        self.assertEqual(revoke["successor"]["合作机构"], "乙队")

        # 新队随后上传同一条样线，取得本轮唯一有效签认
        new = submit(institution="乙队", investigator="乙调查员",
                     credential_no=YI, material="完整")
        self.assertTrue(new["ok"], new)
        self.assertEqual(new["acceptance"], "受理通过")

        receipts = recheck.list_receipts()
        valid = [row for row in receipts if row["签认状态"] == "有效"]
        self.assertEqual(len(valid), 1, "交接不得为两家都发出有效签认")
        self.assertEqual(valid[0]["签认机构"], "乙队")

        # 原队的半份在途成果：补件接办人是乙队
        old_receipt = next(row for row in receipts if row["调查机构"] == "甲队")
        self.assertEqual(old_receipt["补件接办人"], "乙队")
        self.assertEqual(old_receipt["接办签认回执"], new["receipt_no"])

        round_info = recheck.round_status(PROJECT, NORTH, "T-01", 1)
        self.assertEqual(round_info["effective_signoff_count"], 1)
        self.assertEqual(round_info["can_enter_signoff_receipt"], new["receipt_no"])
        self.assertTrue(round_info["next_round_ready"])

    def test_round_status_reports_in_transit_handler_before_completion(self):
        half = submit(material="半份")
        revoke = recheck.revoke_credential(JIA, successor_credential_no=YI)
        self.assertEqual(revoke["successor"]["合作机构"], "乙队")

        round_info = recheck.round_status(PROJECT, NORTH, "T-01", 1)
        self.assertEqual(round_info["effective_signoff_count"], 0)
        self.assertEqual(len(round_info["in_transit_handlers"]), 1)
        handler = round_info["in_transit_handlers"][0]
        self.assertEqual(handler["origin_institution"], "甲队")
        self.assertEqual(handler["handler"], "乙队")
        self.assertEqual(handler["receipt_no"], half["receipt_no"])

    def test_handover_completion_by_successor_gets_signoff(self):
        half = submit(material="半份")
        recheck.revoke_credential(JIA, successor_credential_no=YI)
        completed = recheck.complete_handover(half["receipt_no"], {"credential_no": YI})
        self.assertTrue(completed["ok"], completed)
        self.assertEqual(completed["receipt"]["签认机构"], "乙队")
        self.assertTrue(completed["can_enter_next_review"])
        # 原队和原凭证仍保留在出处里
        self.assertIn("甲队", completed["receipt"]["历史授权出处"])
        self.assertEqual(completed["receipt"]["调查机构"], "甲队")

    def test_successor_cannot_complete_with_other_teams_credential(self):
        half = submit(material="半份")
        recheck.revoke_credential(JIA, successor_credential_no=YI)
        completed = recheck.complete_handover(half["receipt_no"], {"credential_no": JIA_SOUTH})
        self.assertFalse(completed["ok"])


class TestRevocation(RecheckTestBase):
    def test_prior_full_signoff_survives_revocation_with_provenance(self):
        signed = submit(transect="T-OLD")
        self.assertTrue(signed["can_enter_next_review"])
        recheck.revoke_credential(JIA)

        provenance = recheck.receipt_provenance(signed["receipt_no"])
        self.assertTrue(provenance["ok"])
        self.assertEqual(provenance["sign_status"], "有效")
        self.assertEqual(provenance["origin_institution"], "甲队")
        self.assertEqual(provenance["signing_institution"], "甲队")
        self.assertEqual(provenance["signing_credential"], JIA)
        self.assertEqual(provenance["block"], f"{NORTH}｜北区")
        self.assertIn("甲队", provenance["provenance"])
        self.assertEqual(provenance["credential_status_now"], "已撤回")
        self.assertTrue(provenance["historical_block_preserved"])

    def test_after_revocation_old_team_cannot_start_new_write(self):
        recheck.revoke_credential(JIA)
        result = submit(transect="T-NEW")
        self.assertFalse(result["ok"])
        self.assertEqual(result["acceptance"], "撤权拒绝")
        self.assertIn("不得再发起新的调查写入", result["error"])

    def test_revoke_twice_is_ineffective(self):
        first = recheck.revoke_credential(JIA)
        self.assertTrue(first["ok"])
        second = recheck.revoke_credential(JIA)
        self.assertFalse(second["ok"])
        self.assertIn("撤权无效", second["error"])

    def test_old_team_can_still_work_in_its_other_authorized_block(self):
        recheck.revoke_credential(JIA)
        south = submit(region_code=SOUTH, region_name="南区", transect="T-S",
                       credential_no=JIA_SOUTH)
        self.assertTrue(south["ok"], south)
        self.assertEqual(south["acceptance"], "受理通过")


class TestConcurrentSubmission(RecheckTestBase):
    def test_concurrent_same_round_only_one_valid_signoff(self):
        barrier = threading.Barrier(2)

        def worker(institution, investigator, credential_no):
            barrier.wait()
            return submit(institution=institution, investigator=investigator,
                          credential_no=credential_no, transect="T-CON")

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [
                pool.submit(worker, "甲队", "甲调查员", JIA),
                pool.submit(worker, "乙队", "乙调查员", YI),
            ]
            results = [future.result() for future in futures]

        self.assertEqual(sum(1 for result in results if result["sign_status"] == "有效"), 1)
        round_info = recheck.round_status(PROJECT, NORTH, "T-CON", 1)
        self.assertEqual(round_info["effective_signoff_count"], 1)

    def test_concurrent_same_team_only_one_valid_signoff(self):
        barrier = threading.Barrier(4)

        def worker():
            barrier.wait()
            return submit(transect="T-CON-2")

        with ThreadPoolExecutor(max_workers=4) as pool:
            results = [future.result() for future in
                       [pool.submit(worker) for _ in range(4)]]
        self.assertEqual(sum(1 for result in results if result["sign_status"] == "有效"), 1)


class TestHabitatSurveyIntegration(RecheckTestBase):
    """栖息地调查服务：提交报告时校验凭证，受理结果决定下一轮复查。"""

    def setUp(self):
        super().setUp()
        from app.store import store
        store.rows("habitat_survey").clear()
        from app.services import service_for
        self.service = service_for("habitat_survey")

    def _create(self, **values):
        base = {"调查区域": "北区", "植被类型": "阔叶林", "水源距离": "1.2km"}
        base.update(values)
        return self.service.create_entry(base)[0]

    def test_external_creation_requires_valid_credential(self):
        from app.services.base import ServiceRejected
        with self.assertRaises(ServiceRejected):
            self.service.create_entry({
                "调查区域": "北区", "植被类型": "阔叶林", "水源距离": "1.2km",
                "项目编号": PROJECT, "区域代码": NORTH, "样线编号": "T-01",
                "调查机构": "甲队", "调查人": "甲调查员",
            })

    def test_authorized_creation_and_submit_report(self):
        entry = self._create(项目编号=PROJECT, 区域代码=NORTH, 样线编号="T-H",
                             调查机构="甲队", 调查人="甲调查员",
                             外队复勘凭证号=JIA, 材料完整度="完整")
        self.assertIsNotNone(entry)
        updated, message = self.service.run_action(entry["id"], "提交报告")
        self.assertIsNotNone(updated, message)
        self.assertEqual(updated["status"], "已报告")
        self.assertEqual(updated["受理结果"], "受理通过")
        self.assertTrue(updated["可进入下一轮复查"])
        self.assertEqual(updated["回执号"], "RC-DEMO-P-01-DEMO-NR-01-T-H-R1")

    def test_partial_report_blocks_next_round(self):
        entry = self._create(项目编号=PROJECT, 区域代码=NORTH, 样线编号="T-P",
                             调查机构="乙队", 调查人="乙调查员",
                             外队复勘凭证号=YI, 材料完整度="半份")
        updated, message = self.service.run_action(entry["id"], "提交报告")
        self.assertIsNotNone(updated, message)
        self.assertEqual(updated["status"], "已报告")
        self.assertEqual(updated["受理结果"], "受理待补件")
        self.assertFalse(updated["可进入下一轮复查"])
        self.assertIn("暂不能进入下一轮复查", message)

    def test_same_name_block_submit_rejected(self):
        from app.services.base import ServiceRejected
        with self.assertRaises(ServiceRejected) as ctx:
            self._create(项目编号=PROJECT, 区域代码=NORTH_OTHER_PROJECT,
                         调查区域="北区", 样线编号="T-X", 调查机构="甲队",
                         调查人="甲调查员", 外队复勘凭证号=JIA)
        self.assertIn("同名地点", str(ctx.exception))

    def test_after_revocation_create_rejected(self):
        from app.services.base import ServiceRejected
        recheck.revoke_credential(JIA)
        with self.assertRaises(ServiceRejected) as ctx:
            self._create(项目编号=PROJECT, 区域代码=NORTH, 样线编号="T-NEW",
                         调查机构="甲队", 调查人="甲调查员",
                         外队复勘凭证号=JIA, 材料完整度="完整")
        self.assertIn("不得从头发起", str(ctx.exception))


def run_unittest():
    loader = unittest.TestLoader()
    suite = loader.loadTestsFromModule(sys.modules[__name__])
    runner = unittest.TextTestRunner(verbosity=2)
    return 0 if runner.run(suite).wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(run_unittest())
