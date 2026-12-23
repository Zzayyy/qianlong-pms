"""临时脚本：禅道 ql_sale_story -> PMS 原始需求（t_crm_requirement）。

只处理禅道销售需求，不触碰 PMS 其他业务数据；可重复执行：
每次先删除 req_code 以 REQ-ZT 开头的旧记录，再按禅道当前数据重建。
禅道连接只读，所有写操作只发生在 PMS 库。
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from migrate_zentao import (  # noqa: E402
    REQUIREMENT_COLS,
    build_requirement_rows,
    connect,
    insert_many,
    load_env,
    load_source_env,
    text,
)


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

    def sq(sql: str):
        with source.cursor() as cur:
            cur.execute(sql)
            return cur.fetchall()

    def tq(sql: str):
        with target.cursor() as cur:
            cur.execute(sql)
            return cur.fetchall()

    stories = sq(
        """SELECT id, seriNo, productLineId, title, source, storyType, status,
                  checkTime, planEndTime, expecteDeliverTime, storyEndTime,
                  developEndTime, testEndTime, deliverTime, endTime,
                  contract_no, contract_name, contract_signdate, contract_money,
                  createdBy, createdDate, lastEditDate, updatedDate, deleted
           FROM ql_sale_story WHERE deleted='0' ORDER BY id"""
    )
    ext_rows = sq("SELECT id, content FROM ql_sale_story_ext")
    module_rows = sq("SELECT id, name FROM zt_module")
    ext_by_id = {int(r["id"]): text(r["content"]) for r in ext_rows if r.get("id")}
    module_names = {
        int(r["id"]): text(r["name"])
        for r in module_rows
        if r.get("id") and r.get("name")
    }

    user_rows = tq("SELECT id, username, dept_id FROM t_sys_user WHERE deleted=0")
    user_id_by_account = {
        str(r["username"]): int(r["id"]) for r in user_rows if r.get("username")
    }
    user_dept_map = {int(r["id"]): int(r["dept_id"] or 0) for r in user_rows}

    rows = build_requirement_rows(
        stories,
        ext_by_id,
        user_id_by_account=user_id_by_account,
        user_dept_map=user_dept_map,
        module_names=module_names,
        now=datetime.now().replace(microsecond=0),
    )

    with target.cursor() as cur:
        cur.execute("DELETE FROM t_crm_requirement WHERE req_code LIKE 'REQ-ZT%'")
        removed = cur.rowcount
    insert_many(target, "t_crm_requirement", REQUIREMENT_COLS, rows)
    target.commit()

    print(f"禅道原始需求：源 {len(stories)} 条，正文 {len(ext_by_id)} 条", flush=True)
    # 补齐需求正文内嵌图片与 salerstory 附件（可重复执行）
    from migrate_requirement_images import main as backfill_requirement_files  # noqa: E402

    backfill_requirement_files()
    print(f"PMS 旧迁移记录清理：{removed} 条，新写入：{len(rows)} 条", flush=True)
    for status_row in tq(
        """SELECT status, COUNT(*) c FROM t_crm_requirement
           WHERE req_code LIKE 'REQ-ZT%' GROUP BY status ORDER BY c DESC"""
    ):
        print(f"  {status_row['status']}: {status_row['c']}", flush=True)
    for sample in tq(
        """SELECT req_code, req_name, source, status
           FROM t_crm_requirement WHERE req_code LIKE 'REQ-ZT%'
           ORDER BY req_code LIMIT 5"""
    ):
        print(
            f"  {sample['req_code']} {sample['req_name']} "
            f"[{sample['source']}] {sample['status']}",
            flush=True,
        )

    source.close()
    target.close()


if __name__ == "__main__":
    main()
