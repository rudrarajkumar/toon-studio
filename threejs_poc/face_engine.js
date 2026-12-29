import * as THREE from 'three';

const INK = '#1B1D24';
const BLUSH = 'rgba(242, 138, 132, 0.75)';
const SWEAT_FILL = '#73CCFF';
const TONGUE = '#EB7687';

export const EXPRESSIONS = {
  neutral:     { eyes: 'normal',      brows: 'neutral',    mouth: 'smile',   blush: false, sweat: false, gloom: false },
  smug:        { eyes: 'smug',        brows: 'smug',       mouth: 'smirk',   blush: false, sweat: false, gloom: false },
  wide_panic:  { eyes: 'wide_panic',  brows: 'worried',    mouth: 'gritted', blush: true,  sweat: true,  gloom: true  },
  shock:       { eyes: 'wide_panic',  brows: 'high_shock', mouth: 'open_o',  blush: false, sweat: true,  gloom: false },
  cringe:      { eyes: 'squint_x',    brows: 'worried',    mouth: 'gritted', blush: true,  sweat: true,  gloom: true  },
  sparkle_joy: { eyes: 'sparkle_joy', brows: 'neutral',    mouth: 'happy_d', blush: true,  sweat: false, gloom: false },
  laugh:       { eyes: 'happy_arcs',  brows: 'neutral',    mouth: 'happy_d', blush: true,  sweat: false, gloom: false },
  skeptical:   { eyes: 'normal',      brows: 'skeptical',  mouth: 'flat',    blush: false, sweat: false, gloom: false },
  relieved:    { eyes: 'happy_arcs',  brows: 'neutral',    mouth: 'smile',   blush: true,  sweat: true,  gloom: false },
};

function drawEye(ctx, cx, cy, style, isRight, lx, ly) {
  ctx.save();
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';
  const px = cx + lx * 10;
  const py = cy + ly * 8;

  if (style === 'blink') {
    ctx.strokeStyle = INK;
    ctx.lineWidth = 10;
    ctx.beginPath();
    ctx.moveTo(cx - 24, cy + 2);
    ctx.quadraticCurveTo(cx, cy + 12, cx + 24, cy + 2);
    ctx.stroke();
  } else if (style === 'happy_arcs') {
    ctx.strokeStyle = INK;
    ctx.lineWidth = 11;
    ctx.beginPath();
    ctx.moveTo(cx - 24, cy + 10);
    ctx.quadraticCurveTo(cx, cy - 22, cx + 24, cy + 10);
    ctx.stroke();
  } else if (style === 'squint_x') {
    ctx.strokeStyle = INK;
    ctx.lineWidth = 12;
    ctx.beginPath();
    if (!isRight) {
      ctx.moveTo(cx - 22, cy - 18);
      ctx.lineTo(cx + 18, cy);
      ctx.lineTo(cx - 22, cy + 18);
    } else {
      ctx.moveTo(cx + 22, cy - 18);
      ctx.lineTo(cx - 18, cy);
      ctx.lineTo(cx + 22, cy + 18);
    }
    ctx.stroke();
  } else if (style === 'wide_panic') {
    ctx.fillStyle = '#FFFFFF';
    ctx.strokeStyle = INK;
    ctx.lineWidth = 9;
    ctx.beginPath();
    ctx.arc(cx, cy, 31, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = INK;
    ctx.beginPath();
    ctx.arc(px, py, 8.5, 0, Math.PI * 2);
    ctx.fill();
  } else if (style === 'smug') {
    ctx.fillStyle = INK;
    ctx.beginPath();
    ctx.ellipse(px, cy + 6, 20, 19, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = '#FFFFFF';
    ctx.fillRect(cx - 32, cy - 28, 64, 24);
    ctx.strokeStyle = INK;
    ctx.lineWidth = 9;
    ctx.beginPath();
    ctx.moveTo(cx - 27, cy - 4);
    ctx.lineTo(cx + 27, cy - 4);
    ctx.stroke();
    ctx.fillStyle = '#FFFFFF';
    ctx.beginPath();
    ctx.arc(px - 6, cy + 3, 5, 0, Math.PI * 2);
    ctx.fill();
  } else if (style === 'sparkle_joy') {
    ctx.fillStyle = INK;
    ctx.beginPath();
    ctx.ellipse(px, py, 24, 30, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = '#FFFFFF';
    ctx.beginPath();
    ctx.arc(px - 8, py - 9, 9.5, 0, Math.PI * 2);
    ctx.arc(px + 9, py + 10, 4.5, 0, Math.PI * 2);
    ctx.fill();
  } else {
    ctx.fillStyle = INK;
    ctx.beginPath();
    ctx.ellipse(px, py, 19, 25, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = '#FFFFFF';
    ctx.beginPath();
    ctx.arc(px - 6, py - 7, 6.5, 0, Math.PI * 2);
    ctx.fill();
  }
  ctx.restore();
}

function drawBrow(ctx, cx, cy, style, isRight) {
  const dir = isRight ? 1 : -1;
  ctx.save();
  ctx.strokeStyle = INK;
  ctx.lineWidth = 13;
  ctx.lineCap = 'round';
  ctx.beginPath();

  if (style === 'worried') {
    ctx.moveTo(cx - dir * 24, cy - 16);
    ctx.quadraticCurveTo(cx, cy - 10, cx + dir * 26, cy + 12);
  } else if (style === 'high_shock') {
    ctx.moveTo(cx - 24, cy - 12);
    ctx.quadraticCurveTo(cx, cy - 34, cx + 24, cy - 12);
  } else if (style === 'angry') {
    ctx.moveTo(cx - dir * 24, cy + 10);
    ctx.lineTo(cx + dir * 26, cy - 14);
  } else if (style === 'smug') {
    if (!isRight) {
      ctx.moveTo(cx - 26, cy + 4);
      ctx.quadraticCurveTo(cx, cy - 4, cx + 26, cy + 4);
    } else {
      ctx.moveTo(cx - 26, cy - 6);
      ctx.quadraticCurveTo(cx, cy - 22, cx + 26, cy - 4);
    }
  } else if (style === 'skeptical') {
    if (!isRight) {
      ctx.moveTo(cx - 26, cy - 14);
      ctx.quadraticCurveTo(cx, cy - 26, cx + 26, cy - 8);
    } else {
      ctx.moveTo(cx - 26, cy + 6);
      ctx.lineTo(cx + 26, cy + 6);
    }
  } else {
    ctx.moveTo(cx - 24, cy + 2);
    ctx.quadraticCurveTo(cx, cy - 14, cx + 24, cy + 2);
  }
  ctx.stroke();
  ctx.restore();
}

function drawMouth(ctx, cx, cy, style) {
  ctx.save();
  ctx.strokeStyle = INK;
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';

  if (style === 'gritted') {
    const w = 88, h = 38, r = 18;
    ctx.fillStyle = '#FFFFFF';
    ctx.lineWidth = 8;
    ctx.beginPath();
    ctx.roundRect(cx - w / 2, cy - h / 2, w, h, r);
    ctx.fill();
    ctx.stroke();
    ctx.lineWidth = 5;
    ctx.beginPath();
    ctx.moveTo(cx - w / 2 + 4, cy);
    ctx.lineTo(cx + w / 2 - 4, cy);
    for (let i = -2; i <= 2; i++) {
      const gx = cx + i * 14;
      ctx.moveTo(gx, cy - h / 2 + 2);
      ctx.lineTo(gx, cy + h / 2 - 2);
    }
    ctx.stroke();
  } else if (style === 'happy_d' || style === 'vis_A') {
    ctx.fillStyle = '#4A1F2A';
    ctx.lineWidth = 8;
    ctx.beginPath();
    ctx.moveTo(cx - 36, cy - 12);
    ctx.quadraticCurveTo(cx, cy - 18, cx + 36, cy - 12);
    ctx.quadraticCurveTo(cx + 34, cy + 34, cx, cy + 34);
    ctx.quadraticCurveTo(cx - 34, cy + 34, cx - 36, cy - 12);
    ctx.closePath();
    ctx.fill();
    ctx.fillStyle = TONGUE;
    ctx.beginPath();
    ctx.ellipse(cx, cy + 20, 22, 12, 0, Math.PI, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
  } else if (style === 'open_o' || style === 'vis_O') {
    ctx.fillStyle = '#4A1F2A';
    ctx.lineWidth = 8;
    ctx.beginPath();
    ctx.ellipse(cx, cy + 4, 20, 26, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
  } else if (style === 'vis_E') {
    ctx.fillStyle = '#FFFFFF';
    ctx.lineWidth = 8;
    ctx.beginPath();
    ctx.roundRect(cx - 34, cy - 12, 68, 24, 12);
    ctx.fill();
    ctx.stroke();
  } else if (style === 'smirk') {
    ctx.lineWidth = 10;
    ctx.beginPath();
    ctx.moveTo(cx - 26, cy + 4);
    ctx.quadraticCurveTo(cx + 6, cy + 16, cx + 34, cy - 8);
    ctx.stroke();
  } else if (style === 'frown') {
    ctx.lineWidth = 10;
    ctx.beginPath();
    ctx.moveTo(cx - 26, cy + 12);
    ctx.quadraticCurveTo(cx, cy - 10, cx + 26, cy + 12);
    ctx.stroke();
  } else if (style === 'flat' || style === 'vis_M') {
    ctx.lineWidth = 10;
    ctx.beginPath();
    ctx.moveTo(cx - 24, cy + 4);
    ctx.lineTo(cx + 24, cy + 4);
    ctx.stroke();
  } else if (style === 'wavy') {
    ctx.lineWidth = 9;
    ctx.beginPath();
    ctx.moveTo(cx - 30, cy + 4);
    ctx.bezierCurveTo(cx - 14, cy - 10, cx - 2, cy + 18, cx + 12, cy + 2);
    ctx.quadraticCurveTo(cx + 22, cy - 8, cx + 32, cy + 4);
    ctx.stroke();
  } else {
    ctx.lineWidth = 10;
    ctx.beginPath();
    ctx.moveTo(cx - 28, cy - 2);
    ctx.quadraticCurveTo(cx, cy + 22, cx + 28, cy - 2);
    ctx.stroke();
  }
  ctx.restore();
}

export function drawFaceCanvas(ctx, W, H, state) {
  ctx.clearRect(0, 0, W, H);

  if (state.gloom) {
    const g = ctx.createRadialGradient(W * 0.5, H * 0.19, 10, W * 0.5, H * 0.21, 138);
    g.addColorStop(0, 'rgba(122, 130, 196, 0.74)');
    g.addColorStop(0.65, 'rgba(122, 130, 196, 0.30)');
    g.addColorStop(1, 'rgba(122, 130, 196, 0)');
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, W, H * 0.48);
  }

  if (state.blush) {
    ctx.fillStyle = BLUSH;
    ctx.beginPath();
    ctx.ellipse(W * 0.24, H * 0.62, 34, 14, 0, 0, Math.PI * 2);
    ctx.ellipse(W * 0.76, H * 0.62, 34, 14, 0, 0, Math.PI * 2);
    ctx.fill();
  }

  if (state.sweat) {
    ctx.save();
    ctx.translate(W * 0.16, H * 0.44);
    ctx.fillStyle = SWEAT_FILL;
    ctx.strokeStyle = INK;
    ctx.lineWidth = 6;
    ctx.beginPath();
    ctx.moveTo(0, -24);
    ctx.bezierCurveTo(15, -4, 16, 16, 0, 20);
    ctx.bezierCurveTo(-16, 16, -15, -4, 0, -24);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
    ctx.restore();
  }

  const lx = THREE.MathUtils.clamp(state.lookX || 0, -1, 1);
  const ly = THREE.MathUtils.clamp(state.lookY || 0, -1, 1);
  const eyeStyle = state.blink ? 'blink' : (state.eyes || 'normal');

  drawEye(ctx, W * 0.34, H * 0.49, eyeStyle, false, lx, ly);
  drawEye(ctx, W * 0.66, H * 0.49, eyeStyle, true,  lx, ly);

  drawBrow(ctx, W * 0.34, H * 0.34, state.brows || 'neutral', false);
  drawBrow(ctx, W * 0.66, H * 0.34, state.brows || 'neutral', true);

  drawMouth(ctx, W * 0.50, H * 0.68, state.viseme || state.mouth || 'smile');
}

export function createFaceController(size = 512) {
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
    const key = [
      state.eyes, state.brows, state.mouth, state.viseme || '',
      state.blink ? 1 : 0, state.blush ? 1 : 0, state.sweat ? 1 : 0, state.gloom ? 1 : 0,
      Math.round((state.lookX || 0) * 20), Math.round((state.lookY || 0) * 20),
    ].join('|');
    if (key === lastKey) return texture;
    lastKey = key;
    drawFaceCanvas(ctx, size, size, state);
    texture.needsUpdate = true;
    return texture;
  }

  update('neutral');
  return { canvas, texture, update };
}
