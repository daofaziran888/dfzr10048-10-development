"""接班回执领域服务：记录每个分段由哪个班次、哪个执行轮次提交以及是否被采纳。

只有采纳结论为「已采纳」的回执才会把分段登记进版本；迟到回执、声道不符回执
保留在案，便于两班重开任务时核对已到的文字到底有没有进正文。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store

ADOPTED = "已采纳"


class TakeoverReceiptService(BaseModuleService):
    MODULE = "takeover_receipt"
    ENTITY = "接班回执"
    OPERATION_TERM = "登记"
    LIST_FIELDS = [
        "回执编号", "关联接班单", "关联分段", "提交班次", "执行轮次", "文本摘要",
        "采纳结论", "采纳版本", "拒绝原因", "原片标识", "声道号", "回执时间",
    ]
    REQUIRED_FIELDS = ["回执编号", "关联接班单", "关联分段", "提交班次"]
    STATUS_ORDER = [
        "已采纳", "迟到回执", "声道不符未采纳", "非归属班次未采纳",
        "重复写入未采纳", "权限不足未采纳", "接班单已关闭",
    ]
    ACTION_RULES = {}
    NEGATIVE_ACTIONS = [
        "迟到回执", "声道不符未采纳", "非归属班次未采纳",
        "重复写入未采纳", "权限不足未采纳", "接班单已关闭",
    ]

    def get_by_code(self, receipt_code: str) -> dict[str, Any] | None:
        for row in store.rows(self.MODULE):
            if row.get("回执编号") == receipt_code:
                return row
        return None

    def receipts_for_segment(self, segment_code: str) -> list[dict[str, Any]]:
        return [
            row for row in store.rows(self.MODULE)
            if row.get("关联分段") == segment_code
        ]

    def receipts_for_ticket(self, ticket_code: str) -> list[dict[str, Any]]:
        return [
            row for row in store.rows(self.MODULE)
            if row.get("关联接班单") == ticket_code
        ]

    def receipts_for_shift(self, shift: str) -> list[dict[str, Any]]:
        return [row for row in store.rows(self.MODULE) if row.get("提交班次") == shift]

    def adopted_for_version(self, version_code: str) -> list[dict[str, Any]]:
        return [
            row for row in store.rows(self.MODULE)
            if row.get("采纳版本") == version_code and row.get("采纳结论") == ADOPTED
        ]

    def late_for_ticket(self, ticket_code: str) -> list[dict[str, Any]]:
        return [
            row for row in self.receipts_for_ticket(ticket_code)
            if row.get("采纳结论") != ADOPTED
        ]
