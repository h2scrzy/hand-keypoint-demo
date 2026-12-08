/**
 * app.js —— 页面逻辑
 * 摄像头取帧 → MediaPipe HandLandmarker 21 点 → rules.js 判 1–5 手指数 → Canvas 叠加绘制
 * 另有「分组回归」：对内置带标签样本集批量跑一遍，按光照/角度/距离/遮挡分组统计准确率。
 */
import { HandLandmarker, FaceDetector, FilesetResolver } from '../vendor/vision_bundle.js';
import { analyzeHand, brightnessBucket, bucketThresholds, DEFAULT_PROFILE, BUCKET_TEXT } from './rules.js';

const MODEL_BASE = new URL('../models/', import.meta.url).href;
const WASM_BASE = new URL('../vendor/wasm', import.meta.url).href;

const $ = (id) => document.getElementById(id);

const state = {
  profile: structuredClone(DEFAULT_PROFILE),
  bucket: 'normal',
  luma: 128,
  mirror: true,
  showSkeleton: true,
  showFace: true,
  running: false,
  cameraOn: false,
  hands: [],
  faces: [],
  primary: null,
  handedness: '',
  source: null, // { type, w, h, image? }
  lastTs: -1,
  fps: 0,
  frames: 0,
  fpsClock: 0,
  cost: 0,
  device: 'GPU',
  modelsReady: false,
  vision: null,
  faceLoading: false,
  batch: null,
};

let handLandmarker = null;
let faceDetector = null;
let video, overlay, ctx;

/* ------------------------------------------------------------------ */
/* 模型初始化                                                          */
/* ------------------------------------------------------------------ */

function setStatus(text) {
  $('stageStatus').textContent = text;
}

async function initModels() {
  try {
    setStatus('加载 WASM 运行时…');
    const vision = await FilesetResolver.forVisionTasks(WASM_BASE);
    state.vision = vision;

    setStatus('加载手部关键点模型…');
    handLandmarker = await createLandmarker(vision);

    state.modelsReady = true;
    state.device = 'WASM';
    setStatus('模型就绪');
    $('deviceNote').textContent = '推理后端：MediaPipe WASM（本地模型）　模型：hand_landmarker';
    $('btnCamera').disabled = false;
    $('btnRunBatch').disabled = false;

    // 人脸检测是"顺手加的一项"，用懒加载：建检测器在少数机器上会卡住，
    // 所以不阻塞首屏，后台建好就自动开始画框，建不起来也只是少了这个框。
    ensureFaceDetector();

    if (autoRunBatch()) runBatch();
  } catch (err) {
    console.error(err);
    setStatus('模型加载失败');
    $('stageHint').innerHTML = `<span class="hint-icon">⚠️</span><strong>模型加载失败</strong><span>${err.message}</span>`;
  }
}

/** 后台建人脸检测器；成功就点亮「人脸框」，失败就把那个开关灰掉。 */
function ensureFaceDetector() {
  if (faceDetector || state.faceLoading || !state.vision) return;
  state.faceLoading = true;
  createFaceDetector(state.vision)
    .then((fd) => {
      faceDetector = fd;
      $('deviceNote').textContent = '推理后端：MediaPipe WASM（本地模型）　模型：hand_landmarker + blaze_face（可选）';
      const opt = $('optFace');
      if (opt) opt.disabled = false;
    })
    .catch((err) => {
      console.warn('人脸检测模型没建成，已隐藏人脸框开关——手部识别不受影响', err);
      state.showFace = false;
      const opt = $('optFace');
      if (opt) {
        opt.checked = false;
        opt.disabled = true;
        opt.closest('label')?.classList.add('is-off');
      }
    })
    .finally(() => {
      state.faceLoading = false;
    });
}

async function createLandmarker(vision) {
  const options = (delegate) => ({
    baseOptions: { modelAssetPath: MODEL_BASE + 'hand_landmarker.task', delegate },
    runningMode: 'VIDEO',
    numHands: 2,
    minHandDetectionConfidence: 0.5,
    minHandPresenceConfidence: 0.5,
    minTrackingConfidence: 0.5,
  });
  try {
    return await HandLandmarker.createFromOptions(vision, options('GPU'));
  } catch (err) {
    console.warn('GPU delegate 不可用，回退 CPU', err);
    state.device = 'CPU';
    return await HandLandmarker.createFromOptions(vision, options('CPU'));
  }
}

async function createFaceDetector(vision) {
  const options = (delegate) => ({
    baseOptions: { modelAssetPath: MODEL_BASE + 'blaze_face_short_range.tflite', delegate },
    runningMode: 'VIDEO',
    minDetectionConfidence: 0.5,
  });
  try {
    // 人脸检测只是锦上添花，先用 CPU（稳），失败再试 GPU
    return await FaceDetector.createFromOptions(vision, options('CPU'));
  } catch (err) {
    console.warn('人脸检测 CPU 失败，改试 GPU', err);
    return await FaceDetector.createFromOptions(vision, options('GPU'));
  }
}

/* ------------------------------------------------------------------ */
/* 摄像头                                                              */
/* ------------------------------------------------------------------ */

async function startCamera() {
  if (!state.modelsReady) return;
  ensureFaceDetector();
  try {
    if (handLandmarker) await handLandmarker.setOptions({ runningMode: 'VIDEO' });
    if (faceDetector) await faceDetector.setOptions({ runningMode: 'VIDEO' });

    const stream = await navigator.mediaDevices.getUserMedia({
      video: { width: { ideal: 1280 }, height: { ideal: 720 }, facingMode: 'user' },
      audio: false,
    });
    video.srcObject = stream;
    await video.play();
    state.cameraOn = true;
    state.source = { type: 'video', w: video.videoWidth, h: video.videoHeight };
    $('stageHint').hidden = true;
    $('btnCamera').disabled = true;
    $('btnStop').disabled = false;
    setStageAspect(state.source.w, state.source.h);
    resizeCanvas();
    startLoop();
  } catch (err) {
    console.error(err);
    $('stageHint').hidden = false;
    $('stageHint').innerHTML = `<span class="hint-icon">⚠️</span><strong>无法打开摄像头</strong><span>${err.name === 'NotAllowedError' ? '浏览器没有给摄像头权限，可以在地址栏的权限里允许后重试' : err.message}</span>`;
  }
}

function stopCamera() {
  const stream = video.srcObject;
  if (stream) stream.getTracks().forEach((t) => t.stop());
  video.srcObject = null;
  state.running = false;
  state.cameraOn = false;
  ctx.clearRect(0, 0, overlay.width, overlay.height);
  $('stageHint').hidden = false;
  $('stageHint').innerHTML = '<span class="hint-icon">📷</span><strong>摄像头已关闭</strong><span>点「开启摄像头」重新开始，或上传一张手部照片测试</span>';
  $('btnCamera').disabled = false;
  $('btnStop').disabled = true;
  $('countBadge').hidden = true;
}

/* ------------------------------------------------------------------ */
/* 主循环                                                              */
/* ------------------------------------------------------------------ */

function startLoop() {
  state.running = true;
  state.lastTs = -1;
  state.frames = 0;
  state.fpsClock = performance.now();
  requestAnimationFrame(loop);
}

function loop(now) {
  if (!state.running) return;
  requestAnimationFrame(loop);

  if (video.readyState < 2) return;
  if (now - state.lastTs < 16) return; // 最多 ~60fps
  state.lastTs = now;

  const t0 = performance.now();
  let result = null;
  try {
    result = handLandmarker.detectForVideo(video, now);
  } catch (err) {
    console.warn('手部推理失败', err);
    return;
  }
  state.cost = performance.now() - t0;

  if (state.showFace && faceDetector) {
    try {
      state.faces = faceDetector.detectForVideo(video, now).detections || [];
    } catch (err) {
      state.faces = [];
    }
  } else {
    state.faces = [];
  }

  state.hands = result.landmarks || [];
  state.handedness = result.handednesses?.map((h) => h[0]?.categoryName) || [];
  state.luma = sampleLuma(video);
  state.bucket = brightnessBucket(state.luma);
  state.primary = pickPrimary(state.hands, state.source.w, state.source.h);

  render();
  updatePanel();
  updateMetrics();
}

/* ------------------------------------------------------------------ */
/* 绘制                                                                */
/* ------------------------------------------------------------------ */

function render() {
  const { w, h } = state.source || { w: 0, h: 0 };
  ctx.clearRect(0, 0, w, h);

  const mirrored = state.mirror;

  // 图片模式：先把底图画进同一张 canvas，再叠骨架（视频模式交给 <video> 显示）
  if (state.source?.type === 'image' && state.source.image) {
    ctx.save();
    if (mirrored) {
      ctx.translate(w, 0);
      ctx.scale(-1, 1);
    }
    ctx.drawImage(state.source.image, 0, 0, w, h);
    ctx.restore();
  }
  const X = (x) => (mirrored ? 1 - x : x) * w;
  const Y = (y) => y * h;

  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';

  // 手部骨架
  if (state.showSkeleton) {
    state.hands.forEach((landmarks, i) => {
      const analysis = analyzeHand(landmarks, state.profile, state.bucket, w / h);
      const isPrimary = state.primary && state.primary.index === i;

      ctx.strokeStyle = isPrimary ? 'rgba(56, 189, 248, .95)' : 'rgba(148, 163, 184, .8)';
      ctx.lineWidth = isPrimary ? 3 : 2;
      // 注意：tasks-vision 0.10.21 的 HAND_CONNECTIONS 是 [{start, end}, ...]，不是 [[a, b], ...]
      for (const { start, end } of HandLandmarker.HAND_CONNECTIONS) {
        ctx.beginPath();
        ctx.moveTo(X(landmarks[start].x), Y(landmarks[start].y));
        ctx.lineTo(X(landmarks[end].x), Y(landmarks[end].y));
        ctx.stroke();
      }

      landmarks.forEach((p, idx) => {
        const isTip = analysis.fingers.some((f) => f.tip === idx);
        const finger = analysis.fingers.find((f) => f.tip === idx);
        ctx.beginPath();
        ctx.arc(X(p.x), Y(p.y), isTip ? 5 : 3, 0, Math.PI * 2);
        ctx.fillStyle = finger ? (finger.extended ? '#22c55e' : '#94a3b8') : '#e2e8f0';
        ctx.fill();
      });
    });
  }

  // 人脸框
  if (state.showFace) {
    ctx.strokeStyle = 'rgba(244, 114, 182, .95)';
    ctx.lineWidth = 2;
    state.faces.forEach((d) => {
      const b = d.boundingBox;
      if (!b) return;
      const x = (mirrored ? w - (b.originX + b.width) : b.originX);
      ctx.strokeRect(x, b.originY, b.width, b.height);
      const score = d.categories?.[0]?.score ?? 0;
      ctx.font = '600 12px -apple-system, "PingFang SC", "Microsoft YaHei", sans-serif';
      ctx.fillStyle = 'rgba(244, 114, 182, .95)';
      ctx.fillText(`人脸 ${score.toFixed(2)}`, x + 2, Math.max(12, b.originY - 6));
    });
  }
}

function pickPrimary(hands, w, h) {
  if (!hands || !hands.length) return null;
  let best = null;
  hands.forEach((landmarks, index) => {
    const xs = landmarks.map((p) => p.x);
    const ys = landmarks.map((p) => p.y);
    const area = (Math.max(...xs) - Math.min(...xs)) * (Math.max(...ys) - Math.min(...ys));
    if (!best || area > best.area) best = { index, area, landmarks };
  });
  return best;
}

/* ------------------------------------------------------------------ */
/* 面板更新                                                            */
/* ------------------------------------------------------------------ */

function updatePanel() {
  const list = $('fingerList');

  if (!state.primary) {
    list.innerHTML = '<div class="finger-row placeholder">没有检测到手部关键点…</div>';
    $('countBadge').hidden = true;
    $('pillLight').textContent = `光照：${BUCKET_TEXT[state.bucket]}（${Math.round(state.luma)}）`;
    renderBucketTable();
    return;
  }

  const analysis = analyzeHand(state.primary.landmarks, state.profile, state.bucket, state.source.w / state.source.h);
  const handed = state.handedness[state.primary.index] === 'Left' ? '左手' : '右手';

  $('countBadge').hidden = false;
  $('countNum').textContent = analysis.count;
  $('countBadge').querySelector('.count-label').textContent = `${handed} · 根手指`;
  $('pillLight').textContent = `光照：${BUCKET_TEXT[state.bucket]}（${Math.round(state.luma)}）`;

  list.innerHTML = analysis.fingers
    .map((f) => {
      const marker = clampPct(((f.angleLimit - 100) / 75) * 100);
      return `
        <div class="finger ${f.extended ? 'on' : 'off'}">
          <span class="fname">${f.name}</span>
          <span class="bar"><i style="width:${(f.straightness * 100).toFixed(0)}%"></i><u style="left:${marker}%"></u></span>
          <span class="fval">${f.extended ? '伸直' : '弯曲'} ${Math.round(f.angle)}°</span>
        </div>`;
    })
    .join('');

  renderBucketTable(analysis);
}

function clampPct(v) {
  return Math.min(98, Math.max(2, v));
}

function renderBucketTable(analysis) {
  const body = $('bucketTable').querySelector('tbody');
  body.innerHTML = Object.entries(state.profile.buckets)
    .map(([key, b]) => {
      const t = bucketThresholds(state.profile, key);
      const cur = key === state.bucket ? ' class="cur"' : '';
      return `<tr${cur}><td>${b.label}</td><td>${t.angle.toFixed(0)}°</td><td>${t.distRatio.toFixed(2)}</td></tr>`;
    })
    .join('');
  if (analysis) $('valAngle').textContent = `${state.profile.angle}°`;
}

function updateMetrics() {
  state.frames += 1;
  const now = performance.now();
  if (now - state.fpsClock >= 500) {
    state.fps = (state.frames * 1000) / (now - state.fpsClock);
    state.frames = 0;
    state.fpsClock = now;
  }
  $('mFps').textContent = state.fps ? state.fps.toFixed(0) : '--';
  $('mCost').textContent = state.cost ? state.cost.toFixed(1) : '--';
  $('mHands').textContent = state.hands.length;
  $('mFaces').textContent = state.faces.length;
}

/* ------------------------------------------------------------------ */
/* 亮度采样                                                            */
/* ------------------------------------------------------------------ */

const lumaCanvas = document.createElement('canvas');
lumaCanvas.width = 32;
lumaCanvas.height = 24;
const lumaCtx = lumaCanvas.getContext('2d', { willReadFrequently: true });

function sampleLuma(source) {
  try {
    lumaCtx.drawImage(source, 0, 0, lumaCanvas.width, lumaCanvas.height);
    const { data } = lumaCtx.getImageData(0, 0, lumaCanvas.width, lumaCanvas.height);
    let sum = 0;
    for (let i = 0; i < data.length; i += 4) {
      sum += 0.2126 * data[i] + 0.7152 * data[i + 1] + 0.0722 * data[i + 2];
    }
    return sum / (data.length / 4);
  } catch (err) {
    return state.luma;
  }
}

/* ------------------------------------------------------------------ */
/* 画布尺寸                                                            */
/* ------------------------------------------------------------------ */

function resizeCanvas() {
  if (!state.source) return;
  overlay.width = state.source.w;
  overlay.height = state.source.h;
}

function setStageAspect(w, h) {
  $('stage').style.aspectRatio = `${w} / ${h}`;
}

/* ------------------------------------------------------------------ */
/* 图片模式                                                            */
/* ------------------------------------------------------------------ */

function loadImage(src) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error('图片加载失败：' + src));
    img.src = src;
  });
}

async function showImage(img) {
  if (state.cameraOn) stopCamera();
  ensureFaceDetector();

  state.source = { type: 'image', w: img.naturalWidth, h: img.naturalHeight, image: img };
  setStageAspect(state.source.w, state.source.h);
  resizeCanvas();
  $('stageHint').hidden = true;
  $('btnCamera').disabled = false;
  $('btnStop').disabled = true;

  await handLandmarker.setOptions({ runningMode: 'IMAGE' });
  if (faceDetector) await faceDetector.setOptions({ runningMode: 'IMAGE' });

  const t0 = performance.now();
  const result = handLandmarker.detect(img);
  state.cost = performance.now() - t0;

  state.hands = result.landmarks || [];
  state.handedness = result.handednesses?.map((h) => h[0]?.categoryName) || [];
  state.faces = state.showFace && faceDetector ? faceDetector.detect(img).detections || [] : [];
  state.luma = sampleLuma(img);
  state.bucket = brightnessBucket(state.luma);
  state.primary = pickPrimary(state.hands, state.source.w, state.source.h);
  state.fps = 0;

  render();
  updatePanel();
  updateMetrics();
  setStatus(`图片模式 · ${img.naturalWidth}×${img.naturalHeight}`);
}

/* ------------------------------------------------------------------ */
/* 分组回归                                                            */
/* ------------------------------------------------------------------ */

async function runBatch() {
  if (!state.modelsReady || state.batchRunning) return;
  state.batchRunning = true;
  const btn = $('btnRunBatch');
  btn.disabled = true;
  btn.textContent = '运行中…';

  try {
    const labels = await fetch('samples/labels.json').then((r) => r.json());
    await handLandmarker.setOptions({ runningMode: 'IMAGE' });
    await faceDetector?.setOptions({ runningMode: 'IMAGE' });

    const rows = [];
    for (const item of labels.items) {
      const img = await loadImage(item.file);
      const t0 = performance.now();
      let result = { landmarks: [] };
      try {
        result = handLandmarker.detect(img);
      } catch (err) {
        console.warn(item.file, err);
      }
      const cost = performance.now() - t0;

      const luma = sampleLuma(img);
      const bucket = brightnessBucket(luma);
      const primary = pickPrimary(result.landmarks || [], img.naturalWidth, img.naturalHeight);
      const analysis = primary
        ? analyzeHand(primary.landmarks, state.profile, bucket, img.naturalWidth / img.naturalHeight)
        : null;
      const pred = analysis ? analysis.count : 0;

      rows.push({
        ...item,
        pred,
        detected: Boolean(primary),
        luma: Math.round(luma),
        bucket,
        bucketLabel: BUCKET_TEXT[bucket],
        cost,
        ok: pred === item.truth,
      });
    }

    state.batch = renderBatch(rows);
    $('batchBody').hidden = false;
    $('btnExport').disabled = false;
  } catch (err) {
    console.error(err);
    alert('回归测试失败：' + err.message);
  } finally {
    state.batchRunning = false;
    btn.disabled = false;
    btn.textContent = '运行内置样本集';
  }
}

const GROUPS = [
  { key: 'light', title: '光照', map: { low: '低光', normal: '正常', bright: '强光' } },
  { key: 'angle', title: '拍摄角度', map: { front: '正面', rotated: '旋转/倾斜', back: '手背朝镜头', side: '侧面' } },
  { key: 'distance', title: '距离', map: { near: '近距离', far: '远距离' } },
  { key: 'occlusion', title: '遮挡', map: { none: '无遮挡', partial: '部分遮挡' } },
];

function renderBatch(rows) {
  const total = rows.length;
  const correct = rows.filter((r) => r.ok).length;
  const avgCost = rows.reduce((s, r) => s + r.cost, 0) / (total || 1);

  $('sumTotal').textContent = total;
  $('sumAcc').textContent = total ? ((correct / total) * 100).toFixed(1) + '%' : '--';
  $('sumCost').textContent = avgCost.toFixed(1);
  $('sumFail').textContent = total - correct;

  // 分组
  $('groupGrid').innerHTML = GROUPS.map((g) => {
    const lines = Object.entries(g.map)
      .map(([key, label]) => {
        const subset = rows.filter((r) => r[g.key] === key);
        if (!subset.length) return '';
        const right = subset.filter((r) => r.ok).length;
        const acc = (right / subset.length) * 100;
        const color = acc >= 90 ? '#16a34a' : acc >= 70 ? '#d97706' : '#dc2626';
        return `<div class="group-line">
            <span class="gname">${label}</span>
            <span class="bar"><i style="width:${acc}%;background:${color}"></i></span>
            <span class="gval">${right}/${subset.length} · ${acc.toFixed(0)}%</span>
          </div>`;
      })
      .join('');
    return `<div class="group-block"><h3>${g.title}</h3>${lines}</div>`;
  }).join('');

  // 混淆矩阵（真值 0–5：0 是“本来就没有手/握拳”）
  const labelsIdx = [0, 1, 2, 3, 4, 5];
  const cols = [0, 1, 2, 3, 4, 5];
  let html = '<thead><tr><th>真值 \\ 判定</th>' + cols.map((c) => `<th>${c === 0 ? '未检出' : c}</th>`).join('') + '</tr></thead><tbody>';
  for (const t of labelsIdx) {
    html += `<tr><th>${t}</th>`;
    for (const c of cols) {
      const n = rows.filter((r) => r.truth === t && r.pred === c).length;
      const cls = n === 0 ? 'zero' : c === t ? 'hit' : 'miss';
      html += `<td class="${cls}">${n || ''}</td>`;
    }
    html += '</tr>';
  }
  html += '</tbody>';
  $('matrix').innerHTML = html;

  // 失败样本
  const failures = rows.filter((r) => !r.ok);
  $('failureGrid').innerHTML = failures
    .map(
      (r) => `
      <div class="fail-card">
        <img src="${r.file}" alt="${r.file}" loading="lazy" />
        <div class="fc-body">
          <div class="fc-title"><span>真值 ${r.truth}</span><b>判成 ${r.detected ? r.pred : '未检出'}</b></div>
          <div class="fc-tags">${r.bucketLabel} · ${GROUPS[1].map[r.angle] || r.angle} · ${GROUPS[2].map[r.distance] || r.distance} · ${GROUPS[3].map[r.occlusion] || r.occlusion}</div>
        </div>
      </div>`
    )
    .join('');
  $('noFailure').hidden = failures.length > 0;

  return { rows, total, correct, avgCost, generatedAt: new Date().toISOString() };
}

/* ------------------------------------------------------------------ */
/* 交互绑定                                                            */
/* ------------------------------------------------------------------ */

function bindUI() {
  document.querySelectorAll('.tab').forEach((btn) => {
    btn.addEventListener('click', () => switchTab(btn.dataset.tab));
  });

  $('btnCamera').addEventListener('click', startCamera);
  $('btnStop').addEventListener('click', stopCamera);
  $('btnRunBatch').addEventListener('click', runBatch);

  $('fileInput').addEventListener('change', async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const url = URL.createObjectURL(file);
    try {
      const img = await loadImage(url);
      await showImage(img);
    } finally {
      URL.revokeObjectURL(url);
      e.target.value = '';
    }
  });

  $('optMirror').addEventListener('change', (e) => {
    state.mirror = e.target.checked;
    video.classList.toggle('mirrored', state.mirror);
    if (state.source?.type === 'image') rerenderImage();
  });

  $('optSkeleton').addEventListener('change', (e) => {
    state.showSkeleton = e.target.checked;
    if (state.source?.type === 'image') rerenderImage();
  });

  $('optFace').addEventListener('change', (e) => {
    state.showFace = e.target.checked;
    if (state.source?.type === 'image') rerenderImage();
  });

  $('rangeAngle').addEventListener('input', (e) => {
    state.profile.angle = Number(e.target.value);
    $('valAngle').textContent = `${state.profile.angle}°`;
    recompute();
  });

  $('rangeRatio').addEventListener('input', (e) => {
    state.profile.distRatio = Number(e.target.value);
    $('valRatio').textContent = Number(e.target.value).toFixed(2);
    recompute();
  });

  $('btnReset').addEventListener('click', () => {
    state.profile = structuredClone(DEFAULT_PROFILE);
    $('rangeAngle').value = state.profile.angle;
    $('rangeRatio').value = state.profile.distRatio;
    $('valAngle').textContent = `${state.profile.angle}°`;
    $('valRatio').textContent = state.profile.distRatio.toFixed(2);
    recompute();
  });

  $('btnExport').addEventListener('click', () => {
    if (!state.batch) return;
    const blob = new Blob([JSON.stringify(state.batch, null, 2)], { type: 'application/json' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `regression-${new Date().toISOString().slice(0, 10)}.json`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  });
}

function rerenderImage() {
  if (state.source?.type !== 'image') return;
  render();
}

function recompute() {
  if (!state.source) return;
  if (state.source.type === 'image') rerenderImage();
  updatePanel();
}

function switchTab(name) {
  document.querySelectorAll('.tab').forEach((b) => b.classList.toggle('active', b.dataset.tab === name));
  document.querySelectorAll('.tab-panel').forEach((p) => p.classList.toggle('active', p.id === `tab-${name}`));
  if (name === 'batch' && !state.batch && autoRunBatch()) runBatch();
}

function autoRunBatch() {
  return new URLSearchParams(location.search).get('autorun') === 'batch';
}

/* ------------------------------------------------------------------ */
/* 启动                                                                */
/* ------------------------------------------------------------------ */

async function boot() {
  video = $('video');
  overlay = $('overlay');
  ctx = overlay.getContext('2d');
  overlay.width = 960;
  overlay.height = 720;
  video.classList.toggle('mirrored', state.mirror);

  bindUI();

  video.addEventListener('loadedmetadata', () => {
    if (state.source?.type !== 'video') return;
    state.source.w = video.videoWidth;
    state.source.h = video.videoHeight;
    setStageAspect(state.source.w, state.source.h);
    resizeCanvas();
  });

  await initModels();

  // 便于截图/无人值守测试：?img=samples/xxx.jpg 直接跑一张图
  const imgParam = new URLSearchParams(location.search).get('img');
  if (imgParam && state.modelsReady) {
    try {
      const img = await loadImage(imgParam);
      await showImage(img);
    } catch (err) {
      console.warn(err && err.stack ? err.stack : err);
    }
  }

  // ?tab=about / ?tab=batch 可直接定位到某个页签（截图、给 HR 发链接都方便）
  const tabParam = new URLSearchParams(location.search).get('tab');
  if (tabParam && ['live', 'batch', 'about'].includes(tabParam)) switchTab(tabParam);
  if (new URLSearchParams(location.search).get('autorun') === 'batch') switchTab('batch');
}

boot();
