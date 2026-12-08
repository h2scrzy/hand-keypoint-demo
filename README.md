# 手势关键点识别 Demo —— 关键点 → 几何规则 → 1~5 手指数

一个纯前端的实时手指数识别 Demo：摄像头取帧 → MediaPipe HandLandmarker 给出 21 个手部关键点 → 用几何规则算出伸出了几根手指 → 叠加骨架实时输出；另带一个「分组回归」页，把结果按光照 / 角度 / 距离 / 遮挡分组统计，定位哪类样本还判错。

关键点检测用的是开源 MediaPipe HandLandmarker，模型和 wasm 都放在仓库里，断网也能跑；重点不在检测模型本身，而在关键点之后的那套后处理——怎么把坐标变成稳定的手指数、阈值怎么按场景调、回归怎么把失败样本定位出来。

![实时识别](docs/images/realtime.png)

> **在线体验**：<https://xotourllif3.github.io/hand-keypoint-demo/> ｜ **源码**：<https://github.com/XOTOURLlif3/hand-keypoint-demo>

---

## 1. 实现要点

| 环节 | 做法 | 为什么这么做 |
| --- | --- | --- |
| 取帧与推理 | `assets/js/app.js`：`requestAnimationFrame` 逐帧，MediaPipe 用 VIDEO 模式复用检测器 | 掉帧不排队堆积；比 `setInterval` 更省电 |
| 关键点 → 手指数 | `assets/js/rules.js`：指节夹角 + 指尖/指根距离比逐指判定后求和；拇指按「拇指尖到食指根距离 / 掌宽」判张开 | 只看夹角时，握拳的拇指仍有 158°，会把「2」判成 3 根 |
| 阈值迭代 | 侧栏滑杆即时重判；光照三档各带偏移量（低光 154°/1.07、正常 160°/1.12、强光 164°/1.15） | 不用改代码就能按现场光照试参数 |
| 分组回归 | 「分组回归」页：32 张标注样本（12 张基础 + 20 张扰动），输出分组准确率、混淆矩阵、失败清单，可导出 JSON | 先知道是哪一类样本在拖后腿，而不是只看一个总分 |
| 失败归因 | 「分组回归 → 失败样本」与「项目说明 → 已知失败案例」 | 记录哪类样本仍救不回来，以及为什么 |

## 2. 功能

- **实时识别**：浏览器本地推理（WASM），画面不上传；可切换镜像、骨架、人脸框
- **图片测试**：拖入 / 上传一张手部图片，直接得到判定结果与每根手指的明细
- **阈值可视化**：夹角阈值、距离比滑杆实时生效，面板上能看到每根手指「离阈值还有多远」
- **光照分档**：按画面平均亮度自动落到 低光 / 正常 / 强光 三档，每档阈值不同
- **分组回归**：一键跑完内置样本集，出准确率、混淆矩阵、失败样本和 JSON 结果
- **Python 复刻**：`python/` 下是同一套规则的 Python 版，带摄像头实时脚本和离线批量回归

![分组回归](docs/images/regression.png)

## 3. 快速开始

**不想装任何东西？直接开在线版**：<https://xotourllif3.github.io/hand-keypoint-demo/>（GitHub Pages，纯静态，打开即可用摄像头）。

想在本机跑，不需要 Node、不需要后端，只要一个能起静态文件的服务器（`.mjs` / `.wasm` 需要正确的 MIME，所以别直接双击 `index.html`）：

```bash
# 1. 起本地服务器（Python 3.9+，无第三方依赖）
python tools/serve.py            # 默认 http://127.0.0.1:8123

# 2. 打开浏览器
#    实时识别： http://127.0.0.1:8123/index.html
#    分组回归： http://127.0.0.1:8123/index.html?tab=batch
#    项目说明： http://127.0.0.1:8123/index.html?tab=about
```

模型文件和 wasm 都已经放在 `assets/models/`、`assets/vendor/` 里，首次打开不用联网下载模型。

可选：直接给某张图跑一次，方便截图

```
http://127.0.0.1:8123/index.html?img=samples/victory.jpg
```

### Python 复刻（可选，需要 MediaPipe）

```bash
pip install -r requirements.txt

python python/live_demo.py                       # 摄像头实时，按键 s 存图、p 打印五指明细
python python/batch_regression.py                # 对样本集跑离线回归，报告写到 reports/
python python/batch_regression.py --save-visuals # 顺便把预测骨架画到 reports/visuals/
python python/threshold_profiles.py              # 打印三档光照阈值表
```

## 4. 目录结构

```
hand-keypoint-demo/
├── index.html                  # 三个页签：实时识别 / 分组回归 / 项目说明
├── assets/
│   ├── css/style.css
│   ├── js/
│   │   ├── app.js              # 摄像头、绘制、页签、分组回归
│   │   └── rules.js            # ★ 关键点 → 手指数 的规则与阈值（前后端共用同一套参数）
│   ├── models/                 # hand_landmarker.task / blaze_face_short_range.task
│   └── vendor/                 # MediaPipe Tasks Vision 的 wasm 与 JS bundle
├── python/
│   ├── keypoint_rules.py       # rules.js 的 Python 版（同参数）
│   ├── threshold_profiles.py   # 三档光照阈值配置 + 打印对照表
│   ├── detector.py             # MediaPipe 封装
│   ├── live_demo.py            # 摄像头实时版
│   └── batch_regression.py     # 离线批量回归，可导出 JSON
├── samples/
│   ├── labels.json             # 样本标签：真值手指数 + 光照/角度/距离/遮挡 + 来源
│   └── variants/               # 由 tools/make_variants.py 合成的扰动样本
├── tools/
│   ├── serve.py                # 本地静态服务器（补 .mjs/.wasm MIME）
│   └── make_variants.py        # 生成暗光/强光/旋转/远距/遮挡变体
└── docs/
    ├── images/                 # 截图
    └── regression-baseline.md  # 32 样本基线明细
```

## 5. 判定规则

21 个关键点里，每根手指取「根关节 MCP → 近端指节 PIP → 指尖 TIP」三个点：

1. **指节夹角**：`∠(MCP-PIP-TIP)` 接近 180° 才算伸直。弯着的手指这个角只有 0~60°。
2. **距离比**：`|TIP-WRIST| / |PIP-WRIST|` 要明显大于 1，防止「手指弯但手掌前伸」被误判成伸直。

两个条件都满足才记 1 根，五指求和就是手指数。

**拇指是例外**：握拳时拇指压在掌心，指节夹角仍能到 150°+，光看角度必误判。所以拇指改用
`|拇指尖-食指根| / 掌宽`（张开度 spread）判断，握拳时约 0.3~0.7，张开时 0.9 以上。

**阈值按光照分档**：画面平均亮度落到低光 / 正常 / 强光三档，各档给不同的偏移量（样本集回测后定的）：

| 光照档位 | 指节夹角下限 | 距离比下限 | 拇指夹角偏置 | 拇指张开度下限 |
| --- | --- | --- | --- | --- |
| 弱光 / 逆光 | 154.0° | 1.07 | -18.0° | 0.80 |
| 常规光照 | 160.0° | 1.12 | -18.0° | 0.80 |
| 强光 / 过曝 | 164.0° | 1.15 | -18.0° | 0.80 |

## 6. 回归基线（32 张样本）

| 分组 | 准确率 |
| --- | --- |
| 光照 · 低光 | 5/5 · 100% |
| 光照 · 正常 | 18/23 · 78% |
| 光照 · 强光 | 3/4 · 75% |
| 角度 · 正面 | 19/24 · 79% |
| 角度 · 旋转/倾斜 | 5/6 · 83% |
| 角度 · 手背朝镜头 | 2/2 · 100% |
| 距离 · 近距离 | 22/27 · 81% |
| 距离 · 远距离 | 4/5 · 80% |
| 遮挡 · 无遮挡 | 24/28 · 86% |
| 遮挡 · 部分遮挡 | 2/4 · 50% |
| **整体** | **26/32 · 81.3%** |

失败样本逐条记在 [`docs/regression-baseline.md`](docs/regression-baseline.md)，主要是三类：遮挡、远距离、复杂手势（OK 手势的拇指食指成环）。这几个数字就是「按分组回归找问题」的直接产出，也是我认为这个 Demo 比一个好看的 demo 更有价值的地方。

## 7. 样本集

- 基础样本 12 张来自 MediaPipe 官方测试素材（Apache-2.0），覆盖 0/1/2/5 指、双手、暗背景、全身远景、OK 手势；
- 另外用 `tools/make_variants.py` 对 4 张基础样本做了暗光 / 强光 / 旋转 18° / 缩到 42% / 中间遮挡条五种扰动，固定参数、可复现；
- 标签在 `samples/labels.json`，真值由人工标注（多手场景取单只手的手指真值）。

**换成自己的样本**：把图片丢进 `samples/`，在 `samples/labels.json` 里补一条（`file` 写相对仓库根目录的路径、`truth` 写真值手指数，再补 `light/angle/distance/occlusion` 四个标签），刷新「分组回归」页就会重新统计。

## 8. 已知局限

- 遮挡（手指被挡住）基本救不回来，50% 已经是这套几何规则的上限；
- 手指挨得太近时（比如比「2」时两指并拢），关键点会糊在一起，规则容易少判；
- 远距离下手部占画面太小，关键点精度先掉，规则再准也没用；
- 手背朝镜头时拇指张开度会偏小，个别样本会少判一根；
- 规则是纯几何的，没有时序平滑，快速挥动时读数会抖。

## 9. 致谢

- 关键点模型与测试素材：[MediaPipe](https://github.com/google-ai-edge/mediapipe)（Apache-2.0）
- 页面与规则代码：本仓库，MIT License

---

作者：胡深皓 · 浙江万里学院 软件工程（2022.09–2026.06） · h2sczvyy@163.com
