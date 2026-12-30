"""回归测试默认使用独立的内存凭据，不能访问用户的系统凭据。"""

import pytest


@pytest.fixture(autouse=True)
def isolated_vault(monkeypatch):
    from backend import vault

    records = {}

    # 测试也保留地址绑定语义，避免换接口后复用旧密钥。
    def save(slot, binding, value):
        if value:
            records[slot] = (binding, value)
        else:
            records.pop(slot, None)

    def read(slot, binding):
        saved = records.get(slot)
        return saved[1] if saved and saved[0] == binding else ""

    monkeypatch.setattr(vault, "read", read)
    monkeypatch.setattr(vault, "save", save)
    return records
