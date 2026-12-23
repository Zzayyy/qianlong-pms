"""原始需求禅道图片 / 附件补齐（只处理既有 REQ-ZT* 记录，可重复执行）。

- 禅道 `ql_sale_story_ext.content` 里的内嵌图片（/zentao/file-read-{id}.png、{id}.png）
  若在 `zt_file` 仍可查到，则迁入 PMS `t_sys_file`（bucket=zentao 代理下载）并挂到
  `t_crm_requirement_file`，同时把正文 `[图片]` 依次替换为 `<img data-file-id="...">`；
- 禅道 `zt_file` 中 `objectType='salerstory'` 的附件全部迁入需求附件；
- 源图片已丢失的保留 `[图片]` 占位，不覆盖需求的其它字段。
"""

from __future__ import annotations

import html as html_module
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from migrate_zentao import (  # noqa: E402
    connect,
    dt,
    load_env,
    load_source_env,
    text,
    zentao_attachment_mime,
    zentao_external_url,
)
from pms.common.snowflake import next_id  # noqa: E402

_IMG_TAG_RE = re.compile(r"<img\b[^>]*>", re.IGNORECASE)
_IMG_SRC_RE = re.compile(r"""src\s*=\s*["']([^"']+)["']""", re.IGNORECASE)
_PLACEHOLDER_FILE_RE = re.compile(r"^\{(\d+)(?:\.[^}]*)?\}$")
_IMG_EXT = {"png", "jpg", "jpeg", "gif", "webp", "bmp"}


def _image_ids(content: str) -> list[int]:
    """按出现顺序取禅道正文内嵌图片的 zt_file.id；本地 file:// 等无法映射的记 0。"""
    result: list[int] = []
    for tag in _IMG_TAG_RE.findall(content or ""):
        src_match = _IMG_SRC_RE.search(tag)
        if not src_match:
            result.append(0)
            continue
        src = src_match.group(1).strip()
        placeholder = _PLACEHOLDER_FILE_RE.match(src)
        if placeholder:
            result.append(int(placeholder.group(1)))
            continue
        marker = re.search(r"file-read-(\d+)", src)
        if marker:
            result.append(int(marker.group(1)))
            continue
        result.append(0)
    return result


def _rich_text(current: str, ref_ids: list[int], pms_ids: list[int]) -> str:
    """把纯文本正文中的 `[图片]` 按顺序换成内嵌图 HTML，并转成段落 HTML。"""
    if "<img" in current.lower():
        return current
    parts = current.split("[图片]")
    # 文本片段 -> 转义后保留换行；图片占位 -> 有映射写 img，否则保留占位文字
    pieces: list[str] = []
    for index, piece in enumerate(parts):
        pieces.append(html_module.escape(piece).replace("\n", "<br>"))
        if index < len(parts) - 1:
            pms_id = pms_ids[index] if index < len(pms_ids) else 0
            if pms_id:
                pieces.append(f'<img data-file-id="{pms_id}">')
            else:
                pieces.append("[图片]")
    merged = "".join(pieces)
    blocks = [item.strip() for item in re.split(r"(?:<br>\s*){2,}", merged) if item.strip()]
    return "".join(f"<p>{block}</p>" for block in blocks)


def main() -> None:
    target_env = load_env(ROOT / ".env")
    source_env = load_source_env()
    source = connect(
        source_env,
        host_key="MYSQL_HOST",
        port_key="MYSQL_PORT",
        user_key="MYSQL_USER",
        password_key="MYSQL_PASSWORD",
        db_key="MYSQL_DATABASE",
    )
    target = connect(target_env)
    source.autocommit(True)
    now = datetime.now().replace(microsecond=0)

    with source.cursor() as cur:
        cur.execute("SELECT id, content FROM ql_sale_story_ext")
        ext_by_id = {int(r["id"]): text(r["content"]) for r in cur.fetchall()}
        cur.execute(
            """SELECT id, pathname, title, extension, size, objectType, objectID,
                      addedBy, addedDate
               FROM zt_file WHERE deleted='0' AND objectType='salerstory' ORDER BY id"""
        )
        saler_files = cur.fetchall()
        ref_ids: set[int] = set()
        for content in ext_by_id.values():
            ref_ids.update(item for item in _image_ids(content) if item)
        cur.execute(
            """SELECT id, pathname, title, extension, size, objectType, objectID,
                      addedBy, addedDate
               FROM zt_file WHERE deleted='0' AND id IN (%s)"""
            % ",".join(["%s"] * len(ref_ids)),
            sorted(ref_ids),
        ) if ref_ids else None
        ref_files = {int(r["id"]): r for r in cur.fetchall()} if ref_ids else {}

    with target.cursor() as cur:
        cur.execute("SELECT id, username FROM t_sys_user")
        user_ids = {str(r["username"]): int(r["id"]) for r in cur.fetchall()}
        cur.execute(
            "SELECT id, req_code, requirement FROM t_crm_requirement "
            "WHERE deleted=0 AND req_code LIKE 'REQ-ZT%%'"
        )
        requirements = cur.fetchall()

    def creator_id(account: object) -> int:
        return int(user_ids.get(str(account or "").strip(), 0) or 0)

    def file_name_of(row: dict[str, object]) -> str:
        pathname = text(row.get("pathname")).strip()
        fallback = pathname.rsplit("/", 1)[-1] if pathname else "file"
        name = text(row.get("title")).strip() or fallback
        ext = text(row.get("extension")).strip().lower().lstrip(".")
        if ext and "." not in name:
            name = f"{name}.{ext}"
        return name[:256]

    def ensure_file(row: dict[str, object], req_id: int) -> tuple[int, str, int, int, datetime]:
        """确保 t_sys_file 有对应的禅道代理文件记录，返回 PMS 文件 ID 与展示信息。"""
        zt_id = int(row["id"])
        pathname = text(row.get("pathname")).strip().lstrip("/")
        url = zentao_external_url(pathname)
        name = file_name_of(row)
        size = int(row.get("size") or 0)
        ext = text(row.get("extension")).strip().lower().lstrip(".")
        mime = zentao_attachment_mime(ext, name)
        creator = creator_id(row.get("addedBy"))
        created_at = dt(row.get("addedDate")) or now
        with target.cursor() as cur:
            cur.execute(
                "SELECT id FROM t_sys_file WHERE bucket='zentao' AND storage_path=%s AND deleted=0 LIMIT 1",
                (url,),
            )
            hit = cur.fetchone()
            if hit:
                file_id = int(hit["id"])
            else:
                file_id = int(next_id())
                cur.execute(
                    """INSERT INTO t_sys_file
                       (id, file_key, origin_name, storage_path, size, mime, bucket,
                        biz_type, biz_id, create_by, create_time, update_by, update_time,
                        deleted, tenant_id)
                       VALUES (%s,%s,%s,%s,%s,%s,'zentao','REQUIREMENT',%s,%s,%s,%s,%s,0,1)""",
                    (
                        file_id,
                        pathname[:128],
                        name,
                        url,
                        size,
                        mime,
                        req_id,
                        creator,
                        created_at,
                        creator,
                        created_at,
                    ),
                )
            cur.execute(
                "SELECT id FROM t_crm_requirement_file "
                "WHERE requirement_id=%s AND file_id=%s AND deleted=0 LIMIT 1",
                (req_id, file_id),
            )
            if not cur.fetchone():
                cur.execute(
                    """INSERT INTO t_crm_requirement_file
                       (id, requirement_id, file_id, file_name, size,
                        create_by, create_time, update_by, update_time, deleted, tenant_id)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,0,1)""",
                    (
                        int(next_id()),
                        req_id,
                        file_id,
                        name,
                        size,
                        creator,
                        created_at,
                        creator,
                        created_at,
                    ),
                )
        return file_id, name, size, zt_id, created_at

    files_added = 0
    links_added = 0
    text_updated = 0
    saler_by_story: dict[int, list[dict[str, object]]] = {}
    for row in saler_files:
        saler_by_story.setdefault(int(row.get("objectID") or 0), []).append(row)

    with target.cursor() as cur:
        for req in requirements:
            code = str(req["req_code"])
            try:
                old_id = int(code[len("REQ-ZT") :])
            except ValueError:
                continue
            req_id = int(req["id"])
            # 先确认旧附件 / 旧文件数量，用于统计
            cur.execute(
                "SELECT COUNT(*) c FROM t_crm_requirement_file WHERE requirement_id=%s AND deleted=0",
                (req_id,),
            )
            before_links = int(cur.fetchone()["c"])
            # 1) 需求附件（salerstory），并记住其中可用的图片附件用于正文兜底
            saler_image_ids: list[int] = []
            for file_row in saler_by_story.get(old_id, []):
                ext = text(file_row.get("extension")).strip().lower().lstrip(".")
                size = int(file_row.get("size") or 0)
                # 禅道旧图片里混有 342 字节的失效 HTML 占位，跳过避免挂成坏附件
                if ext in _IMG_EXT and size <= 1024:
                    continue
                pms_id, _name, _size, _zt_id, _created = ensure_file(file_row, req_id)
                if ext in _IMG_EXT:
                    saler_image_ids.append(pms_id)
            # 2) 正文内嵌图片
            image_ids = _image_ids(ext_by_id.get(old_id, ""))
            pms_ids: list[int] = []
            for zt_id in image_ids:
                row = ref_files.get(zt_id) if zt_id else None
                if not row:
                    pms_ids.append(0)
                    continue
                pms_id, *_ = ensure_file(row, req_id)
                pms_ids.append(pms_id)
            current = str(req["requirement"] or "")
            marker_count = current.count("[图片]")
            if marker_count:
                filled = list(pms_ids[:marker_count])
                filled += [0] * (marker_count - len(filled))
                fallback_iter = iter(saler_image_ids)
                for index in range(marker_count):
                    if not filled[index]:
                        filled[index] = next(fallback_iter, 0)
                if any(filled):
                    new_text = _rich_text(current, image_ids, filled)
                    if new_text != current:
                        cur.execute(
                            "UPDATE t_crm_requirement SET requirement=%s, update_time=%s WHERE id=%s",
                            (new_text, now, req_id),
                        )
                        text_updated += 1
            cur.execute(
                "SELECT COUNT(*) c FROM t_crm_requirement_file WHERE requirement_id=%s AND deleted=0",
                (req_id,),
            )
            after_links = int(cur.fetchone()["c"])
            if after_links > before_links:
                links_added += after_links - before_links
            files_added += 1 if after_links else 0
    target.commit()
    print(
        f"原始需求处理 {len(requirements)} 条：新增附件关联 {links_added} 条，"
        f"正文改写为富文本 {text_updated} 条",
        flush=True,
    )
    source.close()
    target.close()


if __name__ == "__main__":
    main()
