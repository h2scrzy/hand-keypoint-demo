"""光照分档阈值配置。

与前端 assets/js/rules.js 中的 DEFAULT_PROFILE 保持同一套参数，
两边算出来的手指数才能对齐（前端做演示，Python 做批量回归与实时复核）。

设计依据：
    逆光 / 弱光时，键点会向掌心收缩，指节夹角被"压平"约 5~15 度；
    同时指尖到腕的距离比会略微变小。所以低光档整体放宽，强光档略微收紧
    （强光下轮廓清晰，反而容易出现"指甲盖把指尖拉长"的偏高读数）。
"""

from dataclasses import dataclass, field, replace
from typing import Dict, Iterable, List

LIGHT_BUCKETS = ("low", "normal", "bright")

BUCKET_TEXT = {
    "low": "弱光 / 逆光",
    "normal": "常规光照",
    "bright": "强光 / 过曝",
}


@dataclass(frozen=True)
class FingerThreshold:
    """单根手指的判定阈值。"""

    angle: float          # 指节夹角下限（度）：越大越严格，要求手指更直
    dist_ratio: float     # 指尖/指根到腕距离比下限：越大越严格
    thumb_bias: float = 0.0  # 拇指夹角额外偏置（拇指活动范围大，单独放宽）


@dataclass(frozen=True)
class Profile:
    """一套完整的判定参数。"""

    name: str
    base_angle: float
    base_dist_ratio: float
    bucket_angle_delta: Dict[str, float] = field(
        default_factory=lambda: {"low": -6.0, "normal": 0.0, "bright": 4.0}
    )
    bucket_dist_delta: Dict[str, float] = field(
        default_factory=lambda: {"low": -0.05, "normal": 0.0, "bright": 0.03}
    )
    thumb_bias: float = -18.0
    # 拇指用「拇指尖到食指根的距离 / 掌宽」判断张开程度：
    # 握拳/拇指压在掌心时这个值只有 0.3~0.7，张开时在 0.9 以上。
    thumb_spread: float = 0.8

    def resolve(self, bucket: str = "normal") -> FingerThreshold:
        """按光照档位解析出实际阈值。"""
        if bucket not in LIGHT_BUCKETS:
            raise ValueError(f"未知光照档位: {bucket}，可选 {LIGHT_BUCKETS}")
        return FingerThreshold(
            angle=self.base_angle + self.bucket_angle_delta[bucket],
            dist_ratio=self.base_dist_ratio + self.bucket_dist_delta[bucket],
            thumb_bias=self.thumb_bias,
        )

# 默认参数：在现场用摄像头对着 1~5 根手指逐一试出来的起点，
# 批量回归脚本可以按桶再微调（见 batch_regression.py --sweep）。
DEFAULT_PROFILE = Profile(
    name="default-v1",
    base_angle=160.0,
    base_dist_ratio=1.12,
)

# 一组可直接对比的备选参数，用于说明"阈值不是拍脑袋定的"。
PROFILES: Dict[str, Profile] = {
    "default-v1": DEFAULT_PROFILE,
    "strict": replace(
        DEFAULT_PROFILE,
        name="strict",
        base_angle=168.0,
        base_dist_ratio=1.18,
        bucket_angle_delta={"low": -4.0, "normal": 0.0, "bright": 2.0},
        bucket_dist_delta={"low": -0.03, "normal": 0.0, "bright": 0.02},
    ),
    "loose": replace(
        DEFAULT_PROFILE,
        name="loose",
        base_angle=150.0,
        base_dist_ratio=1.05,
        bucket_angle_delta={"low": -8.0, "normal": 0.0, "bright": 3.0},
        bucket_dist_delta={"low": -0.06, "normal": 0.0, "bright": 0.02},
    ),
}


def all_thresholds(profile: Profile = DEFAULT_PROFILE) -> Dict[str, FingerThreshold]:
    """导出三档阈值，便于打印成对照表。"""
    return {bucket: profile.resolve(bucket) for bucket in LIGHT_BUCKETS}


def describe_table(profile: Profile = DEFAULT_PROFILE) -> str:
    """生成 markdown 对照表，供 README / 报告直接粘贴。"""
    rows: List[str] = [
        "| 光照档位 | 指节夹角下限 | 距离比下限 | 拇指夹角偏置 | 拇指张开度下限 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for bucket, th in all_thresholds(profile).items():
        rows.append(
            f"| {BUCKET_TEXT[bucket]} | {th.angle:.1f}° | {th.dist_ratio:.2f} | "
            f"{th.thumb_bias:+.1f}° | {profile.thumb_spread:.2f} |"
        )
    return "\n".join(rows)


if __name__ == "__main__":
    print(describe_table())
    for name, prof in PROFILES.items():
        print(f"\n[{name}] base={prof.base_angle}° / {prof.base_dist_ratio}")
        for bucket, th in all_thresholds(prof).items():
            print(f"  {bucket:<7} angle>={th.angle:.1f} dist>={th.dist_ratio:.2f}")
