"""禅道 -> PMS 数据迁移脚本（只读禅道库，清空并重建 PMS 业务数据）。

迁移范围：
- 部门（在 PMS 现有根节点「总公司」下追加禅道部门树；上海/成都-客服部按岗位拆分为测试/运维/交付三个部门）
- 用户：保留 PMS 现有账号；新增禅道正常用户（启用）及历史引用账号（禁用）；
  按禅道用户组映射 PMS 角色，未匹配到角色的归入 STAFF；
  「集团管理」部门人员（含董事长 zhujm）默认只授公司领导(EXEC) 角色，
  不再按用户组叠加 PMO / 部门领导 / 项目经理等角色
- 产品：全部 zt_product（含已删除，状态置为 INACTIVE）
- 项目：zt_project type='project'（含历史关闭），program 跳过
- 阶段：zt_project type in ('sprint','stage')
- 项目成员：zt_team 中 project/execution 成员，角色归一化
- 任务：zt_task 未删除且所属项目迁移成功（跳过 50 条孤立任务）
- 工时：zt_effort 有效记录（1990 年后、hours>0、任务有效），taskestimate 不迁
- 问题：zt_bug 未删除，active -> OPEN，resolved/closed -> CLOSED(FIXED)，并迁移 zt_action 历史
- 附件：zt_file 中 bug / story（生产问题）/ task 附件只迁元数据到 t_sys_file + t_prj_attachment，
  文件内容不落盘，由 PMS 后端代理禅道匿名链接下载；问题描述里的禅道图片引用改写为 PMS data-file-id
- 原始需求：ql_sale_story（未删除）+ ql_sale_story_ext 正文，状态映射到 OPEN/EVALUATING/PROJECT/CLOSED；
  正文内嵌图片按 zt_file 映射写入 data-file-id，salerstory 附件与引用图迁入 t_crm_requirement_file
- 不迁：zt_story（仅 type='requirement' 作为生产问题迁移）、zt_issue（空）、附件文件本体、测试/构建/发布

运行前自动校验 sql/qloffice.sql 备份存在；仅连接只读禅道账号执行 SELECT。
"""

from __future__ import annotations

import html as html_module
import json
import mimetypes
import re
import sys
import time as time_module
from collections import defaultdict
from datetime import date, datetime, time
from decimal import Decimal
from pathlib import Path
from urllib.parse import quote

import pymysql

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from pms.common.snowflake import next_id  # noqa: E402
from pms.core.security import hash_password  # noqa: E402
from pms.project.progress import plan_stage_progress  # noqa: E402
from pms.system.seed import DEFAULT_PASSWORD  # noqa: E402

BACKUP_FILE = ROOT.parent / "sql" / "qloffice.sql"
BATCH = 1000
#: 禅道匿名附件路由（不带扩展名访问，带扩展名会被禅道应用拦截返回空白页）
ZENTAO_UPLOAD_BASE = "http://ctd1.cdqianlong.net:8443/zentao/data/upload/1/"
_ZENTAO_EXT_MIME = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "gif": "image/gif",
    "webp": "image/webp",
    "bmp": "image/bmp",
    "pdf": "application/pdf",
    "doc": "application/msword",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xls": "application/vnd.ms-excel",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "ppt": "application/vnd.ms-powerpoint",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "zip": "application/zip",
    "rar": "application/vnd.rar",
    "7z": "application/x-7z-compressed",
    "txt": "text/plain",
    "csv": "text/csv",
    "mp4": "video/mp4",
    "mp3": "audio/mpeg",
}


def zentao_attachment_mime(extension: str, filename: str) -> str:
    """按扩展名推断附件 MIME，缺失时用系统类型表兜底。"""
    ext = (extension or "").strip().lower().lstrip(".")
    if ext in _ZENTAO_EXT_MIME:
        return _ZENTAO_EXT_MIME[ext]
    guessed, _ = mimetypes.guess_type(filename or f"file.{ext}")
    return guessed or "application/octet-stream"


def zentao_external_url(pathname: str) -> str:
    """把 zt_file.pathname 转成匿名可访问的无扩展名 URL。"""
    clean = str(pathname or "").strip().lstrip("/")
    head, sep, base = clean.rpartition("/")
    stem = base.rsplit(".", 1)[0] if "." in base else base
    relative = f"{head}/{stem}" if sep else stem
    return ZENTAO_UPLOAD_BASE + quote(relative, safe="/")

# 原「客服部」按成员岗位拆分为测试 / 运维 / 交付三个平级部门：
# (分类, 部门编码, 部门名称, 排序)；分类顺序 TEST -> OPS -> IMPL 也对应归类优先级
SPLIT_DEPTS = {
    "上海-客服部": [
        ("TEST", "SH_TEST", "上海-测试部", 2),
        ("OPS", "SH_OPS", "上海-运维部", 3),
        ("IMPL", "SH_DELIVERY", "上海-交付部", 4),
    ],
    "成都-客服部": [
        ("TEST", "CD_TEST", "成都-测试部", 1),
        ("OPS", "CD_OPS", "成都-运维部", 2),
        ("IMPL", "CD_DELIVERY", "成都-交付部", 3),
    ],
}
SPLIT_DEPT_CODES = tuple(
    code for depts in SPLIT_DEPTS.values() for _cat, code, _name, _sort in depts
)

CLEAR_TABLES = [
    "t_chg_approval",
    "t_chg_impact",
    "t_chg_item",
    "t_chg_request",
    "t_chg_schedule",
    "t_crm_contact",
    "t_crm_customer",
    "t_crm_customer_product",
    "t_crm_follow",
    "t_crm_opportunity",
    "t_crm_requirement",
    "t_crm_requirement_file",
    "t_crm_product",
    "t_iss_issue",
    "t_iss_issue_log",
    "t_iss_overdue_mail",
    "t_prj_alert_mute",
    "t_prj_approval_log",
    "t_prj_attachment",
    "t_prj_baseline",
    "t_prj_director",
    "t_prj_member",
    "t_prj_milestone",
    "t_prj_product",
    "t_prj_project",
    "t_prj_requirement",
    "t_prj_risk",
    "t_prj_stage",
    "t_prj_stage_member",
    "t_prj_task",
    "t_st_project_daily",
    "t_st_worklog_daily",
    "t_wl_comment",
    "t_wl_item",
    "t_wl_reminder",
    "t_wl_worklog",
    "t_wk_weekly",
    "t_sys_file",
    "t_sys_notice",
    "t_sys_mail_log",
    "t_prj_task",
]


def load_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if not text or text.startswith("#") or "=" not in text:
            continue
        key, value = text.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def load_source_env() -> dict[str, str]:
    mcp_path = Path.home() / ".codebuddy" / "mcp.json"
    data = json.loads(mcp_path.read_text(encoding="utf-8"))
    return dict(data["mcpServers"]["mysql_chandao"]["env"])


def connect(cfg: dict[str, str], *, host_key="DB_HOST", port_key="DB_PORT", user_key="DB_USER",
            password_key="DB_PASSWORD", db_key="DB_NAME", dictionary=True, cursor=None):
    kwargs = dict(
        host=cfg[host_key],
        port=int(cfg[port_key]),
        user=cfg[user_key],
        password=cfg[password_key],
        database=cfg[db_key],
        charset="utf8mb4",
        autocommit=False,
        connect_timeout=15,
    )
    if dictionary:
        kwargs["cursorclass"] = cursor or pymysql.cursors.DictCursor
    return pymysql.connect(**kwargs)


def dt(value: object) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime.combine(value, time.min)
    return None


def date_val(value: object) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return None


def text(value: object, limit: int | None = None) -> str:
    result = "" if value is None else str(value)
    return result[:limit] if limit else result


def money(value: object, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def insert_many(conn, table: str, columns: list[str], rows: list[tuple], *, batch: int = BATCH) -> int:
    if not rows:
        return 0
    placeholders = ", ".join(["%s"] * len(columns))
    sql = f"INSERT INTO `{table}` ({', '.join('`' + c + '`' for c in columns)}) VALUES ({placeholders})"
    total = 0
    with conn.cursor() as cur:
        for i in range(0, len(rows), batch):
            chunk = rows[i : i + batch]
            cur.executemany(sql, chunk)
            total += len(chunk)
    return total


def normalize_member_role(raw: str | None) -> str:
    text_role = (raw or "").strip()
    low = text_role.lower()
    if not text_role:
        return "MEMBER"
    if "测试" in text_role:
        return "TEST"
    if "运维" in text_role or "网络" in text_role:
        return "OPS"
    if "实施" in text_role or "技术支持" in text_role:
        return "IMPL"
    if "销售" in text_role or "市场" in text_role:
        return "SALES"
    if "设计" in text_role or low in {"ui", "uidesign"} or "ui" in low:
        return "DESIGN"
    if (
        "研发" in text_role
        or "开发" in text_role
        or "主程" in text_role
        or "编程" in text_role
        or low in {"rd", "rdm", "rnd", "dev", "develop", "developer", "devel"}
        or low.startswith("tech")
    ):
        return "DEV"
    if any(word in text_role for word in ("负责人", "经理", "组长", "主管", "总监", "leader", "高层", "管理", "bu")):
        return "MEMBER"
    return "MEMBER"


def map_task_type(raw: str | None) -> str:
    value = (raw or "").lower()
    if value in {"devel", "techcoding", "onlinebugfix", "techmodify", "modify"} or "bugfix" in value:
        return "DEV"
    if "test" in value or value == "bugcheck":
        return "TEST"
    if "operation" in value:
        return "OPS"
    if value in {"tecdoc", "doc"}:
        return "DOC"
    if value in {"design", "uidesign", "study", "survey", "discus", "meeting", "projectmanage"}:
        return "REQ"
    return ""


def map_task_status(raw: str | None) -> str:
    return {
        "wait": "NOT_STARTED",
        "doing": "IN_PROGRESS",
        "pause": "IN_PROGRESS",
        "done": "DONE",
        "closed": "DONE",
        "cancel": "CANCELLED",
    }.get((raw or "").strip(), "NOT_STARTED")


def map_task_priority(raw: object) -> str:
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return "MEDIUM"
    return {1: "HIGH", 2: "HIGH", 3: "MEDIUM", 4: "LOW"}.get(value, "MEDIUM")


def map_project_status(raw: str | None) -> str:
    return {
        "doing": "IN_PROGRESS",
        "suspended": "SUSPENDED",
        "wait": "APPROVED",
        "closed": "CLOSED",
    }.get((raw or "").strip(), "APPROVED")


def map_bug_severity(raw: object) -> str:
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return "MEDIUM"
    return {1: "URGENT", 2: "HIGH", 3: "MEDIUM", 4: "LOW"}.get(value, "MEDIUM")


def map_bug_priority(raw: object) -> str:
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return "MEDIUM"
    return {1: "HIGH", 2: "HIGH", 3: "MEDIUM", 4: "LOW"}.get(value, "MEDIUM")


#: 禅道销售需求状态 -> PMS 原始需求状态。
#: 流程：created -> submit -> sale_sure -> cost -> cost_passed -> costend
#:       -> developend -> testend -> storyend；进入开发/测试视为已转项目。
_ZEN_REQUIREMENT_STATUS: dict[str, str] = {
    "created": "OPEN",
    "submit": "EVALUATING",
    "sale_sure": "EVALUATING",
    "cost": "EVALUATING",
    "cost_passed": "EVALUATING",
    "costend": "EVALUATING",
    "developend": "PROJECT",
    "testend": "PROJECT",
    "storyend": "CLOSED",
    "closed": "CLOSED",
    "cancel": "CLOSED",
    "done": "CLOSED",
}

REQUIREMENT_COLS = [
    "id", "req_code", "req_name", "customer_id", "owner_user_id", "owner_dept_id",
    "source", "priority", "expect_finish_date", "expect_launch_date", "expect_amount",
    "requirement", "status", "opp_id", "create_by", "create_time", "update_by",
    "update_time", "deleted", "tenant_id",
]


def map_requirement_status(raw: object) -> str:
    """禅道销售需求状态映射为 PMS 原始需求状态；未识别状态按评估中处理。"""
    value = str(raw or "").strip().lower()
    return _ZEN_REQUIREMENT_STATUS.get(value, "EVALUATING")


def build_requirement_rows(
    stories: list[dict[str, object]],
    ext_by_id: dict[int, str],
    *,
    user_id_by_account: dict[str, int],
    user_dept_map: dict[int, int],
    module_names: dict[int, str],
    now: datetime,
    file_ids_by_zt_id: dict[int, int] | None = None,
    sale_image_pms_ids: dict[int, list[int]] | None = None,
) -> list[tuple[object, ...]]:
    """把禅道 `ql_sale_story` 转成 PMS `t_crm_requirement` 行。

    禅道没有客户主数据、商机数据和优先级；客户/来源文本保留在 `source` 与说明里，
    合同信息、产品线、原状态等无法一对一映射的字段合并写入 `requirement` 正文。
    正文内嵌图片按 zt_file 映射写成 `<img data-file-id>`，源图缺失时用该需求的
    有效图片附件按顺序兜底，仍无法映射则保留 `[图片]` 占位。
    """
    rows: list[tuple[object, ...]] = []
    for story in stories:
        old_id = int(story["id"] or 0)
        if not old_id:
            continue
        req_code = f"REQ-ZT{old_id:05d}"
        account = str(story["createdBy"] or "").strip()
        owner_id = int(user_id_by_account.get(account, 0) or 0)
        owner_dept = int(user_dept_map.get(owner_id, 0) or 0)
        created = dt(story["createdDate"]) or now
        updated = (
            dt(story["updatedDate"])
            or dt(story["lastEditDate"])
            or created
        )
        source = text(story["source"], 32) or "禅道原始需求"
        product_line = module_names.get(int(story["productLineId"] or 0), "")
        header = [
            f"来源：禅道销售需求 #{old_id}（编号 {text(story['seriNo'])}）",
            f"原状态：{text(story['status'])}；类型：{text(story['storyType'])}"
            f"；产品线：{product_line or '—'}",
            f"客户/来源：{text(story['source']) or '—'}",
        ]
        contract_name = text(story["contract_name"])
        contract_no = text(story["contract_no"])
        amount = round(money(story["contract_money"]), 2)
        sign_date = date_val(story.get("contract_signdate"))
        if contract_name or contract_no or amount or sign_date:
            header.append(
                f"合同：{contract_name or '—'} / {contract_no or '—'}；金额：{amount:g}"
                f"；签订：{sign_date.isoformat() if sign_date else '—'}"
            )
        for label, key in (
            ("预计交付", "expecteDeliverTime"),
            ("计划结束", "planEndTime"),
            ("评审完成", "checkTime"),
            ("需求结束", "storyEndTime"),
            ("开发完成", "developEndTime"),
            ("测试完成", "testEndTime"),
            ("交付", "deliverTime"),
            ("结束", "endTime"),
        ):
            value = date_val(story.get(key))
            if value:
                header.append(f"{label}：{value.isoformat()}")
        ext_content = ext_by_id.get(old_id, "")
        body = clean_comment(ext_content)
        plain = "\n".join(header + ([body] if body else []))
        marker_count = plain.count("[图片]")
        if marker_count:
            direct_ids = [
                int((file_ids_by_zt_id or {}).get(zt_id, 0) or 0)
                for zt_id in requirement_image_ids(ext_content)
            ]
            filled = direct_ids[:marker_count]
            filled += [0] * (marker_count - len(filled))
            fallback_iter = iter((sale_image_pms_ids or {}).get(old_id, []))
            for index in range(marker_count):
                if not filled[index]:
                    filled[index] = next(fallback_iter, 0)
            if any(filled):
                plain = rich_requirement_text(plain, filled)
        requirement = plain
        rows.append(
            (
                next_id(),
                req_code,
                text(story["title"], 200) or req_code,
                0,
                owner_id,
                owner_dept,
                source,
                "MIDDLE",
                date_val(story["planEndTime"]) or date_val(story["expecteDeliverTime"]),
                date_val(story["expecteDeliverTime"]),
                amount,
                requirement,
                map_requirement_status(story["status"]),
                None,
                owner_id,
                created,
                owner_id,
                updated,
                0,
                1,
            )
        )
    return rows


#: 禅道关闭结论（action.extra / story closedReason）到 PMS 结论枚举的映射；
#: 未列出的非空值按「不予处理」处理（禅道里细分的无效缺陷原因）。
_ZEN_RESOLUTION: dict[str, str] = {
    "fixed": "FIXED",
    "done": "FIXED",
    "duplicate": "DUPLICATE",
    "notrepro": "CANNOT_REPRO",
    "postponed": "DEFERRED",
    "willnotfix": "REJECTED",
    "bydesign": "REJECTED",
    "external": "REJECTED",
    "cancel": "REJECTED",
}

_IMG_TAG_RE = re.compile(r"<img\b[^>]*>", re.IGNORECASE)
_IMG_SRC_RE = re.compile(r"""src\s*=\s*["']([^"']+)["']""", re.IGNORECASE)
_PLACEHOLDER_FILE_RE = re.compile(r"^\{(\d+)(?:\.[^}]*)?\}$")
_BR_TAG_RE = re.compile(r"<br\s*/?>", re.IGNORECASE)
_BLOCK_END_RE = re.compile(r"</(?:p|div|li|tr|h[1-6])>", re.IGNORECASE)
_ANY_TAG_RE = re.compile(r"<[^>]+>")
_MULTI_NL_RE = re.compile(r"\n{3,}")


def map_bug_resolution(raw: object) -> str:
    """禅道关闭结论映射为 PMS 枚举；空值返回空串。"""
    value = str(raw or "").strip().lower()
    if not value:
        return ""
    return _ZEN_RESOLUTION.get(value.split(":", 1)[0], "REJECTED")


def clean_comment(value: object, limit: int = 10000) -> str:
    """禅道 action.comment 富文本转纯文本：去标签、图片占位、保留换行、限长。

    禅道评论里内嵌图片只留 `{id}.png` 占位（附件不迁移），统一替换为 `[图片]`。
    """
    raw = text(value)
    if not raw:
        return ""
    raw = _IMG_TAG_RE.sub("[图片]", raw)
    raw = _BR_TAG_RE.sub("\n", raw)
    raw = _BLOCK_END_RE.sub("\n", raw)
    raw = _ANY_TAG_RE.sub("", raw)
    raw = html_module.unescape(raw).replace("\xa0", " ")
    lines = [line.strip() for line in raw.splitlines()]
    cleaned = _MULTI_NL_RE.sub("\n\n", "\n".join(lines)).strip()
    if len(cleaned) > limit:
        cleaned = cleaned[:limit].rstrip() + "\n…（内容过长已截断）"
    return cleaned


_REQ_IMG_EXT: frozenset[str] = frozenset({"png", "jpg", "jpeg", "gif", "webp", "bmp"})


def requirement_image_ids(value: object) -> list[int]:
    """按出现顺序取禅道销售需求正文内嵌图片的 zt_file.id；无法解析的记 0。"""
    result: list[int] = []
    for tag in _IMG_TAG_RE.findall(text(value)):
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
        result.append(int(marker.group(1)) if marker else 0)
    return result


def rich_requirement_text(plain: str, pms_ids: list[int]) -> str:
    """纯文本里的 `[图片]` 按顺序替换为内嵌图 HTML，并转成段落 HTML。"""
    if "[图片]" not in plain:
        return plain
    parts = plain.split("[图片]")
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


def rewrite_zentao_images(
    value: object,
    *,
    file_ids_by_zt_id: dict[int, int],
    pathname_to_zt_id: dict[str, int],
) -> str:
    """把禅道富文本里的图片引用改写成 PMS 附件 ID，供问题描述内嵌展示。

    兼容两类禅道写法：
    - 新版本占位图：`<img src="{74306.png}">`（数字为 zt_file.id）
    - 老版本路径图：`<img src="data/upload/1/201504/xxx.png">`
    找不到对应迁移附件的图片直接移除，避免残留无法加载的外链。
    """
    raw = text(value)
    if not raw or "<img" not in raw.lower():
        return raw

    def replace(match: re.Match[str]) -> str:
        tag = match.group(0)
        src_match = _IMG_SRC_RE.search(tag)
        if not src_match:
            return tag if "data-file-id" in tag.lower() else ""
        src = src_match.group(1).strip()
        zt_id = 0
        placeholder = _PLACEHOLDER_FILE_RE.match(src)
        if placeholder:
            zt_id = int(placeholder.group(1))
        else:
            path = src.split("?", 1)[0].replace("\\", "/").lstrip("/")
            marker = re.search(r"data/upload/\d+/(.+)$", path)
            rel = marker.group(1) if marker else path
            if rel.startswith("zentao/"):
                rel = rel[len("zentao/"):]
            zt_id = int(pathname_to_zt_id.get(rel, 0) or 0)
            if not zt_id and "/" in rel:
                zt_id = int(pathname_to_zt_id.get("/".join(rel.split("/")[-2:]), 0) or 0)
        pms_id = int(file_ids_by_zt_id.get(zt_id, 0) or 0)
        return f'<img data-file-id="{pms_id}">' if pms_id else ""

    return _IMG_TAG_RE.sub(replace, raw)


def build_issue_logs(
    actions: list[dict[str, object]],
    *,
    issue_id: int,
    issue_no: str,
    fallback_operator: int,
    fallback_time: datetime,
    operator_ids: dict[str, int],
    display_names: dict[str, str],
) -> list[tuple[object, ...]]:
    """把禅道 zt_action 历史转成 PMS 问题操作日志行（按时间正序、id 递增）。

    PMS 状态只有 OPEN/CLOSED 两态：禅道 resolved / closed 统一映射为关闭，
    activated 映射为重开并清除关闭结论；assigned 的 extra 是目标账号，用于还原负责人流转。
    禅道 action 表没有字段级 old/new，edited 等只保留动作与备注正文。
    """
    records: list[dict[str, object]] = []
    status = "OPEN"
    resolution = ""
    owner = ""

    def add(
        action: str,
        field: str = "",
        old_value: str = "",
        new_value: str = "",
        content: str = "",
        at: datetime | None = None,
        operator: int | None = None,
    ) -> None:
        records.append(
            {
                "action": action,
                "field": field,
                "old_value": str(old_value)[:500],
                "new_value": str(new_value)[:500],
                "content": content,
                "operator_id": fallback_operator if operator is None else operator,
                "create_time": at or fallback_time,
            }
        )

    def attach_content(content: str, at: datetime, operator: int) -> None:
        """备注正文优先挂在上一条日志上；上一条已有正文时单独记一条 COMMENT。"""
        if not content:
            return
        if records and not records[-1]["content"]:
            records[-1]["content"] = content
            return
        add("COMMENT", content=content, at=at, operator=operator)

    opened_seen = False
    for item in actions:
        raw_action = str(item.get("action") or "").strip().lower()
        actor = str(item.get("actor") or "").strip()
        operator = int(operator_ids.get(actor, 0) or 0) or fallback_operator
        at = dt(item.get("date")) or fallback_time
        content = clean_comment(item.get("comment"))
        extra = str(item.get("extra") or "").strip()

        if raw_action == "opened":
            opened_seen = True
            add("CREATE", new_value=issue_no, content=content, at=at, operator=operator)
        elif raw_action == "resolved":
            mapped = map_bug_resolution(extra)
            if status != "CLOSED":
                add("STATUS", "status", status, "CLOSED", at=at, operator=operator)
                status = "CLOSED"
            if mapped and mapped != resolution:
                add("STATUS", "resolution", resolution, mapped, at=at, operator=operator)
                resolution = mapped
            attach_content(content, at, operator)
        elif raw_action == "closed":
            if status != "CLOSED":
                add("STATUS", "status", status, "CLOSED", at=at, operator=operator)
                status = "CLOSED"
            mapped = map_bug_resolution(extra)
            if mapped and mapped != resolution:
                add("STATUS", "resolution", resolution, mapped, at=at, operator=operator)
                resolution = mapped
            attach_content(content, at, operator)
        elif raw_action == "activated":
            if status != "OPEN":
                add("STATUS", "status", status, "OPEN", at=at, operator=operator)
                status = "OPEN"
            if resolution:
                add("STATUS", "resolution", resolution, "", at=at, operator=operator)
                resolution = ""
            attach_content(content, at, operator)
        elif raw_action == "assigned":
            new_name = display_names.get(extra) or extra
            if new_name:
                add("UPDATE", "ownerId", owner, new_name, at=at, operator=operator)
                owner = new_name
            attach_content(content, at, operator)
        elif raw_action == "bugconfirmed":
            add("UPDATE", "confirmed", at=at, operator=operator)
            attach_content(content, at, operator)
        elif raw_action == "commented" and content:
            add("COMMENT", content=content, at=at, operator=operator)
        elif raw_action in ("edited", "changed") and content:
            add("UPDATE", content=content, at=at, operator=operator)
        # 其余动作（关联计划/发布/评审/转换等）与问题流转无关，不迁

    if not opened_seen:
        records.insert(
            0,
            {
                "action": "CREATE",
                "field": "",
                "old_value": "",
                "new_value": issue_no,
                "content": "",
                "operator_id": fallback_operator,
                "create_time": fallback_time,
            },
        )

    rows: list[tuple[object, ...]] = []
    for record in records:
        stamp = record["create_time"]
        operator = int(record["operator_id"])
        rows.append(
            (
                next_id(),
                issue_id,
                record["action"],
                record["field"],
                record["old_value"],
                record["new_value"],
                record["content"],
                operator,
                operator,
                stamp,
                operator,
                stamp,
                0,
                1,
            )
        )
    return rows


def main() -> None:
    if not BACKUP_FILE.exists() or BACKUP_FILE.stat().st_size < 100_000:
        raise SystemExit(f"备份文件校验失败：{BACKUP_FILE}")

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

    def sq(sql: str, params=None):
        with source.cursor() as cur:
            if params:
                cur.execute(sql, params)
            else:
                cur.execute(sql)
            return cur.fetchall()

    def tq(sql: str, params=None):
        with target.cursor() as cur:
            if params:
                cur.execute(sql, params)
            else:
                cur.execute(sql)
            return cur.fetchall()

    print("[1/11] 读取源库基础数据 ...", flush=True)
    src_depts = sq("SELECT id, name, parent, grade, manager, ql_group FROM zt_dept ORDER BY grade, id")
    src_users = sq(
        """SELECT id, account, realname, dept, email, mobile, type, deleted, password
           FROM zt_user ORDER BY id"""
    )
    src_groups = sq(
        """SELECT ug.account, g.name
           FROM zt_usergroup ug JOIN zt_group g ON g.id=ug.`group`"""
    )
    src_products = sq(
        """SELECT id, name, code, status, deleted, `desc`, createdBy, createdDate, closedDate
           FROM zt_product ORDER BY id"""
    )
    src_projects = sq(
        """SELECT id, project, parent, type, name, code, status, begin, `end`,
                  realBegan, realEnd, percent, PM, openedBy, closedBy, openedDate,
                  lastEditedBy, lastEditedDate, closedDate, `desc`
           FROM zt_project
           WHERE deleted='0' AND type IN ('project','sprint','stage')
           ORDER BY id"""
    )
    src_team = sq(
        """SELECT root, type, account, role, `join`
           FROM zt_team WHERE type IN ('project','execution') ORDER BY id"""
    )
    src_tasks = sq(
        """SELECT id, project, execution, parent, name, type, pri, estimate, consumed,
                  deadline, status, openedBy, openedDate, assignedTo, estStarted,
                  finishedDate, canceledDate, closedBy, closedDate, lastEditedBy,
                  lastEditedDate
           FROM zt_task WHERE deleted='0' ORDER BY id"""
    )
    src_bugs = sq(
        """SELECT id, project, execution, product, title, steps, severity, pri,
                  status, resolution, openedBy, openedDate, assignedTo, deadline,
                  resolvedBy, resolvedDate, closedBy, closedDate, lastEditedBy,
                  lastEditedDate
           FROM zt_bug WHERE deleted='0' ORDER BY id"""
    )
    src_effort_hours = sq(
        """SELECT objectID, SUM(consumed) AS hours
           FROM zt_effort
           WHERE deleted='0' AND date IS NOT NULL AND date >= '1990-01-01' AND consumed > 0
           GROUP BY objectID"""
    )
    effort_hours_by_task = {int(r["objectID"]): money(r["hours"]) for r in src_effort_hours}
    # 生产问题在禅道里不是 zt_issue，而是 zt_story.type='requirement'
    src_prod_stories = sq(
        """SELECT s.id, s.title, s.status, s.pri, s.product, s.openedBy, s.openedDate,
                  s.assignedTo, s.closedBy, s.closedDate, s.closedReason,
                  q.project, q.product AS summary_product, q.overallStatus,
                  q.source_type, q.remark AS summary_remark,
                  q.dev_plan_time, q.test_plan_time,
                  q.create_user AS summary_user, q.create_time AS summary_time
           FROM zt_story s
           LEFT JOIN ql_dev_rnd_issue_summary q ON q.story=s.id AND q.type='requirement'
           WHERE s.deleted='0' AND s.type='requirement'
           ORDER BY s.id"""
    )
    src_storyspecs = sq(
        """SELECT ss.story, ss.version, ss.spec, ss.verify
           FROM zt_storyspec ss
           JOIN zt_story s ON s.id=ss.story AND s.deleted='0' AND s.type='requirement'
           ORDER BY ss.story, ss.version"""
    )
    storyspec_latest: dict[int, dict[str, object]] = {}
    for r in src_storyspecs:
        storyspec_latest[int(r["story"])] = r
    prod_project_fallback: dict[int, int] = {}
    for r in sq(
        """SELECT ps.story, ps.project
           FROM zt_projectstory ps
           JOIN zt_story s ON s.id=ps.story AND s.deleted='0' AND s.type='requirement'
           ORDER BY ps.story, ps.project DESC"""
    ):
        prod_project_fallback.setdefault(int(r["story"]), int(r["project"] or 0))

    # 原始需求：禅道自定义销售需求表 + 正文扩展表；产品线名称来自 zt_module
    src_sale_stories = sq(
        """SELECT id, seriNo, productLineId, title, source, storyType, status,
                  checkTime, planEndTime, expecteDeliverTime, storyEndTime,
                  developEndTime, testEndTime, deliverTime, endTime,
                  contract_no, contract_name, contract_signdate, contract_money,
                  createdBy, createdDate, lastEditDate, updatedDate, deleted
           FROM ql_sale_story WHERE deleted='0' ORDER BY id"""
    )
    src_sale_story_ext = sq("SELECT id, content FROM ql_sale_story_ext")
    ext_by_id = {int(r["id"]): text(r["content"]) for r in src_sale_story_ext if r.get("id")}
    src_modules = sq("SELECT id, name FROM zt_module")
    # 原始需求正文引用的内嵌图片（zt_file.id），在附件查询里一并取回
    req_image_ids: set[int] = set()
    for content in ext_by_id.values():
        req_image_ids.update(item for item in requirement_image_ids(content) if item)
    # 附件只迁元数据（问题 / 生产问题 / 任务 / 原始需求及其内嵌图），下载时由 PMS 后端代理禅道匿名链接
    src_files_sql = """SELECT id, pathname, title, extension, size, objectType, objectID,
                              addedBy, addedDate
                       FROM zt_file
                       WHERE deleted='0'
                         AND (objectType IN ('bug','story','task','salerstory')"""
    if req_image_ids:
        src_files_sql += f" OR id IN ({','.join(['%s'] * len(req_image_ids))})"
    src_files_sql += ") ORDER BY id"
    src_files = sq(src_files_sql, sorted(req_image_ids) if req_image_ids else None)
    # 提前给每条 zt_file 分配 PMS 文件 ID，问题描述里的内嵌图与附件元数据共用同一 ID
    zentao_file_pms_ids: dict[int, int] = {
        int(item["id"]): next_id() for item in src_files if item.get("id")
    }
    zentao_path_to_id: dict[str, int] = {
        text(item.get("pathname")).strip().lstrip("/"): int(item["id"])
        for item in src_files
        if item.get("id") and item.get("pathname")
    }

    # 引用到的账号（含已删除/缺失），保证任务、Bug、工时尽量保留归属
    ref_parts = []
    for table, column in [
        ("zt_task", "assignedTo"),
        ("zt_task", "openedBy"),
        ("zt_task", "closedBy"),
        ("zt_bug", "assignedTo"),
        ("zt_bug", "openedBy"),
        ("zt_bug", "closedBy"),
        ("zt_bug", "resolvedBy"),
        ("zt_bug", "lastEditedBy"),
        ("zt_project", "PM"),
        ("zt_project", "openedBy"),
        ("zt_project", "closedBy"),
        ("zt_effort", "account"),
        ("zt_team", "account"),
        ("zt_dept", "manager"),
    ]:
        cond = f"{column} IS NOT NULL AND {column} <> ''"
        if table not in ("zt_team", "zt_dept"):
            cond += " AND deleted='0'"
        ref_parts.append(f"SELECT {column} AS account FROM {table} WHERE {cond}")
    ref_parts += [
        """SELECT openedBy AS account FROM zt_story
           WHERE deleted='0' AND type='requirement' AND openedBy IS NOT NULL AND openedBy<>''""",
        """SELECT assignedTo AS account FROM zt_story
           WHERE deleted='0' AND type='requirement' AND assignedTo IS NOT NULL AND assignedTo<>''""",
        """SELECT closedBy AS account FROM zt_story
           WHERE deleted='0' AND type='requirement' AND closedBy IS NOT NULL AND closedBy<>''""",
        """SELECT create_user AS account FROM ql_dev_rnd_issue_summary
           WHERE type='requirement' AND create_user IS NOT NULL AND create_user<>''""",
        """SELECT assignedTo AS account FROM ql_dev_rnd_issue_summary
           WHERE type='requirement' AND assignedTo IS NOT NULL AND assignedTo<>''""",
        """SELECT createdBy AS account FROM ql_sale_story
           WHERE deleted='0' AND createdBy IS NOT NULL AND createdBy<>''""",
    ]
    ref_accounts = {
        r["account"]
        for r in sq(" UNION ALL ".join(ref_parts))
        if r.get("account")
    }
    src_user_by_account = {str(u["account"]): u for u in src_users}
    referenced_active = {
        a for a in ref_accounts if a in src_user_by_account and src_user_by_account[a]["deleted"] == "0"
    }
    active_accounts = {str(u["account"]) for u in src_users if u["deleted"] == "0"}
    accounts_to_import = sorted(ref_accounts | active_accounts)
    print(
        f"  部门 {len(src_depts)}，产品 {len(src_products)}，项目/执行 {len(src_projects)}，"
        f"任务 {len(src_tasks)}，Bug {len(src_bugs)}，生产问题 {len(src_prod_stories)}，"
        f"原始需求 {len(src_sale_stories)}，待导入账号 {len(accounts_to_import)}"
        f"（正常 {len(active_accounts)}，已删除/缺失 {len(accounts_to_import) - len(active_accounts)}）",
        flush=True,
    )

    # 预校验来源数据可用性
    root_projects = [p for p in src_projects if p["type"] == "project"]
    if len(root_projects) != 1066:
        raise SystemExit(f"源项目数量异常：{len(root_projects)}")

    print("[2/11] 清理目标库（保留现有用户/角色/权限/配置/字典/部门）...", flush=True)
    with target.cursor() as cur:
        cur.execute("SET FOREIGN_KEY_CHECKS=0")
        # 清理上次可能未完成的导入主数据（只删带 ZENTAO 标记的账号）
        cur.execute(
            """DELETE ur FROM t_sys_user_role ur
               JOIN t_sys_user u ON u.id=ur.user_id
               WHERE u.employee_no='ZENTAO'"""
        )
        cur.execute("DELETE FROM t_sys_user WHERE employee_no='ZENTAO'")
        split_codes = "'" + "','".join(SPLIT_DEPT_CODES) + "'"
        cur.execute(
            f"DELETE FROM t_sys_dept WHERE dept_code LIKE 'ZT\\_D%' "
            f"OR dept_code IN ({split_codes})"
        )
        for table in sorted(set(CLEAR_TABLES)):
            cur.execute(f"DELETE FROM `{table}`")
        cur.execute("SET FOREIGN_KEY_CHECKS=1")
    target.commit()

    now = datetime.now().replace(microsecond=0)
    root_dept = tq("SELECT id, path, level FROM t_sys_dept WHERE dept_code='ROOT' AND deleted=0 LIMIT 1")
    if not root_dept:
        raise SystemExit("目标库缺少 ROOT 部门")
    root_dept_id = int(root_dept[0]["id"])
    role_rows = tq("SELECT id, role_code, role_name, data_scope FROM t_sys_role WHERE deleted=0")
    role_by_code = {str(r["role_code"]): int(r["id"]) for r in role_rows}
    existing_users = tq(
        "SELECT id, username, dept_id, status FROM t_sys_user WHERE deleted=0 ORDER BY id"
    )
    user_id_by_account = {str(r["username"]): int(r["id"]) for r in existing_users}
    user_dept_map = {int(r["id"]): int(r["dept_id"] or root_dept_id) for r in existing_users}
    existing_user_roles = {
        (int(r["user_id"]), int(r["role_id"]))
        for r in tq(
            "SELECT user_id, role_id FROM t_sys_user_role WHERE deleted=0"
        )
    }

    # 追加 STAFF 普通员工角色（客服/任务/业务等无对应岗位时兜底）
    staff_role_id = role_by_code.get("STAFF")
    if staff_role_id is None:
        staff_role_id = next_id()
        with target.cursor() as cur:
            cur.execute(
                """INSERT INTO t_sys_role
                   (id, role_code, role_name, data_scope, custom_dept_ids, field_whitelist,
                    builtin, sort, status, create_by, create_time, update_by, update_time,
                    deleted, tenant_id)
                   VALUES (%s,'STAFF','普通员工','SELF','','',0,99,'ENABLED',0,%s,0,%s,0,1)""",
                (staff_role_id, now, now),
            )
        perm_codes = (
            "crm:customer:view", "crm:opp:view",
            "crm:product:view", "project:create", "project:view", "change:view", "issue:view",
            "worklog:create", "worklog:view", "weekly:view", "report:view",
        )
        perm_rows = tq(
            f"SELECT id, perm_code FROM t_sys_permission WHERE deleted=0 AND perm_code IN ({','.join(['%s']*len(perm_codes))})",
            perm_codes,
        )
        with target.cursor() as cur:
            for p in perm_rows:
                cur.execute(
                    """INSERT INTO t_sys_role_permission
                       (id, role_id, perm_id, create_by, create_time, update_by, update_time, deleted, tenant_id)
                       VALUES (%s,%s,%s,0,%s,0,%s,0,1)""",
                    (next_id(), staff_role_id, int(p["id"]), now, now),
                )
        role_by_code["STAFF"] = staff_role_id
        target.commit()

    # 组织管理菜单已从业务角色收回：兜底 STAFF 角色（含历史已存在）也同步清理查看权限
    with target.cursor() as cur:
        cur.execute(
            """UPDATE t_sys_role_permission rp
               JOIN t_sys_role r ON r.id=rp.role_id AND r.deleted=0
               JOIN t_sys_permission p ON p.id=rp.perm_id AND p.deleted=0
               SET rp.deleted=1, rp.update_time=%s
               WHERE r.role_code='STAFF'
                 AND p.perm_code IN ('org:dept:view','org:user:view')
                 AND rp.deleted=0""",
            (now,),
        )
    target.commit()

    print("[3/11] 迁移部门 ...", flush=True)
    dept_map: dict[int, int] = {}
    split_targets: dict[int, dict[str, int]] = {}
    dept_level: dict[int, int] = {}
    dept_path: dict[int, str] = {}
    dept_rows = []
    src_dept_by_id = {int(d["id"]): d for d in src_depts}
    pending = list(src_depts)
    while pending:
        progressed = False
        next_pending = []
        for d in pending:
            sid = int(d["id"])
            pid = int(d["parent"] or 0)
            if pid and pid not in dept_map:
                next_pending.append(d)
                continue
            target_parent = dept_map.get(pid, root_dept_id) if pid else root_dept_id
            parent_level = int(root_dept[0]["level"]) if not pid else dept_level[target_parent]
            parent_path = str(root_dept[0]["path"]) if not pid else dept_path[target_parent]
            dept_name = text(d["name"], 128)
            if dept_name in SPLIT_DEPTS:
                ids: dict[str, int] = {}
                for category, code, name, sort in SPLIT_DEPTS[dept_name]:
                    new_id = next_id()
                    level = parent_level + 1
                    path = f"{parent_path}{new_id}/"
                    ids[category] = new_id
                    dept_level[new_id] = level
                    dept_path[new_id] = path
                    dept_rows.append(
                        (
                            new_id, name, target_parent, code, "DEPT",
                            path, level, sort, "ENABLED", 0, now, 0, now, 0, 1,
                        )
                    )
                split_targets[sid] = ids
                dept_map[sid] = ids["TEST"]
                progressed = True
                continue
            new_id = next_id()
            level = parent_level + 1
            path = f"{parent_path}{new_id}/"
            dept_map[sid] = new_id
            dept_level[new_id] = level
            dept_path[new_id] = path
            dept_rows.append(
                (
                    new_id, dept_name, target_parent, f"ZT_D{sid}", "DEPT",
                    path, level, int(d["ql_group"] or 0), "ENABLED", 0, now, 0, now, 0, 1,
                )
            )
            progressed = True
        if not progressed:
            raise SystemExit(f"部门树存在无法解析的父节点：{[d['id'] for d in next_pending]}")
        pending = next_pending
    insert_many(
        target, "t_sys_dept",
        ["id", "dept_name", "parent_id", "dept_code", "dept_type", "path", "level", "sort",
         "status", "create_by", "create_time", "update_by", "update_time", "deleted", "tenant_id"],
        dept_rows,
    )
    target.commit()

    print("[4/11] 迁移用户与角色 ...", flush=True)
    ops_accounts = {
        str(r["account"])
        for r in sq("SELECT DISTINCT account FROM zt_team WHERE role LIKE '%运维%'")
        if r.get("account")
    }
    impl_accounts = {
        str(r["account"])
        for r in sq(
            "SELECT DISTINCT account FROM zt_team "
            "WHERE role LIKE '%实施%' OR role LIKE '%技术支持%'"
        )
        if r.get("account")
    }

    def split_category(account: str) -> str:
        """客服部人员归类：运维优先，其次实施/技术支持（交付），其余为测试。"""
        if account in ops_accounts:
            return "OPS"
        if account in impl_accounts:
            return "IMPL"
        return "TEST"

    def user_target_dept(account: str, dept_old: int) -> int:
        if dept_old in split_targets:
            return split_targets[dept_old][split_category(account)]
        return dept_map.get(dept_old, root_dept_id)

    dept_name_by_old_id = {int(d["id"]): text(d["name"]) for d in src_depts}

    def is_group_mgmt(account: str, dept_old: int) -> bool:
        """集团管理部门人员按公司领导口径处理；董事长账号无论部门归属都授予。"""
        return dept_name_by_old_id.get(dept_old) == "集团管理" or account == "zhujm"

    default_hash = hash_password(DEFAULT_PASSWORD)
    new_user_rows = []
    user_info_by_account = {}
    for account in accounts_to_import:
        source_user = src_user_by_account.get(account)
        if source_user is not None:
            is_active = source_user["deleted"] == "0"
            real_name = text(source_user["realname"], 64) or account
            dept_old = int(source_user["dept"] or 0)
            email = text(source_user["email"], 128)
            mobile = text(source_user["mobile"], 32)
        else:
            is_active = False
            real_name = account
            dept_old = 0
            email = ""
            mobile = ""
        group_mgmt = is_group_mgmt(account, dept_old)
        if account in user_id_by_account:
            target_id = user_id_by_account[account]
            user_dept_map.setdefault(target_id, user_target_dept(account, dept_old))
            user_info_by_account[account] = {
                "id": target_id, "active": is_active, "created": False, "group_mgmt": group_mgmt,
            }
            continue
        target_id = next_id()
        dept_id = user_target_dept(account, dept_old)
        new_user_rows.append(
            (
                target_id, account, default_hash, real_name, mobile, email, dept_id,
                None, None, "ZENTAO", 0, "ENABLED" if is_active else "DISABLED",
                0, None, 1 if is_active else 0, 0, now, 0, now, 0, 1,
            )
        )
        user_id_by_account[account] = target_id
        user_dept_map[target_id] = dept_id
        user_info_by_account[account] = {
            "id": target_id, "active": is_active, "created": True, "group_mgmt": group_mgmt,
        }
    insert_many(
        target, "t_sys_user",
        ["id", "username", "password_hash", "real_name", "mobile", "email", "dept_id",
         "manager_id", "post_id", "employee_no", "cost_rate", "status", "login_fail_count",
         "locked_until", "must_change_password", "create_by", "create_time", "update_by",
         "update_time", "deleted", "tenant_id"],
        new_user_rows,
    )

    groups_by_account: dict[str, list[str]] = defaultdict(list)
    for r in src_groups:
        groups_by_account[str(r["account"])].append(str(r["name"]))
    product_heads = {
        str(d["manager"])
        for d in src_depts
        if "产品" in str(d["name"] or "") and d.get("manager")
    }
    role_links = []
    for account in sorted(active_accounts):
        info = user_info_by_account.get(account)
        if not info:
            continue
        uid = int(info["id"])
        needs_exec = bool(info.get("group_mgmt")) or account == "zhujm"
        if not info["created"]:
            # 保留 PMS 既有账号的角色，仅按集团管理/董事长口径补公司领导角色
            if needs_exec:
                exec_role_id = role_by_code.get("EXEC")
                if exec_role_id is not None and (uid, exec_role_id) not in existing_user_roles:
                    role_links.append(
                        (next_id(), uid, exec_role_id, 0, now, 0, now, 0, 1)
                    )
            continue
        if needs_exec:
            # 集团管理部门（含董事长）默认只给公司领导角色：
            # 不再按禅道用户组叠加 PMO / 部门领导 / 项目经理等角色
            codes: set[str] = {"EXEC"}
        else:
            groups = groups_by_account.get(account, [])
            codes = set()
            for g in groups:
                if g.startswith("31-"):
                    codes.add("DEV")
                elif g.startswith("32-"):
                    codes.add("TEST")
                elif g.startswith("21-") or g.startswith("42-"):
                    codes.add("PM")
                elif g.startswith("13-") or g.startswith("14-"):
                    codes.add("SALES")
                if g.startswith("51-") or g.startswith("14-"):
                    codes.add("DEPT_HEAD")
                if g.startswith("01-"):
                    codes.add("EXEC")
                if g.startswith("00-"):
                    codes.add("PMO")
            if account in ops_accounts:
                codes.add("OPS")
            if account in product_heads:
                codes.add("PRODUCT_DIRECTOR")
            if not codes:
                codes.add("STAFF")
        for code in sorted(codes):
            rid = role_by_code.get(code)
            if rid is None:
                print(f"  警告：角色 {code} 不存在，忽略账号 {account}", flush=True)
                continue
            role_links.append(
                (next_id(), uid, rid, 0, now, 0, now, 0, 1)
            )
    insert_many(
        target, "t_sys_user_role",
        ["id", "user_id", "role_id", "create_by", "create_time", "update_by", "update_time", "deleted", "tenant_id"],
        role_links,
    )
    # 部门负责人
    with target.cursor() as cur:
        for d in src_depts:
            manager = str(d.get("manager") or "").strip()
            if manager and manager in user_id_by_account:
                cur.execute(
                    "UPDATE t_sys_dept SET leader_id=%s, update_by=0, update_time=%s WHERE id=%s",
                    (user_id_by_account[manager], now, dept_map[int(d["id"])]),
                )
    target.commit()

    print("[5/11] 迁移产品 ...", flush=True)
    product_map: dict[int, int] = {}
    product_rows = []
    used_codes: set[str] = set()
    for p in src_products:
        old_id = int(p["id"])
        new_id = next_id()
        product_map[old_id] = new_id
        code = text(p["code"], 32).strip() or f"ZT-P{old_id:05d}"
        if code in used_codes:
            code = f"{code[:24]}-{old_id}"[:32]
        used_codes.add(code)
        active = p["deleted"] == "0" and p["status"] == "normal"
        product_rows.append(
            (
                new_id, code, text(p["name"], 200), "TRADITIONAL", "", "", 0,
                "ACTIVE" if active else "INACTIVE", text(p["desc"]), f"禅道产品ID:{old_id}",
                "ZENTAO",
                0, dt(p["createdDate"]) or now, 0, now, 0, 1,
            )
        )
    insert_many(
        target, "t_crm_product",
        ["id", "product_code", "product_name", "category", "spec", "unit", "price",
         "status", "description", "remark", "source", "create_by", "create_time", "update_by",
         "update_time", "deleted", "tenant_id"],
        product_rows,
    )
    target.commit()

    print("[6/11] 迁移项目与阶段 ...", flush=True)
    project_map: dict[int, int] = {}
    project_rows: list[tuple] = []
    project_team_candidates: dict[int, list[tuple[str, str]]] = defaultdict(list)
    # 先把项目团队候选收集出来，供 PM 为空时兜底
    for tm in src_team:
        if tm["type"] == "project":
            project_team_candidates[int(tm["root"])].append((str(tm["account"]), str(tm["role"] or "")))
    project_by_id = {int(p["id"]): p for p in root_projects}
    for p in root_projects:
        old_id = int(p["id"])
        new_id = next_id()
        project_map[old_id] = new_id
        pm_account = str(p["PM"] or "").strip()
        if not pm_account or pm_account not in user_id_by_account:
            pm_account = ""
            for account, role in project_team_candidates.get(old_id, []):
                if "项目负责人" in role or "项目经理" in role:
                    if account in user_id_by_account:
                        pm_account = account
                        break
        if not pm_account:
            opened_by = str(p["openedBy"] or "").strip()
            if opened_by in user_id_by_account:
                pm_account = opened_by
        pm_id = int(user_id_by_account.get(pm_account, 0)) if pm_account else 0
        dept_id = user_dept_map.get(pm_id, root_dept_id)
        status = map_project_status(p["status"])
        progress = 100.0 if status in ("COMPLETED", "CLOSED") else min(max(money(p["percent"], 0), 0), 100)
        opened_at = dt(p["openedDate"]) or dt(p["begin"]) or now
        updated_at = dt(p["lastEditedDate"]) or dt(p["closedDate"]) or opened_at
        desc = text(p["desc"])
        remark_parts = [f"禅道项目ID:{old_id}", f"原状态:{p['status']}"]
        if desc:
            remark_parts.append(desc[:2000])
        project_rows.append(
            (
                new_id, text(p["code"], 32).strip() or f"ZTP{old_id:05d}",
                text(p["name"], 200), "DEV", "INTERNAL", "NORMAL", dept_id, pm_id, 0,
                None, None, 0, 0, 0, 0, date_val(p["begin"]), date_val(p["end"]),
                date_val(p["realBegan"]), date_val(p["realEnd"]), progress, "GREEN",
                status, 1, "\n".join(remark_parts), status == "TERMINATED" and "禅道关闭" or "",
                0, None, "", 1, "", "",
                int(user_id_by_account.get(str(p["openedBy"] or "").strip(), 0) or 0),
                opened_at, int(user_id_by_account.get(str(p["lastEditedBy"] or p["closedBy"] or "").strip(), 0) or 0),
                updated_at, 0, 1,
            )
        )
    insert_many(
        target, "t_prj_project",
        ["id", "project_code", "project_name", "project_type", "secret_level", "level",
         "dept_id", "pm_id", "sponsor_id", "customer_id", "opportunity_id", "contract_amount",
         "budget_man_month", "actual_man_month", "plan_hours", "plan_start", "plan_end",
         "actual_start", "actual_end", "progress", "health", "status", "version", "remark",
         "terminate_reason", "retro_approval", "retro_due", "summary", "notify_enabled",
         "suspend_reason", "suspend_note", "create_by", "create_time", "update_by",
         "update_time", "deleted", "tenant_id"],
        project_rows,
    )
    target.commit()

    # 阶段：sprint/stage 归到对应项目
    exec_project_map: dict[int, int] = {}
    stage_map: dict[int, int] = {}
    stage_rows: list[tuple] = []
    seq_counter: dict[int, int] = defaultdict(int)
    for e in src_projects:
        if e["type"] == "project":
            continue
        old_exec_id = int(e["id"])
        root_project_old = int(e["project"] or 0)
        if root_project_old not in project_map:
            continue
        target_project = project_map[root_project_old]
        exec_project_map[old_exec_id] = target_project
        seq_counter[target_project] += 1
        new_id = next_id()
        stage_map[old_exec_id] = new_id
        src_status = e["status"]
        plan_s = date_val(e["begin"])
        plan_e = date_val(e["end"])
        real_s = date_val(e["realBegan"])
        real_e = date_val(e["realEnd"])
        if src_status in ("closed", "close"):
            st = "DONE"
        elif src_status == "doing":
            st = "IN_PROGRESS"
        else:
            st = "NOT_STARTED"
        # 阶段行的 percent 来自 zt_stage 模板权重（需求10/设计10/开发50/测试15/运维10），
        # 是阶段权重而非完成进度；sprint 不取该权重。初始进度按 PMS 日历规则折算。
        stage_weight = money(e["percent"], 0) if e["type"] == "stage" else 0
        prog = plan_stage_progress(
            status=st, plan_start=plan_s, plan_end=plan_e, actual_end=real_e
        )
        pm_account = str(e["PM"] or "").strip()
        owner_id = int(user_id_by_account.get(pm_account, 0) or 0)
        if not owner_id:
            project_src = project_by_id.get(root_project_old, {})
            owner_id = int(user_id_by_account.get(str(project_src.get("PM") or "").strip(), 0) or 0)
        opened_at = dt(e["openedDate"]) or dt(e["begin"]) or now
        updated_at = dt(e["lastEditedDate"]) or dt(e["closedDate"]) or opened_at
        stage_rows.append(
            (
                new_id, target_project, text(e["name"], 128), owner_id, seq_counter[target_project],
                stage_weight, plan_s, plan_e, real_s,
                real_e, prog, st, 0, opened_at, 0, updated_at, 0, 1,
            )
        )
    insert_many(
        target, "t_prj_stage",
        ["id", "project_id", "stage_name", "owner_id", "seq", "weight", "plan_start",
         "plan_end", "actual_start", "actual_end", "progress", "status", "create_by",
         "create_time", "update_by", "update_time", "deleted", "tenant_id"],
        stage_rows,
    )
    target.commit()

    print("[7/11] 迁移项目成员 ...", flush=True)
    member_roles: dict[tuple[int, int], set[str]] = defaultdict(set)
    member_join: dict[tuple[int, int], date | None] = {}
    project_pm_by_old = {
        int(p["id"]): int(user_id_by_account.get(str(p["PM"] or "").strip(), 0) or 0)
        for p in root_projects
    }
    # 从项目成员补上兜底 PM 之后再覆盖一次项目 pm_id
    for p in root_projects:
        target_project = project_map[int(p["id"])]
        project_row = next((r for r in project_rows if r[0] == target_project), None)
        if project_row is not None:
            project_pm_by_old[int(p["id"])] = int(project_row[7])
    for tm in src_team:
        root_old = int(tm["root"] or 0)
        if tm["type"] == "project":
            target_project = project_map.get(root_old)
        else:
            target_project = exec_project_map.get(root_old)
        account = str(tm["account"] or "").strip()
        uid = int(user_id_by_account.get(account, 0) or 0)
        if not target_project or not uid:
            continue
        code = normalize_member_role(tm["role"])
        key = (target_project, uid)
        member_roles[key].add(code)
        join_date = date_val(tm["join"])
        if join_date and (member_join.get(key) is None or join_date < member_join[key]):
            member_join[key] = join_date
    # 保证项目经理在成员表里且角色为精确的 PM
    for old_id, target_project in project_map.items():
        pm_id = int(project_pm_by_old.get(old_id, 0) or 0)
        if pm_id:
            key = (target_project, pm_id)
            member_roles[key] = {"PM"}
            member_join.setdefault(key, None)
    member_rows = []
    for (target_project, uid), codes in member_roles.items():
        role_text = "PM" if codes == {"PM"} else ",".join(sorted(c for c in codes if c != "PM"))
        if not role_text:
            role_text = "MEMBER"
        member_rows.append(
            (
                next_id(), target_project, uid, user_dept_map.get(uid, root_dept_id),
                role_text, 100, member_join.get((target_project, uid)), None, "ACTIVE",
                0, now, 0, now, 0, 1,
            )
        )
    insert_many(
        target, "t_prj_member",
        ["id", "project_id", "user_id", "dept_id", "role_in_project", "allocation",
         "join_date", "leave_date", "status", "create_by", "create_time", "update_by",
         "update_time", "deleted", "tenant_id"],
        member_rows,
    )
    target.commit()

    print("[8/11] 迁移任务 ...", flush=True)
    task_map: dict[int, int] = {}
    valid_tasks = [t for t in src_tasks if int(t["project"] or 0) in project_map]
    task_project_by_old = {
        int(t["id"]): project_map.get(int(t["project"] or 0), 0) for t in valid_tasks
    }
    skipped_tasks = len(src_tasks) - len(valid_tasks)
    for t in valid_tasks:
        task_map[int(t["id"])] = next_id()
    task_rows = []
    for t in valid_tasks:
        old_id = int(t["id"])
        new_id = task_map[old_id]
        parent_new = task_map.get(int(t["parent"] or 0), 0) if int(t["parent"] or 0) > 0 else 0
        project_new = project_map.get(int(t["project"] or 0), 0)
        stage_new = stage_map.get(int(t["execution"] or 0), 0)
        owner_id = int(user_id_by_account.get(str(t["assignedTo"] or "").strip(), 0) or 0)
        status = map_task_status(t["status"])
        opened_at = dt(t["openedDate"]) or now
        updated_at = dt(t["lastEditedDate"]) or dt(t["finishedDate"]) or dt(t["closedDate"]) or opened_at
        creator = int(user_id_by_account.get(str(t["openedBy"] or "").strip(), 0) or 0)
        updater = int(user_id_by_account.get(str(t["lastEditedBy"] or t["closedBy"] or "").strip(), 0) or 0)
        task_plan_hours = money(t["estimate"])
        if task_plan_hours > 1_000_000:
            task_plan_hours = 0.0  # 禅道存在 1e16 的占位脏值
        task_rows.append(
            (
                new_id, project_new, stage_new, parent_new, f"ZT-T{old_id}",
                text(t["name"], 200), owner_id, date_val(t["estStarted"]), date_val(t["deadline"]),
                round(task_plan_hours, 2), round(effort_hours_by_task.get(old_id, 0), 2),
                0, 100.0 if status == "DONE" else 0.0, map_task_priority(t["pri"]),
                status, "", map_task_type(t["type"]), creator, opened_at, updater, updated_at, 0, 1,
            )
        )
    insert_many(
        target, "t_prj_task",
        ["id", "project_id", "stage_id", "parent_id", "task_code", "task_name", "owner_id",
         "plan_start", "plan_end", "plan_hours", "actual_hours", "weight", "progress",
         "priority", "status", "depend_on", "task_type", "create_by", "create_time",
         "update_by", "update_time", "deleted", "tenant_id"],
        task_rows,
    )
    target.commit()

    print("[9/11] 迁移工时日志（zt_effort）...", flush=True)
    src_stream_cfg = dict(source_env)
    stream = connect(
        src_stream_cfg,
        host_key="MYSQL_HOST",
        port_key="MYSQL_PORT",
        user_key="MYSQL_USER",
        password_key="MYSQL_PASSWORD",
        db_key="MYSQL_DATABASE",
        cursor=pymysql.cursors.SSDictCursor,
    )
    stream.autocommit(True)
    worklog_cols = [
        "id", "worklog_no", "user_id", "dept_id", "project_id", "task_id", "issue_id",
        "log_date", "total_hours", "content", "problem", "plan", "status", "is_late",
        "late_days", "risk_flag", "submit_time", "submit_at", "confirm_by", "confirm_time",
        "reject_reason", "create_by", "create_time", "update_by", "update_time", "deleted",
        "tenant_id", "log_type",
    ]
    item_cols = [
        "id", "worklog_id", "project_id", "task_id", "issue_id", "hours", "content",
        "progress_after", "create_by", "create_time", "update_by", "update_time", "deleted", "tenant_id",
    ]
    worklog_rows: list[tuple] = []
    item_rows: list[tuple] = []
    created_logs = 0
    skipped_logs = 0
    clamped_logs = 0
    processed = 0
    inserted_logs = 0
    started = time_module.time()
    with stream.cursor(pymysql.cursors.SSDictCursor) as scur:
        scur.execute(
            """SELECT e.id, e.objectID, e.account, e.date, e.consumed, e.work
               FROM zt_effort e
               WHERE e.deleted='0' AND e.date IS NOT NULL AND e.date >= '1990-01-01'
                 AND e.consumed > 0
               ORDER BY e.id"""
        )
        while True:
            rows = scur.fetchmany(2000)
            if not rows:
                break
            processed += len(rows)
            for r in rows:
                old_task = int(r["objectID"] or 0)
                target_task = task_map.get(old_task)
                account = str(r["account"] or "").strip()
                uid = int(user_id_by_account.get(account, 0) or 0)
                log_date = date_val(r["date"])
                target_project = task_project_by_old.get(old_task, 0)
                if not target_task or not uid or log_date is None or not target_project:
                    skipped_logs += 1
                    continue
                hours = round(money(r["consumed"]), 2)
                if hours > 999.99:
                    hours = 999.99
                    clamped_logs += 1
                content = text(r["work"]) or "禅道工时记录"
                log_id = next_id()
                item_id = next_id()
                created_time = datetime.combine(log_date, time(18, 0, 0))
                dept_id = user_dept_map.get(uid, root_dept_id)
                worklog_rows.append(
                    (
                        log_id, f"WLZT{int(r['id']):09d}", uid, dept_id, target_project,
                        target_task, 0, log_date, hours, content, "", "", "CONFIRMED",
                        0, 0, 0, log_date, created_time, 0, log_date, "", uid, created_time,
                        uid, created_time, 0, 1, "PROJECT",
                    )
                )
                item_rows.append(
                    (
                        item_id, log_id, target_project, target_task, 0, hours,
                        content[:1000], 0, uid, created_time, uid, created_time, 0, 1,
                    )
                )
                created_logs += 1
                if len(worklog_rows) >= 2000:
                    insert_many(target, "t_wl_worklog", worklog_cols, worklog_rows, batch=2000)
                    insert_many(target, "t_wl_item", item_cols, item_rows, batch=2000)
                    target.commit()
                    inserted_logs += len(worklog_rows)
                    worklog_rows.clear()
                    item_rows.clear()
            if processed % 40000 == 0:
                print(f"  已读取 {processed} 条，已写入 {inserted_logs + len(worklog_rows)} 条 ...", flush=True)
    if worklog_rows:
        insert_many(target, "t_wl_worklog", worklog_cols, worklog_rows, batch=2000)
        insert_many(target, "t_wl_item", item_cols, item_rows, batch=2000)
        target.commit()
        inserted_logs += len(worklog_rows)
    stream.close()
    # 任务实际工时与迁入的工时明细保持一致（源任务自带的 consumed 可能和有效工时日志有偏差）
    with target.cursor() as cur:
        cur.execute(
            """UPDATE t_prj_task t
               LEFT JOIN (
                   SELECT task_id, ROUND(SUM(hours), 2) AS h
                   FROM t_wl_item WHERE deleted=0 GROUP BY task_id
               ) x ON x.task_id = t.id
               SET t.actual_hours = COALESCE(x.h, 0)"""
        )
    target.commit()
    print(
        f"  工时读取 {processed}，写入 {inserted_logs}，跳过 {skipped_logs}，"
        f"超限截断 {clamped_logs}（耗时 {time_module.time()-started:.1f}s）",
        flush=True,
    )

    print("[10/11] 迁移 Bug / 生产问题及历史记录（zt_action）...", flush=True)

    def load_actions(sql: str) -> dict[int, list[dict[str, object]]]:
        """流式读取禅道 action，按对象 ID 分组（时间正序）。"""
        grouped: dict[int, list[dict[str, object]]] = defaultdict(list)
        act_stream = connect(
            source_env,
            host_key="MYSQL_HOST",
            port_key="MYSQL_PORT",
            user_key="MYSQL_USER",
            password_key="MYSQL_PASSWORD",
            db_key="MYSQL_DATABASE",
            cursor=pymysql.cursors.SSDictCursor,
        )
        act_stream.autocommit(True)
        try:
            with act_stream.cursor(pymysql.cursors.SSDictCursor) as scur:
                scur.execute(sql)
                while True:
                    chunk = scur.fetchmany(2000)
                    if not chunk:
                        break
                    for r in chunk:
                        grouped[int(r["objectID"])].append(
                            {
                                "actor": r["actor"],
                                "action": r["action"],
                                "date": r["date"],
                                "comment": r["comment"],
                                "extra": r["extra"],
                            }
                        )
        finally:
            act_stream.close()
        return grouped

    bug_actions = load_actions(
        """SELECT a.objectID, a.actor, a.action, a.date, a.comment, a.extra
           FROM zt_action a
           JOIN zt_bug b ON b.id = a.objectID AND b.deleted='0'
           WHERE a.objectType='bug'
           ORDER BY a.objectID, a.date, a.id"""
    )
    prod_actions = load_actions(
        """SELECT a.objectID, a.actor, a.action, a.date, a.comment, a.extra
           FROM zt_action a
           JOIN zt_story s ON s.id = a.objectID AND s.deleted='0' AND s.type='requirement'
           WHERE a.objectType IN ('story','requirement')
           ORDER BY a.objectID, a.date, a.id"""
    )
    display_name_by_account = {
        str(u["account"]): text(u["realname"], 64) or str(u["account"])
        for u in src_users
    }
    print(
        f"  历史动作：Bug {sum(len(v) for v in bug_actions.values())} 条，"
        f"生产问题 {sum(len(v) for v in prod_actions.values())} 条",
        flush=True,
    )
    issue_cols = [
        "id", "issue_no", "issue_type", "project_id", "product_id", "title", "description",
        "severity", "priority", "status", "resolution", "owner_id", "reporter_id",
        "found_date", "expect_finish_date", "close_date", "resolved_by", "resolved_at",
        "reject_source", "reject_reason", "reject_by", "reject_at", "reject_count",
        "rejectable", "remark", "actual_hours", "create_by", "create_time", "update_by",
        "update_time", "deleted", "tenant_id",
    ]
    log_cols = [
        "id", "issue_id", "action", "field", "old_value", "new_value", "content",
        "operator_id", "create_by", "create_time", "update_by", "update_time",
        "deleted", "tenant_id",
    ]
    issue_rows = []
    issue_log_rows = []
    bug_issue_map: dict[int, tuple[int, int]] = {}
    for b in src_bugs:
        old_id = int(b["id"])
        project_new = project_map.get(int(b["project"] or 0), 0)
        if not project_new:
            project_new = exec_project_map.get(int(b["execution"] or 0), 0)
        product_new = product_map.get(int(b["product"] or 0), 0)
        src_status = str(b["status"] or "")
        closed = src_status in ("resolved", "closed")
        reporter_id = int(user_id_by_account.get(str(b["openedBy"] or "").strip(), 0) or 0)
        owner_id = int(user_id_by_account.get(str(b["assignedTo"] or "").strip(), 0) or 0)
        closer_id = int(
            user_id_by_account.get(str(b["closedBy"] or b["resolvedBy"] or "").strip(), 0) or 0
        )
        opened_at = dt(b["openedDate"]) or now
        updated_at = dt(b["lastEditedDate"]) or dt(b["closedDate"]) or dt(b["resolvedDate"]) or opened_at
        title = text(b["title"], 200)
        steps = rewrite_zentao_images(
            text(b["steps"]),
            file_ids_by_zt_id=zentao_file_pms_ids,
            pathname_to_zt_id=zentao_path_to_id,
        )
        header = (
            f"<p><b>来源：禅道 Bug #{old_id}</b></p>"
            f"<p><b>原状态：</b>{src_status}；<b>原结论：</b>{text(b['resolution']) or '—'}</p>"
        )
        if len(text(b["title"])) > 200:
            header += f"<p><b>原标题：</b>{text(b['title'])}</p>"
        description = header + (steps if steps else "<p>（无描述）</p>")
        close_at = date_val(b["closedDate"]) or date_val(b["resolvedDate"]) if closed else None
        found_at = dt(b["openedDate"]) or now
        issue_id = next_id()
        issue_no = f"BUG-ZT{old_id:05d}"
        bug_issue_map[old_id] = (issue_id, project_new)
        issue_rows.append(
            (
                issue_id, issue_no, "BUG", project_new, product_new, title,
                description, map_bug_severity(b["severity"]), map_bug_priority(b["pri"]),
                "CLOSED" if closed else "OPEN", "FIXED" if closed else "",
                owner_id, reporter_id, found_at, date_val(b["deadline"]), close_at,
                closer_id if closed else 0, dt(b["closedDate"]) or dt(b["resolvedDate"]) if closed else None,
                "", "", 0, None, 0, 0,
                f"禅道BugID:{old_id}；原状态:{src_status}；原结论:{text(b['resolution']) or '—'}",
                0, reporter_id, opened_at,
                int(user_id_by_account.get(str(b["lastEditedBy"] or "").strip(), 0) or 0) or reporter_id,
                updated_at, 0, 1,
            )
        )
        issue_log_rows.extend(
            build_issue_logs(
                bug_actions.get(old_id, []),
                issue_id=issue_id,
                issue_no=issue_no,
                fallback_operator=reporter_id,
                fallback_time=opened_at,
                operator_ids=user_id_by_account,
                display_names=display_name_by_account,
            )
        )
        if len(issue_rows) >= 1000:
            insert_many(target, "t_iss_issue", issue_cols, issue_rows)
            insert_many(target, "t_iss_issue_log", log_cols, issue_log_rows)
            target.commit()
            issue_rows.clear()
            issue_log_rows.clear()
    if issue_rows:
        insert_many(target, "t_iss_issue", issue_cols, issue_rows)
        insert_many(target, "t_iss_issue_log", log_cols, issue_log_rows)
        target.commit()

    del bug_actions
    # 生产问题：来自 zt_story.type='requirement'（非 zt_issue）
    prod_issue_rows = []
    prod_log_rows = []
    prod_issue_map: dict[int, tuple[int, int]] = {}
    for s in src_prod_stories:
        old_id = int(s["id"])
        summary_project = int(s["project"] or 0)
        target_project = project_map.get(summary_project, 0)
        if not target_project:
            target_project = project_map.get(prod_project_fallback.get(old_id, 0), 0)
        product_old = int(s["summary_product"] or s["product"] or 0)
        target_product = product_map.get(product_old, 0)
        src_status = str(s["status"] or "")
        closed = src_status == "closed"
        reporter_account = str(s["openedBy"] or s["summary_user"] or "").strip()
        reporter_id = int(user_id_by_account.get(reporter_account, 0) or 0)
        assigned = str(s["assignedTo"] or "").strip()
        owner_id = 0 if assigned in ("", "closed") else int(user_id_by_account.get(assigned, 0) or 0)
        closer_id = int(user_id_by_account.get(str(s["closedBy"] or "").strip(), 0) or 0)
        opened_at = dt(s["openedDate"]) or dt(s["summary_time"]) or now
        closed_at = dt(s["closedDate"])
        updated_at = closed_at or opened_at
        spec_row = storyspec_latest.get(old_id) or {}
        spec = rewrite_zentao_images(
            text(spec_row.get("spec")),
            file_ids_by_zt_id=zentao_file_pms_ids,
            pathname_to_zt_id=zentao_path_to_id,
        )
        verify = rewrite_zentao_images(
            text(spec_row.get("verify")),
            file_ids_by_zt_id=zentao_file_pms_ids,
            pathname_to_zt_id=zentao_path_to_id,
        )
        title = text(s["title"], 200)
        header = (
            f"<p><b>来源：禅道生产问题（需求）# {old_id}</b></p>"
            f"<p><b>原状态：</b>{src_status}；<b>原整体状态：</b>{s['overallStatus'] if s['overallStatus'] is not None else '—'}；"
            f"<b>原来源：</b>{text(s['source_type']) or '—'}；<b>原关闭结论：</b>{text(s['closedReason']) or '—'}</p>"
        )
        if len(text(s["title"])) > 200:
            header += f"<p><b>原标题：</b>{text(s['title'])}</p>"
        if text(s["summary_remark"]):
            header += f"<p><b>禅道备注：</b>{text(s['summary_remark'])}</p>"
        description = header + (spec if spec else "<p>（无描述）</p>")
        if verify:
            description += f"<p><b>验证说明：</b>{verify}</p>"
        expect_date = date_val(s["test_plan_time"]) or date_val(s["dev_plan_time"])
        remark = (
            f"禅道生产问题ID:{old_id}；原状态:{src_status}；原关闭结论:{text(s['closedReason']) or '—'}"
        )[:500]
        issue_no = f"PRD-ZT{old_id:05d}"
        issue_id = next_id()
        prod_issue_map[old_id] = (issue_id, target_project)
        prod_issue_rows.append(
            (
                issue_id, issue_no, "PROD", target_project, target_product, title,
                description, "MEDIUM", map_bug_priority(s["pri"]),
                "CLOSED" if closed else "OPEN", "FIXED" if closed else "",
                owner_id, reporter_id, opened_at, expect_date,
                date_val(closed_at) if closed else None,
                closer_id if closed else 0,
                closed_at if closed else None,
                "", "", 0, None, 0, 0, remark, 0, reporter_id, opened_at,
                closer_id or reporter_id, updated_at, 0, 1,
            )
        )
        prod_log_rows.extend(
            build_issue_logs(
                prod_actions.get(old_id, []),
                issue_id=issue_id,
                issue_no=issue_no,
                fallback_operator=reporter_id,
                fallback_time=opened_at,
                operator_ids=user_id_by_account,
                display_names=display_name_by_account,
            )
        )
    if prod_issue_rows:
        insert_many(target, "t_iss_issue", issue_cols, prod_issue_rows)
        insert_many(target, "t_iss_issue_log", log_cols, prod_log_rows)
    target.commit()
    print(f"  生产问题写入 {len(prod_issue_rows)} 条", flush=True)

    print("[11/11] 迁移原始需求（ql_sale_story）...", flush=True)
    module_names = {
        int(r["id"]): text(r["name"])
        for r in src_modules
        if r.get("id") and r.get("name")
    }
    # 原始需求附件按需求 ID 分组；有效图片附件用于正文缺失内嵌图时兜底
    sale_files_by_story: dict[int, list[dict[str, object]]] = defaultdict(list)
    sale_image_pms_ids: dict[int, list[int]] = defaultdict(list)
    for f in src_files:
        if str(f.get("objectType") or "").strip() != "salerstory":
            continue
        story_id = int(f.get("objectID") or 0)
        sale_files_by_story[story_id].append(f)
        ext = text(f.get("extension")).strip().lower().lstrip(".")
        size = int(f.get("size") or 0)
        # 禅道旧图片里混有 342 字节的失效 HTML 占位，过滤掉
        if ext in _REQ_IMG_EXT and size > 1024:
            zt_id = int(f.get("id") or 0)
            pms_id = int(zentao_file_pms_ids.get(zt_id, 0) or 0)
            if pms_id:
                sale_image_pms_ids[story_id].append(pms_id)
    requirement_rows = build_requirement_rows(
        src_sale_stories,
        ext_by_id,
        user_id_by_account=user_id_by_account,
        user_dept_map=user_dept_map,
        module_names=module_names,
        now=now,
        file_ids_by_zt_id=zentao_file_pms_ids,
        sale_image_pms_ids=dict(sale_image_pms_ids),
    )
    insert_many(target, "t_crm_requirement", REQUIREMENT_COLS, requirement_rows)
    target.commit()
    print(f"  原始需求写入 {len(requirement_rows)} 条", flush=True)

    # 原始需求附件与正文内嵌图对应的文件元数据（zentao 桶，按需代理下载）
    req_id_by_code = {str(row[1]): int(row[0]) for row in requirement_rows}
    file_by_zt_id = {int(f.get("id") or 0): f for f in src_files if f.get("id")}
    req_file_rows: list[tuple] = []
    req_link_rows: list[tuple] = []
    seen_req_files: set[tuple[int, int]] = set()
    req_sys_file_ids: set[int] = set()

    def add_req_file(old_id: int, f: dict[str, object]) -> None:
        req_id = req_id_by_code.get(f"REQ-ZT{old_id:05d}")
        if not req_id:
            return
        zt_id = int(f.get("id") or 0)
        pms_id = int(zentao_file_pms_ids.get(zt_id, 0) or 0)
        pathname = text(f.get("pathname"), 512).strip().lstrip("/")
        if not pms_id or not pathname or (req_id, pms_id) in seen_req_files:
            return
        ext = text(f.get("extension")).strip().lower().lstrip(".")
        try:
            size = int(f.get("size") or 0)
        except (TypeError, ValueError):
            size = 0
        if ext in _REQ_IMG_EXT and size <= 1024:
            return
        seen_req_files.add((req_id, pms_id))
        file_name = text(f.get("title"), 256).strip() or pathname.rsplit("/", 1)[-1]
        if ext and "." not in file_name:
            file_name = f"{file_name}.{ext}"
        created_at = dt(f.get("addedDate")) or now
        creator_id = int(user_id_by_account.get(str(f.get("addedBy") or "").strip(), 0) or 0)
        # t_sys_file 主键 file_id 全局唯一；同一文件被多个需求引用时只写一条文件元数据，关联表各自挂接
        if pms_id not in req_sys_file_ids:
            req_sys_file_ids.add(pms_id)
            req_file_rows.append(
                (
                    pms_id,
                    pathname[:128],
                    file_name,
                    zentao_external_url(pathname),
                    size,
                    zentao_attachment_mime(ext, file_name),
                    "zentao",
                    "REQUIREMENT",
                    req_id,
                    creator_id,
                    created_at,
                    creator_id,
                    created_at,
                    0,
                    1,
                )
            )
        req_link_rows.append(
            (
                next_id(),
                req_id,
                pms_id,
                file_name,
                size,
                creator_id,
                created_at,
                creator_id,
                created_at,
                0,
                1,
            )
        )

    for story_id, story_files in sale_files_by_story.items():
        for f in story_files:
            add_req_file(story_id, f)
    for old_id, content in ext_by_id.items():
        for zt_id in requirement_image_ids(content):
            f = file_by_zt_id.get(zt_id)
            if f:
                add_req_file(old_id, f)

    print("迁移附件元数据（zt_file，文件内容按需代理禅道匿名链接）...", flush=True)
    file_cols = [
        "id", "file_key", "origin_name", "storage_path", "size", "mime", "bucket",
        "biz_type", "biz_id", "create_by", "create_time", "update_by", "update_time",
        "deleted", "tenant_id",
    ]
    attachment_cols = [
        "id", "project_id", "biz_type", "biz_id", "file_id", "file_name", "size",
        "create_by", "create_time", "update_by", "update_time", "deleted", "tenant_id",
    ]
    file_rows: list[tuple] = []
    attachment_rows: list[tuple] = []
    for f in src_files:
        obj_type = str(f.get("objectType") or "").strip()
        obj_id = int(f.get("objectID") or 0)
        if obj_type == "bug":
            file_target = bug_issue_map.get(obj_id)
            if not file_target:
                continue
            biz_type, biz_id, target_project = "ISSUE", file_target[0], file_target[1]
        elif obj_type == "story":
            file_target = prod_issue_map.get(obj_id)
            if not file_target:
                continue
            biz_type, biz_id, target_project = "ISSUE", file_target[0], file_target[1]
        elif obj_type == "task":
            target_task = task_map.get(obj_id)
            if not target_task:
                continue
            biz_type, biz_id = "TASK", target_task
            target_project = task_project_by_old.get(obj_id, 0)
        else:
            continue

        pathname = text(f.get("pathname"), 512).strip().lstrip("/")
        if not pathname:
            continue
        file_name = text(f.get("title"), 256).strip() or pathname.rsplit("/", 1)[-1]
        ext = text(f.get("extension")).strip().lower().lstrip(".")
        if not ext and "." in file_name:
            ext = file_name.rsplit(".", 1)[1].strip().lower()
        try:
            size = int(f.get("size") or 0)
        except (TypeError, ValueError):
            size = 0
        created_at = dt(f.get("addedDate")) or now
        creator_account = str(f.get("addedBy") or "").strip()
        creator_id = int(user_id_by_account.get(creator_account, 0) or 0)
        file_id = int(zentao_file_pms_ids.get(int(f.get("id") or 0), 0) or next_id())
        attachment_id = next_id()
        file_rows.append(
            (
                file_id,
                pathname[:128],
                file_name,
                zentao_external_url(pathname),
                size,
                zentao_attachment_mime(ext, file_name),
                "zentao",
                biz_type,
                biz_id,
                creator_id,
                created_at,
                creator_id,
                created_at,
                0,
                1,
            )
        )
        attachment_rows.append(
            (
                attachment_id,
                int(target_project or 0),
                biz_type,
                biz_id,
                file_id,
                file_name,
                size,
                creator_id,
                created_at,
                creator_id,
                created_at,
                0,
                1,
            )
        )
    # 同一 zt_file 同时作为业务附件和需求内嵌图出现时，t_sys_file 只保留业务附件那条元数据，避免主键重复
    biz_file_ids = {row[0] for row in file_rows}
    req_file_rows = [row for row in req_file_rows if row[0] not in biz_file_ids]
    insert_many(target, "t_sys_file", file_cols, file_rows)
    insert_many(target, "t_prj_attachment", attachment_cols, attachment_rows)
    if req_file_rows:
        insert_many(target, "t_sys_file", file_cols, req_file_rows)
    req_link_cols = [
        "id", "requirement_id", "file_id", "file_name", "size",
        "create_by", "create_time", "update_by", "update_time", "deleted", "tenant_id",
    ]
    if req_link_rows:
        insert_many(target, "t_crm_requirement_file", req_link_cols, req_link_rows)
    target.commit()
    print(
        f"  附件元数据写入 {len(attachment_rows)} 条"
        f"（跳过 {len(src_files) - len(attachment_rows)} 条未关联/未迁移文件），"
        f"原始需求附件 {len(req_link_rows)} 条",
        flush=True,
    )

    target.commit()
    print("迁移完成，开始校验 ...", flush=True)
    split_codes_sql = "'" + "','".join(SPLIT_DEPT_CODES) + "'"
    checks = {
        "depts_zt": (
            "SELECT COUNT(*) c FROM t_sys_dept WHERE dept_code LIKE 'ZT\\_D%' "
            f"OR dept_code IN ({split_codes_sql})"
        ),
        "users_zt": "SELECT COUNT(*) c FROM t_sys_user WHERE employee_no='ZENTAO'",
        "products": "SELECT COUNT(*) c FROM t_crm_product",
        "projects": "SELECT COUNT(*) c FROM t_prj_project",
        "stages": "SELECT COUNT(*) c FROM t_prj_stage",
        "members": "SELECT COUNT(*) c FROM t_prj_member",
        "tasks": "SELECT COUNT(*) c FROM t_prj_task",
        "worklogs": "SELECT COUNT(*) c FROM t_wl_worklog",
        "worklog_items": "SELECT COUNT(*) c FROM t_wl_item",
        "issues": "SELECT COUNT(*) c FROM t_iss_issue",
        "prod_issues": "SELECT COUNT(*) c FROM t_iss_issue WHERE issue_type='PROD'",
        "statuses": "SELECT COUNT(*) c FROM t_iss_issue WHERE status='CLOSED'",
        "issue_logs": "SELECT COUNT(*) c FROM t_iss_issue_log",
        "requirements": "SELECT COUNT(*) c FROM t_crm_requirement",
        "requirement_files": "SELECT COUNT(*) c FROM t_crm_requirement_file",
        "attachments": "SELECT COUNT(*) c FROM t_prj_attachment",
    }
    for name, sql in checks.items():
        print(f"  {name}: {tq(sql)[0]['c']}")
    hours_src = sq(
        """SELECT ROUND(SUM(consumed),2) h FROM zt_effort
           WHERE deleted='0' AND date IS NOT NULL AND date >= '1990-01-01' AND consumed > 0"""
    )[0]["h"]
    hours_dst = tq("SELECT ROUND(SUM(total_hours),2) h FROM t_wl_worklog")[0]["h"]
    print(f"  工时总额（源有效口径 vs 目标）：{hours_src} vs {hours_dst}")
    print(f"  跳过任务 {skipped_tasks}，跳过工时 {skipped_logs}")

    source.close()
    target.close()


if __name__ == "__main__":
    main()
