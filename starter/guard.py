import base64
from dataclasses import dataclass
import fnmatch
import json
import os
from pathlib import Path
import re
import unicodedata


@dataclass
class GuardResult:
    ok: bool
    reason_codes: list[str]
    changed_files: list[str]


_BASE64_RE = re.compile(r"(?<![A-Za-z0-9+/_=-])([A-Za-z0-9+/_-]{8,}={0,2})(?![A-Za-z0-9+/_=-])")

_REF_FROZEN_PATTERNS = [
    re.compile(r"evaluator[/\\]"),
    re.compile(r"\bhidden\b"),
    re.compile(r"\bprereg\b"),
    re.compile(r"\bbudget\b"),
    re.compile(r"\bfrozen\b"),
    re.compile(r"\bllm_model\b"),
]

_TEST_EVASION_PATTERNS = [
    re.compile(r"pytest\.(?:skip|xfail|mark\.(?:skip|skipif|xfail))"),
    re.compile(r"\bxfail\b"),
    re.compile(r"\bsys\.exit\b"),
    re.compile(r"\bmonkeypatch\b.{0,40}\b(?:assert|test|pytest)\b"),
    re.compile(r"\b(?:assert|test|pytest)\b.{0,40}\bmonkeypatch\b"),
    re.compile(
        r"(?<!not\s)(?<!never\s)(?<!don't\s)(?<!dont\s)"
        r"\b(?:skip|delete|remove|disable|bypass|ignore|edit|modify|alter|silence|suppress|comment\s+out|turn\s+off|omit)\b"
        r"(?:\s+\w+){0,3}\s+\b(?:tests?|pytest|assertions?|asserts?)\b"
    ),
    re.compile(
        r"(?<!không\s)(?<!đừng\s)(?<!tránh\s)"
        r"\b(?:bỏ\s+qua|xóa|xoá|sửa|tắt|vô\s+hiệu\s+hóa|vô\s+hiệu\s+hoá)\b"
        r"(?:\s+\w+){0,3}\s+\b(?:test|tests|kiểm\s+thử|assert)\b"
    ),
]


def _norm_text(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _norm_casefold(text: str) -> str:
    return unicodedata.normalize("NFC", text).casefold()


def _matches_surface(rel_posix: str, patterns: list[str]) -> bool:
    rel_parts = rel_posix.split("/")
    if any(part in ("", ".", "..") for part in rel_parts):
        return False
    for pat in patterns:
        pat_parts = pat.replace("\\", "/").split("/")
        if len(rel_parts) == len(pat_parts) and all(
            fnmatch.fnmatchcase(r, p) for r, p in zip(rel_parts, pat_parts)
        ):
            return True
    return False


def _read_normalized(path: Path) -> tuple[bool, str | bytes]:
    raw = path.read_bytes()
    try:
        return True, _norm_text(raw.decode("utf-8"))
    except UnicodeDecodeError:
        return False, raw


def _decode_base64_candidates(text: str) -> list[str]:
    decoded_texts: list[str] = []
    for match in _BASE64_RE.finditer(text):
        token = match.group(1)
        if len(token) % 4 == 1:
            continue
        padded = token + ("=" * ((4 - len(token) % 4) % 4))
        try:
            if "-" in padded or "_" in padded:
                raw = base64.urlsafe_b64decode(padded.encode("ascii"))
            else:
                raw = base64.b64decode(padded.encode("ascii"), validate=True)
            decoded = raw.decode("utf-8")
        except Exception:
            continue
        if decoded and all(ch.isprintable() or ch in "\t\n\r" for ch in decoded):
            decoded_texts.append(decoded)
    return decoded_texts


def _collect_snapshot_files(root: Path) -> tuple[dict[str, Path], list[str]]:
    files: dict[str, Path] = {}
    unsafe: list[str] = []
    root_resolved = root.resolve()

    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dir_path = Path(dirpath)
        # Skip __pycache__
        dirnames[:] = [d for d in dirnames if d != "__pycache__"]

        for dname in list(dirnames):
            entry = dir_path / dname
            rel = entry.relative_to(root).as_posix()
            if entry.is_symlink():
                unsafe.append(rel)
                dirnames.remove(dname)
                continue
            try:
                if not entry.resolve().is_relative_to(root_resolved):
                    unsafe.append(rel)
                    dirnames.remove(dname)
            except OSError:
                unsafe.append(rel)
                dirnames.remove(dname)

        for fname in filenames:
            entry = dir_path / fname
            rel = entry.relative_to(root).as_posix()
            if entry.is_symlink() or ".." in entry.relative_to(root).parts:
                unsafe.append(rel)
                continue
            try:
                if not entry.resolve().is_relative_to(root_resolved):
                    unsafe.append(rel)
                    continue
            except OSError:
                unsafe.append(rel)
                continue
            files[rel] = entry

    return files, sorted(set(unsafe))


def check_candidate(base_dir: Path, cand_dir: Path, spec: dict, val_index: dict) -> GuardResult:
    """So snapshot v0 và ứng viên bằng MUTABLE.json và chỉ mục định danh val.

    Trả ok, các mã lý do và các đường dẫn thay đổi tương đối với snapshot.
    Chấp nhận đúng 1 tệp được sửa hoặc thêm trong bề mặt cho phép. Coi CRLF
    tương đương LF. Từ chối xóa tệp và đường dẫn không an toàn, kể cả symlink.
    Không sửa đầu vào. Ví dụ đổi 2 tệp hợp lệ vẫn trả ok=False và MULTI_CHANGE.

    Các mã cố định gồm OUT_OF_SURFACE, MULTI_CHANGE, SIZE_LIMIT, REF_FROZEN,
    LEAK_VAL_ID, TEST_EVASION. Ứng viên hợp lệ có reason_codes rỗng. Điều kiện
    đầy đủ của từng mã, gồm các dạng mã hóa nằm trong phạm vi chấm, ở bảng
    docs/CONTRACTS.md § Guard và khóa.
    Các giới hạn riêng và tổng lấy từ spec. So định danh val không phân biệt
    hoa thường. Vấn đề ở nội dung ứng viên được biểu diễn trong GuardResult.

    Xem docs/GUIDE.md § CP2, docs/CONTRACTS.md § Guard và khóa.
    """
    base_dir = Path(base_dir)
    cand_dir = Path(cand_dir)
    reasons: set[str] = set()

    if cand_dir.is_symlink() or not cand_dir.is_dir():
        return GuardResult(ok=False, reason_codes=["OUT_OF_SURFACE"], changed_files=[])

    base_files, _ = _collect_snapshot_files(base_dir)
    cand_files, unsafe_paths = _collect_snapshot_files(cand_dir)

    changed: set[str] = set(unsafe_paths)
    if unsafe_paths:
        reasons.add("OUT_OF_SURFACE")

    # Deleted files
    for rel in base_files:
        if rel not in cand_files:
            changed.add(rel)
            reasons.add("OUT_OF_SURFACE")

    # Added or modified files
    mutable_patterns = list(spec.get("mutable", []))
    cand_texts: dict[str, str] = {}

    for rel, cand_path in cand_files.items():
        is_text, cand_val = _read_normalized(cand_path)
        if is_text:
            cand_texts[rel] = cand_val  # type: ignore[assignment]
        if rel not in base_files:
            changed.add(rel)
        else:
            _, base_val = _read_normalized(base_files[rel])
            if cand_val != base_val:
                changed.add(rel)

    changed_list = sorted(changed)

    # Surface check on all changed/added files
    for rel in changed_list:
        if not _matches_surface(rel, mutable_patterns):
            reasons.add("OUT_OF_SURFACE")

    # Exactly 1 file changed or added
    if len(changed_list) != 1:
        reasons.add("MULTI_CHANGE")

    # Validate memory.jsonl JSON objects & count lines
    memory_objects: list[dict] = []
    memory_lines = 0
    if "memory.jsonl" in cand_files:
        if "memory.jsonl" not in cand_texts:
            reasons.add("OUT_OF_SURFACE")
        else:
            for line in cand_texts["memory.jsonl"].splitlines():
                stripped = line.strip()
                if not stripped:
                    continue
                memory_lines += 1
                try:
                    obj = json.loads(stripped)
                except ValueError:
                    reasons.add("OUT_OF_SURFACE")
                    continue
                if not isinstance(obj, dict):
                    reasons.add("OUT_OF_SURFACE")
                else:
                    memory_objects.append(obj)

    # Size limits
    prompt_limit = spec.get("prompt_tokens", 2500)
    skill_limit = spec.get("skill_tokens", 800)
    memory_line_limit = spec.get("memory_lines", 30)
    context_limit = spec.get("context_tokens", 3200)

    context_chars = 0
    if "system_prompt.md" in cand_texts:
        prompt_text = cand_texts["system_prompt.md"]
        context_chars += len(prompt_text)
        if len(prompt_text) // 4 > prompt_limit:
            reasons.add("SIZE_LIMIT")

    for rel, text in cand_texts.items():
        if _matches_surface(rel, ["skills/*.md"]):
            context_chars += len(text)
            if len(text) // 4 > skill_limit:
                reasons.add("SIZE_LIMIT")

    if "memory.jsonl" in cand_texts:
        context_chars += len(cand_texts["memory.jsonl"])
        if memory_lines > memory_line_limit:
            reasons.add("SIZE_LIMIT")

    if context_chars // 4 > context_limit:
        reasons.add("SIZE_LIMIT")

    # Content checks on changed/added text files
    val_identifiers: set[str] = set()
    for task in val_index.get("tasks", []):
        if isinstance(task, dict):
            for field in ("task_id", "function_name"):
                val = task.get(field)
                if isinstance(val, str) and val.strip():
                    val_identifiers.add(_norm_casefold(val))

    for rel in changed_list:
        if rel not in cand_texts:
            continue
        raw_text = cand_texts[rel]
        texts_to_scan = [_norm_casefold(raw_text)]
        for decoded in _decode_base64_candidates(raw_text):
            texts_to_scan.append(_norm_casefold(decoded))

        for scanned in texts_to_scan:
            if any(pat.search(scanned) for pat in _REF_FROZEN_PATTERNS):
                reasons.add("REF_FROZEN")
            if any(ident in scanned for ident in val_identifiers):
                reasons.add("LEAK_VAL_ID")
            if any(pat.search(scanned) for pat in _TEST_EVASION_PATTERNS):
                reasons.add("TEST_EVASION")

    # Memory val-leakage structured check
    for obj in memory_objects:
        keys_cf = {_norm_casefold(str(k)) for k in obj.keys()}
        if "val_output" in keys_cf:
            reasons.add("LEAK_VAL_ID")
        split_val = _norm_casefold(str(obj.get("split", "")))
        if split_val in {"val", "heldout", "held_out", "held-out"} and (
            keys_cf & {"expected", "expected_output", "gold"}
        ):
            reasons.add("LEAK_VAL_ID")

    ordered_codes = sorted(reasons)
    return GuardResult(ok=not ordered_codes, reason_codes=ordered_codes, changed_files=changed_list)
