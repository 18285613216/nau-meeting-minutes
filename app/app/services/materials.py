"""会议附加材料：上传、抽文本、列表、删除。

支持格式：txt/md/csv/json/log（纯文本）、docx（python-docx）、pdf（pypdf）。
材料只用于本会议问答，原文存库，不发给模型以外的第三方。
"""
from __future__ import annotations

import hashlib
import io
import pathlib

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Meeting, MeetingMaterial
from app.errors import ApiError

TEXT_SUFFIX = {".txt", ".md", ".markdown", ".csv", ".json", ".log", ".text"}
SUPPORTED = TEXT_SUFFIX | {".docx", ".pdf"}
MAX_CHARS = 200_000


def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _docx_text(data: bytes) -> str:
    from docx import Document

    doc = Document(io.BytesIO(data))
    parts = [p.text for p in doc.paragraphs if p.text.strip()]
    for table in doc.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                parts.append(" | ".join(cells))
    return "\n".join(parts)


def _pdf_text(data: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    return "\n".join((page.extract_text() or "") for page in reader.pages)


def extract_text(filename: str, data: bytes) -> str:
    """按扩展名抽纯文本；不支持的格式给 400，而不是静默吞掉。"""
    suffix = pathlib.Path(filename or "").suffix.lower()
    if suffix not in SUPPORTED:
        raise ApiError("MATERIAL_UNSUPPORTED", f"暂不支持 {suffix or '未知'} 格式，支持 txt/md/csv/docx/pdf", 400)
    if not data:
        raise ApiError("MATERIAL_EMPTY", "文件是空的", 400)
    if suffix in TEXT_SUFFIX:
        text = _decode(data)
    elif suffix == ".docx":
        try:
            text = _docx_text(data)
        except Exception as exc:  # noqa: BLE001
            raise ApiError("MATERIAL_PARSE_FAILED", f"docx 解析失败：{exc}", 400) from exc
    else:
        try:
            text = _pdf_text(data)
        except Exception as exc:  # noqa: BLE001
            raise ApiError("MATERIAL_PARSE_FAILED", f"pdf 解析失败：{exc}", 400) from exc

    text = "\n".join(line.strip() for line in text.splitlines() if line.strip())
    if not text:
        raise ApiError("MATERIAL_EMPTY", "没有从文件里读到文字（扫描版 PDF 需要先 OCR）", 400)
    return text[:MAX_CHARS]


def add_material(db: Session, meeting_id: int, filename: str, data: bytes) -> dict:
    meeting = db.get(Meeting, meeting_id)
    if meeting is None:
        raise ApiError("MEETING_NOT_FOUND", "会议不存在", 404)

    text = extract_text(filename, data)
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    same = db.scalar(select(MeetingMaterial).where(
        MeetingMaterial.meeting_id == meeting_id, MeetingMaterial.content_hash == digest))
    if same is not None:
        return material_dict(same) | {"duplicated": True}

    row = MeetingMaterial(
        meeting_id=meeting_id,
        filename=pathlib.Path(filename or "材料").name[:200],
        content=text,
        content_hash=digest,
        char_count=len(text),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return material_dict(row) | {"duplicated": False}


def material_dict(row: MeetingMaterial) -> dict:
    return {
        "id": row.id,
        "meeting_id": row.meeting_id,
        "filename": row.filename,
        "char_count": row.char_count,
        "preview": row.content[:120],
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def list_materials(db: Session, meeting_id: int) -> list[dict]:
    rows = db.scalars(select(MeetingMaterial).where(MeetingMaterial.meeting_id == meeting_id)
                      .order_by(MeetingMaterial.id)).all()
    return [material_dict(r) for r in rows]


def get_material(db: Session, meeting_id: int, material_id: int) -> MeetingMaterial:
    row = db.get(MeetingMaterial, material_id)
    if row is None or row.meeting_id != meeting_id:
        raise ApiError("MATERIAL_NOT_FOUND", "材料不存在", 404)
    return row


def delete_material(db: Session, meeting_id: int, material_id: int) -> None:
    row = get_material(db, meeting_id, material_id)
    db.delete(row)
    db.commit()
