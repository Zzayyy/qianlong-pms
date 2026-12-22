"""变更记录可见范围测试（部门领导按本部门及下级只读查看）。"""

from __future__ import annotations

from pms.change.api import (
    _can_view_dept_change,
    _change_scope_clause,
    _change_visibility_clauses,
)
from pms.core.context import AuthContext
from pms.project.models import PrjProject

DEPT_ID = 10
SUB_DEPT_ID = 11
OTHER_DEPT = 20


def _context(*, roles: frozenset[str] = frozenset({"DEPT_HEAD"})) -> AuthContext:
    return AuthContext(
        user_id=1,
        username="u1",
        real_name="部门领导",
        dept_id=DEPT_ID,
        dept_path=f"/{DEPT_ID}/",
        roles=roles,
        permissions=frozenset({"change:view"}),
        visible_dept_ids=frozenset({DEPT_ID, SUB_DEPT_ID}),
    )


def test_dept_head_can_view_dept_and_sub_dept_changes() -> None:
    """部门领导可查看本部门及下级部门项目的变更（不受普通成员互看开关影响）。"""
    context = _context()
    assert _can_view_dept_change(context, PrjProject(dept_id=DEPT_ID))
    assert _can_view_dept_change(context, PrjProject(dept_id=SUB_DEPT_ID))
    assert not _can_view_dept_change(context, PrjProject(dept_id=OTHER_DEPT))


def test_dept_change_scope_requires_dept_head_role() -> None:
    """非部门领导即使有部门范围，也不放开部门内他人项目的变更查看。"""
    member = _context(roles=frozenset())
    assert not _can_view_dept_change(member, PrjProject(dept_id=DEPT_ID))
    assert len(_change_visibility_clauses(_context())) == 3
    assert len(_change_visibility_clauses(member)) == 2


def test_mine_scope_only_keeps_personal_clauses() -> None:
    """scope=mine 只保留本人负责/参与条件，部门级可见也收窄；全量范围不再返回全部。"""
    dept_head = _context()
    assert len(_change_visibility_clauses(dept_head, mine_only=True)) == 2
    assert _change_scope_clause(dept_head, scope="mine") is not None
    all_scope = AuthContext(
        user_id=2,
        username="boss",
        real_name="公司领导",
        dept_id=DEPT_ID,
        dept_path=f"/{DEPT_ID}/",
        roles=frozenset({"EXEC"}),
        permissions=frozenset({"change:view"}),
        visible_dept_ids=None,
    )
    assert _change_scope_clause(all_scope) is None
    assert _change_scope_clause(all_scope, scope="mine") is not None
