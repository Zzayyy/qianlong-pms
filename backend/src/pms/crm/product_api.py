"""产品列表接口：报价与方案的基础档案（设计稿 04 §4.2.1）。

权限口径：
- 查看：登录即可（产品档案是全公司共享的基础资料，菜单也是全员可见）；
- 新增 / 编辑 / 删除：`crm:product:manage`，默认只授予「产品总监」与系统管理员。
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from pms.common.response import ok, paged
from pms.core.context import AuthContext
from pms.core.deps import Pagination, get_pagination, get_session, require_permissions
from pms.crm import service
from pms.crm.models import CrmProduct, ProductStatus
from pms.org.models import SysUser
from pms.project.models import PrjProduct, PrjProject
from pms.project.visibility import project_visibility_filter

router = APIRouter(prefix="/api/v1/products", tags=["产品列表"])


class ProductIn(BaseModel):
    """产品新增 / 编辑入参（整体覆盖）。"""

    productName: str = Field(min_length=1, max_length=200)
    category: str = "TRADITIONAL"
    spec: str = Field(default="", max_length=200)
    unit: str = Field(default="", max_length=16)
    # 字数下限在服务层校验，便于返回中文业务提示而不是 422
    description: str = Field(default="", max_length=5000)
    status: str = ProductStatus.ACTIVE
    remark: str = Field(default="", max_length=2000)


def _out(item: CrmProduct) -> dict[str, object]:
    """产品出参（参考价已停用，不再下发）。"""
    return {
        "id": item.id,
        "productCode": item.product_code,
        "productName": item.product_name,
        "category": item.category,
        "spec": item.spec,
        "unit": item.unit,
        "description": item.description or "",
        "status": item.status,
        "source": item.source or "LOCAL",
        "remark": item.remark,
        "createTime": item.create_time.isoformat() if item.create_time else "",
    }


async def _product_project_counts(
    session: AsyncSession, context: AuthContext, product_ids: set[int]
) -> dict[int, int]:
    """按当前用户项目可见范围统计各产品关联项目数（避免泄露不可见项目）。"""
    if not product_ids:
        return {}
    visibility = await project_visibility_filter(session, context)
    stmt = (
        select(PrjProduct.product_id, func.count(func.distinct(PrjProduct.project_id)))
        .join(PrjProject, PrjProject.id == PrjProduct.project_id)
        .where(
            PrjProduct.product_id.in_(product_ids),
            PrjProduct.deleted == 0,
            PrjProject.deleted == 0,
        )
    )
    if visibility is not None:
        stmt = stmt.where(visibility)
    stmt = stmt.group_by(PrjProduct.product_id)
    rows = await session.execute(stmt)
    return {int(product_id): int(count) for product_id, count in rows.all()}


async def _product_projects(
    session: AsyncSession, context: AuthContext, product_id: int
) -> list[dict[str, object]]:
    """当前用户可见的产品关联项目（含项目经理姓名）。"""
    visibility = await project_visibility_filter(session, context)
    stmt = (
        select(PrjProject)
        .join(PrjProduct, PrjProduct.project_id == PrjProject.id)
        .where(
            PrjProduct.product_id == product_id,
            PrjProduct.deleted == 0,
            PrjProject.deleted == 0,
        )
        .order_by(PrjProject.id.desc())
    )
    if visibility is not None:
        stmt = stmt.where(visibility)
    projects = list((await session.execute(stmt)).scalars().all())
    pm_ids = {int(item.pm_id or 0) for item in projects if item.pm_id}
    names: dict[int, str] = {}
    if pm_ids:
        rows = await session.execute(
            select(SysUser.id, SysUser.real_name, SysUser.username).where(
                SysUser.id.in_(pm_ids)
            )
        )
        names = {
            int(user_id): str(real_name or username or "")
            for user_id, real_name, username in rows.all()
        }
    return [
        {
            "id": item.id,
            "projectCode": item.project_code,
            "projectName": item.project_name,
            "status": item.status,
            "pmId": item.pm_id,
            "pmName": names.get(int(item.pm_id or 0), ""),
        }
        for item in projects
    ]


@router.get("", summary="产品列表")
async def list_products(
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("crm:product:view"))],
    pagination: Annotated[Pagination, Depends(get_pagination)],
    keyword: Annotated[str, Query()] = "",
    category: Annotated[str, Query()] = "",
    status: Annotated[str, Query()] = "",
    source: Annotated[str, Query()] = "",
) -> object:
    """分页查询产品档案（`crm:product:view`，默认返回全部；`source` 可筛自建/禅道迁移）。"""
    total = await service.count_products(session, keyword, category, status, source)
    items = await service.list_products(
        session,
        keyword,
        category,
        status,
        source,
        offset=pagination.offset,
        limit=pagination.page_size,
    )
    counts = await _product_project_counts(session, context, {int(item.id) for item in items})
    return paged(
        [{**_out(item), "projectCount": counts.get(int(item.id), 0)} for item in items],
        total,
        pagination.page_num,
        pagination.page_size,
    )


@router.get("/{product_id}", summary="产品详情")
async def product_detail(
    product_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("crm:product:view"))],
) -> object:
    """产品详情（含产品说明与当前用户可见的关联项目）。"""
    product = await service.get_product(session, product_id)
    return ok(
        {
            **_out(product),
            "projects": await _product_projects(session, context, product_id),
        }
    )


@router.post("", summary="新增产品")
async def create_product(
    body: ProductIn,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("crm:product:manage"))],
) -> object:
    """新增产品档案，编码自动生成 `PD-0001`。"""
    product = await service.create_product(
        session,
        context,
        product_name=body.productName,
        category=body.category,
        spec=body.spec,
        unit=body.unit,
        description=body.description,
        status=body.status,
        remark=body.remark,
    )
    await session.commit()
    return ok(_out(product))


@router.put("/{product_id}", summary="编辑产品")
async def update_product(
    product_id: int,
    body: ProductIn,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("crm:product:manage"))],
) -> object:
    """编辑产品档案（整体覆盖，编码不变）。"""
    product = await service.update_product(
        session,
        context,
        product_id,
        product_name=body.productName,
        category=body.category,
        spec=body.spec,
        unit=body.unit,
        description=body.description,
        status=body.status,
        remark=body.remark,
    )
    await session.commit()
    return ok(_out(product))


@router.delete("/{product_id}", summary="删除产品")
async def delete_product(
    product_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("crm:product:manage"))],
) -> object:
    """删除产品（软删）。"""
    await service.delete_product(session, context, product_id)
    await session.commit()
    return ok(message="产品已删除")
