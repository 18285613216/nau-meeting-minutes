"""会议接口：新建 / 列表 / 详情 / 分析 / 条目原文。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile
from fastapi.responses import FileResponse
from urllib.parse import quote

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.base import get_db
from app.envelope import ok
from app.errors import ApiError
from app.services import meetings as svc

router = APIRouter(tags=["meetings"])


class MeetingCreate(BaseModel):
    content: str = Field(..., description="会议逐字稿正文")
    title: str = Field("", description="会议名称，留空自动按时间生成")
    meeting_date: str = Field("", description="会议时间原文写法，如 12月1日 15:00")
    participants: list[str] | None = Field(None, description="参会人，留空则按逐字稿自动识别")
    project_id: int | None = Field(None, description="归到哪个项目（T2 多会议）")


class MeetingUpdate(BaseModel):
    title: str | None = Field(None, description="会议名称，不传表示本次不改")
    meeting_date: str | None = Field(None, description="会议时间")
    participants: list[str] | None = Field(None, description="参会人列表")


@router.post("/meetings", status_code=201, summary="新建会议（自动切句入库）")
def create_meeting(payload: MeetingCreate, db: Session = Depends(get_db)):
    meeting = svc.create_meeting(
        db,
        content=payload.content,
        title=payload.title,
        meeting_date=payload.meeting_date,
        project_id=payload.project_id,
        participants=payload.participants,
    )
    return ok(
        {
            "id": meeting.id,
            "title": meeting.title,
            "meeting_date": meeting.meeting_date,
            "participants": meeting.participants or [],
        },
        message="会议已创建，可以开始整理",
    )


@router.post("/meetings/prefill", summary="粘贴逐字稿后猜会议名称/时间/参会人（只填表单，不建会议）")
def prefill(payload: MeetingCreate, db: Session = Depends(get_db)):
    return ok(svc.prefill_meeting(payload.content))


@router.get("/meetings", summary="会议列表")
def list_meetings(
    q: str = Query("", description="按名称搜索"),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    return ok(svc.list_meetings(db, q=q, limit=limit, offset=offset))


@router.patch("/meetings/{meeting_id}", summary="改会议信息（名称 / 时间 / 参会人）")
def update_meeting(meeting_id: int, payload: MeetingUpdate, db: Session = Depends(get_db)):
    return ok(
        svc.update_meeting(
            db,
            meeting_id,
            title=payload.title,
            meeting_date=payload.meeting_date,
            participants=payload.participants,
        ),
        message="会议信息已更新",
    )


@router.delete("/meetings/{meeting_id}", summary="删除会议（软删除，列表和详情不再出现）")
def delete_meeting(meeting_id: int, db: Session = Depends(get_db)):
    return ok(svc.delete_meeting(db, meeting_id), message="会议已删除")


@router.get("/meetings/{meeting_id}", summary="会议详情（含逐字稿、分句、纪要、条目）")
def get_meeting(meeting_id: int, db: Session = Depends(get_db)):
    return ok(svc.get_detail(db, meeting_id))


@router.post("/meetings/{meeting_id}/analyze", summary="整理会议（模型 + 逐条溯源校验）")
def analyze(meeting_id: int, force: bool = Query(False, description="true=忽略缓存重新分析"), db: Session = Depends(get_db)):
    data = svc.analyze_meeting(db, meeting_id, force=force)
    return ok(data, message="整理完成" + ("（mock 规则引擎，未接真实模型）" if data["analysis"]["is_mock"] else ""))


class SummaryUpdate(BaseModel):
    summary: str = Field("", description="人工修改后的会议摘要")


@router.patch("/meetings/{meeting_id}/summary", summary="改摘要（人工编辑）")
def update_summary(meeting_id: int, payload: SummaryUpdate, db: Session = Depends(get_db)):
    return ok(svc.update_summary(db, meeting_id, payload.summary), message="摘要已更新")


@router.post("/meetings/{meeting_id}/save", summary="保存整理结果（清掉未保存标记）")
def save_minutes(meeting_id: int, db: Session = Depends(get_db)):
    return ok(svc.save_minutes(db, meeting_id), message="已保存")


@router.get("/meetings/{meeting_id}/export", summary="导出 Markdown（只导已保存内容）")
def export_minutes(meeting_id: int, db: Session = Depends(get_db)):
    filename, body = svc.export_markdown(db, meeting_id)
    quoted = quote(filename)
    return Response(
        content=body,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename=minutes.md; filename*=UTF-8''{quoted}"},
    )


@router.get("/meetings/{meeting_id}/minutes", summary="只取纪要头 + 条目")
def get_minutes(meeting_id: int, db: Session = Depends(get_db)):
    detail = svc.get_detail(db, meeting_id)
    return ok({k: detail[k] for k in ("meeting", "analysis", "minutes", "items", "items_flat")})


@router.get("/meetings/{meeting_id}/history", summary="这场会议的手动修改/删除记录")
def get_history(meeting_id: int, db: Session = Depends(get_db)):
    return ok({"items": svc.list_history(db, meeting_id)})


@router.delete("/history/{history_id}", summary="删掉一条历史记录")
def remove_history(history_id: int, db: Session = Depends(get_db)):
    return ok(svc.delete_history(db, history_id))


@router.get("/meetings/{meeting_id}/transcripts/{transcript_id}",
             summary="取一条逐字稿（校对界面用：修正文本 + ASR 原文）")
def transcript_detail(meeting_id: int, transcript_id: int, db: Session = Depends(get_db)):
    return ok(svc.get_transcript(db, meeting_id, transcript_id))


class TranscriptCorrect(BaseModel):
    content: str
    confirm: bool = False


@router.patch("/meetings/{meeting_id}/transcripts/{transcript_id}",
              summary="人工校对逐字稿（保存修正文本，原 ASR 结果留底）")
def correct_transcript(meeting_id: int, transcript_id: int, body: TranscriptCorrect,
                       db: Session = Depends(get_db)):
    return ok(svc.correct_transcript(db, meeting_id, transcript_id, body.content, body.confirm))


@router.post("/meetings/{meeting_id}/audio", status_code=201, summary="上传录音并转写（保存音频 + 生成新版逐字稿）")
def upload_audio(meeting_id: int, file: UploadFile = File(...), language: str = Query("zh"),
                 speakers: int | None = Query(None, ge=1, le=8),
                 db: Session = Depends(get_db)):
    data = file.file.read(svc.AUDIO_MAX_BYTES + 1)
    if len(data) > svc.AUDIO_MAX_BYTES:
        raise ApiError("AUDIO_TOO_LARGE", "音频超过 25MB，请压缩或只上传片段", 413)
    return ok(svc.attach_audio(db, meeting_id, file.filename or "audio", data, language=language, speakers=speakers))


@router.get("/meetings/{meeting_id}/audio", summary="会议音频列表（详情页播放）")
def list_audio(meeting_id: int, db: Session = Depends(get_db)):
    return ok(svc.list_audio(db, meeting_id))


@router.get("/meetings/{meeting_id}/audio/{audio_id}/file", summary="播放/下载会议音频")
def audio_file(meeting_id: int, audio_id: int, download: bool = Query(False, description="true 则按附件下载"),
               db: Session = Depends(get_db)):
    path, filename = svc.audio_file(db, meeting_id, audio_id)
    return FileResponse(
        path,
        media_type="application/octet-stream",
        filename=filename,
        content_disposition_type="attachment" if download else "inline",
    )


@router.get("/meetings/{meeting_id}/transcripts", summary="逐字稿版本列表（第 1 版手打 / 第 2 版语音 …）")
def transcripts(meeting_id: int, db: Session = Depends(get_db)):
    return ok(svc.list_transcripts(db, meeting_id))
