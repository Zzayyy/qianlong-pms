"""进程内缓存：权限点缓存、登出标记与会话版本。

说明：系统按单进程部署（Uvicorn 默认 `--workers 1`），因此不依赖外部缓存
服务，所有缓存都放在当前进程内存里：

- 权限点缓存：减少每次请求的权限查询，角色/授权变更后主动失效；
- 登出黑名单：令牌登出后立即失效，避免旧令牌在有效期内继续访问；
- 会话版本（epoch）：停用账号、改密、变更角色等操作递增版本，旧令牌失效。

若将来改为多进程/多实例部署，需要把这些状态换成共享存储，否则各进程之间
的登出、权限变更最多延迟到各自缓存过期后才生效。
"""

from __future__ import annotations

import time
from typing import Final

#: 权限缓存键前缀（角色/授权变更后按前缀整体清理）
PERM_CACHE: Final[str] = "pms:perm:user:"

#: 缓存默认生存时间（秒）
DEFAULT_TTL: Final[int] = 300

_store: dict[str, tuple[str, float]] = {}


async def cache_get(key: str) -> str | None:
    """读取缓存，过期或不存在时返回 None。"""
    item = _store.get(key)
    if item is None:
        return None
    value, expire_at = item
    if expire_at <= time.monotonic():
        _store.pop(key, None)
        return None
    return value


async def cache_set(key: str, value: str, ttl: int = DEFAULT_TTL) -> None:
    """写入缓存（带过期时间）。"""
    _store[key] = (value, time.monotonic() + ttl)


async def cache_delete(key: str) -> None:
    """删除单个缓存键。"""
    _store.pop(key, None)


async def cache_delete_prefix(prefix: str) -> int:
    """按前缀批量删除缓存（如角色授权变更后清理权限缓存），返回删除条数。"""
    targets = [key for key in _store if key.startswith(prefix)]
    for key in targets:
        _store.pop(key, None)
    return len(targets)


# ---------------- 会话黑名单：登出后令牌立即失效 ----------------
_blacklist: dict[str, float] = {}


async def blacklist_add(token: str, ttl: int) -> None:
    """加入黑名单，`ttl` 后随令牌一起过期。"""
    _blacklist[token] = time.monotonic() + ttl


async def blacklist_contains(token: str) -> bool:
    """判断令牌是否已登出。"""
    deadline = _blacklist.get(token)
    if deadline is None:
        return False
    if deadline <= time.monotonic():
        _blacklist.pop(token, None)
        return False
    return True


# ---------------- 用户会话版本 ----------------
# 令牌中携带 epoch：停用账号、改密、变更角色/部门等操作会递增版本，
# 旧令牌因此立即失效（权限与数据范围不再等到令牌过期才刷新）。
_epochs: dict[int, int] = {}


async def get_user_epoch(user_id: int) -> int:
    """读取用户当前会话版本（缺省 0）。"""
    return _epochs.get(int(user_id), 0)


async def bump_user_epoch(user_id: int) -> int:
    """递增用户会话版本，使已签发的令牌立即失效。"""
    value = await get_user_epoch(user_id) + 1
    _epochs[int(user_id)] = value
    return value
