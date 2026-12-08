"""live_demo.py —— 摄像头实时手指数识别（Python 版）

对应简历里"Python 接摄像头实时识别、按光照分组调阈值"这一步。
与网页版同一套规则参数（python/keypoint_rules.py ↔ assets/js/rules.js）。

快捷键：
    q  退出
    s  截一张当前画面到 samples_user/（自己采样本时用）
    m  切换镜像
    [ ]  手动切换光照档位（自动 / 低光 / 正常 / 强光）
    p  在终端打印当前这只手的五指明细（夹角、距离比、阈值）
"""

from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime
from pathlib import Path

try:
    import cv2
    import numpy as np
except ImportError as exc:  # pragma: no cover - 只影响本地跑脚本
    raise SystemExit(
        "缺少依赖：opencv-python / numpy。\n"
        "web 版（index.html）不需要装任何东西；要跑 Python 版请先执行：\n"
        "    pip install -r requirements.txt\n"
        f"原始错误：{exc}"
    ) from exc

from detector import HandDetector
from keypoint_rules import analyze_hand, brightness_bucket, count_to_gesture_name, frame_luma
from threshold_profiles import BUCKET_TEXT, DEFAULT_PROFILE, PROFILES, all_thresholds

ROOT = Path(__file__).resolve().parents[1]
USER_SAMPLES = ROOT / "samples_user"

# 手部骨架连线（21 点标准拓扑），自己画一遍比依赖 mediapipe.solutions 更稳
HAND_CONNECTIONS = (
    (0, 1), (1, 2), (2, 3), (3, 4),
    (0, 5), (5, 6), (6, 7), (7, 8),
    (5, 9), (9, 10), (10, 11), (11, 12),
    (9, 13), (13, 14), (14, 15), (15, 16),
    (13, 17), (17, 18), (18, 19), (19, 20),
    (0, 17),
)

MODE_CYCLE = ("auto", "low", "normal", "bright")


def draw_hand(frame: np.ndarray, landmarks, result, color=(0, 200, 255)) -> None:
    h, w = frame.shape[:2]
    pts = [(int(x * w), int(y * h)) for x, y, _ in landmarks]
    for a, b in HAND_CONNECTIONS:
        cv2.line(frame, pts[a], pts[b], color, 2, cv2.LINE_AA)
    for i, (x, y) in enumerate(pts):
        r = 5 if i in (4, 8, 12, 16, 20, 0) else 3
        cv2.circle(frame, (x, y), r, (255, 255, 255), -1, cv2.LINE_AA)
        cv2.circle(frame, (x, y), r, color, 1, cv2.LINE_AA)

    # 每根伸直的手指涂绿、弯的涂灰，方便肉眼核对
    for finger in result.fingers:
        tip = finger.tip
        tx, ty = int(tip[0] / (4 / 3) * w), int(tip[1] * h)
        c = (80, 220, 80) if finger.extended else (120, 120, 120)
        cv2.circle(frame, (tx, ty), 7, c, -1, cv2.LINE_AA)


def draw_hud(frame: np.ndarray, count: int, bucket: str, mode: str, fps: float, hand_count: int) -> None:
    h, w = frame.shape[:2]
    cv2.rectangle(frame, (0, 0), (w, 64), (18, 24, 38), -1)
    cv2.putText(frame, f"Fingers: {count}", (16, 44), cv2.FONT_HERSHEY_DUPLEX, 1.3, (90, 220, 255), 2, cv2.LINE_AA)
    cv2.putText(
        frame,
        f"{count_to_gesture_name(count)} | light={BUCKET_TEXT[bucket]} ({mode}) | hands={hand_count}",
        (250, 40),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.62,
        (230, 230, 230),
        1,
        cv2.LINE_AA,
    )
    cv2.putText(frame, f"{fps:4.1f} fps", (w - 120, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.62, (160, 200, 160), 1, cv2.LINE_AA)
    cv2.putText(
        frame,
        "q quit  s snapshot  m mirror  [ ] light bucket  p details",
        (16, h - 16),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.5,
        (200, 200, 200),
        1,
        cv2.LINE_AA,
    )


def print_details(result) -> None:
    print("\n--- 五指明细 ---")
    print(f"手指数：{result.count}  阈值：夹角>={result.angle_limit}°  距离比>={result.ratio_limit}")
    for f in result.fingers:
        flag = "伸直" if f.extended else "弯曲"
        if f.key == "thumb":
            print(f"  {f.name:<3} 夹角 {f.angle:6.1f}° (>= {f.angle_limit:5.1f})  张开度 {f.spread:.2f} (>= 0.80)  -> {flag}")
        else:
            print(f"  {f.name:<3} 夹角 {f.angle:6.1f}° (>= {f.angle_limit:5.1f})  距离比 {f.ratio:.2f} (>= {f.ratio_limit:.2f})  -> {flag}")


def main() -> None:
    parser = argparse.ArgumentParser(description="摄像头实时手指数识别")
    parser.add_argument("--camera", type=int, default=0, help="摄像头序号，默认 0")
    parser.add_argument("--profile", default="default-v1", choices=sorted(PROFILES), help="阈值档位")
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=720)
    parser.add_argument("--max-hands", type=int, default=2)
    args = parser.parse_args()

    profile = PROFILES[args.profile]
    print(f"阈值档位：{profile.name}")
    for bucket, th in all_thresholds(profile).items():
        print(f"  {BUCKET_TEXT[bucket]:<10} 夹角>={th.angle:.1f}°  距离比>={th.dist_ratio:.2f}")

    cap = cv2.VideoCapture(args.camera, cv2.CAP_DSHOW)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, args.width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, args.height)
    if not cap.isOpened():
        raise SystemExit(f"打不开摄像头 {args.camera}，检查是否被其他程序占用，或换 --camera 1")

    detector = HandDetector(num_hands=args.max_hands, running_mode="VIDEO")
    mirror = True
    mode_index = 0
    user_samples_ready = False
    fps, last_ts = 0.0, time.time()
    last_result = None

    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                print("读帧失败，退出")
                break
            if mirror:
                frame = cv2.flip(frame, 1)

            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            luma = frame_luma(gray)
            auto_bucket = brightness_bucket(luma)
            mode = MODE_CYCLE[mode_index]
            bucket = auto_bucket if mode == "auto" else mode

            hands = detector.detect_array(rgb, timestamp_ms=int(time.time() * 1000))
            counts = []
            for hand in hands:
                result = analyze_hand(hand.landmarks, profile, bucket, aspect=frame.shape[1] / frame.shape[0])
                counts.append(result.count)
                draw_hand(frame, hand.landmarks, result)
                last_result = result

            primary = max(counts) if counts else 0
            draw_hud(frame, primary, bucket, mode, fps, len(counts))

            if len(counts) > 1:
                cv2.putText(
                    frame,
                    "counts=" + "/".join(str(c) for c in counts),
                    (250, 96),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.7,
                    (120, 220, 120),
                    2,
                    cv2.LINE_AA,
                )

            cv2.imshow("Hand keypoint demo - finger count", frame)

            key = cv2.waitKey(1) & 0xFF
            if key == ord("q"):
                break
            if key == ord("m"):
                mirror = not mirror
            if key == ord("["):
                mode_index = (mode_index - 1) % len(MODE_CYCLE)
            if key == ord("]"):
                mode_index = (mode_index + 1) % len(MODE_CYCLE)
            if key == ord("p") and last_result is not None:
                print_details(last_result)
            if key == ord("s"):
                USER_SAMPLES.mkdir(exist_ok=True)
                name = datetime.now().strftime("shot_%Y%m%d_%H%M%S.jpg")
                cv2.imwrite(str(USER_SAMPLES / name), frame)
                print(f"已保存 {USER_SAMPLES / name}，建议记下当时的手指数与光照，补进 samples_user/labels.csv")

            now = time.time()
            fps = 0.9 * fps + 0.1 * (1.0 / max(1e-6, now - last_ts))
            last_ts = now
    finally:
        cap.release()
        cv2.destroyAllWindows()
        detector.close()
        print("已退出")


if __name__ == "__main__":
    sys.exit(main())
