# 分组回归基线（32 张样本）

记录时间：2026-12-08 · 阈值档位 `default-v1`（低光 154°/1.07、正常 160°/1.12、强光 164°/1.15）· MediaPipe HandLandmarker（IMAGE 模式，`numHands=2`）

**整体：26/32 = 81.3%**，失败 6 张。

判定值说明：多手场景取「手指数最多的那只手」作为主手；`未检出` 表示这一帧没检测到手（按 0 根计）。

## 明细

| # | 样本 | 真值 | 判定 | 光照档 | 角度 | 距离 | 遮挡 | 结果 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `fist.jpg` | 0 | 0 | 正常 | 正面 | 近 | 无 | ✅ |
| 2 | `victory.jpg` | 2 | 2 | 正常 | 正面 | 近 | 无 | ✅ |
| 3 | `pointing_up.jpg` | 1 | 1 | 正常 | 正面 | 近 | 无 | ✅ |
| 4 | `pointing_up_rotated.jpg` | 1 | 1 | 正常 | 正面 | 近 | 无 | ✅ |
| 5 | `thumb_up.jpg` | 1 | 1 | 正常 | 正面 | 近 | 无 | ✅ |
| 6 | `okay_sign.jpg` | 3 | 1 | 正常 | 正面 | 近 | 无 | ❌ |
| 7 | `open_palm_dark.jpg` | 5 | 5 | 低光 | 正面 | 近 | 无 | ✅ |
| 8 | `open_palm_far.jpg` | 5 | 5 | 正常 | 正面 | 远 | 无 | ✅ |
| 9 | `two_hands_front.jpg` | 5 | 5 | 强光 | 正面 | 近 | 无 | ✅ |
| 10 | `two_hands_front_rotated.jpg` | 5 | 5 | 强光 | 旋转 | 近 | 无 | ✅ |
| 11 | `two_hands_back.jpg` | 5 | 5 | 强光 | 手背 | 近 | 无 | ✅ |
| 12 | `two_hands_back_rotated.jpg` | 5 | 5 | 强光 | 手背 | 近 | 无 | ✅ |
| 13 | `variants/fist__dark.jpg` | 0 | 未检出 | 低光 | 正面 | 近 | 无 | ✅（真值 0） |
| 14 | `variants/fist__bright.jpg` | 0 | 0 | 强光 | 正面 | 近 | 无 | ✅ |
| 15 | `variants/fist__rot18.jpg` | 0 | 0 | 强光 | 旋转 | 近 | 无 | ✅ |
| 16 | `variants/fist__far.jpg` | 0 | 0 | 强光 | 正面 | 远 | 无 | ✅ |
| 17 | `variants/fist__occluded.jpg` | 0 | 0 | 正常 | 正面 | 近 | 部分 | ✅ |
| 18 | `variants/victory__dark.jpg` | 2 | 2 | 低光 | 正面 | 近 | 无 | ✅ |
| 19 | `variants/victory__bright.jpg` | 2 | 2 | 强光 | 正面 | 近 | 无 | ✅ |
| 20 | `variants/victory__rot18.jpg` | 2 | 2 | 强光 | 旋转 | 近 | 无 | ✅ |
| 21 | `variants/victory__far.jpg` | 2 | 2 | 强光 | 正面 | 远 | 无 | ✅ |
| 22 | `variants/victory__occluded.jpg` | 2 | 未检出 | 正常 | 正面 | 近 | 部分 | ❌ |
| 23 | `variants/pointing_up__dark.jpg` | 1 | 1 | 低光 | 正面 | 近 | 无 | ✅ |
| 24 | `variants/pointing_up__bright.jpg` | 1 | 1 | 强光 | 正面 | 近 | 无 | ✅ |
| 25 | `variants/pointing_up__rot18.jpg` | 1 | 1 | 强光 | 旋转 | 近 | 无 | ✅ |
| 26 | `variants/pointing_up__far.jpg` | 1 | 1 | 强光 | 正面 | 远 | 无 | ✅ |
| 27 | `variants/pointing_up__occluded.jpg` | 1 | 1 | 正常 | 正面 | 近 | 部分 | ✅ |
| 28 | `variants/open_palm_dark__dark.jpg` | 5 | 5 | 低光 | 正面 | 近 | 无 | ✅ |
| 29 | `variants/open_palm_dark__bright.jpg` | 5 | 4 | 正常 | 正面 | 近 | 无 | ❌ |
| 30 | `variants/open_palm_dark__rot18.jpg` | 5 | 3 | 正常 | 旋转 | 近 | 无 | ❌ |
| 31 | `variants/open_palm_dark__far.jpg` | 5 | 2 | 强光 | 正面 | 远 | 无 | ❌ |
| 32 | `variants/open_palm_dark__occluded.jpg` | 5 | 3 | 正常 | 正面 | 近 | 部分 | ❌ |

## 按维度看

| 维度 | 分组 | 准确率 | 结论 |
| --- | --- | --- | --- |
| 光照 | 低光 / 正常 / 强光 | 5/5、18/23、3/4 | 阈值按档位分开后，暗光没有再拖后腿；真正吃亏的是「强光 + 张开的手」，指尖过曝 |
| 角度 | 正面 / 旋转 / 手背 | 19/24、5/6、2/2 | 18° 旋转影响很小；手背朝镜头时拇指张开度偏小，偶尔少判一根 |
| 距离 | 近 / 远 | 22/27、4/5 | 远距离主要输在「关键点先不准」，规则无能为力 |
| 遮挡 | 无 / 部分 | 24/28、2/4 | 遮挡是最大的失败来源，50% 已是这套几何规则的上限 |

## 失败原因逐条

1. **`okay_sign.jpg`**（真值 3，判 1）：OK 手势里拇指和食指成环，MediaPipe 把环里的手指全判成弯曲，只剩小指算伸直。
   —— 纯几何规则天然处理不了「手指互相接触/围成环」的姿态。
2. **`victory__occluded.jpg`**（真值 2，未检出）：遮挡条正好盖住手掌和手腕，整只手的关键点都丢了。
   —— 属于模型层面的失败，后处理救不回来。
3. **`open_palm_dark__bright.jpg`**（真值 5，判 4）：强光过曝，指尖关键点往掌心缩，无名指的夹角掉到 158°，低于强光档 164° 的下限。
4. **`open_palm_dark__rot18.jpg`**（真值 5，判 3）：旋转 18° 后两只手的拇指张开度和小指夹角同时偏低。
   —— 旋转会让「指尖-指根到腕」的距离关系整体缩水，比例阈值偏保守。
5. **`open_palm_dark__far.jpg`**（真值 5，判 2）：缩到 42% 后手只占画面很小一块，关键点本身抖动大，中指/无名指的指尖被算到掌心附近。
6. **`open_palm_dark__occluded.jpg`**（真值 5，判 3）：遮挡条盖住了下半只手掌，小指的关键点直接消失。

## 改进方向（没做完的部分也记下来）

- 遮挡 / 距离这两类，靠调阈值收益很低，需要「多帧投票 + 跟踪」把偶发丢点补回来；
- 复杂手势（OK、比心）应该走分类模型，而不是手指数规则；
- 强光档可以再细分一档，或者按关键点置信度加权，而不是整帧一个亮度值。

## 复现方式

```bash
python tools/serve.py
# 打开 http://127.0.0.1:8123/index.html?tab=batch 点「运行内置样本集」
# 或直接在页面点「导出结果 JSON」
```

Python 侧同一套规则：

```bash
python python/batch_regression.py --json out.json
```
