"""展览筹划领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from typing import Any

from app.services import exhibition_insurance
from app.services.base import BaseModuleService


class ExhibitPlanService(BaseModuleService):
    MODULE = "exhibit_plan"
    ENTITY = "展览项目"
    OPERATION_TERM = "提交审批"
    ACTION_HOLD = None
    LIST_FIELDS = ["展览名称", "展览主题", "借展文物", "展览周期", "展厅区域", "策展人", "开展日期", "备注说明"]
    REQUIRED_FIELDS = ["展览名称", "展览主题", "借展文物"]
    STATUS_ORDER = ["筹划中", "已审批", "布展中", "展览中", "已撤展"]
    ACTION_RULES = {"提交审批": "已审批", "审批通过": "布展中", "开始布展": "展览中", "撤展登记": "已撤展"}
    NEGATIVE_ACTIONS = []

    def _action_blocked(self, entry: dict[str, Any], action: str) -> str | None:
        """办布展前用同一份展览保单归属核对；已签展位沿用原依据，不拦回看。

        尚未办完的展位（筹划中、已审批、布展中）在进入下一环节前复核一次：
        有归属但当前没有有效覆盖时暂缓，原依据仍可调阅，补保后按有效覆盖继续。
        """
        if action not in exhibition_insurance.INSTALLATION_ACTIONS:
            return None
        if entry.get("status") not in ("筹划中", "已审批", "布展中"):
            return None
        return exhibition_insurance.installation_hold_message(entry)
