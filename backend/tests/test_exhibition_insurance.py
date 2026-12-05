"""展览保险链路回归测试：保单归属只算一次、双命中只列一次。

运行：cd backend && .venv/bin/python -I -m unittest discover -s tests -v
（用 -I 避免从当前目录装载同名模块；工作库指向临时文件，不污染 runtime。）
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# 在导入 app 之前指定独立数据库，避免写入 runtime/workbench.sqlite3。
_TMP = tempfile.NamedTemporaryFile(suffix=".sqlite3", delete=False)
_TMP.close()
os.environ["WORKBENCH_DB"] = _TMP.name

from app.services import exhibition_insurance  # noqa: E402
from app.services.cross_module import exhibition_chain  # noqa: E402
from app.store import store  # noqa: E402


def _reset(module: str, rows: list[dict]) -> None:
    """直接替换某模块的记录，构造互相独立的测试数据。"""
    with store.edit(module):
        current = store.rows(module)
        current.clear()
        current.extend(rows)


class ExhibitionInsuranceTest(unittest.TestCase):
    def setUp(self) -> None:
        # baseline：只保留计划、外借、保单三张表的最小事实，便于逐项断言。
        self._write("exhibit_plan", [
            {"id": 1, "status": "筹划中", "pending": True, "abnormal": False,
             "展览名称": "测试展", "展览主题": "测试", "借展文物": "测试文物"},
            {"id": 2, "status": "展览中", "pending": False, "abnormal": False,
             "展览名称": "已签展", "展览主题": "测试", "借展文物": "测试文物"},
        ])
        self._write("loan_out", [
            {"id": 1, "status": "已借出", "pending": False, "abnormal": False,
             "藏品编号": "ARTI-9001", "借用单位": "某馆", "借展项目": "测试展"},
            {"id": 2, "status": "已借出", "pending": False, "abnormal": False,
             "藏品编号": "ARTI-9002", "借用单位": "某馆", "借展项目": "已签展"},
        ])
        self._write("transport_record", [])
        self._write("insurance_policy", [])

    @staticmethod
    def _write(module: str, rows: list[dict]) -> None:
        _reset(module, rows)

    @staticmethod
    def _add_policy(row: dict) -> None:
        with store.edit("insurance_policy"):
            rows = store.rows("insurance_policy")
            row_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1
            rows.append({"id": row_id, "pending": True, "abnormal": False, **row})

    def _chain(self, name: str) -> dict:
        chains = exhibition_chain(name)["chains"]
        self.assertEqual(len(chains), 1)
        return chains[0]

    def test_policy_matching_both_bases_is_listed_once(self) -> None:
        self._add_policy({"关联文物": "ARTI-9001 测试展", "保险公司": "甲", "保险金额": 100,
                          "status": "已投保"})
        chain = self._chain("测试展")
        self.assertEqual([p["id"] for p in chain["insurances"]], [1])
        self.assertEqual(chain["summary"]["insurance_count"], 1)
        self.assertEqual(chain["summary"]["insurance_count"], len(chain["insurances"]))

    def test_each_basis_alone_still_included(self) -> None:
        self._add_policy({"关联文物": "ARTI-9001", "保险公司": "甲", "保险金额": 100,
                          "status": "已投保"})
        self._add_policy({"关联文物": "测试展", "保险公司": "乙", "保险金额": 200,
                          "status": "保障中"})
        chain = self._chain("测试展")
        self.assertEqual(sorted(p["id"] for p in chain["insurances"]), [1, 2])
        self.assertEqual(chain["summary"]["insurance_count"], 2)

    def test_count_list_and_source_from_same_computation(self) -> None:
        self._add_policy({"关联文物": "ARTI-9001 测试展", "保险公司": "甲", "保险金额": 100,
                          "status": "已投保"})
        chain = self._chain("测试展")
        self.assertEqual(chain["summary"]["insurance_count"], len(chain["insurances"]))

        attribution = exhibition_insurance.attribution_for_plan(store.rows("exhibit_plan")[0])
        self.assertEqual(attribution["policy_count"], len(attribution["policies"]))
        self.assertEqual(attribution["policy_count"], 1)
        self.assertEqual(attribution["source"], "insurance_policy")
        self.assertEqual(attribution["policies"][0]["匹配依据"], ["藏品编号", "展览名称"])

    def test_expired_policy_stays_as_history_and_needs_supplement(self) -> None:
        self._add_policy({"关联文物": "ARTI-9001 测试展", "保险公司": "甲", "保险金额": 100,
                          "status": "已到期"})
        chain = self._chain("测试展")
        self.assertEqual([p["id"] for p in chain["insurances"]], [1])

        attribution = exhibition_insurance.attribution_for_plan(store.rows("exhibit_plan")[0])
        self.assertEqual(attribution["policy_count"], 1)
        self.assertEqual(attribution["covered_count"], 0)
        self.assertTrue(attribution["needs_supplement"])
        self.assertIsNone(attribution["renewal_policy"])

    def test_new_underwriting_is_the_continuation_basis(self) -> None:
        self._add_policy({"关联文物": "ARTI-9001 测试展", "保险公司": "甲", "保险金额": 100,
                          "status": "已到期"})
        self._add_policy({"关联文物": "ARTI-9001 测试展", "保险公司": "乙", "保险金额": 200,
                          "status": "已投保"})
        attribution = exhibition_insurance.attribution_for_plan(store.rows("exhibit_plan")[0])
        self.assertEqual(attribution["policy_count"], 2)
        self.assertEqual(attribution["covered_count"], 1)
        self.assertFalse(attribution["needs_supplement"])
        self.assertEqual(attribution["renewal_policy"]["id"], 2)

        # 重新打开核保详情：历史（已到期）和续办（已投保）各只出现一次。
        chain = self._chain("测试展")
        self.assertEqual([p["id"] for p in chain["insurances"]], [1, 2])

    def test_installation_action_held_then_released_after_supplement(self) -> None:
        from app.services import service_for

        self._add_policy({"关联文物": "ARTI-9001 测试展", "保险公司": "甲", "保险金额": 100,
                          "status": "已到期"})
        exhibit = service_for("exhibit_plan")
        entry, message = exhibit.run_action(1, "审批通过")
        self.assertIsNone(entry)
        self.assertIn("补保", message)
        # 拦下后仍能查到原依据
        attribution = exhibition_insurance.attribution_for_plan(store.rows("exhibit_plan")[0])
        self.assertEqual(attribution["policies"][0]["id"], 1)

        self._add_policy({"关联文物": "ARTI-9001", "保险公司": "乙", "保险金额": 200,
                          "status": "已投保"})
        entry, message = exhibit.run_action(1, "审批通过")
        self.assertIsNotNone(entry)
        self.assertEqual(entry["status"], "布展中")

    def test_one_computation_reads_one_snapshot(self) -> None:
        from unittest import mock

        self._add_policy({"关联文物": "ARTI-9001 测试展", "保险公司": "甲", "保险金额": 100,
                          "status": "已投保"})
        original_rows = store.rows
        reads: list[str] = []

        def tracking_rows(module: str):
            reads.append(module)
            return original_rows(module)

        with mock.patch.object(store, "rows", side_effect=tracking_rows):
            chain = self._chain("测试展")
        # 保单只读取一次，清单/条数/依据由同一份快照算出。
        self.assertEqual(reads.count("insurance_policy"), 1)
        self.assertEqual(chain["summary"]["insurance_count"], len(chain["insurances"]))


if __name__ == "__main__":
    unittest.main()
