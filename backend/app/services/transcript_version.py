"""转写版本落库领域服务：把转写结果冻结成带父版本号的版本记录，产出版本记录数据集供字幕包引用与纠错回路消费。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class TranscriptVersionService(BaseModuleService):
    MODULE = "transcript_version"
    ENTITY = "版本记录"
    OPERATION_TERM = "落库"
    LIST_FIELDS = ["版本编号", "关联任务", "版本号", "父版本号", "变更行数", "变更摘要", "生效时间", "被引用次数", "采用分段"]
    REQUIRED_FIELDS = ["版本编号", "关联任务", "版本号"]
    STATUS_ORDER = ["草稿", "过渡中", "已生效", "已废止"]
    ACTION_RULES = {"启动过渡": "过渡中", "生效版本": "已生效", "废止版本": "已废止"}
    NEGATIVE_ACTIONS = ["废止版本"]

    def create_version(
        self, version_id: str, task_id: str, version_no: str,
        parent: str, change_lines: int, summary: str,
    ) -> tuple[dict[str, Any] | None, str]:
        """创建新转写版本。"""
        rows = store.rows(self.MODULE)
        for r in rows:
            if r.get("版本编号") == version_id:
                return None, f"版本编号 {version_id} 已存在"
        entry = {
            "id": max((int(r.get("id", 0)) for r in rows), default=0) + 1,
            "版本编号": version_id, "关联任务": task_id,
            "版本号": version_no, "父版本号": parent,
            "变更行数": str(change_lines), "变更摘要": summary,
            "生效时间": "-", "被引用次数": "0",
            "status": "草稿", "pending": True, "abnormal": False,
        }
        rows.append(entry)
        return entry, f"版本 {version_id} 已创建"

    def get_effective_version(self, task_id: str) -> dict[str, Any] | None:
        """获取指定任务的当前生效版本。"""
        rows = store.rows(self.MODULE)
        for r in rows:
            if r.get("关联任务") == task_id and r.get("status") == "已生效":
                return r
        return None

    def is_referenced(self, version_id: str) -> bool:
        """检查版本是否被字幕包引用。"""
        rows = store.rows(self.MODULE)
        for r in rows:
            if r.get("版本编号") == version_id:
                return int(r.get("被引用次数", "0")) > 0
        return False

    def increment_ref_count(self, version_id: str) -> tuple[bool, str]:
        """增加版本的被引用次数。"""
        rows = store.rows(self.MODULE)
        for r in rows:
            if r.get("版本编号") == version_id:
                current = int(r.get("被引用次数", "0"))
                r["被引用次数"] = str(current + 1)
                return True, f"版本 {version_id} 引用次数: {current + 1}"
        return False, f"版本 {version_id} 不存在"

    def get_versions_by_task(self, task_id: str) -> list[dict[str, Any]]:
        """获取指定任务的全部版本记录，按版本号排序。"""
        rows = store.rows(self.MODULE)
        vers = [r for r in rows if r.get("关联任务") == task_id]
        vers.sort(key=lambda r: r.get("版本号", "v0"))
        return vers

    def get_by_code(self, version_code: str) -> dict[str, Any] | None:
        """按版本编号取版本记录。"""
        for r in store.rows(self.MODULE):
            if r.get("版本编号") == version_code:
                return r
        return None

    def adopted_segments(self, version_code: str) -> list[dict[str, Any]]:
        """版本实际采用的分段：分段编号@执行轮次，正文来源以这里为准。"""
        row = self.get_by_code(version_code)
        if row is None:
            return []
        return [
            {"分段编号": item.split("@", 1)[0], "执行轮次": item.split("@", 1)[-1]}
            for item in str(row.get("采用分段", "")).split(",")
            if item
        ]

    def source_trace(self, version_code: str) -> dict[str, Any]:
        """版本页核对正文来源：分段、执行轮次、回执与写入次数。"""
        from app.services.takeover_receipt import TakeoverReceiptService
        from app.services.takeover_segment import TakeoverSegmentService

        segments = TakeoverSegmentService()
        receipts = TakeoverReceiptService()
        version = self.get_by_code(version_code)
        trace: list[dict[str, Any]] = []
        for item in self.adopted_segments(version_code):
            segment = segments.get_by_code(item["分段编号"])
            if segment is None:
                trace.append({**item, "存在": False})
                continue
            trace.append({
                "分段编号": item["分段编号"],
                "执行轮次": item["执行轮次"],
                "实际执行轮次": segment.get("执行轮次"),
                "文本来源": segment.get("文本来源"),
                "采纳回执": segment.get("采纳回执"),
                "采纳版本": segment.get("采纳版本"),
                "写入次数": segment.get("写入次数"),
                "原片标识": segment.get("原片标识"),
                "声道号": segment.get("声道号"),
                "回执": [
                    {
                        "回执编号": r.get("回执编号"),
                        "提交班次": r.get("提交班次"),
                        "执行轮次": r.get("执行轮次"),
                        "采纳结论": r.get("采纳结论"),
                    }
                    for r in receipts.receipts_for_segment(item["分段编号"])
                ],
                "存在": True,
            })
        return {
            "版本编号": version_code,
            "关联任务": version.get("关联任务") if version else None,
            "采用分段": trace,
        }