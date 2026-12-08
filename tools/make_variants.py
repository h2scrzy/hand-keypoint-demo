"""make_variants.py —— 从原始样本生成「分组回归」用的扰动样本

为什么要合成：
    样本集只有十几张官方测试图，光照/角度/距离/遮挡四个分组里有些分组样本太少，
    回归结果会不稳定。这里用固定随机种子（无随机）做几何/亮度扰动，
    把同一张图扩成多组样本，保证每次跑出来的结果完全可复现。

用法：
    python tools/make_variants.py            # 生成到 samples/variants/ 并更新 labels.json
    python tools/make_variants.py --dry-run  # 只打印将生成的文件

注意：
    遮挡样本的 ground truth 仍然沿用原图的手指数（"本来应该是几根"），
    遮挡后识别不出来 —— 这正是回归报告里要暴露的失败样本。
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Tuple

from PIL import Image, ImageDraw, ImageEnhance

ROOT = Path(__file__).resolve().parents[1]
SAMPLES_DIR = ROOT / "samples"
VARIANTS_DIR = SAMPLES_DIR / "variants"
LABELS_PATH = SAMPLES_DIR / "labels.json"


@dataclass(frozen=True)
class VariantSpec:
    suffix: str
    light: str
    angle: str
    distance: str
    occlusion: str
    note: str


SPECS: Tuple[VariantSpec, ...] = (
    VariantSpec("__dark", "low", "front", "near", "none", "亮度 gamma 压到 2.4，模拟弱光"),
    VariantSpec("__bright", "bright", "front", "near", "none", "亮度 gamma 提到 0.6，模拟强光/过曝"),
    VariantSpec("__rot18", "normal", "rotated", "near", "none", "整体旋转 18°，模拟手部角度偏"),
    VariantSpec("__far", "normal", "front", "far", "none", "缩到 42% 再补边距，模拟离镜头较远"),
    VariantSpec("__occluded", "normal", "front", "near", "partial", "中间横向遮挡条，模拟手指被挡住"),
)

# 只给这几张基础样本做扰动：覆盖 0/1/2/5 指 + 弱光场景，避免样本集膨胀
BASE_SAMPLES = (
    "fist.jpg",
    "victory.jpg",
    "pointing_up.jpg",
    "open_palm_dark.jpg",
)


def _gamma(img: Image.Image, value: float) -> Image.Image:
    """value > 1 压暗、value < 1 提亮（out = 255 * (in/255) ** value）"""
    lut = [min(255, int(255 * ((i / 255) ** value))) for i in range(256)]
    return img.convert("RGB").point(lut * 3)


def _rotate(img: Image.Image, degrees: float = 18.0) -> Image.Image:
    return img.convert("RGB").rotate(degrees, resample=Image.BICUBIC, expand=True, fillcolor=(245, 245, 245))


def _shrink(img: Image.Image, scale: float = 0.42) -> Image.Image:
    w, h = img.size
    small = img.convert("RGB").resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.LANCZOS)
    canvas = Image.new("RGB", (w, h), (236, 240, 245))
    canvas.paste(small, ((w - small.width) // 2, (h - small.height) // 2))
    return canvas


def _occlude(img: Image.Image) -> Image.Image:
    out = img.convert("RGB").copy()
    w, h = out.size
    draw = ImageDraw.Draw(out)
    top = int(h * 0.38)
    bottom = int(h * 0.60)
    draw.rectangle([0, top, w, bottom], fill=(120, 120, 120))
    return out


TRANSFORMS: Dict[str, Tuple[VariantSpec, Callable[[Image.Image], Image.Image]]] = {
    "__dark": (SPECS[0], lambda im: _gamma(im, 2.4)),
    "__bright": (SPECS[1], lambda im: _gamma(im, 0.6)),
    "__rot18": (SPECS[2], _rotate),
    "__far": (SPECS[3], _shrink),
    "__occluded": (SPECS[4], _occlude),
}


def load_labels() -> dict:
    if not LABELS_PATH.exists():
        raise SystemExit(f"找不到 {LABELS_PATH}，请先准备好基础样本与标签")
    return json.loads(LABELS_PATH.read_text(encoding="utf-8"))


def base_items(labels: dict) -> Dict[str, dict]:
    return {Path(item["file"]).name: item for item in labels["items"] if not item.get("variant", False)}


def make_variants(dry_run: bool = False) -> List[dict]:
    labels = load_labels()
    bases = base_items(labels)
    generated: List[dict] = []

    if not dry_run:
        VARIANTS_DIR.mkdir(parents=True, exist_ok=True)

    for base_name in BASE_SAMPLES:
        if base_name not in bases:
            print(f"[skip] {base_name} 不在样本集里", file=sys.stderr)
            continue
        base = bases[base_name]
        src = SAMPLES_DIR / base_name
        if not src.exists():
            print(f"[skip] 缺少图片 {src}", file=sys.stderr)
            continue

        with Image.open(src) as img:
            for suffix, (spec, fn) in TRANSFORMS.items():
                out_name = f"{Path(base_name).stem}{suffix}.jpg"
                out_path = VARIANTS_DIR / out_name
                generated.append(
                    {
                        "file": f"samples/variants/{out_name}",
                        "truth": base["truth"],
                        "hands": base.get("hands", 1),
                        "light": spec.light,
                        "angle": spec.angle,
                        "distance": spec.distance,
                        "occlusion": spec.occlusion,
                        "variant": True,
                        "base": f"samples/{base_name}",
                        "note": spec.note,
                        "source": base.get("source", ""),
                        "license": base.get("license", ""),
                    }
                )
                if dry_run:
                    print(f"[dry-run] 将生成 {out_path.relative_to(ROOT)}  ({spec.note})")
                    continue
                fn(img).save(out_path, quality=88)

    if dry_run:
        return generated

    # 保留基础样本，替换旧的扰动条目
    kept = [item for item in labels["items"] if not item.get("variant", False)]
    labels["items"] = kept + generated
    labels["count"] = len(labels["items"])
    LABELS_PATH.write_text(json.dumps(labels, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"已生成 {len(generated)} 张扰动样本，labels.json 现有 {labels['count']} 条")
    return generated


def main() -> None:
    parser = argparse.ArgumentParser(description="生成手部样本的扰动变体")
    parser.add_argument("--dry-run", action="store_true", help="只打印，不写文件")
    args = parser.parse_args()
    make_variants(dry_run=args.dry_run)


if __name__ == "__main__":
    main()
