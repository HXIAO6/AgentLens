"""用例约束与评分配比单独存入每次任务的快照。"""

from typing import Literal
from pydantic import BaseModel, Field, ConfigDict, model_validator


class Criteria(BaseModel):
    model_config = ConfigDict(str_max_length=2000, extra="forbid")
    policy: Literal["默认", "不限", "首个", "必须", "顺序", "禁用全部", "禁止指定"] = (
        "默认"
    )
    names: str = ""
    limit: int = Field(default=0, ge=0, le=100)
    use_result: bool = False
    output: Literal["不限", "数字", "JSON"] = "不限"
    minimum: int = Field(default=0, ge=0, le=10000)
    maximum: int = Field(default=0, ge=0, le=10000)
    required: str = ""
    forbidden: str = ""
    prefix: str = ""
    suffix: str = ""
    lines: int = Field(default=0, ge=0, le=1000)
    fields: str = ""
    alternatives: str = ""
    time_ms: int = Field(default=0, ge=0, le=3600000)
    tokens: int = Field(default=0, ge=0, le=10000000)

    @model_validator(mode="after")
    def consistent(self):
        if self.maximum and self.maximum < self.minimum:
            raise ValueError("字数范围错误")
        if self.policy in ("首个", "必须", "顺序", "禁止指定") and not split(
            self.names
        ):
            raise ValueError("请填写工具标识")
        if self.policy == "禁用全部" and self.use_result:
            raise ValueError("禁止工具时不能要求使用工具结果")
        if self.output == "数字" and self.fields:
            raise ValueError("纯数字与 JSON 字段冲突")
        return self


def split(value):
    return [s.strip() for s in value.replace("，", ",").split(",") if s.strip()]


class Weights(BaseModel):
    answer: int = Field(default=50, ge=0, le=100)
    tool: int = Field(default=30, ge=0, le=100)
    instruction: int = Field(default=20, ge=0, le=100)

    @model_validator(mode="after")
    def check(self):
        if self.answer + self.tool + self.instruction != 100:
            raise ValueError("权重之和须为 100")
        return self
