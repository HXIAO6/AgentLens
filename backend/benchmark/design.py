"""一组只改变一个主要条件。样本参数由组内独立种子决定，不依赖抽题顺序。"""

from dataclasses import dataclass, field
from random import Random
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class Item(BaseModel):
    # 评分项名称就是可核查的满分标准，不依赖裁判自己猜测题意
    dimension: Literal["answer", "tool", "instruction"]
    points: int = Field(gt=0, le=100)
    goal: str = Field(min_length=2, max_length=240)


class Design(BaseModel):
    code: str
    focus: str
    contrast: str
    source: str
    tools: list[str]
    items: list[Item] = Field(min_length=3, max_length=6)

    @model_validator(mode="after")
    def valid(self):
        dims = {i.dimension for i in self.items}
        if sum(i.points for i in self.items) != 100 or dims != {
            "answer",
            "instruction",
        } | ({"tool"} if self.tools else set()):
            raise ValueError("评分项须覆盖适用维度且合计100分")
        return self


@dataclass
class Task:
    prompt: str
    expected: str
    # 每项按“维度、分值、满分标准”声明
    marks: list
    mode: str = "人工"
    criteria: dict = field(default_factory=dict)
    scene: object = None


@dataclass(frozen=True)
class Pair:
    code: str
    skill: str
    focus: str
    title: str
    level: int
    contrast: str
    source: str
    factory: object

    def build(self, seed, b):
        return self.factory(Random(f"2.0/{self.code}/{seed}"), b)


def content(points, goal):
    return ("answer", points, goal)


def process(points, goal):
    return ("tool", points, goal)


def form(points, goal):
    return ("instruction", points, goal)


def register(bank, skill, source):
    # 不自动扫描文件，显式注册保证题组版本与顺序可复现
    def pair(code, focus, title, level, contrast):
        def add(fn):
            bank.append(Pair(code, skill, focus, title, level, contrast, source, fn))
            return fn

        return add

    return pair
