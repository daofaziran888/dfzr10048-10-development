"""分段接班链路测试：按权限移交、单执行轮次、声道抵扣与版本正文来源。"""
from __future__ import annotations

import pytest

from app.services.shift_takeover import ShiftTakeoverService
from app.services.takeover_receipt import TakeoverReceiptService
from app.services.takeover_segment import TakeoverSegmentService
from app.services.transcript_version import TranscriptVersionService
from app.store import store


@pytest.fixture(autouse=True)
def reset_store():
    """每个用例重置内存仓库，避免回执与认领互相污染。"""
    from app.seed import SEED_ROWS
    store._tables = {name: [dict(row) for row in rows] for name, rows in SEED_ROWS.items()}
    yield


class TestClaimByPermission:
    def test_claim_requires_permission(self):
        svc = ShiftTakeoverService()
        entry, msg = svc.claim_ticket("TOVR-0002", "乙班值班员", "只读查询")
        assert entry is None
        assert "接班编辑" in msg

    def test_claim_requires_receiving_shift(self):
        svc = ShiftTakeoverService()
        entry, msg = svc.claim_ticket(
            "TOVR-0002", "甲班值班员", "接班编辑", shift="甲班")
        assert entry is None
        assert "乙班" in msg

    def test_claim_moves_second_half_to_receiver(self):
        svc = ShiftTakeoverService()
        view, msg = svc.claim_ticket("TOVR-0002", "乙班值班员", "接班编辑")
        assert view
        by_code = {s["分段编号"]: s for s in view["分段"]}
        # 前半段保持原班归属。
        assert by_code["T2-SEG-01"]["归属班次"] == "甲班"
        assert by_code["T2-SEG-01"]["分段状态"] == "已确认"
        # 后半段移交乙班，执行轮次替换并记录移交前轮次。
        assert by_code["T2-SEG-02"]["归属班次"] == "乙班"
        assert by_code["T2-SEG-02"]["执行轮次"].startswith("EXEC-T2-B")
        assert by_code["T2-SEG-02"]["移交前轮次"] == "EXEC-T2-A02"

    def test_claim_only_once(self):
        svc = ShiftTakeoverService()
        svc.claim_ticket("TOVR-0002", "乙班值班员", "接班编辑")
        entry, msg = svc.claim_ticket("TOVR-0002", "乙班值班员", "接班编辑")
        assert entry is None
        assert "不能重复认领" in msg

    def test_claim_splits_segment_crossing_boundary(self):
        svc = ShiftTakeoverService()
        segment = TakeoverSegmentService().get_by_code("T2-SEG-02")
        segment["起止毫秒"] = "1500-3500"  # 跨过 2000ms 的分界
        svc.claim_ticket("TOVR-0002", "乙班值班员", "接班编辑")
        front = TakeoverSegmentService().get_by_code("T2-SEG-02")
        tail = TakeoverSegmentService().get_by_code("T2-SEG-02-R")
        assert front["起止毫秒"] == "1500-2000"
        assert front["归属班次"] == "甲班"
        assert tail is not None
        assert tail["起止毫秒"] == "2000-3500"
        assert tail["归属班次"] == "乙班"

    def test_ticket_view_splits_shifts(self):
        view = ShiftTakeoverService().ticket_view("TOVR-0001")
        assert view is not None
        out_codes = {s["分段编号"] for s in view["转出班次"]["分段"]}
        in_codes = {s["分段编号"] for s in view["接手班次"]["分段"]}
        assert out_codes == {"T1-SEG-01", "T1-SEG-02"}
        assert "T1-SEG-03" in in_codes
        # 两班看到的都是各自归属的分段，不交叉。
        assert not out_codes & in_codes


class TestLateReceipt:
    def test_late_receipt_not_adopted(self):
        svc = ShiftTakeoverService()
        receipt, msg = svc.submit_receipt(
            "TOVR-0001", "T1-SEG-03", "甲班", "EXEC-T1-A03", "甲班迟到文本")
        assert receipt is not None
        assert receipt["采纳结论"] == "迟到未采纳"
        assert "迟到" in msg

    def test_late_receipt_keeps_receiver_text(self):
        svc = ShiftTakeoverService()
        svc.submit_receipt("TOVR-0001", "T1-SEG-03", "甲班", "EXEC-T1-A03", "甲班迟到文本")
        segment = TakeoverSegmentService().get_by_code("T1-SEG-03")
        assert segment["文本来源"] == "乙班/EXEC-T1-B01"
        assert segment["文本摘要"] == "下面进入架构设计部分"
        assert segment["写入次数"] == "1"

    def test_adopted_receipt_registers_version(self):
        svc = ShiftTakeoverService()
        svc.submit_receipt("TOVR-0001", "T1-SEG-04", "乙班", "EXEC-T1-B02", "乙班续办文字")
        segments = TranscriptVersionService().adopted_segments("TRSV-0004")
        assert {"分段编号": "T1-SEG-04", "执行轮次": "EXEC-T1-B02"} in segments


class TestSingleRoundWrite:
    def test_other_channel_cannot_offset(self):
        svc = ShiftTakeoverService()
        receipt, _ = svc.submit_receipt(
            "TOVR-0001", "T1-SEG-04", "乙班", "EXEC-T1-B02", "声道2文字", channel="2")
        assert receipt["采纳结论"] == "声道不符未采纳"
        segment = TakeoverSegmentService().get_by_code("T1-SEG-04")
        assert segment["分段状态"] == "待续办"
        assert segment["写入次数"] == "0"

    def test_other_original_cannot_offset(self):
        svc = ShiftTakeoverService()
        receipt, _ = svc.submit_receipt(
            "TOVR-0001", "T1-SEG-04", "乙班", "EXEC-T1-B02", "别的原片",
            channel="1", original_id="ORIG-T1-OTHER")
        assert receipt["采纳结论"] == "声道不符未采纳"

    def test_confirmed_segment_rejects_second_write(self):
        svc = ShiftTakeoverService()
        receipt, _ = svc.submit_receipt(
            "TOVR-0001", "T1-SEG-03", "乙班", "EXEC-T1-B01", "重复写入")
        assert receipt["采纳结论"] == "重复写入未采纳"
        segment = TakeoverSegmentService().get_by_code("T1-SEG-03")
        assert segment["写入次数"] == "1"

    def test_segment_action_blocked_after_confirmed(self):
        svc = TakeoverSegmentService()
        entry, msg = svc.run_action(3, "登记在途")
        assert entry is None
        assert "已确认" in msg

    def test_old_round_cannot_write_after_claim(self):
        svc = ShiftTakeoverService()
        svc.claim_ticket("TOVR-0002", "乙班值班员", "接班编辑")
        receipt, _ = svc.submit_receipt(
            "TOVR-0002", "T2-SEG-02", "甲班", "EXEC-T2-A02", "甲班在途文字")
        assert receipt["采纳结论"] == "迟到未采纳"

    def test_receiver_writes_once_then_version_has_one_entry(self):
        svc = ShiftTakeoverService()
        svc.claim_ticket("TOVR-0002", "乙班值班员", "接班编辑")
        first, _ = svc.submit_receipt(
            "TOVR-0002", "T2-SEG-02", "乙班", "EXEC-T2-B02", "乙班续办文字")
        assert first["采纳结论"] == "已采纳"
        second, _ = svc.submit_receipt(
            "TOVR-0002", "T2-SEG-02", "乙班", "EXEC-T2-B02", "再次写入")
        assert second["采纳结论"] == "重复写入未采纳"
        source = TranscriptVersionService().source_trace("TRSV-0005")
        rows = [r for r in source["采用分段"] if r["分段编号"] == "T2-SEG-02"]
        assert len(rows) == 1
        assert rows[0]["执行轮次"] == "EXEC-T2-B02"
        assert rows[0]["写入次数"] == "1"


class TestTaskHandoverView:
    def test_task_view_shows_who_can_submit(self):
        view = ShiftTakeoverService().task_view("T1")
        assert view["仍可提交班次"] == ["乙班"]
        assert view["已采纳分段数"] == 3
        assert view["未采纳回执数"] == 2

    def test_task_view_marks_adoption_status(self):
        view = ShiftTakeoverService().task_view("T1")
        by_code = {s["分段编号"]: s for s in view["分段"]}
        assert by_code["T1-SEG-03"]["正文是否采纳"] == "是"
        assert "否" in by_code["T1-SEG-04"]["正文是否采纳"]

    def test_source_trace_matches_actual_round(self):
        source = TranscriptVersionService().source_trace("TRSV-0004")
        assert source["关联任务"] == "T1"
        for row in source["采用分段"]:
            assert row["执行轮次"] == row["实际执行轮次"]
            assert row["写入次数"] == "1"


class TestStoryScenario:
    """复现需求场景：T4 前半段已确认、原班后半段在途、领单后原班回执迟到。"""

    def test_reopened_task_shows_submit_rights(self):
        view = ShiftTakeoverService().task_view("T4")
        assert view["仍可提交班次"] == ["乙班"]
        by_code = {s["分段编号"]: s for s in view["分段"]}
        assert by_code["T4-SEG-01"]["正文是否采纳"] == "是"
        assert by_code["T4-SEG-02"]["正文是否采纳"] == "是"
        assert by_code["T4-SEG-03"]["可提交班次"] == "乙班"
        assert by_code["T4-SEG-04"]["可提交班次"] == "乙班"

    def test_late_receipt_visible_but_not_adopted(self):
        view = ShiftTakeoverService().task_view("T4")
        by_code = {s["分段编号"]: s for s in view["分段"]}
        assert by_code["T4-SEG-03"]["最近回执结论"] == "迟到未采纳"
        assert "否" in by_code["T4-SEG-03"]["正文是否采纳"]
        assert view["未采纳回执数"] == 1
        assert view["已采纳分段数"] == 2

    def test_receiver_finishes_second_half_with_one_write(self):
        svc = ShiftTakeoverService()
        first, _ = svc.submit_receipt(
            "TOVR-0004", "T4-SEG-03", "乙班", "EXEC-T4-B01", "乙班续办的第一段")
        assert first["采纳结论"] == "已采纳"
        second, _ = svc.submit_receipt(
            "TOVR-0004", "T4-SEG-04", "乙班", "EXEC-T4-B02", "乙班续办的第二段")
        assert second["采纳结论"] == "已采纳"
        source = TranscriptVersionService().source_trace("TRSV-0007")
        rounds = {r["分段编号"]: r["执行轮次"] for r in source["采用分段"]}
        # 前半段仍只写入一次，后半段落在接手班次的执行轮次。
        assert rounds["T4-SEG-01"] == "EXEC-T4-A01"
        assert rounds["T4-SEG-02"] == "EXEC-T4-A02"
        assert rounds["T4-SEG-03"] == "EXEC-T4-B01"
        assert rounds["T4-SEG-04"] == "EXEC-T4-B02"
        assert all(r["写入次数"] == "1" for r in source["采用分段"])

    def test_late_receipt_does_not_change_version(self):
        svc = ShiftTakeoverService()
        svc.submit_receipt("TOVR-0004", "T4-SEG-03", "甲班", "EXEC-T4-A03", "原班迟到文字")
        segment = TakeoverSegmentService().get_by_code("T4-SEG-03")
        assert segment["采纳版本"] == "-"
        assert segment["文本来源"] == "-"
        version = TranscriptVersionService().get_by_code("TRSV-0007")
        assert "T4-SEG-03" not in str(version["采用分段"])


class TestTicketCompletion:
    def test_cannot_complete_with_open_segments(self):
        svc = ShiftTakeoverService()
        ticket = svc.get_by_code("TOVR-0001")
        entry, msg = svc.run_action(int(ticket["id"]), "完成接班")
        assert entry is None
        assert "未确认" in msg

    def test_ticket_completes_after_all_confirmed(self):
        svc = ShiftTakeoverService()
        svc.submit_receipt("TOVR-0001", "T1-SEG-04", "乙班", "EXEC-T1-B02", "最后一段")
        ticket = svc.get_by_code("TOVR-0001")
        assert ticket["status"] == "已完成"
        assert ticket["pending"] is False

    def test_receipts_rejected_after_completion(self):
        svc = ShiftTakeoverService()
        svc.submit_receipt("TOVR-0001", "T1-SEG-04", "乙班", "EXEC-T1-B02", "最后一段")
        receipt, _ = svc.submit_receipt(
            "TOVR-0001", "T1-SEG-04", "乙班", "EXEC-T1-B02", "完成后补交")
        assert receipt["采纳结论"] == "接班单已关闭"


class TestReceiptBookkeeping:
    def test_receipt_service_lists_late(self):
        receipts = TakeoverReceiptService().late_for_ticket("TOVR-0001")
        assert [r["回执编号"] for r in receipts] == ["RCPT-0003", "RCPT-0005"]

    def test_adopted_receipts_bind_version(self):
        adopted = TakeoverReceiptService().adopted_for_version("TRSV-0004")
        assert {r["关联分段"] for r in adopted} == {"T1-SEG-01", "T1-SEG-02", "T1-SEG-03"}

    def test_receipt_ids_increment(self):
        svc = ShiftTakeoverService()
        receipt, _ = svc.submit_receipt(
            "TOVR-0002", "T2-SEG-03", "甲班", "EXEC-T2-A03", "未认领时提交")
        assert receipt["采纳结论"] == "已采纳"
        assert receipt["回执编号"] not in {"RCPT-0006", "RCPT-0007", "RCPT-0008"}
