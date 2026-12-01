from dataclasses import dataclass


@dataclass(frozen=True)
class Scenario:
    code: str
    name: str
    reading: tuple[int, int, int]
    flags: int


SCENARIOS = (
    Scenario("T01", "正常环境", (250, 550, 500), 0),
    Scenario("T02", "高温", (380, 550, 500), 1),
    Scenario("T03", "干燥", (250, 200, 500), 2),
    Scenario("T04", "低光照", (250, 550, 50), 4),
    Scenario("T05", "高温与干燥", (380, 200, 500), 3),
    Scenario("T06", "恢复正常", (250, 550, 500), 0),
    Scenario("T07", "潮湿", (250, 930, 500), 8),
)
FLAG_NAMES = ((1, "高温"), (2, "干燥"), (4, "低光照"), (8, "潮湿"))


def flag_names(mask):
    return "、".join(name for flag, name in FLAG_NAMES if mask & flag) or "正常"


def alarm_level(mask):
    return min(2, mask.bit_count())


def threshold_mask(reading):
    temperature, humidity, light = reading
    return ((1 if temperature >= 320 else 0) | (2 if humidity <= 300 else 0) |
            (4 if light <= 100 else 0) | (8 if humidity >= 850 else 0))
