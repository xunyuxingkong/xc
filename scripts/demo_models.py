"""Exact arithmetic for the native visualizations."""
from fractions import Fraction


def integer(value, minimum, maximum, name):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f"{name} 必须为 {minimum} 至 {maximum} 的整数。")
    return value


def equal_sum_pairs(n):
    integer(n, 1, 20, "数值个数")
    frequencies = tuple(n - abs(i - n + 1) for i in range(2 * n - 1))
    return frequencies, sum(count ** 2 for count in frequencies)


def cooperative_work(a, b):
    integer(a, 1, 120, "甲的单独工期")
    integer(b, 1, 120, "乙的单独工期")
    rates = Fraction(1, a), Fraction(1, b)
    return rates, 1 / sum(rates)


def relative_motion(distance, speed_a, speed_b, progress=0, *, pursuit=False):
    integer(distance, 1, 1000, "起始间距")
    integer(speed_a, 1, 200, "甲的速度")
    integer(speed_b, 1, 200, "乙的速度")
    integer(progress, 0, 100, "时间进度")
    closing = speed_a - speed_b if pursuit else speed_a + speed_b
    if closing <= 0:
        raise ValueError("后方速度不大于前方速度，无法追及。")
    duration = Fraction(distance, closing)
    elapsed = duration * progress / 100
    return duration, elapsed, speed_a * elapsed, distance + (speed_b if pursuit else -speed_b) * elapsed


def two_set_inclusion(total, count_a, count_b, common):
    integer(total, 0, 200, "总量")
    integer(count_a, 0, total, "集合 A")
    integer(count_b, 0, total, "集合 B")
    lower, upper = max(0, count_a + count_b - total), min(count_a, count_b)
    if type(common) is not int or not lower <= common <= upper:
        raise ValueError(f"该条件下交集须在 {lower} 至 {upper} 之间。")
    return count_a - common, common, count_b - common, total - count_a - count_b + common


def period_growth(base, first, second):
    integer(base, 1, 1000, "基期量")
    integer(first, -99, 200, "第一期增长率")
    integer(second, -99, 200, "第二期增长率")
    middle = base * Fraction(100 + first, 100)
    final = middle * Fraction(100 + second, 100)
    return middle, final, (final - base) / base
