"""接班分段归属领域服务：按接班单拆分音轨分段并登记唯一执行轮次。

同一个分段只允许一个执行轮次继续写入；接班单被认领后，后半段归属接手班次，
前半段仍留在转出班次，已确认分段不再接受第二个执行轮次。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store

# 班次到执行轮次前缀的固定映射，便于从轮次编号看出来源班次。
ROUND_PREFIX = {"甲班": "A", "乙班": "B", "丙班": "C", "丁班": "D"}
CONFIRMED = "已确认"
OPEN_STATES = ("待续办", "在途")


def shift_round_prefix(shift: str) -> str:
    return ROUND_PREFIX.get(shift, "Z")


def next_round_id(task_id: str, shift: str, seq: str) -> str:
    """生成某班次在某分段上的执行轮次编号。"""
    return f"EXEC-{task_id}-{shift_round_prefix(shift)}{str(seq).zfill(2)}"


class TakeoverSegmentService(BaseModuleService):
    MODULE = "takeover_segment"
    ENTITY = "接班分段"
    OPERATION_TERM = "归属"
    LIST_FIELDS = [
        "分段编号", "关联接班单", "关联任务", "分段序号", "起止毫秒", "归属班次",
        "执行轮次", "原片标识", "声道号", "可提交班次", "分段状态", "采纳版本",
        "采纳回执", "正文是否采纳", "文本来源", "文本摘要", "写入次数", "移交前轮次",
    ]
    REQUIRED_FIELDS = ["分段编号", "关联接班单", "关联任务", "归属班次"]
    STATUS_ORDER = ["待续办", CONFIRMED, "在途", "已退回"]
    ACTION_RULES = {"登记在途": "在途", "退回分段": "已退回"}
    NEGATIVE_ACTIONS = ["退回分段"]

    # ---- 查询 -------------------------------------------------------------

    def get_by_code(self, segment_code: str) -> dict[str, Any] | None:
        for row in store.rows(self.MODULE):
            if row.get("分段编号") == segment_code:
                return row
        return None

    def segments_for_ticket(self, ticket_code: str) -> list[dict[str, Any]]:
        rows = [
            row for row in store.rows(self.MODULE)
            if row.get("关联接班单") == ticket_code
        ]
        rows.sort(key=lambda row: str(row.get("分段序号", "")))
        return rows

    def _ticket_for(self, ticket_code: str) -> dict[str, Any] | None:
        for row in store.rows("shift_takeover"):
            if row.get("接班单编号") == ticket_code:
                return row
        return None

    def _receipts_for(self, segment_code: str) -> list[dict[str, Any]]:
        rows = [
            row for row in store.rows("takeover_receipt")
            if row.get("关联分段") == segment_code
        ]
        rows.sort(key=lambda row: int(row.get("id", 0)))
        return rows

    # ---- 提交权 -----------------------------------------------------------

    def can_submit(self, segment: dict[str, Any]) -> tuple[bool, str, str]:
        """返回（是否可提交、可提交班次、可提交执行轮次）。

        已确认分段对任何班次都已关闭；待认领时归转出班次；认领后各分段归
        自己的归属班次；已完成或已撤回的接班单不再接受提交。
        """
        ticket = self._ticket_for(str(segment.get("关联接班单", "")))
        status = str(ticket.get("status", "")) if ticket else ""
        if segment.get("分段状态") == CONFIRMED or status in ("已完成", "已撤回"):
            return False, "已关闭", "-"
        if status == "待认领":
            return True, str(ticket.get("转出班次", "-")), str(segment.get("执行轮次", "-"))
        if status == "已认领":
            owner = str(segment.get("归属班次", "-"))
            return True, owner, str(segment.get("执行轮次", "-"))
        return False, "已关闭", "-"

    def decorate(self, segment: dict[str, Any]) -> dict[str, Any]:
        """给分段补上提交权与最近回执结论，供两班分开查询。"""
        data = dict(segment)
        receipts = self._receipts_for(str(segment.get("分段编号", "")))
        latest = receipts[-1] if receipts else None
        allowed, shift, round_id = self.can_submit(segment)
        data["可提交班次"] = shift if allowed else "已关闭"
        data["可提交执行轮次"] = round_id if allowed else "-"
        data["最近回执"] = latest.get("回执编号", "-") if latest else "-"
        data["最近回执结论"] = latest.get("采纳结论", "-") if latest else "-"
        if segment.get("分段状态") == CONFIRMED and segment.get("采纳版本", "-") != "-":
            data["正文是否采纳"] = "是"
        elif latest and latest.get("采纳结论") != "已采纳":
            data["正文是否采纳"] = f"否（{latest.get('采纳结论')}）"
        else:
            data["正文是否采纳"] = "未收到回执"
        data["回执"] = [
            {
                "回执编号": row.get("回执编号"),
                "提交班次": row.get("提交班次"),
                "执行轮次": row.get("执行轮次"),
                "采纳结论": row.get("采纳结论"),
                "采纳版本": row.get("采纳版本"),
                "拒绝原因": row.get("拒绝原因"),
                "回执时间": row.get("回执时间"),
            }
            for row in receipts
        ]
        return data

    def list_entries(
        self,
        *,
        filters: dict[str, str] | None = None,
        keyword: str | None = None,
        status: str | None = None,
        page: int = 1,
        size: int = 20,
    ) -> tuple[list[dict[str, Any]], int]:
        computed = ("可提交班次", "可提交执行轮次", "正文是否采纳", "最近回执结论")
        filters = filters or {}
        raw_filters = {k: v for k, v in filters.items() if k not in computed}
        rows, _ = super().list_entries(
            filters=raw_filters, keyword=keyword, status=status, page=1, size=1_000_000)
        decorated = [self.decorate(row) for row in rows]
        # 计算字段不属于原始表结构，需要装饰后再过滤。
        for field in computed:
            expected = filters.get(field)
            if expected:
                decorated = [
                    row for row in decorated
                    if expected.casefold() in str(row.get(field, "")).casefold()
                ]
        total = len(decorated)
        start = (page - 1) * size
        return decorated[start:start + size], total
    def get_entry(self, entry_id: int) -> dict[str, Any] | None:
        row = store.find(self.MODULE, entry_id)
        return self.decorate(row) if row else None

    # ---- 写入 -------------------------------------------------------------

    def create_segment(
        self,
        segment_code: str,
        ticket_code: str,
        task_id: str,
        seq: str,
        start_ms: int,
        end_ms: int,
        shift: str,
        round_id: str,
        original_id: str,
        channel: str = "1",
    ) -> tuple[dict[str, Any] | None, str]:
        """在接班单下登记一个音轨分段，初始为待续办。"""
        if self.get_by_code(segment_code):
            return None, f"分段编号 {segment_code} 已存在"
        rows = store.rows(self.MODULE)
        entry = {
            "id": max((int(r.get("id", 0)) for r in rows), default=0) + 1,
            "分段编号": segment_code, "关联接班单": ticket_code,
            "关联任务": task_id, "分段序号": str(seq).zfill(2),
            "起止毫秒": f"{start_ms}-{end_ms}", "归属班次": shift,
            "执行轮次": round_id, "原片标识": original_id, "声道号": str(channel),
            "分段状态": "待续办", "采纳版本": "-", "采纳回执": "-",
            "文本来源": "-", "文本摘要": "-", "写入次数": "0", "移交前轮次": "-",
            "status": "待续办", "pending": True, "abnormal": False,
        }
        rows.append(entry)
        return entry, f"分段 {segment_code} 已登记到接班单 {ticket_code}"

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        entry, missing = super().create_entry(values)
        if entry is None:
            return None, missing
        entry.setdefault("分段编号", values.get("分段编号"))
        entry["分段状态"] = entry.get("status", "待续办")
        entry.setdefault("写入次数", "0")
        entry.setdefault("采纳版本", "-")
        entry.setdefault("采纳回执", "-")
        entry.setdefault("文本来源", "-")
        entry.setdefault("移交前轮次", "-")
        return entry, []

    def run_action(
        self, entry_id: int, action: str, context: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if entry.get("分段状态") == CONFIRMED:
            return None, (
                f"分段 {entry.get('分段编号')} 已确认，只保留一个执行轮次，"
                f"写入次数固定为 {entry.get('写入次数', '1')}"
            )
        ticket = self._ticket_for(str(entry.get("关联接班单", "")))
        if ticket and ticket.get("status") in ("已完成", "已撤回"):
            return None, (
                f"分段 {entry.get('分段编号')} 所在接班单"
                f" {ticket.get('接班单编号')} 已{ticket.get('status')}，不再接受动作"
            )
        result, message = super().run_action(entry_id, action, context)
        if result is not None:
            result["分段状态"] = result.get("status")
        return result, message
