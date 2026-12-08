/**
 * rules.js —— 关键点几何规则：从 21 个手部关键点判定 1–5 根手指数
 *
 * 对应实习里的一环：模型只给出关键点坐标，手指数要自己从坐标里“算”出来。
 * 这里的判定和实习时的做法保持一致：两条件同时满足才算这根手指伸直
 *   1) 指节夹角：MCP-PIP 与 PIP-TIP 的夹角要足够大（接近 180° 才是伸直）
 *   2) 距离比例：指尖到手腕的距离要明显大于指根到手腕的距离（防止夹角误判）
 * 阈值不是拍脑袋定的：按画面亮度分成 低光 / 正常 / 强光 三档，每档单独给阈值，
 * 侧栏滑杆可直接调，调完立刻按新阈值重新判定：阈值是按实测效果迭代出来的，不是拍脑袋定的。
 */

export const WRIST = 0;
export const PALM = { index: 5, pinky: 17 }; // 食指根、小指根，用于量掌宽

export const FINGERS = [
  { key: 'thumb',  name: '拇指', joints: [1, 2, 3, 4],  thumb: true },
  { key: 'index',  name: '食指', joints: [5, 6, 7, 8],  thumb: false },
  { key: 'middle', name: '中指', joints: [9, 10, 11, 12], thumb: false },
  { key: 'ring',   name: '无名指', joints: [13, 14, 15, 16], thumb: false },
  { key: 'pinky',  name: '小指', joints: [17, 18, 19, 20], thumb: false },
];

/** 默认阈值档位：angle 为指节夹角阈值（度），distRatio 为指尖/指根到腕距离比值阈值 */
export const DEFAULT_PROFILE = {
  angle: 160,
  distRatio: 1.12,
  buckets: {
    // 低光：关键点抖动，阈值放宽一点，避免漏判
    low:    { angleDelta: -6, distDelta: -0.05, label: '低光' },
    // 正常：默认档
    normal: { angleDelta: 0,  distDelta: 0,     label: '正常' },
    // 强光/逆光：指尖容易过曝，关键点往掌心缩，阈值收紧一点
    bright: { angleDelta: 4,  distDelta: 0.03,  label: '强光' },
  },
  // 拇指单独一套：它的“指节夹角”在握拳时也能到 150°+，光看角度会误判，
  // 所以用「拇指尖到食指根的距离 / 掌宽」判断张开程度（spread），更稳。
  thumb: { angleOffset: -18, spread: 0.8 },
};

const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

function vec(landmark, aspect) {
  return { x: landmark.x * aspect, y: landmark.y, z: (landmark.z || 0) };
}

function distance(a, b) {
  return Math.hypot(a.x - b.x, a.y - b.y, (a.z || 0) - (b.z || 0));
}

/** 以 b 为顶点、a-b-c 的夹角（度） */
function angleAt(a, b, c) {
  const v1 = { x: a.x - b.x, y: a.y - b.y };
  const v2 = { x: c.x - b.x, y: c.y - b.y };
  const n1 = Math.hypot(v1.x, v1.y) || 1e-6;
  const n2 = Math.hypot(v2.x, v2.y) || 1e-6;
  const cos = clamp((v1.x * v2.x + v1.y * v2.y) / (n1 * n2), -1, 1);
  return (Math.acos(cos) * 180) / Math.PI;
}

/** 当前光照档位对应的实际阈值 */
export function bucketThresholds(profile, bucket) {
  const b = profile.buckets[bucket] || profile.buckets.normal;
  return {
    angle: clamp(profile.angle + b.angleDelta, 120, 178),
    distRatio: clamp(profile.distRatio + b.distDelta, 0.85, 1.8),
    label: b.label,
  };
}

/**
 * 单只手的关键点分析
 * @param {Array<{x:number,y:number,z:number}>} landmarks 21 个归一化关键点
 * @param {object} profile 阈值配置
 * @param {string} bucket 光照档位：low | normal | bright
 * @param {number} aspect 画面宽高比（宽/高），用于把归一化坐标还原成等比坐标
 */
export function analyzeHand(landmarks, profile = DEFAULT_PROFILE, bucket = 'normal', aspect = 4 / 3) {
  const pts = landmarks.map((p) => vec(p, aspect));
  const wrist = pts[WRIST];
  const threshold = bucketThresholds(profile, bucket);
  const palmWidth = distance(pts[PALM.index], pts[PALM.pinky]) || 1e-6;

  const fingers = FINGERS.map((finger) => {
    const [j0, j1, , j3] = finger.joints;
    const mcp = pts[j0];
    const pip = pts[j1];
    const tip = pts[j3];

    // 指节夹角：拇指用 IP 关节（j2）为顶点，其余用 PIP
    const vertex = finger.thumb ? pts[finger.joints[2]] : pip;
    const angle = angleAt(finger.thumb ? pts[finger.joints[1]] : mcp, vertex, tip);

    const tipToWrist = distance(tip, wrist);
    const baseToWrist = distance(finger.thumb ? mcp : pip, wrist);
    const ratio = tipToWrist / (baseToWrist || 1e-6);

    // 拇指张开程度：拇指尖到食指根的距离 / 掌宽
    const spread = distance(tip, pts[PALM.index]) / palmWidth;

    const angleLimit = finger.thumb ? threshold.angle + profile.thumb.angleOffset : threshold.angle;
    const ratioLimit = threshold.distRatio;
    const spreadLimit = profile.thumb.spread;

    const extended = finger.thumb
      ? angle >= angleLimit && spread >= spreadLimit
      : angle >= angleLimit && ratio >= ratioLimit;

    // 0–1 的“伸直度”，用于面板上直观看到每根手指离阈值有多远
    const straightness = clamp((angle - 100) / 75, 0, 1);

    return {
      key: finger.key,
      name: finger.name,
      angle: Math.round(angle * 10) / 10,
      ratio: Math.round(ratio * 100) / 100,
      spread: Math.round(spread * 100) / 100,
      angleLimit: Math.round(angleLimit * 10) / 10,
      ratioLimit: Math.round(ratioLimit * 100) / 100,
      spreadLimit: Math.round(spreadLimit * 100) / 100,
      straightness,
      extended,
      tip,
    };
  });

  const count = fingers.filter((f) => f.extended).length;
  return { count, fingers, threshold, palmWidth };
}

/** 画面平均亮度 → 光照档位（85/172 这两个界是拿样本集回测调出来的） */
export function brightnessBucket(luma) {
  if (luma < 85) return 'low';
  if (luma > 172) return 'bright';
  return 'normal';
}

export const BUCKET_TEXT = { low: '低光', normal: '正常', bright: '强光' };
