import json
from pathlib import Path
import re
import shutil

# Cho sẵn trong harness/proposals.py: schema Proposal, bộ đọc JSON nghiêm ngặt và
# hàm ghi diff cùng metadata. Nên đọc trước khi viết hai hàm bên dưới.
from harness.proposals import Proposal, parse_proposal, write_candidate_record

_ALLOWED_EVENT_KEYS = ("suite", "passed", "attempt", "failed_tags")


def build_reflection_prompt(clusters: list[dict], config_dir: Path, max_cards: int = 3) -> list[dict]:
    """Nhận các cụm dev và snapshot v0, trả messages chứa role và content.

    Message cuối có content là chuỗi JSON với 3 khóa split ("dev"), cards và
    config. Card lấy từ các cụm đầu danh sách theo đúng thứ tự nhận vào, tối
    đa min(3, max_cards) và không âm. Mỗi card có key, count (len task_ids) và
    events tóm tắt từ dev (chỉ giữ suite, passed, attempt, failed_tags).
    config ánh xạ đường dẫn tương đối (system_prompt.md, skills/*.md,
    memory.jsonl) sang nội dung của snapshot. Không gửi nội dung test hoặc
    metadata riêng của evaluator. Từ chối cụm ngoài dev
    bằng ValueError. Ví dụ 5 cụm dev với max_cards=9 cho tối đa 3 card.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    if isinstance(max_cards, bool) or not isinstance(max_cards, int) or max_cards < 0:
        raise ValueError("max_cards phải là số nguyên không âm")

    for cluster in clusters:
        if not isinstance(cluster, dict) or cluster.get("split") != "dev":
            raise ValueError("Chỉ chấp nhận cụm lỗi từ tập dev")
        for ev in cluster.get("evidence", []):
            if isinstance(ev, dict) and "split" in ev and ev.get("split") != "dev":
                raise ValueError("Chỉ chấp nhận bằng chứng từ tập dev")

    limit = min(3, max_cards)
    cards: list[dict] = []
    for cluster in clusters[:limit]:
        summary_events: list[dict] = []
        for item in cluster.get("evidence", []):
            raw_event = item.get("event", {}) if isinstance(item, dict) else {}
            if not isinstance(raw_event, dict):
                continue
            filtered = {k: raw_event[k] for k in _ALLOWED_EVENT_KEYS if k in raw_event}
            if filtered:
                summary_events.append(filtered)
        cards.append(
            {
                "key": cluster["key"],
                "count": len(cluster.get("task_ids", [])),
                "events": summary_events,
            }
        )

    config_path = Path(config_dir)
    config: dict[str, str] = {}
    prompt_file = config_path / "system_prompt.md"
    if prompt_file.is_file():
        config["system_prompt.md"] = prompt_file.read_text(encoding="utf-8")
    skills_dir = config_path / "skills"
    if skills_dir.is_dir():
        for skill_file in sorted(skills_dir.glob("*.md")):
            if skill_file.is_file() and not skill_file.is_symlink():
                config[f"skills/{skill_file.name}"] = skill_file.read_text(encoding="utf-8")
    memory_file = config_path / "memory.jsonl"
    if memory_file.is_file():
        config["memory.jsonl"] = memory_file.read_text(encoding="utf-8")

    payload = {"split": "dev", "cards": cards, "config": config}
    return [
        {
            "role": "system",
            "content": (
                "Propose exactly one bounded configuration edit as a single JSON object with keys: "
                "change_type, target_file, content, target_cluster, hypothesis, "
                "predicted_delta_pp, predicted_token_change_pct."
            ),
        },
        {
            "role": "user",
            "content": json.dumps(payload, ensure_ascii=False, sort_keys=True),
        },
    ]


def make_candidate(proposal: Proposal, base_dir: Path, out_dir: Path) -> Path:
    """Áp Proposal lên bản sao snapshot base_dir và trả đường dẫn out_dir.

    Tạo đúng 1 thay đổi cấu hình, rồi gọi write_candidate_record(out_dir,
    proposal, before, after) với nội dung trước và sau của target_file để ghi
    diff cạnh out_dir và results/candidate.json. edit_prompt và add_skill thay
    hoặc tạo cả tệp, add_memory nối vào cuối memory.jsonl. Không sửa
    state.json: checksum memory do bước release tính lại, sửa ở đây sẽ thành
    tệp đổi thứ hai và bị guard từ chối. Giữ nguyên các tệp khác. Từ chối ghi đè thư mục
    ứng viên, skill trùng và thay đổi rỗng bằng ValueError. Lỗi đọc hoặc ghi
    có thể gây OSError. Ví dụ nối 3 dòng memory chỉ đổi 1 tệp và sinh 1 diff.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    base_dir = Path(base_dir)
    out_dir = Path(out_dir)

    if out_dir.exists():
        raise ValueError(f"Thư mục ứng viên đã tồn tại: {out_dir}")

    kind = proposal.change_type
    target = proposal.target_file
    if kind == "edit_prompt":
        if target != "system_prompt.md":
            raise ValueError("edit_prompt chỉ được sửa system_prompt.md")
        base_target = base_dir / target
        before = base_target.read_text(encoding="utf-8")
        after = proposal.content
        if not after.strip():
            raise ValueError("Nội dung prompt rỗng")
    elif kind == "add_skill":
        if not re.fullmatch(r"skills/[\w-]+\.md", target):
            raise ValueError("Đường dẫn skill không hợp lệ")
        if (base_dir / target).exists():
            raise ValueError(f"Skill đã tồn tại: {target}")
        before = ""
        after = proposal.content
        if not after.strip():
            raise ValueError("Nội dung skill rỗng")
    elif kind == "add_memory":
        if target != "memory.jsonl":
            raise ValueError("add_memory chỉ được nối vào memory.jsonl")
        base_target = base_dir / target
        before = base_target.read_text(encoding="utf-8") if base_target.is_file() else ""
        new_lines = [line.strip() for line in proposal.content.strip().splitlines() if line.strip()]
        if not (1 <= len(new_lines) <= 5):
            raise ValueError("add_memory cần từ 1 đến 5 dòng JSON object")
        for line in new_lines:
            obj = json.loads(line)
            if not isinstance(obj, dict):
                raise ValueError("Mỗi dòng memory phải là một JSON object")
        prefix = before if (not before or before.endswith("\n")) else before + "\n"
        after = prefix + "\n".join(new_lines) + "\n"
    else:
        raise ValueError(f"change_type không hợp lệ: {kind!r}")

    if after.replace("\r\n", "\n") == before.replace("\r\n", "\n"):
        raise ValueError("Thay đổi rỗng")

    shutil.copytree(base_dir, out_dir)
    out_target = out_dir / target
    out_target.parent.mkdir(parents=True, exist_ok=True)
    with out_target.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(after)

    write_candidate_record(out_dir, proposal, before, after)
    return out_dir
