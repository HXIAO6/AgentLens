"""约束接口输入，外部轨迹仅作为数据读取。"""

from pydantic import BaseModel, Field, ConfigDict, model_validator, SecretStr
from typing import Literal
from .catalog import TOOLS
from .abilities import Probe
from .scenarios import Scenario, validate_reference
from .evaluation.schema import Criteria, Weights
from .analysis import RULES
from uuid import uuid4
from datetime import datetime


def uid():
    return uuid4().hex[:12]


def now():
    return datetime.now().isoformat(timespec="milliseconds")


class Schema(BaseModel):
    model_config = ConfigDict(str_max_length=10000, allow_inf_nan=False)


class Agent(Schema):
    name: str = Field(min_length=1, max_length=60)
    provider: Literal["离线", "Ollama", "DeepSeek", "Qwen", "兼容接口"] = "离线"
    model: str = Field(default="本地工具", min_length=1, max_length=100)
    # 此字段绝不进入配置快照、版本记录或导出
    api_key: SecretStr = Field(default=SecretStr(""), exclude=True)
    base_url: str = Field(default="", max_length=500)
    system: str = "按任务要求调用工具，仅输出最终结果。"
    steps: int = Field(default=10, ge=1, le=50)
    timeout: int = Field(default=90, ge=1, le=600)
    budget: int = Field(default=10000, ge=1, le=1000000)
    tools: list[str] = list(TOOLS)

    @model_validator(mode="after")
    def check(self):
        if not set(self.tools) <= set(TOOLS):
            raise ValueError("未知工具")
        return self


class Case(Schema):
    # 场景切片和评分依据只进裁判包，不出现在参评消息中
    scenario: Scenario | None = None

    @model_validator(mode="after")
    def validate_scenario(self):
        if self.scenario:
            if (
                self.probe
                or self.tool
                or self.mode in ("序列", "包含")
                or self.criteria.policy != "默认"
            ):
                raise ValueError("智能场景题不能混合其他执行策略")
            validate_reference(self.mode, self.expected)
        return self

    # 历史题目不携带对照信息，原有评分规则保持不变
    probe: Probe | None = None
    # 不显示高级设置时，默认延续已有用例的工具要求
    criteria: Criteria = Field(default_factory=Criteria)
    prompt: str = Field(min_length=1, max_length=5000)
    suite: str = Field(default="自定义", max_length=50)
    expected: str = ""
    tool: str = ""
    mode: Literal["完全匹配", "包含", "数值", "JSON", "序列", "人工"] = "完全匹配"
    tolerance: float = Field(default=0.001, ge=0)


class Batch(Schema):
    # 自定义组卷也能使用内置题，结果归类以发起入口为准
    custom_dataset: bool = False
    # 省略时兼容旧客户端传入的固定权重
    scoring: Literal["adaptive", "fixed"] | None = None
    judge_id: str = Field(default="", max_length=80)
    weights: Weights = Field(default_factory=Weights)
    name: str = Field(default="", max_length=80)
    agents: list[str] = Field(min_length=1, max_length=3)
    # 深度卷允许 300 道，参评模型仍最多三个
    cases: list[Case] = Field(min_length=1, max_length=300)


class Event(Schema):
    type: Literal["模型", "任务", "工具"] = "工具"
    name: str = Field(max_length=100)
    input: str = ""
    output: str = ""
    status: Literal["ok", "invalid", "denied", "error"] = "ok"
    ms: float = Field(default=0, ge=0, le=1e10)


class Trace(Schema):
    prompt: str
    events: list[Event] = Field(min_length=1, max_length=500)
    answer: str = ""
    status: Literal["完成", "失败", "取消"] = "完成"
    tokens: int | None = Field(default=None, ge=0)
    ms: float = Field(default=0, ge=0, le=1e10)
    model: str = "外部日志"
    case: Case | None = None


def fresh(agent, case, batch, rules):
    # 保存运行时完整配置，后续修改智能体不改变历史
    return dict(
        id=uid(),
        date=now(),
        agent=agent,
        case=case,
        batch=batch,
        rules=rules,
        source=agent["provider"],
        prompt=case["prompt"],
        status="排队中",
        events=[],
        alerts=[],
        answer="",
        ms=0,
        tokens=None,
        passed=None,
    )


def defaults():
    return {name: d for name, (d, _) in RULES.items()}
