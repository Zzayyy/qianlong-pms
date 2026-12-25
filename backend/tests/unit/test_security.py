"""认证凭据与本人联系方式校验测试。"""

from __future__ import annotations

import pytest

from pms.common.exceptions import ParamError, UnauthorizedError
from pms.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from pms.org.api import _validate_profile_contact


def test_password_hash_and_verify() -> None:
    """BCrypt 哈希可验证且不相同。"""
    hashed = hash_password("P@ssw0rd")
    assert hashed != "P@ssw0rd"
    assert verify_password("P@ssw0rd", hashed) is True
    assert verify_password("wrong", hashed) is False


def test_token_roundtrip() -> None:
    """令牌可签发并解析出声明。"""
    token = create_access_token("1001", {"roles": ["DEV"], "dept": 30})
    payload = decode_access_token(token)
    assert payload["sub"] == "1001"
    assert payload["roles"] == ["DEV"]
    assert payload["dept"] == 30


def test_invalid_token_raises() -> None:
    """非法令牌抛未认证异常。"""
    with pytest.raises(UnauthorizedError):
        decode_access_token("not-a-token")


@pytest.mark.parametrize(
    ("mobile", "email", "current_mobile", "expected"),
    [
        ("", "", "", ("", "")),
        (
            " 13800138000 ",
            " user.name+tag@example.com ",
            "",
            ("13800138000", "user.name+tag@example.com"),
        ),
        # 历史非标准号码未改动时允许只改邮箱
        ("11111111111", "a@b.cn", "11111111111", ("11111111111", "a@b.cn")),
    ],
)
def test_profile_contact_valid(
    mobile: str,
    email: str,
    current_mobile: str,
    expected: tuple[str, str],
) -> None:
    """手机号与邮箱均选填，合法输入会去空格后返回。"""
    assert _validate_profile_contact(mobile, email, current_mobile) == expected


@pytest.mark.parametrize(
    "mobile",
    [
        "12345678901",
        "11111111111",
        "1380013800",
        "138001380000",
        "1380013800a",
        "+8613800138000",
    ],
)
def test_profile_mobile_format_rejected(mobile: str) -> None:
    """新填写或修改的手机号须为 1[3-9] 开头的 11 位大陆手机号。"""
    with pytest.raises(ParamError, match="手机号格式不正确"):
        _validate_profile_contact(mobile, "", "")


@pytest.mark.parametrize("email", ["plain", "a@b", "a b@example.com", "@example.com"])
def test_profile_email_format_rejected(email: str) -> None:
    """非空邮箱不符合基本格式时拒绝保存。"""
    with pytest.raises(ParamError, match="邮箱格式不正确"):
        _validate_profile_contact("", email)
