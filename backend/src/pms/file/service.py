"""文件与项目文档服务：落库（`t_sys_file` + `t_prj_attachment`）、列表、删除。"""

from __future__ import annotations

from collections.abc import AsyncIterator
import mimetypes
from pathlib import Path
from typing import Final
from urllib.parse import quote

import httpx
from fastapi import UploadFile
from fastapi.responses import FileResponse, Response, StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from pms.common.exceptions import BizRuleError, ForbiddenError, NotFoundError
from pms.core.context import AuthContext
from pms.file.storage import StoredFile, resolve_storage_path, save_upload
from pms.org.models import SysUser
from pms.project import service as project_service
from pms.project.models import PrjAttachment, PrjMilestone, PrjStage, PrjTask
from pms.system.models import SysFile

BIZ_TYPES: Final[frozenset[str]] = frozenset(
    # OTHER：不属于任何节点/任务的散装资料（合同扫描件、会议纪要等）
    # ISSUE：问题跟踪的附件/截图，biz_id 为问题 ID
    {"PROJECT", "STAGE", "MILESTONE", "TASK", "CHANGE", "ISSUE", "OTHER"}
)


async def create_attachment(
    session: AsyncSession,
    context: AuthContext,
    *,
    upload: UploadFile,
    project_id: int,
    biz_type: str = "PROJECT",
    biz_id: int = 0,
) -> dict[str, object]:
    """保存上传文件并写入附件关联，返回附件出参。"""
    kind = (biz_type or "PROJECT").upper()
    if kind not in BIZ_TYPES:
        raise BizRuleError(f"不支持的文档归属类型：{kind}")
    label = await _ensure_biz_owner(session, project_id, kind, biz_id)
    # 产品级问题（只挂产品、没有项目）也允许传附件/截图：
    # 磁盘目录用「无项目」占位，附件归属仍靠 biz_type + biz_id 精确锁定
    project_code = ""
    if project_id > 0:
        project_code = (await project_service.get_project(session, project_id)).project_code

    stored: StoredFile = await save_upload(
        upload,
        project_id,
        project_code=project_code or "无项目",
        biz_type=kind,
        biz_label=label,
    )
    file = SysFile(
        file_key=stored.file_key,
        origin_name=stored.origin_name,
        storage_path=stored.storage_path,
        size=stored.size,
        mime=stored.mime,
        bucket="local",
        biz_type=kind,
        biz_id=biz_id,
        create_by=context.user_id,
    )
    session.add(file)
    await session.flush()
    await session.refresh(file)  # 取回 server_default 生成的 create_time

    attachment = PrjAttachment(
        project_id=project_id,
        biz_type=kind,
        biz_id=biz_id,
        file_id=file.id,
        file_name=stored.origin_name,
        size=stored.size,
        create_by=context.user_id,
    )
    session.add(attachment)
    await session.flush()
    return _attachment_out(attachment, file, context.real_name)


async def _ensure_biz_owner(
    session: AsyncSession, project_id: int, biz_type: str, biz_id: int
) -> str:
    """校验节点/任务归属当前项目，返回用于磁盘分目录的节点名（无则空串）。"""
    if biz_type in {"PROJECT", "OTHER"}:
        # 项目级与「其他」不绑定节点，无需再校验归属
        return ""
    if biz_id <= 0:
        raise BizRuleError("请选择文档所属节点")
    if biz_type == "STAGE":
        stage = await session.get(PrjStage, biz_id)
        if stage is None or stage.deleted or stage.project_id != project_id:
            raise NotFoundError("阶段不存在")
        return stage.stage_name
    if biz_type == "MILESTONE":
        milestone = await session.get(PrjMilestone, biz_id)
        if milestone is None or milestone.deleted or milestone.project_id != project_id:
            raise NotFoundError("里程碑不存在")
        return milestone.milestone_name
    if biz_type == "TASK":
        task = await session.get(PrjTask, biz_id)
        if task is None or task.deleted or task.project_id != project_id:
            raise NotFoundError("任务不存在")
        return task.task_code or task.task_name
    if biz_type == "ISSUE":
        from pms.issue.models import IssIssue

        issue = await session.get(IssIssue, biz_id)
        if issue is None or issue.deleted or issue.project_id != project_id:
            raise NotFoundError("问题不存在")
        return issue.issue_no
    return ""


async def list_attachments(
    session: AsyncSession,
    project_id: int,
    *,
    biz_type: str = "",
    biz_id: int = 0,
) -> list[dict[str, object]]:
    """项目文档列表（含上传人姓名与时间）。"""
    stmt = (
        select(PrjAttachment, SysFile)
        .join(SysFile, SysFile.id == PrjAttachment.file_id)
        .where(PrjAttachment.project_id == project_id, PrjAttachment.deleted == 0)
        .order_by(PrjAttachment.id.desc())
    )
    if biz_type:
        stmt = stmt.where(PrjAttachment.biz_type == biz_type.upper())
    if biz_id:
        stmt = stmt.where(PrjAttachment.biz_id == biz_id)
    rows = (await session.execute(stmt)).all()
    uploader_ids = {file.create_by for _, file in rows if file.create_by}
    names = await _user_names(session, uploader_ids)
    return [
        _attachment_out(attachment, file, names.get(file.create_by or 0, ""))
        for attachment, file in rows
    ]


async def _user_names(session: AsyncSession, user_ids: set[int]) -> dict[int, str]:
    """批量取姓名。"""
    if not user_ids:
        return {}
    rows = await session.execute(
        select(SysUser.id, SysUser.real_name).where(SysUser.id.in_(user_ids))
    )
    return {row[0]: row[1] for row in rows.all()}


def _attachment_out(
    attachment: PrjAttachment, file: SysFile, uploader: str = ""
) -> dict[str, object]:
    """附件出参。"""
    return {
        "id": attachment.id,
        "fileId": attachment.file_id,
        "fileName": attachment.file_name,
        "size": int(attachment.size),
        "mime": file.mime,
        "bizType": attachment.biz_type,
        "bizId": attachment.biz_id,
        "uploader": uploader,
        "uploadTime": file.create_time.isoformat(sep=" ", timespec="seconds")
        if file.create_time
        else "",
    }


async def get_file(session: AsyncSession, file_id: int) -> SysFile:
    """取文件记录（含软删校验）。"""
    file = await session.get(SysFile, file_id)
    if file is None or file.deleted:
        raise NotFoundError("文件不存在")
    return file


async def get_attachment(session: AsyncSession, file_id: int) -> PrjAttachment | None:
    """取文件对应的项目附件关联。"""
    stmt = select(PrjAttachment).where(
        PrjAttachment.file_id == file_id, PrjAttachment.deleted == 0
    )
    return (await session.execute(stmt)).scalars().first()


async def file_location(session: AsyncSession, file_id: int) -> tuple[SysFile, Path]:
    """返回文件记录与磁盘路径（下载前校验存在性）。"""
    file = await get_file(session, file_id)
    path = resolve_storage_path(file.storage_path)
    if not path.is_file():
        raise NotFoundError("文件已丢失，请联系管理员")
    return file, path


#: 禅道迁移附件：不落本地磁盘，下载时按 storage_path 记录的匿名地址实时读取
ZENTAO_BUCKET: Final[str] = "zentao"

#: 复用一个长连接池，避免每次下载都重新建连；超时给足大文件下载
_remote_client: httpx.AsyncClient | None = None


def _remote_http_client() -> httpx.AsyncClient:
    """懒加载全局远端文件客户端（连接复用）。"""
    global _remote_client
    if _remote_client is None or _remote_client.is_closed:
        _remote_client = httpx.AsyncClient(
            timeout=httpx.Timeout(60.0, connect=10.0),
            follow_redirects=True,
            limits=httpx.Limits(max_connections=64, max_keepalive_connections=24),
        )
    return _remote_client


def _guess_mime(file: SysFile) -> str:
    """优先使用入库时记录的 MIME，缺失时按原文件名兜底推断。"""
    if file.mime:
        return file.mime
    guessed, _ = mimetypes.guess_type(file.origin_name or file.storage_path or "")
    return guessed or "application/octet-stream"


async def _open_remote_stream(file: SysFile) -> AsyncIterator[bytes]:
    """打开禅道匿名文件流；响应头缺类型/空白页按远端文件失效处理。"""
    url = str(file.storage_path or "").strip()
    if not url.startswith(("http://", "https://")):
        raise NotFoundError("外部文件地址无效")
    client = _remote_http_client()
    try:
        response = await client.send(client.build_request("GET", url), stream=True)
    except httpx.HTTPError as exc:
        raise NotFoundError("远端文件读取失败，请稍后重试") from exc

    content_type = response.headers.get("content-type", "").lower()
    content_length = response.headers.get("content-length", "")
    # 禅道旧文件缺失时会返回 HTTP 200 + 1 字节空白 HTML，需要按失效处理
    if (
        response.status_code != 200
        or content_length == "0"
        or (content_length == "1" and content_type.startswith("text/html"))
    ):
        await response.aclose()
        raise NotFoundError("远端文件不存在或已失效")

    async def chunks() -> AsyncIterator[bytes]:
        try:
            async for chunk in response.aiter_bytes():
                if chunk:
                    yield chunk
        finally:
            await response.aclose()

    return chunks()


async def download_response(session: AsyncSession, file_id: int) -> Response:
    """按文件来源返回下载响应：本地文件走 FileResponse，禅道附件流式代理转发。

    代理时用 PMS 记录的原始文件名与 MIME 补齐响应头，避免浏览器把
    xlsx/docx 识别成 zip 或因 URL 无扩展名而丢失文件名；流式转发不把
    整个文件读进后端内存，减少大附件等待。
    """
    file = await get_file(session, file_id)
    if file.bucket == ZENTAO_BUCKET:
        chunks = await _open_remote_stream(file)
        quoted = quote(file.origin_name or "file", safe="")
        return StreamingResponse(
            chunks,
            media_type=_guess_mime(file),
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quoted}"},
        )
    path = resolve_storage_path(file.storage_path)
    if not path.is_file():
        raise NotFoundError("文件已丢失，请联系管理员")
    return FileResponse(path, filename=file.origin_name, media_type=_guess_mime(file))


async def delete_file(
    session: AsyncSession, file_id: int, context: AuthContext
) -> None:
    """删除文档：上传人本人或具备 `project:doc:manage` 的管理者。"""
    file = await get_file(session, file_id)
    attachment = await get_attachment(session, file_id)
    is_owner = file.create_by == context.user_id
    if not is_owner and not context.has_permission("project:doc:manage"):
        raise ForbiddenError("仅上传人本人或文档管理员可删除")
    file.deleted = 1
    file.update_by = context.user_id
    if attachment is not None:
        attachment.deleted = 1
        attachment.update_by = context.user_id
    await session.flush()


async def project_of_file(session: AsyncSession, file_id: int) -> int:
    """文件所属项目 ID（无关联返回 0）。"""
    attachment = await get_attachment(session, file_id)
    return attachment.project_id if attachment is not None else 0


async def stage_doc_count(session: AsyncSession, project_id: int, stage_id: int) -> int:
    """某阶段的文档数量（阶段完成校验用）。"""
    return await project_service.count_attachments(
        session, project_id, biz_type="STAGE", biz_id=stage_id
    )
