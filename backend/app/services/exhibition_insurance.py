"""展览保单归属核对：展览管理链路和策展办理共用的唯一计算口径。

一个保单可以凭两种依据纳入展览：关联文物里出现外借藏品的藏品编号，
或关联文物里出现展览名称。两种依据同时命中时仍然只算一次，归属只登记一遍。
本模块只做读取和判定，不改动任何模块的状态。
"""
from __future__ import annotations

from typing import Any, Iterable

from app.store import store

# 真正处于保障期的保单状态；只有这些明细可以支撑新的布展。
COVERAGE_STATUSES = ("已投保", "保障中")

# 展览进入布展环节前必须复核当前覆盖的动作。
INSTALLATION_ACTIONS = ("审批通过", "开始布展")

# 归属依据的两种来源，保持既有口径。
BASIS_ARTIFACT = "藏品编号"
BASIS_EXHIBIT = "展览名称"


def _text(value: Any) -> str:
    return str(value or "")


def attribution_bases(policy: dict[str, Any], plan_name: str, loan_codes: Iterable[str]) -> list[str]:
    """返回该保单命中本次展览归属的依据；空列表表示与本次展览无关。"""
    reference = _text(policy.get("关联文物"))
    if not reference:
        return []
    bases: list[str] = []
    if any(_text(code) and _text(code) in reference for code in loan_codes):
        bases.append(BASIS_ARTIFACT)
    if _text(plan_name) and _text(plan_name) in reference:
        bases.append(BASIS_EXHIBIT)
    return bases


def policy_attribution(
    plan_name: str,
    loan_codes: Iterable[str],
    policies: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """一次算清某次展览的保单归属，同一保单只出现一次。

    每条结果都带着命中依据，清单、条数和依据来自同一次计算，
    不会因为两种依据分别命中而重复登记。
    """
    rows = store.rows("insurance_policy") if policies is None else policies
    codes = [_text(code) for code in loan_codes]
    matched: list[dict[str, Any]] = []
    seen: set[Any] = set()
    for policy in rows:
        policy_id = policy.get("id")
        if policy_id in seen:
            continue
        bases = attribution_bases(policy, plan_name, codes)
        if not bases:
            continue
        seen.add(policy_id)
        matched.append({
            "id": policy_id,
            "保险公司": policy.get("保险公司"),
            "保险金额": policy.get("保险金额"),
            "status": policy.get("status"),
            "匹配依据": bases,
            "covered": policy.get("status") in COVERAGE_STATUSES,
        })
    return matched


def loan_codes_for_plan(plan: dict[str, Any], loans: list[dict[str, Any]] | None = None) -> list[str]:
    """按展览名称或展览编号找出本次外借的藏品编号，口径与展览链路一致。"""
    plan_name = _text(plan.get("展览名称"))
    plan_ref = _text(plan.get("id"))
    rows = store.rows("loan_out") if loans is None else loans
    codes: list[str] = []
    for loan in rows:
        project = _text(loan.get("借展项目"))
        if plan_name in project or plan_ref in project:
            codes.append(_text(loan.get("藏品编号")))
    return [code for code in codes if code]


def attribution_for_plan(plan: dict[str, Any], loans: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """某次展览的完整归属核对结果：保单清单、条数、依据和当前覆盖。

    清单与条数来自同一次 policy_attribution 计算；`source` 标明引用来源。
    旧依据（包括已撤回/已到期的保单）照原样保留为历史归属；
    `renewal_policy` 是补保后确有覆盖、可据以继续办理的那一项。
    """
    codes = loan_codes_for_plan(plan, loans)
    policies = policy_attribution(_text(plan.get("展览名称")), codes)
    covered = [policy for policy in policies if policy["covered"]]
    return {
        "exhibit": {
            "id": plan.get("id"),
            "展览名称": plan.get("展览名称"),
            "status": plan.get("status"),
        },
        "loans": codes,
        "policies": policies,
        "policy_count": len(policies),
        "covered": covered,
        "covered_count": len(covered),
        "coverage_statuses": list(COVERAGE_STATUSES),
        "source": "insurance_policy",
        # 本次有借展藏品、或已登记过保单归属时，就必须有当前覆盖；
        # 旧依据仍保留，补保后按有效覆盖继续。
        "needs_supplement": (bool(codes) or bool(policies)) and not covered,
        "renewal_policy": covered[-1] if covered else None,
    }


def installation_hold_message(plan: dict[str, Any], loans: list[dict[str, Any]] | None = None) -> str | None:
    """布展复核：本次借展还没有任何有效覆盖时，给出可继续核对的凭据信息。"""
    attribution = attribution_for_plan(plan, loans)
    if not attribution["needs_supplement"]:
        return None
    if attribution["policies"]:
        bases = "、".join(
            f"保单 {policy['id']}（{policy['status']}）" for policy in attribution["policies"]
        )
        detail = f"已登记的保单归属均无有效覆盖：{bases}"
    else:
        detail = "尚未登记任何保单归属"
    return (
        f"展览「{plan.get('展览名称', '')}」{detail}；"
        "原依据仍可调阅，请补保后按有效覆盖的明细继续办理布展"
    )
