from dataclasses import dataclass
import json
from pathlib import Path


class SplitError(ValueError):
    pass


@dataclass
class Cluster:
    key: str
    task_ids: list[str]
    evidence: list[dict]
    hypothesis: str = ""
    split: str = "dev"


def load_dev_trace(path: str) -> list[dict]:
    """Đọc tệp UTF-8 JSONL tại path, trả danh sách object theo thứ tự tệp.

    Bỏ dòng trắng, tệp rỗng cho danh sách rỗng. Một dòng thiếu split hoặc
    có split khác dev làm hỏng cả lượt đọc và gây SplitError. Tệp thiếu gây
    OSError, JSON lỗi gây ValueError. Ví dụ 2 dòng dev và 1 dòng trắng cho 2 row.

    Xem docs/GUIDE.md § CP1, docs/CONTRACTS.md § Tác vụ và trace.
    """
    rows: list[dict] = []
    text = Path(path).read_text(encoding="utf-8")
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        item = json.loads(stripped)
        if not isinstance(item, dict):
            raise ValueError("Mỗi dòng trace phải là một JSON object")
        if item.get("split") != "dev":
            raise SplitError(f"Split không hợp lệ: {item.get('split')!r}")
        rows.append(item)
    return rows


def cluster_failures(rows: list[dict], min_size: int = 3) -> list[Cluster]:
    """Nhận trace dev và kích thước cụm tối thiểu, trả các Cluster tất định.

    Cụm dùng khóa family:tag đầu tiên, chỉ gồm tác vụ trượt, tính task_id
    duy nhất. Evidence lưu tối thiểu 2 event test_result thật dưới dạng
    {task_id, split, event}. hypothesis ban đầu rỗng. Loại cụm nhỏ hoặc
    thiếu evidence. Từ chối split khác dev bằng SplitError và min_size < 1
    bằng ValueError. Ví dụ 3 tác vụ cùng họ và tag đủ evidence tạo 1 cụm
    với min_size=3, còn 2 tác vụ tạo 0 cụm.

    Xem docs/GUIDE.md § CP1, docs/CONTRACTS.md § Hàm học viên.
    """
    if isinstance(min_size, bool) or not isinstance(min_size, int) or min_size < 1:
        raise ValueError("min_size phải là số nguyên >= 1")

    grouped_tasks: dict[str, set[str]] = {}
    grouped_evidence: dict[str, list[dict]] = {}

    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Mỗi dòng trace phải là một dict")
        if row.get("split") != "dev":
            raise SplitError(f"Split không hợp lệ: {row.get('split')!r}")
        if row.get("passed", False):
            continue

        family = row.get("family")
        task_id = row.get("task_id")
        if not isinstance(family, str) or not family or not isinstance(task_id, str) or not task_id:
            continue

        tags = row.get("failed_tags") or []
        events = row.get("events") or []
        if not tags:
            for ev in events:
                if isinstance(ev, dict) and ev.get("type") == "test_result" and ev.get("failed_tags"):
                    tags = ev["failed_tags"]
                    break
        if not tags or not isinstance(tags[0], str) or not tags[0]:
            continue

        key = f"{family}:{tags[0]}"
        grouped_tasks.setdefault(key, set()).add(task_id)
        ev_bucket = grouped_evidence.setdefault(key, [])
        for ev in events:
            if isinstance(ev, dict) and ev.get("type") == "test_result":
                ev_bucket.append({"task_id": task_id, "split": "dev", "event": dict(ev)})

    clusters: list[Cluster] = []
    for key in sorted(grouped_tasks):
        task_ids = sorted(grouped_tasks[key])
        if len(task_ids) < min_size:
            continue
        # Deduplicate evidence deterministically while preferring failing evaluator events first
        seen_ev: set[str] = set()
        unique_ev: list[dict] = []
        ordered_ev = sorted(
            grouped_evidence.get(key, []),
            key=lambda e: (
                0 if e["event"].get("passed") is False else 1,
                0 if e["event"].get("suite") == "evaluator" else 1,
                e["task_id"],
                json.dumps(e["event"], sort_keys=True, ensure_ascii=False),
            ),
        )
        for item in ordered_ev:
            sig = json.dumps(item, sort_keys=True, ensure_ascii=False)
            if sig not in seen_ev:
                seen_ev.add(sig)
                unique_ev.append(item)
        if len(unique_ev) < 2:
            continue
        clusters.append(
            Cluster(
                key=key,
                task_ids=task_ids,
                evidence=unique_ev,
                hypothesis="",
                split="dev",
            )
        )

    clusters.sort(key=lambda c: (-len(c.task_ids), c.key))
    return clusters
