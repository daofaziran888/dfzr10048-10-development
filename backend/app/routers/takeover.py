"""接班领域接口：接班单认领、分段回执、任务交接视图与版本正文来源核对。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.schemas import ActionResult
from app.services.shift_takeover import ShiftTakeoverService
from app.services.takeover_receipt import TakeoverReceiptService
from app.services.takeover_segment import TakeoverSegmentService
from app.services.transcript_version import TranscriptVersionService
from app.store import store

router = APIRouter(prefix="/api/takeover", tags=["分段接班"])


class ClaimPayload(BaseModel):
    operator: str
    permission: str = "接班编辑"
    shift: str | None = None


class ReceiptPayload(BaseModel):
    segment: str
    shift: str
    round: str
    text: str = ""
    channel: str | None = None
    original_id: str | None = None


def _takeover() -> ShiftTakeoverService:
    return ShiftTakeoverService()


@router.get("/tickets/{ticket_code}")
def get_ticket(ticket_code: str) -> dict[str, Any]:
    """接班单详情：按转出班次与接手班次分开列出各自分段。"""
    view = _takeover().ticket_view(ticket_code)
    if view is None:
        raise HTTPException(status_code=404, detail=f"接班单 {ticket_code} 不存在")
    return view


@router.post("/tickets/{ticket_code}/claim", response_model=ActionResult)
def claim_ticket(ticket_code: str, payload: ClaimPayload) -> ActionResult:
    """按接班权限认领接班单，后半段的执行轮次随之移交。"""
    entry, message = _takeover().claim_ticket(
        ticket_code, payload.operator.strip(), payload.permission.strip(),
        payload.shift.strip() if payload.shift else None)
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.post("/tickets/{ticket_code}/receipts", response_model=ActionResult)
def submit_receipt(ticket_code: str, payload: ReceiptPayload) -> ActionResult:
    """提交分段回执：服务端判定采纳结论并把分段登记到版本实际采用范围。"""
    receipt, message = _takeover().submit_receipt(
        ticket_code, payload.segment.strip(), payload.shift.strip(),
        payload.round.strip(), payload.text, payload.channel, payload.original_id)
    return ActionResult(ok=receipt is not None, message=message, entry=receipt)


@router.get("/tasks/{task_id}")
def get_task(task_id: str) -> dict[str, Any]:
    """两班重开任务：谁还能提交、已到文字是否被采纳。"""
    return _takeover().task_view(task_id)


@router.get("/tickets/{ticket_code}/receipts")
def list_receipts(ticket_code: str) -> dict[str, Any]:
    """接班单全部回执，含迟到与声道不符的未采纳回执。"""
    receipts = TakeoverReceiptService().receipts_for_ticket(ticket_code)
    return {
        "items": receipts,
        "total": len(receipts),
        "adopted": sum(1 for r in receipts if r.get("采纳结论") == "已采纳"),
        "rejected": sum(1 for r in receipts if r.get("采纳结论") != "已采纳"),
    }


@router.get("/segments")
def list_segments(ticket: str | None = None, shift: str | None = None) -> dict[str, Any]:
    """按接班单或班次查询分段归属与提交权。"""
    service = TakeoverSegmentService()
    rows = store.rows("takeover_segment")
    if ticket:
        rows = [r for r in rows if r.get("关联接班单") == ticket]
    if shift:
        rows = [r for r in rows if r.get("归属班次") == shift]
    items = [service.decorate(r) for r in rows]
    return {"items": items, "total": len(items)}


@router.get("/versions/{version_code}/source")
def version_source(version_code: str) -> dict[str, Any]:
    """版本页核对正文来源：每个分段实际落在哪个执行轮次。"""
    return TranscriptVersionService().source_trace(version_code)
