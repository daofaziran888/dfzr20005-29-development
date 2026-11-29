"""客诉反馈领域服务：客诉记录关联溯源批次，实现问题追踪闭环。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class CustomerFbService(BaseModuleService):
    MODULE = "customer_fb"
    ENTITY = "客诉记录"
    OPERATION_TERM = "关闭客诉"
    LIST_FIELDS = ["客诉内容", "涉及批次", "处理进展", "答复结果", "关联溯源", "关联发运单", "车次", "投诉类型", "投诉客户", "要求签收时间", "签收时间更正", "取证单号", "下一步", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["客诉内容", "涉及批次", "处理进展", "关联溯源"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"关闭客诉": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def validate_create(self, values: dict[str, Any]) -> tuple[bool, str]:
        trace_id = values.get("关联溯源")
        if trace_id is not None:
            try:
                tid = int(trace_id)
            except (ValueError, TypeError):
                return False, f"关联溯源 ID 无效：{trace_id}"
            if not store.exists("trace_honey", tid):
                return False, f"关联溯源记录 {tid} 不存在或已被撤回"
        return True, ""

    def validate_action(self, entry: dict[str, Any], action: str) -> tuple[bool, str]:
        if action == "关闭客诉":
            trace_id = entry.get("关联溯源")
            if trace_id is not None:
                try:
                    tid = int(trace_id)
                except (ValueError, TypeError):
                    return False, f"关联溯源 ID 无效：{trace_id}"
                if not store.exists_confirmed("trace_honey", tid):
                    return False, f"关联溯源记录 {tid} 未确认，请先确认溯源记录后再关闭客诉"
        return True, ""