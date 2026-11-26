"""分段接班单领域服务：按接班权限把任务拆成可分段移交的接班单。

核心行为：
- 接班单只能整单认领，认领后按已完成音轨毫秒把后半段划给接手班次；
- 每个分段同一时间只保留一个执行轮次，移交前轮次只进历史，不再接受回执；
- 回执按分段声道校验，同一原片的另一声道不能抵扣；
- 确认回执由服务端登记到版本，记录该版本实际采用的分段与执行轮次。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.takeover_segment import (
    CONFIRMED,
    TakeoverSegmentService,
    next_round_id,
)
from app.store import store

CLAIM_PERMISSION = "接班编辑"
ADOPTED = "已采纳"

# 回执结论 -> (回执状态, 是否异常)
CONCLUSION_STATUS = {
    ADOPTED: ("已采纳", False),
    "迟到未采纳": ("迟到回执", True),
    "声道不符未采纳": ("声道不符未采纳", True),
    "非归属班次未采纳": ("非归属班次未采纳", True),
    "重复写入未采纳": ("重复写入未采纳", True),
    "权限不足未采纳": ("权限不足未采纳", True),
    "接班单已关闭": ("接班单已关闭", True),
}


class ShiftTakeoverService(BaseModuleService):
    MODULE = "shift_takeover"
    ENTITY = "接班单"
    OPERATION_TERM = "移交"
    LIST_FIELDS = [
        "接班单编号", "关联任务", "关联版本", "转出班次", "接手班次", "接班权限",
        "已完成音轨毫秒", "分段范围", "承接人标识", "转出人标识", "认领时间",
    ]
    REQUIRED_FIELDS = ["接班单编号", "关联任务", "关联版本", "转出班次", "接手班次"]
    STATUS_ORDER = ["待认领", "已认领", "已完成", "已撤回"]
    ACTION_RULES = {"撤回接班": "已撤回", "完成接班": "已完成"}
    NEGATIVE_ACTIONS = ["撤回接班"]

    def __init__(self) -> None:
        self.segments = TakeoverSegmentService()

    # ---- 查询 -------------------------------------------------------------

    def get_by_code(self, ticket_code: str) -> dict[str, Any] | None:
        for row in store.rows(self.MODULE):
            if row.get("接班单编号") == ticket_code:
                return row
        return None

    def tickets_for_task(self, task_id: str) -> list[dict[str, Any]]:
        return [r for r in store.rows(self.MODULE) if r.get("关联任务") == task_id]

    def decorate(self, ticket: dict[str, Any]) -> dict[str, Any]:
        """接班单一览补上分段进度，便于原班和接手班次分开查看。"""
        data = dict(ticket)
        segments = self.segments.segments_for_ticket(str(ticket.get("接班单编号", "")))
        data["分段数"] = len(segments)
        data["已确认分段数"] = sum(1 for s in segments if s.get("分段状态") == CONFIRMED)
        data["待续办分段数"] = sum(1 for s in segments if s.get("分段状态") != CONFIRMED)
        data["可提交班次"] = sorted({
            str(s.get("归属班次")) for s in segments
            if s.get("分段状态") != CONFIRMED
        }) or ["已关闭"]
        data["回执数"] = len([
            r for r in store.rows("takeover_receipt")
            if r.get("关联接班单") == ticket.get("接班单编号")
        ])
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
        rows, total = super().list_entries(
            filters=filters, keyword=keyword, status=status, page=page, size=size)
        return [self.decorate(row) for row in rows], total

    def get_entry(self, entry_id: int) -> dict[str, Any] | None:
        row = store.find(self.MODULE, entry_id)
        return self.decorate(row) if row else None

    def run_action(
        self, entry_id: int, action: str, context: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        ticket = store.find(self.MODULE, entry_id)
        if ticket is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        code = ticket.get("接班单编号")
        if action == "完成接班":
            segments = self.segments.segments_for_ticket(str(code))
            open_segments = [s for s in segments if s.get("分段状态") != CONFIRMED]
            if open_segments:
                return None, (
                    f"接班单 {code} 还有 {len(open_segments)} 个分段未确认，不能完成接班"
                )
            if ticket.get("status") != "已认领":
                return None, f"接班单 {code} 当前状态为 {ticket.get('status')}，不能完成接班"
        if action == "撤回接班" and ticket.get("status") != "待认领":
            return None, f"接班单 {code} 已被认领，需先由接手班次处理完分段才能撤回"
        result, message = super().run_action(entry_id, action, context)
        if result is not None and action == "完成接班":
            result["pending"] = False
        return result, message

    # ---- 认领 -------------------------------------------------------------

    def claim_ticket(
        self,
        ticket_code: str,
        operator: str,
        permission: str,
        shift: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        """按接班权限认领接班单，并把后半段的执行轮次移交接手班次。"""
        ticket = self.get_by_code(ticket_code)
        if ticket is None:
            return None, f"接班单 {ticket_code} 不存在"
        if permission != CLAIM_PERMISSION:
            return None, (
                f"当前权限「{permission}」不能接班，需要「{CLAIM_PERMISSION}」权限"
            )
        if shift is not None and shift != str(ticket.get("接手班次")):
            return None, (
                f"接班单 {ticket_code} 只能由{ticket.get('接手班次')}认领，"
                f"当前班次 {shift} 不具备接手归属"
            )
        if ticket.get("status") != "待认领":
            return None, f"接班单 {ticket_code} 当前状态为 {ticket.get('status')}，不能重复认领"

        receiver = str(ticket.get("接手班次", ""))
        boundary = int(str(ticket.get("已完成音轨毫秒", "0")) or 0)
        moved: list[str] = []
        for segment in self.segments.segments_for_ticket(ticket_code):
            start, end = _parse_range(segment.get("起止毫秒", "0-0"))
            if segment.get("分段状态") == CONFIRMED:
                continue
            if end <= boundary:
                # 前半段已经确认或仍在原班手里，认领不改变归属。
                continue
            if start < boundary < end:
                # 跨过分界的在途分段按音轨边界切开，只移交后半截。
                segment["起止毫秒"] = f"{start}-{boundary}"
                segment["status"] = segment.get("分段状态", "在途")
                self.segments.create_segment(
                    f"{segment.get('分段编号')}-R", ticket_code,
                    str(segment.get("关联任务")), str(segment.get("分段序号")),
                    boundary, end, receiver,
                    next_round_id(str(ticket.get("关联任务")), receiver, str(segment.get("分段序号"))),
                    str(segment.get("原片标识")), str(segment.get("声道号", "1")),
                )
                moved.append(f"{segment.get('分段编号')}-R")
                continue
            previous = str(segment.get("执行轮次", "-"))
            segment["移交前轮次"] = previous
            segment["执行轮次"] = next_round_id(
                str(ticket.get("关联任务")), receiver, str(segment.get("分段序号")))
            segment["归属班次"] = receiver
            segment["pending"] = True
            moved.append(str(segment.get("分段编号")))

        ticket["status"] = "已认领"
        ticket["pending"] = True
        ticket["承接人标识"] = operator
        ticket["认领时间"] = "2026-11-26 10:15"
        detail = self.ticket_view(ticket_code)
        return detail, (
            f"接班单 {ticket_code} 已由{receiver}认领，"
            f"后半段 {len(moved)} 个分段移交，执行轮次随之切换"
        )

    # ---- 回执 -------------------------------------------------------------

    def submit_receipt(
        self,
        ticket_code: str,
        segment_code: str,
        shift: str,
        round_id: str,
        text: str,
        channel: str | None = None,
        original_id: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        """提交分段回执：服务端判定采纳结论并登记版本实际采用的分段。"""
        ticket = self.get_by_code(ticket_code)
        if ticket is None:
            return None, f"接班单 {ticket_code} 不存在"
        segment = self.segments.get_by_code(segment_code)
        if segment is None or segment.get("关联接班单") != ticket_code:
            return None, f"分段 {segment_code} 不属于接班单 {ticket_code}"

        conclusion = self._judge(ticket, segment, shift, round_id, channel, original_id)
        adopted = conclusion == ADOPTED
        status, abnormal = CONCLUSION_STATUS[conclusion]
        receipt = self._append_receipt(
            ticket, segment, shift, round_id, text, conclusion, status, abnormal)
        if adopted:
            self._adopt(ticket, segment, receipt, shift, round_id, text)
        segment["最近回执"] = receipt["回执编号"]
        return receipt, (
            f"分段 {segment_code} 回执{conclusion}"
            + (f"，已登记到版本 {ticket.get('关联版本')}" if adopted else "")
        )

    def _judge(
        self,
        ticket: dict[str, Any],
        segment: dict[str, Any],
        shift: str,
        round_id: str,
        channel: str | None,
        original_id: str | None,
    ) -> str:
        ticket_status = str(ticket.get("status", ""))
        if ticket_status in ("已完成", "已撤回"):
            return "接班单已关闭"
        if shift != str(ticket.get("转出班次")) and shift != str(ticket.get("接手班次")):
            return "权限不足未采纳"

        # 声道校验先于归属校验：同一原片的另一声道永远不能抵扣本分段。
        expected_channel = str(segment.get("声道号", "1"))
        if channel is not None and str(channel) != expected_channel:
            return "声道不符未采纳"
        if original_id is not None and str(original_id) != str(segment.get("原片标识", "")):
            return "声道不符未采纳"

        if ticket_status == "待认领":
            # 未认领时仍归转出班次，其他班次不能提前提交。
            if shift != str(ticket.get("转出班次")):
                return "非归属班次未采纳"
            if segment.get("分段状态") == CONFIRMED:
                return "重复写入未采纳"
            if round_id != str(segment.get("执行轮次")):
                return "迟到未采纳"
            return ADOPTED

        # 已认领：移交前轮次的回执一律算迟到，不与接管后的轮次抢写。
        if round_id == str(segment.get("移交前轮次", "-")):
            return "迟到未采纳"
        if shift != str(segment.get("归属班次")):
            return "非归属班次未采纳"
        if segment.get("分段状态") == CONFIRMED:
            return "重复写入未采纳"
        if round_id != str(segment.get("执行轮次")):
            return "非归属班次未采纳"
        return ADOPTED

    def _append_receipt(
        self,
        ticket: dict[str, Any],
        segment: dict[str, Any],
        shift: str,
        round_id: str,
        text: str,
        conclusion: str,
        status: str,
        abnormal: bool,
    ) -> dict[str, Any]:
        rows = store.rows("takeover_receipt")
        seq = max(
            (int(str(r.get("回执编号", "RCPT-0000")).split("-")[-1]) for r in rows),
            default=0,
        ) + 1
        receipt = {
            "id": max((int(r.get("id", 0)) for r in rows), default=0) + 1,
            "回执编号": f"RCPT-{seq:04d}",
            "关联接班单": ticket.get("接班单编号"),
            "关联分段": segment.get("分段编号"),
            "提交班次": shift,
            "执行轮次": round_id,
            "文本摘要": text[:40] if text else "-",
            "采纳结论": conclusion,
            "采纳版本": ticket.get("关联版本") if conclusion == ADOPTED else "-",
            "拒绝原因": _reject_reason(conclusion, ticket, segment, round_id),
            "原片标识": segment.get("原片标识"),
            "声道号": str(segment.get("声道号", "1")),
            "回执时间": "2026-11-26 10:30",
            "status": status,
            "pending": abnormal,
            "abnormal": abnormal,
        }
        rows.append(receipt)
        return receipt

    def _adopt(
        self,
        ticket: dict[str, Any],
        segment: dict[str, Any],
        receipt: dict[str, Any],
        shift: str,
        round_id: str,
        text: str,
    ) -> None:
        """服务端登记版本实际采用的分段：确认分段、绑定回执、累计写入次数。"""
        segment["分段状态"] = CONFIRMED
        segment["status"] = CONFIRMED
        segment["pending"] = False
        segment["abnormal"] = False
        segment["采纳版本"] = ticket.get("关联版本")
        segment["采纳回执"] = receipt["回执编号"]
        segment["文本来源"] = f"{shift}/{round_id}"
        segment["文本摘要"] = text[:40] if text else "-"
        segment["写入次数"] = "1"
        segment["执行轮次"] = round_id
        self._register_version_segment(str(ticket.get("关联版本")), segment)
        self._maybe_complete(ticket)

    def _register_version_segment(self, version_code: str, segment: dict[str, Any]) -> None:
        for row in store.rows("transcript_version"):
            if row.get("版本编号") == version_code:
                used = [item for item in str(row.get("采用分段", "")).split(",") if item]
                code = str(segment.get("分段编号"))
                entry = f"{code}@{segment.get('执行轮次')}"
                if not any(item.startswith(f"{code}@") for item in used):
                    used.append(entry)
                row["采用分段"] = ",".join(used)
                return

    def _maybe_complete(self, ticket: dict[str, Any]) -> None:
        segments = self.segments.segments_for_ticket(str(ticket.get("接班单编号")))
        if segments and all(s.get("分段状态") == CONFIRMED for s in segments):
            ticket["status"] = "已完成"
            ticket["pending"] = False

    # ---- 视图 -------------------------------------------------------------

    def ticket_view(self, ticket_code: str) -> dict[str, Any] | None:
        ticket = self.get_by_code(ticket_code)
        if ticket is None:
            return None
        segments = [self.segments.decorate(s) for s in self.segments.segments_for_ticket(ticket_code)]
        return {
            "接班单": ticket,
            "转出班次": {
                "班次": ticket.get("转出班次"),
                "分段": [s for s in segments if s.get("归属班次") == ticket.get("转出班次")],
            },
            "接手班次": {
                "班次": ticket.get("接手班次"),
                "分段": [s for s in segments if s.get("归属班次") == ticket.get("接手班次")],
            },
            "分段": segments,
        }

    def task_view(self, task_id: str) -> dict[str, Any]:
        """两班重开任务时的交接视图：谁还能提交、已到文字是否被采纳。"""
        tickets = self.tickets_for_task(task_id)
        result = []
        for ticket in tickets:
            view = self.ticket_view(str(ticket.get("接班单编号")))
            if view:
                result.append(view)
        segments = [
            self.segments.decorate(s)
            for t in tickets
            for s in self.segments.segments_for_ticket(str(t.get("接班单编号")))
        ]
        open_owners = sorted({
            str(s.get("可提交班次")) for s in segments
            if s.get("可提交班次") not in ("已关闭", "-")
        })
        adopted = [s for s in segments if s.get("正文是否采纳") == "是"]
        # 未采纳按回执统计：每一份到达但没有进正文的文字都留痕。
        rejected_receipts = [
            r for r in store.rows("takeover_receipt")
            if r.get("关联接班单") in {t.get("接班单编号") for t in tickets}
            and r.get("采纳结论") != ADOPTED
        ]
        return {
            "关联任务": task_id,
            "接班单": result,
            "仍可提交班次": open_owners,
            "已采纳分段数": len(adopted),
            "未采纳回执数": len(rejected_receipts),
            "分段": segments,
        }


def _parse_range(value: str) -> tuple[int, int]:
    parts = str(value or "0-0").split("-")
    try:
        return int(parts[0]), int(parts[-1])
    except (ValueError, IndexError):
        return 0, 0


def _reject_reason(
    conclusion: str, ticket: dict[str, Any], segment: dict[str, Any], round_id: str,
) -> str:
    if conclusion == ADOPTED:
        return "-"
    if conclusion == "迟到未采纳":
        return (
            f"接班单 {ticket.get('接班单编号')} 已认领，分段已移交"
            f"{segment.get('归属班次')}，原执行轮次 {round_id} 回执迟到"
        )
    if conclusion == "声道不符未采纳":
        return (
            f"同一原片 {segment.get('原片标识')} 的其他声道不能抵扣分段 "
            f"{segment.get('分段编号')} 的声道 {segment.get('声道号')}"
        )
    if conclusion == "重复写入未采纳":
        return f"分段 {segment.get('分段编号')} 已由执行轮次 {segment.get('执行轮次')} 确认，只允许一个执行轮次写入"
    if conclusion == "非归属班次未采纳":
        return f"分段 {segment.get('分段编号')} 当前归属{segment.get('归属班次')}，执行轮次 {round_id} 不在归属班次"
    if conclusion == "权限不足未采纳":
        return f"班次不在接班单 {ticket.get('接班单编号')} 的转出/接手范围内"
    return "接班单已完成或已撤回，不再接收回执"
