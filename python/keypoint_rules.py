"""keypoint_rules.py —— 从 21 个手部关键点判定手指数（Python 版，与前端 rules.js 同参数）

一条关键点 = (x, y, z) 归一化坐标（0~1，原点在左上角）。
判定逻辑与实习时一致：两根条件同时满足才算"伸直"
    1) 指节夹角：MCP-PIP 与 PIP-TIP 的夹角足够大（接近 180°）
    2) 距离比例：指尖到手腕的距离 / 指根到手腕的距离 足够大

拇指单独一套：握拳时拇指的指节夹角也能到 150°+，只看角度会误判，
所以改用「拇指尖到食指根的距离 / 掌宽」（张开度 spread）判断，阈值 0.8。

这样做的原因（写在简历里也写在这里）：
    只靠夹角时，手掌严重侧转会让所有手指夹角一起变小，导致整体漏判；
    只靠距离比时，手指弯曲但手掌前伸又会误判。两者取"与"，互相兜底。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, List, Sequence, Tuple

from threshold_profiles import DEFAULT_PROFILE, Profile, LIGHT_BUCKETS

WRIST = 0
PALM_LEFT = 5
PALM_RIGHT = 17

# (key, 中文名, 四个关键点下标, 是否拇指)
FINGERS: Tuple[Tuple[str, str, Tuple[int, int, int, int], bool], ...] = (
    ("thumb", "拇指", (1, 2, 3, 4), True),
    ("index", "食指", (5, 6, 7, 8), False),
    ("middle", "中指", (9, 10, 11, 12), False),
    ("ring", "无名指", (13, 14, 15, 16), False),
    ("pinky", "小指", (17, 18, 19, 20), False),
)

Point = Tuple[float, float, float]


def _vec(landmark: Sequence[float], aspect: float = 4 / 3) -> Point:
    x, y = float(landmark[0]), float(landmark[1])
    z = float(landmark[2]) if len(landmark) > 2 else 0.0
    return (x * aspect, y, z)


def distance(a: Point, b: Point) -> float:
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


def angle_at(a: Point, b: Point, c: Point) -> float:
    """以 b 为顶点、a-b-c 的夹角（度）。"""
    v1 = (a[0] - b[0], a[1] - b[1])
    v2 = (c[0] - b[0], c[1] - b[1])
    n1 = math.hypot(*v1) or 1e-6
    n2 = math.hypot(*v2) or 1e-6
    cos = max(-1.0, min(1.0, (v1[0] * v2[0] + v1[1] * v2[1]) / (n1 * n2)))
    return math.degrees(math.acos(cos))


@dataclass
class FingerResult:
    key: str
    name: str
    angle: float          # 指节夹角（度）
    ratio: float          # 指尖/指根到腕距离比
    spread: float         # 拇指张开度（拇指尖到食指根 / 掌宽）
    angle_limit: float
    ratio_limit: float
    straightness: float   # 0~1，面板上的伸直度
    extended: bool
    tip: Point


@dataclass
class HandResult:
    count: int
    fingers: List[FingerResult]
    angle_limit: float
    ratio_limit: float
    palm_width: float

    def summary(self) -> str:
        flags = "".join("1" if f.extended else "0" for f in self.fingers)
        return f"{self.count} 指 (拇指/食指/中指/无名/小指={flags})"


def bucket_thresholds(profile: Profile = DEFAULT_PROFILE, bucket: str = "normal"):
    """按光照档位解析阈值（与前端 bucketThresholds 一致）。"""
    if bucket not in LIGHT_BUCKETS:
        bucket = "normal"
    th = profile.resolve(bucket)
    angle = max(120.0, min(178.0, th.angle))
    ratio = max(0.85, min(1.8, th.dist_ratio))
    return angle, ratio


def analyze_hand(
    landmarks: Sequence[Sequence[float]],
    profile: Profile = DEFAULT_PROFILE,
    bucket: str = "normal",
    aspect: float = 4 / 3,
) -> HandResult:
    """分析单只手，返回手指数与每根手指的明细。"""
    pts = [_vec(p, aspect) for p in landmarks]
    wrist = pts[WRIST]
    angle_limit, ratio_limit = bucket_thresholds(profile, bucket)
    palm_width = distance(pts[PALM_LEFT], pts[PALM_RIGHT]) or 1e-6

    fingers: List[FingerResult] = []
    for key, name, joints, is_thumb in FINGERS:
        j0, j1, j2, j3 = joints
        mcp, pip, tip = pts[j0], pts[j1], pts[j3]

        # 拇指以 IP(2) 为顶点、MCP(2) 为起点；其余以 PIP/MCP 为参照
        vertex = pts[j2] if is_thumb else pip
        start = pts[j1] if is_thumb else mcp
        angle = angle_at(start, vertex, tip)

        tip_to_wrist = distance(tip, wrist)
        base_to_wrist = distance(mcp if is_thumb else pip, wrist)
        ratio = tip_to_wrist / (base_to_wrist or 1e-6)

        # 拇指张开度：拇指尖到食指根(5)的距离 / 掌宽，握拳时明显偏小
        spread = distance(tip, pts[PALM_LEFT]) / palm_width

        this_angle_limit = angle_limit + (profile.thumb_bias if is_thumb else 0.0)
        this_ratio_limit = ratio_limit

        if is_thumb:
            extended = angle >= this_angle_limit and spread >= profile.thumb_spread
        else:
            extended = angle >= this_angle_limit and ratio >= this_ratio_limit
        straightness = max(0.0, min(1.0, (angle - 100.0) / 75.0))

        fingers.append(
            FingerResult(
                key=key,
                name=name,
                angle=round(angle, 1),
                ratio=round(ratio, 3),
                spread=round(spread, 3),
                angle_limit=round(this_angle_limit, 1),
                ratio_limit=round(this_ratio_limit, 3),
                straightness=round(straightness, 3),
                extended=extended,
                tip=tip,
            )
        )

    count = sum(1 for f in fingers if f.extended)
    return HandResult(
        count=count,
        fingers=fingers,
        angle_limit=round(angle_limit, 1),
        ratio_limit=round(ratio_limit, 3),
        palm_width=palm_width,
    )


def brightness_bucket(luma: float) -> str:
    """平均亮度 → 光照档位（85 / 172 两个界是拿样本集回测调出来的，与前端一致）。"""
    if luma < 85:
        return "low"
    if luma > 172:
        return "bright"
    return "normal"


def frame_luma(gray) -> float:
    """灰度帧的平均亮度（numpy 数组，0~255）。"""
    try:
        import numpy as np

        return float(np.asarray(gray, dtype="float32").mean())
    except Exception:  # pragma: no cover - 没有 numpy 时退化为抽样
        h = len(gray)
        step = max(1, h // 24)
        samples = [gray[i][:: max(1, len(gray[i]) // 32)] for i in range(0, h, step)]
        flat = [float(v) for row in samples for v in row]
        return sum(flat) / max(1, len(flat))


def count_to_gesture_name(count: int) -> str:
    names: Dict[int, str] = {
        0: "握拳",
        1: "1 根手指",
        2: "2 根手指",
        3: "3 根手指",
        4: "4 根手指",
        5: "5 根手指（张开手掌）",
    }
    return names.get(count, f"异常读数 {count}")
