import * as THREE from 'three';

const INK = '#191B22';
const BLUSH = 'rgba(244, 134, 128, 0.78)';
const SWEAT_FILL = '#6ECBFF';
const TONGUE = '#EC7486';

// Bold TOI proportions calibrated to fill the face overlay cleanly
export const FACE_CALIBRATION = {
  eyeOffsetX: 0.24, // Left = 0.26, Right = 0.74
  eyeY: 0.50,
  browY: 0.25,
  mouthY: 0.77,
  blushY: 0.65,
  offsetY: 0.0,
  scale: 1.0,
};

export const EXPRESSIONS = {
  neutral:     { eyes: 'normal',      brows: 'neutral',    mouth: 'smile',   blush: false, sweat: false, gloom: false },
  smug:        { eyes: 'smug',        brows: 'smug',       mouth: 'smirk',   blush: false, sweat: false, gloom: false },
  wide_panic:  { eyes: 'wide_panic',  brows: 'worried',    mouth: 'gritted', blush: true,  sweat: true,  gloom: true  },
  shock:       { eyes: 'wide_panic',  brows: 'high_shock', mouth: 'open_o',  blush: false, sweat: true,  gloom: false },
  cringe:      { eyes: 'squint_x',    brows: 'worried',    mouth: 'gritted', blush: true,  sweat: true,  gloom: true  },
  sparkle_joy: { eyes: 'sparkle_joy', brows: 'neutral',    mouth: 'happy_d', blush: true,  sweat: false, gloom: false },
  laugh:       { eyes: 'happy_arcs',  brows: 'neutral',    mouth: 'happy_d', blush: true,  sweat: false, gloom: false },
  skeptical:   { eyes: 'normal',      brows: 'skeptical',  mouth: 'flat',    blush: false, sweat: false, gloom: false },
  sad_quiet:   { eyes: 'sad_glossy',  brows: 'sad',        mouth: 'frown',   blush: true,  sweat: false, gloom: false },
  relieved:    { eyes: 'happy_arcs',  brows: 'neutral',    mouth: 'smile',   blush: true,  sweat: true,  gloom: false },
};

function roundedRectPath(ctx, x, y, w, h, r) {
  const rad = Math.min(r, w * 0.5, h * 0.5);
  ctx.beginPath();
  ctx.moveTo(x + rad, y);
  ctx.arcTo(x + w, y, x + w, y + h, rad);
  ctx.arcTo(x + w, y + h, x, y + h, rad);
  ctx.arcTo(x, y + h, x, y, rad);
  ctx.arcTo(x, y, x + w, y, rad);
  ctx.closePath();
}

function drawEye(ctx, cx, cy, s, style, isRight, lx, ly) {
  ctx.save();
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';
  const px = cx + lx * 16 * s;
  const py = cy + ly * 12 * s;

  if (style === 'blink') {
    ctx.strokeStyle = INK;
    ctx.lineWidth = 18 * s;
    ctx.beginPath();
    ctx.moveTo(cx - 42 * s, cy + 4 * s);
    ctx.quadraticCurveTo(cx, cy + 22 * s, cx + 42 * s, cy + 4 * s);
    ctx.stroke();
  } else if (style === 'happy_arcs') {
    ctx.strokeStyle = INK;
    ctx.lineWidth = 19 * s;
    ctx.beginPath();
    ctx.moveTo(cx - 42 * s, cy + 16 * s);
    ctx.quadraticCurveTo(cx, cy - 38 * s, cx + 42 * s, cy + 16 * s);
    ctx.stroke();
  } else if (style === 'squint_x') {
    ctx.strokeStyle = INK;
    ctx.lineWidth = 20 * s;
    ctx.beginPath();
    if (!isRight) {
      ctx.moveTo(cx - 38 * s, cy - 30 * s);
      ctx.lineTo(cx + 30 * s, cy);
      ctx.lineTo(cx - 38 * s, cy + 30 * s);
    } else {
      ctx.moveTo(cx + 38 * s, cy - 30 * s);
      ctx.lineTo(cx - 30 * s, cy);
      ctx.lineTo(cx + 38 * s, cy + 30 * s);
    }
    ctx.stroke();
  } else if (style === 'wide_panic') {
    ctx.fillStyle = '#FFFFFF';
    ctx.strokeStyle = INK;
    ctx.lineWidth = 15 * s;
    ctx.beginPath();
    ctx.arc(cx, cy, 52 * s, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = INK;
    ctx.beginPath();
    ctx.arc(px, py, 14 * s, 0, Math.PI * 2);
    ctx.fill();
  } else if (style === 'smug') {
    // Transparent alpha clip — never paints a white box over cel skin
    ctx.save();
    ctx.beginPath();
    ctx.rect(cx - 64 * s, cy - 4 * s, 128 * s, 82 * s);
    ctx.clip();
    ctx.fillStyle = INK;
    ctx.beginPath();
    ctx.ellipse(px, cy + 8 * s, 36 * s, 36 * s, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = '#FFFFFF';
    ctx.beginPath();
    ctx.arc(px - 10 * s, cy + 9 * s, 9 * s, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();

    ctx.strokeStyle = INK;
    ctx.lineWidth = 16 * s;
    ctx.beginPath();
    ctx.moveTo(cx - 46 * s, cy - 4 * s);
    ctx.lineTo(cx + 46 * s, cy - 4 * s);
    ctx.stroke();
  } else if (style === 'sparkle_joy') {
    ctx.fillStyle = INK;
    ctx.beginPath();
    ctx.ellipse(px, py, 40 * s, 50 * s, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = '#FFFFFF';
    ctx.beginPath();
    ctx.arc(px - 13 * s, py - 15 * s, 16 * s, 0, Math.PI * 2);
    ctx.arc(px + 15 * s, py + 17 * s, 7.5 * s, 0, Math.PI * 2);
    ctx.fill();
  } else if (style === 'sad_glossy') {
    ctx.fillStyle = INK;
    ctx.beginPath();
    ctx.ellipse(px, py + 4 * s, 34 * s, 40 * s, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = '#FFFFFF';
    ctx.beginPath();
    ctx.arc(px - 11 * s, py - 8 * s, 12.5 * s, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = 'rgba(130, 215, 255, 0.85)';
    ctx.beginPath();
    ctx.ellipse(px + 8 * s, py + 24 * s, 13 * s, 6.5 * s, 0, 0, Math.PI * 2);
    ctx.fill();
  } else {
    ctx.fillStyle = INK;
    ctx.beginPath();
    ctx.ellipse(px, py, 33 * s, 44 * s, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = '#FFFFFF';
    ctx.beginPath();
    ctx.arc(px - 10 * s, py - 12 * s, 11.5 * s, 0, Math.PI * 2);
    ctx.fill();
  }
  ctx.restore();
}

function drawBrow(ctx, cx, cy, s, style, isRight) {
  const dir = isRight ? 1 : -1;
  ctx.save();
  ctx.strokeStyle = INK;
  ctx.lineWidth = 22 * s;
  ctx.lineCap = 'round';
  ctx.beginPath();

  if (style === 'worried' || style === 'sad') {
    ctx.moveTo(cx - dir * 42 * s, cy - 26 * s);
    ctx.quadraticCurveTo(cx, cy - 16 * s, cx + dir * 44 * s, cy + 20 * s);
  } else if (style === 'high_shock') {
    ctx.moveTo(cx - 40 * s, cy - 18 * s);
    ctx.quadraticCurveTo(cx, cy - 54 * s, cx + 40 * s, cy - 18 * s);
  } else if (style === 'angry') {
    ctx.moveTo(cx - dir * 42 * s, cy + 16 * s);
    ctx.lineTo(cx + dir * 44 * s, cy - 22 * s);
  } else if (style === 'smug') {
    if (!isRight) {
      ctx.moveTo(cx - 44 * s, cy + 8 * s);
      ctx.quadraticCurveTo(cx, cy - 6 * s, cx + 44 * s, cy + 8 * s);
    } else {
      ctx.moveTo(cx - 44 * s, cy - 8 * s);
      ctx.quadraticCurveTo(cx, cy - 36 * s, cx + 44 * s, cy - 6 * s);
    }
  } else if (style === 'skeptical') {
    if (!isRight) {
      ctx.moveTo(cx - 44 * s, cy - 22 * s);
      ctx.quadraticCurveTo(cx, cy - 42 * s, cx + 44 * s, cy - 12 * s);
    } else {
      ctx.moveTo(cx - 44 * s, cy + 10 * s);
      ctx.lineTo(cx + 44 * s, cy + 10 * s);
    }
  } else {
    ctx.moveTo(cx - 42 * s, cy + 4 * s);
    ctx.quadraticCurveTo(cx, cy - 24 * s, cx + 42 * s, cy + 4 * s);
  }
  ctx.stroke();
  ctx.restore();
}

function drawMouth(ctx, cx, cy, s, style) {
  ctx.save();
  ctx.strokeStyle = INK;
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';

  if (style === 'gritted') {
    const w = 152 * s, h = 64 * s;
    ctx.fillStyle = '#FFFFFF';
    ctx.lineWidth = 14 * s;
    roundedRectPath(ctx, cx - w / 2, cy - h / 2, w, h, 30 * s);
    ctx.fill();
    ctx.stroke();
    ctx.lineWidth = 8.5 * s;
    ctx.beginPath();
    ctx.moveTo(cx - w / 2 + 8 * s, cy);
    ctx.lineTo(cx + w / 2 - 8 * s, cy);
    for (let i = -2; i <= 2; i++) {
      const gx = cx + i * 24 * s;
      ctx.moveTo(gx, cy - h / 2 + 4 * s);
      ctx.lineTo(gx, cy + h / 2 - 4 * s);
    }
    ctx.stroke();
  } else if (style === 'happy_d' || style === 'vis_A') {
    ctx.fillStyle = '#4A1F2A';
    ctx.lineWidth = 14 * s;
    ctx.beginPath();
    ctx.moveTo(cx - 60 * s, cy - 18 * s);
    ctx.quadraticCurveTo(cx, cy - 28 * s, cx + 60 * s, cy - 18 * s);
    ctx.quadraticCurveTo(cx + 58 * s, cy + 56 * s, cx, cy + 56 * s);
    ctx.quadraticCurveTo(cx - 58 * s, cy + 56 * s, cx - 60 * s, cy - 18 * s);
    ctx.closePath();
    ctx.fill();
    ctx.fillStyle = TONGUE;
    ctx.beginPath();
    ctx.ellipse(cx, cy + 34 * s, 36 * s, 19 * s, 0, Math.PI, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
  } else if (style === 'open_o' || style === 'vis_O') {
    ctx.fillStyle = '#4A1F2A';
    ctx.lineWidth = 14 * s;
    ctx.beginPath();
    ctx.ellipse(cx, cy + 6 * s, 34 * s, 44 * s, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
  } else if (style === 'vis_E') {
    ctx.fillStyle = '#FFFFFF';
    ctx.lineWidth = 13 * s;
    roundedRectPath(ctx, cx - 62 * s, cy - 20 * s, 124 * s, 40 * s, 20 * s);
    ctx.fill();
    ctx.stroke();
  } else if (style === 'smirk') {
    ctx.lineWidth = 16 * s;
    ctx.beginPath();
    ctx.moveTo(cx - 44 * s, cy + 6 * s);
    ctx.quadraticCurveTo(cx + 10 * s, cy + 26 * s, cx + 56 * s, cy - 14 * s);
    ctx.stroke();
  } else if (style === 'frown') {
    ctx.lineWidth = 16 * s;
    ctx.beginPath();
    ctx.moveTo(cx - 44 * s, cy + 18 * s);
    ctx.quadraticCurveTo(cx, cy - 18 * s, cx + 44 * s, cy + 18 * s);
    ctx.stroke();
  } else if (style === 'flat' || style === 'vis_M') {
    ctx.lineWidth = 16 * s;
    ctx.beginPath();
    ctx.moveTo(cx - 42 * s, cy + 6 * s);
    ctx.lineTo(cx + 42 * s, cy + 6 * s);
    ctx.stroke();
  } else {
    ctx.lineWidth = 16 * s;
    ctx.beginPath();
    ctx.moveTo(cx - 46 * s, cy - 4 * s);
    ctx.quadraticCurveTo(cx, cy + 36 * s, cx + 46 * s, cy - 4 * s);
    ctx.stroke();
  }
  ctx.restore();
}

export function drawFaceCanvas12FPS(ctx, W, H, state, cal = FACE_CALIBRATION) {
  ctx.clearRect(0, 0, W, H);
  const s = (W / 512) * (cal.scale || 1.0);
  const oy = (cal.offsetY || 0) * H;

  if (state.gloom) {
    const g = ctx.createRadialGradient(W * 0.5, H * 0.09 + oy, 12 * s, W * 0.5, H * 0.12 + oy, 200 * s);
    g.addColorStop(0, 'rgba(116, 124, 194, 0.78)');
    g.addColorStop(0.65, 'rgba(116, 124, 194, 0.28)');
    g.addColorStop(1, 'rgba(116, 124, 194, 0)');
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, W, H * 0.44);
  }

  if (state.blush) {
    ctx.fillStyle = BLUSH;
    ctx.beginPath();
    ctx.ellipse(W * 0.15, H * cal.blushY + oy, 54 * s, 21 * s, 0, 0, Math.PI * 2);
    ctx.ellipse(W * 0.85, H * cal.blushY + oy, 54 * s, 21 * s, 0, 0, Math.PI * 2);
    ctx.fill();
  }

  if (state.sweat) {
    const dy = (state.sweatOffset || 0) * s;
    ctx.save();
    ctx.translate(W * 0.08, H * 0.42 + oy + dy);
    ctx.fillStyle = SWEAT_FILL;
    ctx.strokeStyle = INK;
    ctx.lineWidth = 10 * s;
    ctx.beginPath();
    ctx.moveTo(0, -36 * s);
    ctx.bezierCurveTo(22 * s, -6 * s, 24 * s, 24 * s, 0, 30 * s);
    ctx.bezierCurveTo(-24 * s, 24 * s, -22 * s, -6 * s, 0, -36 * s);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
    ctx.restore();
  }

  const lx = THREE.MathUtils.clamp(state.lookX || 0, -1, 1);
  const ly = THREE.MathUtils.clamp(state.lookY || 0, -1, 1);
  const eyeStyle = state.blink ? 'blink' : (state.eyes || 'normal');
  const leftX = W * (0.5 - cal.eyeOffsetX);
  const rightX = W * (0.5 + cal.eyeOffsetX);

  drawEye(ctx, leftX,  H * cal.eyeY  + oy, s, eyeStyle, false, lx, ly);
  drawEye(ctx, rightX, H * cal.eyeY  + oy, s, eyeStyle, true,  lx, ly);

  drawBrow(ctx, leftX,  H * cal.browY + oy, s, state.brows || 'neutral', false);
  drawBrow(ctx, rightX, H * cal.browY + oy, s, state.brows || 'neutral', true);

  drawMouth(ctx, W * 0.5, H * cal.mouthY + oy, s, state.viseme || state.mouth || 'smile');
}

export function createFaceController12FPS(size = 512, cal = FACE_CALIBRATION) {
  const canvas = document.createElement('canvas');
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext('2d');
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 4;

  let lastKey = '';

  function update(presetName = 'neutral', overrides = {}) {
    const base = EXPRESSIONS[presetName] || EXPRESSIONS.neutral;
    const state = { ...base, ...overrides };
    const key = JSON.stringify(state);
    if (key === lastKey) return texture;
    lastKey = key;
    drawFaceCanvas12FPS(ctx, size, size, state, cal);
    texture.needsUpdate = true;
    return texture;
  }

  update('neutral');
  return { canvas, texture, update };
}
