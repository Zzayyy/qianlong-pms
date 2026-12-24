"""一次性小脚本: 回填禅道迁移项目已有阶段的 weight 权重.

背景:
- 老 migrate_zentao.py 把 t_prj_stage.weight 硬编码写成了 0, 而禅道阶段行
  (type='stage') 的 percent 字段实际是 zt_stage 模板权重 (需求10/设计10/开发50/测试15/运维10);
- 本脚本只更新 weight 字段, 不改 progress / plan_start / plan_end 等任何其它列;
- 匹配规则与 migrate_zentao.py 当年生成 seq 的顺序一致: 按项目下源 zt_project 记录 id 升序
  对应 seq=1..N, 并二次核对 stage_name 一致; 被人工改名/删过的阶段跳过并打印, 不写库;
- 禅道库只读, 所有写操作只发生在 PMS 库; --apply 执行前先把旧值写入回滚 JSON.

用法 (在 backend/ 目录下执行):
    py -3.12 scripts/backfill_stage_weights.py                 # 只预览, 不写库
    py -3.12 scripts/backfill_stage_weights.py --apply         # 真正更新 weight 并生成回滚文件
    py -3.12 scripts/backfill_stage_weights.py --rollback <回滚.json>          # 预览回滚
    py -3.12 scripts/backfill_stage_weights.py --rollback <回滚.json> --apply  # 执行回滚
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

SCRIPTS = Path(__file__).resolve().parent
ROOT = SCRIPTS.parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from migrate_zentao import connect, load_env, load_source_env, money, text  # noqa: E402

_ZENTAO_PROJECT_RE = re.compile(r"^\s*禅道项目ID:(\d+)")


def build_parser() -> argparse.ArgumentParser:
    """构造参数解析器."""
    parser = argparse.ArgumentParser(description="回填禅道迁移项目的阶段 weight")
    parser.add_argument("--apply", action="store_true", help="真正写库; 缺省只预览")
    parser.add_argument("--rollback", default="", help="从回滚 JSON 文件恢复原 weight")
    return parser


def _open_source():
    source_env = load_source_env()
    source = connect(
        source_env,
        host_key="MYSQL_HOST",
        port_key="MYSQL_PORT",
        user_key="MYSQL_USER",
        password_key="MYSQL_PASSWORD",
        db_key="MYSQL_DATABASE",
    )
    source.autocommit(True)
    return source


def run_backfill(apply: bool) -> None:
    source = _open_source()
    target = connect(load_env(ROOT / ".env"))
    try:
        with source.cursor() as cur:
            cur.execute(
                """SELECT id, project, type, name, percent
                   FROM zt_project
                   WHERE deleted='0' AND type IN ('sprint', 'stage')
                   ORDER BY project, id"""
            )
            src_children = cur.fetchall()

        # 按父项目分组, 组内按源 id 升序编号 seq (与 migrate_zentao.py 的 seq_counter 一致)
        src_by_project_seq: dict[int, dict[int, dict[str, Any]]] = {}
        for item in src_children:
            pid = int(item["project"] or 0)
            seq_map = src_by_project_seq.setdefault(pid, {})
            seq_map[len(seq_map) + 1] = item

        with target.cursor() as cur:
            cur.execute(
                """SELECT id, project_name, remark
                   FROM t_prj_project
                   WHERE deleted=0 AND remark LIKE '禅道项目ID:%'
                   ORDER BY id"""
            )
            pms_projects = cur.fetchall()

            proj_by_id: dict[int, dict[str, Any]] = {}
            for row in pms_projects:
                m = _ZENTAO_PROJECT_RE.match(str(row["remark"] or ""))
                if m:
                    row["oldProjectId"] = int(m.group(1))
                    proj_by_id[int(row["id"])] = row

            if not proj_by_id:
                print("未找到带 禅道项目ID 标记的迁移项目, 无需处理.")
                return

            placeholders = ", ".join(["%s"] * len(proj_by_id))
            cur.execute(
                f"""SELECT id, project_id, stage_name, seq, weight
                    FROM t_prj_stage
                    WHERE deleted=0 AND project_id IN ({placeholders})
                    ORDER BY project_id, seq, id""",
                list(proj_by_id.keys()),
            )
            pms_stages = cur.fetchall()

        updates: list[tuple[float, int]] = []
        backup_items: list[dict[str, Any]] = []
        samples: list[str] = []
        skipped_missing: list[str] = []
        skipped_renamed: list[str] = []
        already_ok = 0

        for stage in pms_stages:
            pid = int(stage["project_id"])
            proj = proj_by_id[pid]
            seq = int(stage["seq"] or 0)
            src = src_by_project_seq.get(int(proj["oldProjectId"]), {}).get(seq)
            label = f"{proj['project_name']} / seq={seq} {stage['stage_name']}"
            if src is None:
                skipped_missing.append(label)
                continue
            expected_name = text(src["name"], 128)
            if str(stage["stage_name"] or "") != expected_name:
                skipped_renamed.append(f"{label} (源名称: {expected_name})")
                continue

            new_weight = round(
                money(src["percent"], 0) if src["type"] == "stage" else 0.0, 2
            )
            old_weight = round(float(stage["weight"] or 0), 2)
            if abs(old_weight - new_weight) < 0.0001:
                already_ok += 1
                continue
            sid = int(stage["id"])
            updates.append((new_weight, sid))
            backup_items.append(
                {
                    "id": str(sid),
                    "projectName": str(proj["project_name"]),
                    "stageName": str(stage["stage_name"]),
                    "oldWeight": old_weight,
                    "newWeight": new_weight,
                }
            )
            if len(samples) < 20:
                samples.append(
                    f"  {label}: {old_weight:.2f} -> {new_weight:.2f} ({src['type']})"
                )

        print(
            f"匹配概览: 迁移项目 {len(proj_by_id)} 个, 未删除阶段 {len(pms_stages)} 条 | "
            f"待更新 {len(updates)} 条, 已是一致 {already_ok} 条, "
            f"名称不一致跳过 {len(skipped_renamed)} 条, 找不到源 seq 跳过 {len(skipped_missing)} 条"
        )
        for line in samples:
            print(line)
        if len(updates) > len(samples):
            print(f"  ... 其余 {len(updates) - len(samples)} 条省略打印")
        for title, rows in (
            ("名称不一致跳过 (为保护人工修改未动)", skipped_renamed[:10]),
            ("找不到源 seq 跳过 (可能人工新增/调整过)", skipped_missing[:10]),
        ):
            if rows:
                print(title + ":")
                for line in rows:
                    print("  - " + line)

        if not apply:
            print("\n当前为预览模式 (未写库)。确认无误后加 --apply 执行。")
            return
        if not updates:
            print("\n没有需要更新的记录。")
            return

        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = (
            Path(tempfile.gettempdir()) / f"stage_weights_rollback_{stamp}.json"
        )
        backup_path.write_text(
            json.dumps(backup_items, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"\n回滚备份已写入: {backup_path}")

        try:
            with target.cursor() as cur:
                cur.executemany(
                    "UPDATE t_prj_stage SET weight=%s WHERE id=%s", updates
                )
            target.commit()
        except Exception:
            target.rollback()
            raise
        print(f"已提交更新 {len(updates)} 个阶段的 weight (仅改 weight 字段)。")
    finally:
        source.close()
        target.close()


def run_rollback(path: str, apply: bool) -> None:
    backup_items = json.loads(Path(path).read_text(encoding="utf-8"))
    pairs = [
        (round(float(item["oldWeight"]), 2), int(item["id"])) for item in backup_items
    ]
    print(f"回滚文件共 {len(pairs)} 条记录: {path}")
    for item in backup_items[:10]:
        print(f"  {item['projectName']} / {item['stageName']}: 恢复为 {item['oldWeight']}")

    if not apply:
        print("\n当前为预览模式 (未写库)。确认回滚请再加 --apply。")
        return

    target = connect(load_env(ROOT / ".env"))
    try:
        with target.cursor() as cur:
            cur.executemany(
                "UPDATE t_prj_stage SET weight=%s WHERE id=%s", pairs
            )
        target.commit()
        print(f"已回滚恢复 {len(pairs)} 个阶段的 weight。")
    except Exception:
        target.rollback()
        raise
    finally:
        target.close()


def main() -> None:
    args = build_parser().parse_args()
    if args.rollback:
        run_rollback(str(args.rollback), bool(args.apply))
    else:
        run_backfill(bool(args.apply))


if __name__ == "__main__":
    main()
