import * as THREE from 'three';

const INK = '#2A1748';
const MOUTH_BG = '#6B213B';
const TONGUE = '#EB6D7F';
const BLUSH = 'rgba(242, 136, 153, 0.86)';
const SWEAT_FILL = '#7AD2FF';

// Calibrated to exact red-hoodie reference feature-to-head proportions
export const FACE_CALIBRATION = {
  eyeOffsetX: 0.225, // Left = 0.275, Right = 0.725
  eyeY: 0.50,
  browY: 0.28,
  mouthY: 0.76,
  blushY: 0.65,
  offsetY: 0.0,
  scale: 1.0,
};

export const EXPRESSIONS = {
  neutral:     { eyes: 'neutral_lid',   brows: 'flat_neutral', mouth: 'flat',         blush: false, sweat: false },
  smug:        { eyes: 'smug_lid',      brows: 'smug',         mouth: 'smirk',        blush: false, sweat: false },
  wide_panic:  { eyes: 'panic_glossy',  brows: 'worried',      mouth: 'wavy_gritted', blush: false, sweat: true  },
  shock:       { eyes: 'big_glossy',    brows: 'high_shock',   mouth: 'open_o',       blush: false, sweat: false },
  cringe:      { eyes: 'squint_x',      brows: 'worried',      mouth: 'wavy_gritted', blush: true,  sweat: true  },
  sparkle_joy: { eyes: 'sparkle_joy',   brows: 'happy',        mouth: 'happy_d',      blush: true,  sweat: false },
  laugh:       { eyes: 'happy_arcs',    brows: 'happy',        mouth: 'laugh_d',      blush: true,  sweat: false },
  skeptical:   { eyes: 'skeptical_lid', brows: 'skeptical',    mouth: 'flat',         blush: false, sweat: false },
  sad_quiet:   { eyes: 'sad_lid',       brows: 'sad',          mouth: 'frown',        blush: true,  sweat: false },
  relieved:    { eyes: 'happy_arcs',    brows: 'happy',        mouth: 'smile',        blush: true,  sweat: false },
};

function drawGlossyOrb(ctx, cx, cy, rx, ry, s, lx, ly, bigSparkle = false) {
  const px = cx + lx * 14 * s;
  const py = cy + ly * 10 * s;
  ctx.fillStyle = INK;
  ctx.beginPath();
  ctx.ellipse(px, py, rx, ry, 0, 0, Math.PI * 2);
  ctx.fill();

  ctx.fillStyle = '#FFFFFF';
  ctx.beginPath();
  ctx.arc(px - rx * 0.28, py - ry * 0.26, (bigSparkle ? 17.5 : 14.5) * s, 0, Math.PI * 2);
  ctx.fill();

  ctx.beginPath();
  ctx.arc(px + rx * 0.28, py + ry * 0.28, (bigSparkle ? 8.5 : 6.5) * s, 0, Math.PI * 2);
  ctx.fill();
}

function drawEye(ctx, cx, cy, s, style, isRight, lx, ly) {
  ctx.save();
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';

  if (style === 'blink') {
    ctx.strokeStyle = INK;
    ctx.lineWidth = 18 * s;
    ctx.beginPath();
    ctx.moveTo(cx - 42 * s, cy + 4 * s);
    ctx.quadraticCurveTo(cx, cy + 20 * s, cx + 42 * s, cy + 4 * s);
    ctx.stroke();
  } else if (style === 'happy_arcs') {
    ctx.strokeStyle = INK;
    ctx.lineWidth = 20 * s;
    ctx.beginPath();
    ctx.moveTo(cx - 42 * s, cy + 16 * s);
    ctx.quadraticCurveTo(cx, cy - 36 * s, cx + 42 * s, cy + 16 * s);
    ctx.stroke();
  } else if (style === 'squint_x') {
    ctx.strokeStyle = INK;
    ctx.lineWidth = 19 * s;
    ctx.beginPath();
    if (!isRight) {
      ctx.moveTo(cx - 38 * s, cy - 28 * s);
      ctx.lineTo(cx + 30 * s, cy + 2 * s);
      ctx.lineTo(cx - 38 * s, cy + 30 * s);
    } else {
      ctx.moveTo(cx + 38 * s, cy - 28 * s);
      ctx.lineTo(cx - 30 * s, cy + 2 * s);
      ctx.lineTo(cx + 38 * s, cy + 30 * s);
    }
    ctx.stroke();
  } else if (style === 'neutral_lid') {
    const lidY = cy - 20 * s;
    ctx.save();
    ctx.beginPath();
    ctx.rect(cx - 72 * s, lidY, 144 * s, 120 * s);
    ctx.clip();
    drawGlossyOrb(ctx, cx, cy + 2 * s, 40 * s, 44 * s, s, lx, ly, false);
    ctx.restore();

    ctx.strokeStyle = INK;
    ctx.lineWidth = 16 * s;
    ctx.beginPath();
    ctx.moveTo(cx - 44 * s, lidY);
    ctx.lineTo(cx + 44 * s, lidY);
    ctx.stroke();
  } else if (style === 'smug_lid' || style === 'skeptical_lid') {
    const lidY = cy - 4 * s;
    ctx.save();
    ctx.beginPath();
    ctx.rect(cx - 72 * s, lidY, 144 * s, 110 * s);
    ctx.clip();
    const px = cx + lx * 14 * s;
    ctx.fillStyle = INK;
    ctx.beginPath();
    ctx.ellipse(px, cy + 4 * s, 38 * s, 38 * s, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = '#FFFFFF';
    ctx.beginPath();
    ctx.arc(px - 11 * s, cy + 12 * s, 10 * s, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();

    ctx.strokeStyle = INK;
    ctx.lineWidth = 16 * s;
    ctx.beginPath();
    ctx.moveTo(cx - 48 * s, lidY);
    ctx.lineTo(cx + 48 * s, lidY);
    ctx.stroke();
  } else if (style === 'sad_lid') {
    const tilt = isRight ? 0.28 : -0.28;
    ctx.save();
    ctx.translate(cx, cy);
    ctx.rotate(tilt);
    ctx.beginPath();
    ctx.rect(-72 * s, -12 * s, 144 * s, 120 * s);
    ctx.clip();
    ctx.rotate(-tilt);
    drawGlossyOrb(ctx, 0, 6 * s, 39 * s, 44 * s, s, lx, ly, false);
    ctx.restore();

    ctx.save();
    ctx.translate(cx, cy);
    ctx.rotate(tilt);
    ctx.strokeStyle = INK;
    ctx.lineWidth = 15 * s;
    ctx.beginPath();
    ctx.moveTo(-45 * s, -12 * s);
    ctx.lineTo(45 * s, -12 * s);
    ctx.stroke();
    ctx.restore();
  } else if (style === 'panic_glossy') {
    drawGlossyOrb(ctx, cx, cy, 43 * s, 53 * s, s, lx, ly, false);
    // Subtle outer under-eye tension crease
    const dir = isRight ? 1 : -1;
    ctx.strokeStyle = INK;
    ctx.lineWidth = 9 * s;
    ctx.beginPath();
    ctx.moveTo(cx + dir * 10 * s, cy + 62 * s);
    ctx.quadraticCurveTo(cx + dir * 42 * s, cy + 56 * s, cx + dir * 50 * s, cy + 28 * s);
    ctx.stroke();
  } else if (style === 'sparkle_joy') {
    drawGlossyOrb(ctx, cx, cy, 45 * s, 56 * s, s, lx, ly, true);
  } else {
    // 'big_glossy' (shock / default)
    drawGlossyOrb(ctx, cx, cy, 45 * s, 57 * s, s, lx, ly, true);
  }

  ctx.restore();
}

function drawBrow(ctx, cx, cy, s, style, isRight) {
  const dir = isRight ? 1 : -1; // -dir = inner (nose), +dir = outer (temple)
  ctx.save();
  ctx.strokeStyle = INK;
  ctx.lineWidth = 22 * s;
  ctx.lineCap = 'round';
  ctx.beginPath();

  if (style === 'flat_neutral') {
    const y = cy + 32 * s;
    ctx.moveTo(cx - 46 * s, y);
    ctx.quadraticCurveTo(cx, y - 8 * s, cx + 46 * s, y);
  } else if (style === 'smug') {
    if (!isRight) {
      const y = cy + 12 * s;
      ctx.moveTo(cx - 44 * s, y + 6 * s);
      ctx.quadraticCurveTo(cx, y - 16 * s, cx + 44 * s, y + 4 * s);
    } else {
      const y = cy + 24 * s;
      ctx.moveTo(cx - 44 * s, y + 2 * s);
      ctx.quadraticCurveTo(cx, y - 10 * s, cx + 44 * s, y + 6 * s);
    }
  } else if (style === 'skeptical') {
    if (!isRight) {
      const y = cy + 4 * s;
      ctx.moveTo(cx - 44 * s, y + 10 * s);
      ctx.quadraticCurveTo(cx, y - 34 * s, cx + 44 * s, y + 8 * s);
    } else {
      const y = cy + 32 * s;
      ctx.moveTo(cx - 46 * s, y);
      ctx.lineTo(cx + 46 * s, y);
    }
  } else if (style === 'worried') {
    const y = cy + 14 * s;
    ctx.moveTo(cx - dir * 32 * s, y - 24 * s);
    ctx.bezierCurveTo(
      cx - dir * 12 * s, y + 4 * s,
      cx + dir * 16 * s, y - 4 * s,
      cx + dir * 44 * s, y + 18 * s
    );
  } else if (style === 'sad') {
    const y = cy + 20 * s;
    ctx.moveTo(cx - dir * 34 * s, y - 14 * s);
    ctx.quadraticCurveTo(cx, y - 2 * s, cx + dir * 42 * s, y + 16 * s);
  } else if (style === 'high_shock') {
    const y = cy - 2 * s;
    ctx.moveTo(cx - 38 * s, y + 12 * s);
    ctx.quadraticCurveTo(cx, y - 28 * s, cx + 38 * s, y + 12 * s);
  } else {
    // 'happy'
    const y = cy + 6 * s;
    ctx.moveTo(cx - 38 * s, y + 10 * s);
    ctx.quadraticCurveTo(cx, y - 22 * s, cx + 38 * s, y + 10 * s);
  }

  ctx.stroke();
  ctx.restore();
}

function drawMouth(ctx, cx, cy, s, style) {
  ctx.save();
  ctx.strokeStyle = INK;
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';

  if (style === 'wavy_gritted' || style === 'gritted') {
    // Organic trembling wavy-bean teeth bar (matches panels 03 & 05)
    ctx.fillStyle = '#FFFFFF';
    ctx.lineWidth = 13 * s;
    ctx.beginPath();
    ctx.moveTo(cx - 64 * s, cy + 4 * s);
    ctx.bezierCurveTo(cx - 64 * s, cy - 26 * s, cx - 22 * s, cy - 28 * s, cx, cy - 16 * s);
    ctx.bezierCurveTo(cx + 22 * s, cy - 28 * s, cx + 64 * s, cy - 26 * s, cx + 64 * s, cy + 4 * s);
    ctx.bezierCurveTo(cx + 64 * s, cy + 28 * s, cx + 22 * s, cy + 28 * s, cx, cy + 18 * s);
    ctx.bezierCurveTo(cx - 22 * s, cy + 28 * s, cx - 64 * s, cy + 28 * s, cx - 64 * s, cy + 4 * s);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();

    ctx.lineWidth = 7.5 * s;
    ctx.beginPath();
    ctx.moveTo(cx - 56 * s, cy + 2 * s);
    ctx.quadraticCurveTo(cx - 28 * s, cy - 5 * s, cx, cy + 2 * s);
    ctx.quadraticCurveTo(cx + 28 * s, cy + 9 * s, cx + 56 * s, cy + 2 * s);
    ctx.stroke();
  } else if (style === 'panic_open' || style === 'vis_A') {
    // Inverted trembling panic scream mouth (matches panel 11)
    ctx.beginPath();
    ctx.moveTo(cx - 68 * s, cy + 14 * s);
    ctx.bezierCurveTo(cx - 66 * s, cy - 26 * s, cx - 22 * s, cy - 32 * s, cx, cy - 24 * s);
    ctx.bezierCurveTo(cx + 22 * s, cy - 32 * s, cx + 66 * s, cy - 26 * s, cx + 68 * s, cy + 14 * s);
    ctx.bezierCurveTo(cx + 68 * s, cy + 36 * s, cx + 26 * s, cy + 36 * s, cx, cy + 22 * s);
    ctx.bezierCurveTo(cx - 26 * s, cy + 36 * s, cx - 68 * s, cy + 36 * s, cx - 68 * s, cy + 14 * s);
    ctx.closePath();

    ctx.fillStyle = MOUTH_BG;
    ctx.fill();
    ctx.save();
    ctx.clip();
    ctx.fillStyle = TONGUE;
    ctx.beginPath();
    ctx.ellipse(cx, cy + 22 * s, 50 * s, 24 * s, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();

    ctx.lineWidth = 13 * s;
    ctx.stroke();
  } else if (style === 'happy_d' || style === 'laugh_d') {
    const w = style === 'laugh_d' ? 66 * s : 52 * s;
    const h = style === 'laugh_d' ? 54 * s : 46 * s;
    ctx.beginPath();
    ctx.moveTo(cx - w, cy - 16 * s);
    ctx.quadraticCurveTo(cx, cy - 10 * s, cx + w, cy - 16 * s);
    ctx.bezierCurveTo(cx + w, cy + h, cx - w, cy + h, cx - w, cy - 16 * s);
    ctx.closePath();

    ctx.fillStyle = MOUTH_BG;
    ctx.fill();
    ctx.save();
    ctx.clip();
    ctx.fillStyle = TONGUE;
    ctx.beginPath();
    ctx.ellipse(cx, cy + h * 0.62, w * 0.78, h * 0.48, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();

    ctx.lineWidth = 13 * s;
    ctx.stroke();
  } else if (style === 'open_o' || style === 'vis_O') {
    ctx.beginPath();
    ctx.ellipse(cx, cy + 6 * s, 32 * s, 43 * s, 0, 0, Math.PI * 2);
    ctx.closePath();

    ctx.fillStyle = MOUTH_BG;
    ctx.fill();
    ctx.save();
    ctx.clip();
    ctx.fillStyle = TONGUE;
    ctx.beginPath();
    ctx.ellipse(cx, cy + 36 * s, 28 * s, 22 * s, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();

    ctx.lineWidth = 13 * s;
    ctx.stroke();
  } else if (style === 'vis_E') {
    const w = 112 * s, h = 34 * s, r = 17 * s;
    ctx.fillStyle = '#FFFFFF';
    ctx.lineWidth = 12 * s;
    ctx.beginPath();
    ctx.roundRect(cx - w / 2, cy - h / 2, w, h, r);
    ctx.fill();
    ctx.stroke();
  } else if (style === 'smirk') {
    ctx.lineWidth = 15 * s;
    ctx.beginPath();
    ctx.moveTo(cx - 34 * s, cy + 8 * s);
    ctx.quadraticCurveTo(cx + 8 * s, cy + 16 * s, cx + 42 * s, cy - 6 * s);
    ctx.stroke();
  } else if (style === 'frown') {
    ctx.lineWidth = 15 * s;
    ctx.beginPath();
    ctx.moveTo(cx - 32 * s, cy + 16 * s);
    ctx.quadraticCurveTo(cx, cy - 10 * s, cx + 32 * s, cy + 16 * s);
    ctx.stroke();
  } else if (style === 'flat' || style === 'vis_M') {
    ctx.lineWidth = 15 * s;
    ctx.beginPath();
    ctx.moveTo(cx - 28 * s, cy + 6 * s);
    ctx.lineTo(cx + 28 * s, cy + 6 * s);
    ctx.stroke();
  } else {
    // 'smile'
    ctx.lineWidth = 15 * s;
    ctx.beginPath();
    ctx.moveTo(cx - 36 * s, cy - 2 * s);
    ctx.quadraticCurveTo(cx, cy + 26 * s, cx + 36 * s, cy - 2 * s);
    ctx.stroke();
  }
  ctx.restore();
}

export function drawFaceCanvas12FPS(ctx, W, H, state, cal = FACE_CALIBRATION) {
  ctx.clearRect(0, 0, W, H);
  const s = (W / 512) * (cal.scale || 1.0);
  const oy = (cal.offsetY || 0) * H;

  if (state.blush) {
    ctx.fillStyle = BLUSH;
    ctx.beginPath();
    ctx.ellipse(W * 0.17, H * cal.blushY + oy, 36 * s, 14 * s, 0, 0, Math.PI * 2);
    ctx.ellipse(W * 0.83, H * cal.blushY + oy, 36 * s, 14 * s, 0, 0, Math.PI * 2);
    ctx.fill();
  }

  if (state.sweat) {
    const dy = (state.sweatOffset || 0) * s;
    ctx.save();
    ctx.translate(W * 0.10, H * 0.42 + oy + dy);
    ctx.fillStyle = SWEAT_FILL;
    ctx.strokeStyle = INK;
    ctx.lineWidth = 9 * s;
    ctx.beginPath();
    ctx.moveTo(0, -30 * s);
    ctx.bezierCurveTo(19 * s, -4 * s, 21 * s, 20 * s, 0, 26 * s);
    ctx.bezierCurveTo(-21 * s, 20 * s, -19 * s, -4 * s, 0, -30 * s);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();

    ctx.fillStyle = '#FFFFFF';
    ctx.beginPath();
    ctx.ellipse(-5 * s, 4 * s, 4 * s, 8 * s, 0.2, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  }

  const lx = THREE.MathUtils.clamp(state.lookX || 0, -1, 1);
  const ly = THREE.MathUtils.clamp(state.lookY || 0, -1, 1);
  const eyeStyle = state.blink ? 'blink' : (state.eyes || 'neutral_lid');
  const leftX = W * (0.5 - cal.eyeOffsetX);
  const rightX = W * (0.5 + cal.eyeOffsetX);

  drawEye(ctx, leftX,  H * cal.eyeY  + oy, s, eyeStyle, false, lx, ly);
  drawEye(ctx, rightX, H * cal.eyeY  + oy, s, eyeStyle, true,  lx, ly);

  drawBrow(ctx, leftX,  H * cal.browY + oy, s, state.brows || 'flat_neutral', false);
  drawBrow(ctx, rightX, H * cal.browY + oy, s, state.brows || 'flat_neutral', true);

  drawMouth(ctx, W * 0.5, H * cal.mouthY + oy, s, state.viseme || state.mouth || 'flat');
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
