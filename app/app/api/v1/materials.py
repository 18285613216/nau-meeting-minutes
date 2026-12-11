"""材料接口：上传、列表、删除。上传只收文本/Office/PDF，抽不出文字直接报错。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, UploadFile
from sqlalchemy.orm import Session

from app.db.base import get_db
from app.envelope import ok
from app.services import materials as svc

router = APIRouter(tags=["materials"])


@router.post("/meetings/{meeting_id}/materials", status_code=201, summary="上传会议材料")
async def upload(meeting_id: int, file: UploadFile = File(...), db: Session = Depends(get_db)):
    data = await file.read()
    row = svc.add_material(db, meeting_id, file.filename or "材料", data)
    return ok(row, message="材料已保存" if not row.get("duplicated") else "同一份材料已经传过了")


@router.get("/meetings/{meeting_id}/materials", summary="材料列表")
def list_all(meeting_id: int, db: Session = Depends(get_db)):
    return ok({"items": svc.list_materials(db, meeting_id)})


@router.get("/meetings/{meeting_id}/materials/{material_id}", summary="材料全文")
def detail(meeting_id: int, material_id: int, db: Session = Depends(get_db)):
    row = svc.get_material(db, meeting_id, material_id)
    return ok({"id": row.id, "filename": row.filename, "content": row.content,
               "char_count": row.char_count})


@router.delete("/meetings/{meeting_id}/materials/{material_id}", summary="删除材料")
def remove(meeting_id: int, material_id: int, db: Session = Depends(get_db)):
    svc.delete_material(db, meeting_id, material_id)
    return ok({"deleted": material_id})
