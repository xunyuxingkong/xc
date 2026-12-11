"""Only registered parameters and pure Python functions can drive a demo."""
from dataclasses import dataclass
from fractions import Fraction

if __package__:
    from . import demo_models as models
else:
    import demo_models as models


@dataclass(frozen=True)
class Parameter:
    name: str
    minimum: int
    maximum: int


@dataclass(frozen=True)
class DemoResult:
    summary: str
    rows: tuple
    axis: str


def display(value):
    value = Fraction(value)
    if value.denominator == 1:
        return str(value.numerator)
    return f"{value.numerator}/{value.denominator}（约 {float(value):.3f}）"


def equal_sum(n):
    counts, total = models.equal_sum_pairs(n)
    return DemoResult(f"双人同和值方案数 · {total}", tuple((str(i), count) for i, count in enumerate(counts)),
                      "以 0 开始的下标和值 → 单人频数")


def work(a, b):
    rates, duration = models.cooperative_work(a, b)
    return DemoResult(f"合作工期 · {display(duration)} 天",
                      tuple(zip(("甲", "乙", "合计"), (*rates, sum(rates)))), "每日完成的工作量")


def motion(distance, speed_a, speed_b, progress):
    duration, elapsed, point_a, point_b = models.relative_motion(distance, speed_a, speed_b, progress)
    return DemoResult(f"相遇用时 · {display(duration)} 小时　当前 · {display(elapsed)} 小时",
                      (("甲的位置", point_a), ("乙的位置", point_b), ("相距", point_b - point_a)), "从甲的起点计量（千米）")


def sets(total, count_a, count_b, common):
    counts = models.two_set_inclusion(total, count_a, count_b, common)
    return DemoResult(f"至少满足一项 · {sum(counts[:3])} 人",
                      tuple(zip(("仅 A", "A 与 B", "仅 B", "都不满足"), counts)), "互斥分区人数")


def growth(base, first, second):
    middle, final, rate = models.period_growth(base, first, second)
    return DemoResult(f"两期累计增长率 · {display(rate * 100)}%",
                      (("基期", base), ("第一期", middle), ("第二期", final)), "同口径数量")


REGISTRY = {
    "equal_sum_pairs": ({"n": Parameter("数值个数", 1, 20)}, equal_sum),
    "cooperative_work": ({"a": Parameter("甲的单独工期（天）", 1, 120),
                          "b": Parameter("乙的单独工期（天）", 1, 120)}, work),
    "relative_motion": ({"distance": Parameter("起始间距（千米）", 1, 1000),
                         "speed_a": Parameter("甲的速度（千米/小时）", 1, 200),
                         "speed_b": Parameter("乙的速度（千米/小时）", 1, 200),
                         "progress": Parameter("相遇前时间进度（%）", 0, 100)}, motion),
    "two_set_inclusion": ({"total": Parameter("总人数", 0, 200),
                           "count_a": Parameter("A 人数", 0, 200),
                           "count_b": Parameter("B 人数", 0, 200),
                           "common": Parameter("交集人数", 0, 200)}, sets),
    "period_growth": ({"base": Parameter("基期量", 1, 1000),
                       "first": Parameter("第一期增长率（%）", -99, 200),
                       "second": Parameter("第二期增长率（%）", -99, 200)}, growth),
}


def check_parameters(item):
    registration = REGISTRY.get(item["model_key"])
    values = item["parameters"]
    if registration is None or set(values) != set(registration[0]):
        raise ValueError("模型或参数未注册。")
    fields, calculate = registration
    for name, field in fields.items():
        spec = values[name]
        low, high, default, step = (spec[key] for key in ("min", "max", "default", "step"))
        if not field.minimum <= low <= default <= high <= field.maximum or step < 1 or (default - low) % step:
            raise ValueError(f"{field.name}的默认值、范围或步长无效。")
    calculate(**{key: spec["default"] for key, spec in values.items()})
    return registration
