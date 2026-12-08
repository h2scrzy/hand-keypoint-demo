"""batch_regression.py —— 样本集批量回归 + 分组统计 + 混淆矩阵

对应简历里"按光照/角度/距离/遮挡分组做回归测试，定位误识别集中在哪里"这一步。

输出：
    reports/regression-<profile>.md     人类可读报告（分组准确率、失败样本清单）
    reports/regression-<profile>.json   机器可读明细（每张图的读数、阈值、置信度）

用法：
    python python/batch_regression.py
    python python/batch_regression.py --profile strict --save-visuals
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Dict, List, Optional

try:
    import cv2
except ImportError as exc:  # pragma: no cover - 只影响本地跑脚本
    raise SystemExit(
        "缺少依赖：opencv-python。\n"
        "web 版（index.html）不需要装任何东西；要跑 Python 版请先执行：\n"
        "    pip install -r requirements.txt\n"
        f"原始错误：{exc}"
    ) from exc

sys.path.insert(0, str(Path(__file__).resolve().parent))

from detector import HandDetector  # noqa: E402
from keypoint_rules import analyze_hand, brightness_bucket, frame_luma  # noqa: E402
from threshold_profiles import BUCKET_TEXT, PROFILES, all_thresholds  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "samples"
REPORTS = ROOT / "reports"
GROUPS = ("light", "angle", "distance", "occlusion")
GROUP_TEXT = {"light": "光照", "angle": "角度", "distance": "距离", "occlusion": "遮挡"}


def load_labels() -> dict:
    path = SAMPLES / "labels.json"
    if not path.exists():
        raise SystemExit(f"缺少 {path}，先用 tools/make_variants.py 生成样本集")
    return json.loads(path.read_text(encoding="utf-8"))


def image_luma(path: Path) -> float:
    img = cv2.imread(str(path))
    if img is None:
        return 128.0
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    return frame_luma(gray)


def run_one(detector: HandDetector, item: dict, profile, force_bucket: Optional[str] = None) -> dict:
    path = ROOT / item["file"]
    if not path.exists():
        return {"file": item["file"], "missing": True}

    img = cv2.imread(str(path))
    aspect = img.shape[1] / img.shape[0] if img is not None else 4 / 3
    luma = image_luma(path)
    auto_bucket = brightness_bucket(luma)
    bucket = force_bucket or auto_bucket

    hands = detector.detect_file(path)
    results = [analyze_hand(h.landmarks, profile, bucket, aspect=aspect) for h in hands]
    counts = [r.count for r in results]
    truth = int(item["truth"])
    expected_hands = int(item.get("hands", 1))

    # 判定：每只手都对上 truth，且手数量对得上，才算这张图通过
    per_hand_ok = bool(counts) and all(c == truth for c in counts)
    hand_count_ok = len(counts) == expected_hands
    passed = per_hand_ok and hand_count_ok

    return {
        "file": item["file"],
        "truth": truth,
        "expected_hands": expected_hands,
        "detected_hands": len(counts),
        "counts": counts,
        "primary": max(counts) if counts else 0,
        "passed": passed,
        "luma": round(luma, 1),
        "auto_bucket": auto_bucket,
        "bucket_used": bucket,
        "light": item.get("light", "normal"),
        "angle": item.get("angle", "front"),
        "distance": item.get("distance", "near"),
        "occlusion": item.get("occlusion", "none"),
        "variant": bool(item.get("variant", False)),
        "note": item.get("note", ""),
        "detail": [
            {
                "count": r.count,
                "angle_limit": r.angle_limit,
                "ratio_limit": r.ratio_limit,
                "fingers": {f.name: {"angle": f.angle, "ratio": f.ratio, "extended": f.extended} for f in r.fingers},
            }
            for r in results
        ],
    }


def save_visual(item: dict, result: dict, out_dir: Path) -> None:
    """把检测结果画到缩略图上，失败样本一眼能看出是哪一步错了。"""
    path = ROOT / item["file"]
    img = cv2.imread(str(path))
    if img is None:
        return
    ok = result.get("passed", False)
    color = (60, 170, 60) if ok else (40, 40, 220)
    label = f"truth={result['truth']} pred={result['counts']} {'OK' if ok else 'FAIL'}"
    cv2.rectangle(img, (0, 0), (img.shape[1], 34), (20, 20, 28), -1)
    cv2.putText(img, label, (8, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2, cv2.LINE_AA)
    out = out_dir / (Path(item["file"]).stem + "_pred.jpg")
    cv2.imwrite(str(out), img)


def group_table(rows: List[dict], key: str) -> Dict[str, Dict[str, float]]:
    stats: Dict[str, Dict[str, float]] = defaultdict(lambda: {"total": 0, "pass": 0})
    for row in rows:
        if row.get("missing"):
            continue
        g = str(row.get(key, "?"))
        stats[g]["total"] += 1
        stats[g]["pass"] += 1 if row["passed"] else 0
    return dict(sorted(stats.items()))


def confusion(rows: List[dict], size: int = 6) -> List[List[int]]:
    matrix = [[0] * size for _ in range(size)]
    for row in rows:
        if row.get("missing"):
            continue
        truth = min(max(row["truth"], 0), size - 1)
        pred = min(max(row["primary"], 0), size - 1)
        matrix[truth][pred] += 1
    return matrix


def build_markdown(rows: List[dict], profile_name: str) -> str:
    total = len([r for r in rows if not r.get("missing")])
    passed = len([r for r in rows if r.get("passed")])
    acc = passed / total * 100 if total else 0.0

    lines: List[str] = []
    lines.append(f"# 分组回归报告 · {profile_name}\n")
    lines.append(f"- 样本总数：**{total}**，通过：**{passed}**，整图准确率：**{acc:.1f}%**")
    lines.append("- 判定口径：一张图里每只手的读数都等于 truth，且检出手数与标注一致，才算通过。")
    lines.append(
        "- 阈值：" + "；".join(
            f"{BUCKET_TEXT[b]} 夹角≥{th.angle:.0f}°/比≥{th.dist_ratio:.2f}"
            for b, th in all_thresholds(PROFILES[profile_name]).items()
        )
    )
    lines.append("")

    lines.append("## 分组准确率\n")
    lines.append("| 分组 | 样本 | 通过 | 准确率 |")
    lines.append("| --- | ---: | ---: | ---: |")
    for key in GROUPS:
        for group, st in group_table(rows, key).items():
            rate = st["pass"] / st["total"] * 100 if st["total"] else 0.0
            lines.append(f"| {GROUP_TEXT[key]} = {group} | {int(st['total'])} | {int(st['pass'])} | {rate:.0f}% |")
    lines.append("")

    matrix = confusion(rows)
    lines.append("## 混淆矩阵（行=truth，列=预测，多手图取最大读数）\n")
    head = "| truth \\ pred | " + " | ".join(str(i) for i in range(6)) + " |"
    lines.append(head)
    lines.append("| --- | " + " | ".join("---:" for _ in range(6)) + " |")
    for i, row in enumerate(matrix):
        lines.append(f"| **{i}** | " + " | ".join(str(v) for v in row) + " |")
    lines.append("")

    failures = [r for r in rows if not r.get("passed") and not r.get("missing")]
    lines.append(f"## 失败样本（{len(failures)} 张）\n")
    if not failures:
        lines.append("无。\n")
    else:
        lines.append("| 图片 | truth | 读数 | 触发的分组 | 亮度 | 备注 |")
        lines.append("| --- | ---: | --- | --- | ---: | --- |")
        for r in failures:
            tags = ", ".join(
                f"{GROUP_TEXT[k]}={r[k]}" for k in GROUPS if r[k] not in ("normal", "front", "near", "none")
            ) or "基础样本"
            lines.append(
                f"| {Path(r['file']).name} | {r['truth']} | {r['counts']} | {tags} | {r['luma']} | {r['note']} |"
            )
        lines.append("")

    # 自动归因：按分组统计失败集中度，帮读者一眼看到"哪类最救不回来"
    lines.append("## 误识别集中在哪\n")
    bucket_fail = Counter()
    bucket_total = Counter()
    for r in rows:
        if r.get("missing"):
            continue
        for key in GROUPS:
            tag = f"{GROUP_TEXT[key]}={r[key]}"
            bucket_total[tag] += 1
            if not r["passed"]:
                bucket_fail[tag] += 1
    ranked = sorted(bucket_fail.items(), key=lambda kv: (-kv[1], kv[0]))[:6]
    if ranked:
        for tag, cnt in ranked:
            lines.append(f"- {tag}：失败 {cnt}/{bucket_total[tag]}")
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="样本集批量回归")
    parser.add_argument("--profile", default="default-v1", choices=sorted(PROFILES))
    parser.add_argument("--save-visuals", action="store_true", help="把预测结果画到 reports/visuals/")
    parser.add_argument("--max-hands", type=int, default=2)
    args = parser.parse_args()

    profile = PROFILES[args.profile]
    labels = load_labels()
    REPORTS.mkdir(exist_ok=True)
    visual_dir = REPORTS / "visuals"

    rows: List[dict] = []
    with HandDetector(num_hands=args.max_hands, running_mode="IMAGE") as detector:
        for item in labels["items"]:
            row = run_one(detector, item, profile)
            rows.append(row)
            if args.save_visuals and not row.get("missing"):
                visual_dir.mkdir(parents=True, exist_ok=True)
                save_visual(item, row, visual_dir)
            status = "OK  " if row.get("passed") else "FAIL"
            print(f"[{status}] {Path(item['file']).name:<34} truth={row['truth']} pred={row['counts']} luma={row['luma']}")

    md = build_markdown(rows, args.profile)
    md_path = REPORTS / f"regression-{args.profile}.md"
    md_path.write_text(md, encoding="utf-8")

    payload = {
        "profile": args.profile,
        "thresholds": {b: {"angle": th.angle, "ratio": th.dist_ratio} for b, th in all_thresholds(profile).items()},
        "summary": {
            "total": len([r for r in rows if not r.get("missing")]),
            "passed": len([r for r in rows if r.get("passed")]),
        },
        "rows": rows,
    }
    json_path = REPORTS / f"regression-{args.profile}.json"
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    total = payload["summary"]["total"] or 1
    print(f"\n准确率 {payload['summary']['passed']}/{total} = {payload['summary']['passed'] / total * 100:.1f}%")
    print(f"报告：{md_path}")
    print(f"明细：{json_path}")


if __name__ == "__main__":
    main()
