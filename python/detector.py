"""detector.py —— MediaPipe 手部/人脸检测的薄封装

模型文件不在仓库里（体积太大），脚本会自动按下面的顺序找：
    1) 环境变量 HAND_MODEL / FACE_MODEL 指定的绝对路径
    2) 仓库内置的 assets/models/*.task（npm run fetch-model 或 README 里的下载命令）
找不到就打印下载地址，而不是抛一个看不懂的异常。
"""

from __future__ import annotations

import os
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[1]
MODEL_DIR = ROOT / "assets" / "models"

HAND_MODEL_NAME = "hand_landmarker.task"
FACE_MODEL_NAME = "blaze_face_short_range.tflite"
HAND_MODEL_URL = "https://storage.googleapis.com/mediapipe-assets/hand_landmarker.task"
FACE_MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/face_detector/"
    "blaze_face_short_range/float16/1/blaze_face_short_range.tflite"
)


def _import_vision():
    """兼容 mediapipe 0.10.x 与 1.x 的导入路径。"""
    try:
        from mediapipe.tasks.python import vision  # type: ignore

        return vision
    except Exception as exc:  # pragma: no cover
        raise SystemExit(
            "导入 mediapipe 失败，请先安装依赖：pip install -r requirements.txt\n"
            f"原始错误：{exc}"
        )


def model_path(env_key: str, filename: str, url: str, auto_download: bool = True) -> Path:
    """按 环境变量 → 仓库 assets/models → 自动下载 的顺序定位模型。"""
    env_value = os.environ.get(env_key)
    if env_value:
        p = Path(env_value).expanduser()
        if p.exists():
            return p
        raise SystemExit(f"{env_key} 指向的文件不存在：{p}")

    p = MODEL_DIR / filename
    if p.exists():
        return p

    if not auto_download:
        raise SystemExit(f"缺少模型 {p}\n请先执行：python python/download_models.py\n或手动下载：{url}")

    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    print(f"[download] {url}\n        -> {p}", flush=True)
    urllib.request.urlretrieve(url, p)  # noqa: S310 - 固定官方地址
    return p


@dataclass
class HandObservation:
    """一次检测里的一只手。"""

    landmarks: List[Tuple[float, float, float]]
    handedness: str      # "Left" / "Right" / "Unknown"
    score: float


class HandDetector:
    """手部关键点检测（IMAGE 用于批量回归，VIDEO 用于实时摄像头）。"""

    def __init__(self, num_hands: int = 2, running_mode: str = "IMAGE", min_score: float = 0.3):
        vision = _import_vision()
        self._vision = vision
        self._mode_name = running_mode.upper()
        mode = vision.RunningMode.IMAGE if self._mode_name == "IMAGE" else vision.RunningMode.VIDEO

        base_options = self._base_options()
        options = vision.HandLandmarkerOptions(
            base_options=base_options,
            running_mode=mode,
            num_hands=num_hands,
            min_hand_detection_confidence=min_score,
            min_hand_presence_confidence=min_score,
            min_tracking_confidence=min_score,
        )
        self._landmarker = vision.HandLandmarker.create_from_options(options)

    @staticmethod
    def _base_options():
        from mediapipe.tasks.python import BaseOptions  # type: ignore

        path = model_path("HAND_MODEL", HAND_MODEL_NAME, HAND_MODEL_URL)
        return BaseOptions(model_asset_path=str(path))

    def detect_file(self, image_path: str | Path) -> List[HandObservation]:
        import mediapipe as mp  # type: ignore

        image = mp.Image.create_from_file(str(image_path))
        result = self._landmarker.detect(image)
        return self._to_observations(result)

    def detect_array(self, rgb, timestamp_ms: int = 0) -> List[HandObservation]:
        """rgb: numpy uint8 数组（H, W, 3）。VIDEO 模式需要递增的 timestamp。"""
        import mediapipe as mp  # type: ignore

        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        if self._mode_name == "VIDEO":
            result = self._landmarker.detect_for_video(image, timestamp_ms)
        else:
            result = self._landmarker.detect(image)
        return self._to_observations(result)

    def _to_observations(self, result) -> List[HandObservation]:
        out: List[HandObservation] = []
        landmarks = getattr(result, "hand_landmarks", None) or []
        handedness = getattr(result, "handedness", None) or []
        for idx, hand in enumerate(landmarks):
            label, score = "Unknown", 0.0
            if idx < len(handedness) and handedness[idx]:
                category = handedness[idx][0]
                label = getattr(category, "category_name", "Unknown")
                score = float(getattr(category, "score", 0.0))
            out.append(
                HandObservation(
                    landmarks=[(lm.x, lm.y, getattr(lm, "z", 0.0)) for lm in hand],
                    handedness=label,
                    score=score,
                )
            )
        return out

    def close(self) -> None:
        try:
            self._landmarker.close()
        except Exception:
            pass

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        self.close()


class FaceDetectorLite:
    """可选：人脸框检测，用来对应简历里"人脸识别"那一句。"""

    def __init__(self, min_score: float = 0.4):
        vision = _import_vision()
        from mediapipe.tasks.python import BaseOptions  # type: ignore

        path = model_path("FACE_MODEL", FACE_MODEL_NAME, FACE_MODEL_URL)
        options = vision.FaceDetectorOptions(
            base_options=BaseOptions(model_asset_path=str(path)),
            running_mode=vision.RunningMode.IMAGE,
            min_detection_confidence=min_score,
        )
        self._detector = vision.FaceDetector.create_from_options(options)

    def detect_file(self, image_path: str | Path):
        import mediapipe as mp  # type: ignore

        image = mp.Image.create_from_file(str(image_path))
        result = self._detector.detect(image)
        return [
            (d.bounding_box.origin_x, d.bounding_box.origin_y, d.bounding_box.width, d.bounding_box.height)
            for d in (result.detections or [])
        ]

    def close(self) -> None:
        try:
            self._detector.close()
        except Exception:
            pass


def sample_landmarks() -> List[Sequence[float]]:
    """测试用：一只"张开手掌"的近似关键点，方便没有摄像头时验证规则函数。"""
    return [
        (0.50, 0.80, 0), (0.44, 0.72, 0), (0.40, 0.66, 0), (0.36, 0.60, 0), (0.32, 0.55, 0),
        (0.47, 0.55, 0), (0.46, 0.45, 0), (0.45, 0.38, 0), (0.45, 0.32, 0),
        (0.52, 0.53, 0), (0.52, 0.42, 0), (0.52, 0.34, 0), (0.52, 0.28, 0),
        (0.57, 0.55, 0), (0.58, 0.45, 0), (0.59, 0.38, 0), (0.60, 0.32, 0),
        (0.62, 0.58, 0), (0.64, 0.50, 0), (0.66, 0.44, 0), (0.68, 0.39, 0),
    ]


if __name__ == "__main__":
    from keypoint_rules import analyze_hand

    print("mediapipe:", __import__("mediapipe").__version__)
    print(analyze_hand(sample_landmarks()).summary())
    print("模型位置:", model_path("HAND_MODEL", HAND_MODEL_NAME, HAND_MODEL_URL, auto_download=False))
    sys.exit(0)
