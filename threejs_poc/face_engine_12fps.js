import * as THREE from 'three';

const INK = '#2B164A';
const MOUTH_BG = '#6B213B';
const TONGUE = '#EB6D7F';
const BLUSH = 'rgba(241, 132, 151, 0.90)';
const SWEAT_FILL = '#7AD2FF';

// Exact +10% scale increase over v4 (1.20 -> 1.32) for eyes, eyebrows, and mouth
export const FACE_CALIBRATION = {
  eyeOffsetX: 0.232,
  eyeY: 0.508,
  browY: 0.252,
  mouthY: 0.778,
  blushY: 0.655,
  offsetY: 0.0,
  scale: 1.32,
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

function drawGlossyOrb(ctx, px, py, rx, ry, s, lx, ly, mainSpec = 30, subSpec = 13) {
  ctx.fillStyle = INK;
  ctx.beginPath();
  ctx.ellipse(px, py, rx, ry, 0, 0, Math.PI * 2);
  ctx.fill();

  // Strong directional specular shift makes up/down/left/right eye gaze read immediately
  const sx = lx * 16 * s;
  const sy = ly * 24 * s;

  ctx.fillStyle = '#FFFFFF';
  ctx.beginPath();
  ctx.arc(px - rx * 0.28 + sx, py - ry * 0.20 + sy, mainSpec * s, 0, Math.PI * 2);
  ctx.fill();

  ctx.beginPath();
  ctx.arc(px + rx * 0.27 + sx * 0.65, py + ry * 0.26 + sy * 0.65, subSpec * s, 0, Math.PI * 2);
  ctx.fill();
}

function drawEye(ctx, cx, cy, s, style, isRight, lx, ly) {
  ctx.save();
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';

  // Full 4-way eye-only travel (high visibility on screen; zero collision with frozen brows/mouth)
  const orbDX = lx * 56 * s;
  const orbDY = ly < 0 ? ly * 62 * s : ly * 84 * s;
  const lidDX = lx * 36 * s;
  const lidDY = ly < 0 ? ly * 52 * s : ly * 74 * s;

  if (style === 'blink') {
    ctx.strokeStyle = INK;
    ctx.lineWidth = 34 * s;
    ctx.beginPath();
    ctx.moveTo(cx - 82 * s, cy + 8 * s);
    ctx.quadraticCurveTo(cx, cy + 40 * s, cx + 82 * s, cy + 8 * s);
    ctx.stroke();
  } else if (style === 'happy_arcs') {
    const gx = lx * 24 * s;
    const gy = ly < 0 ? ly * 32 * s : ly * 44 * s;
    ctx.strokeStyle = INK;
    ctx.lineWidth = 36 * s;
    ctx.beginPath();
    ctx.moveTo(cx + gx - 84 * s, cy + gy + 30 * s);
    ctx.quadraticCurveTo(cx + gx, cy + gy - 72 * s, cx + gx + 84 * s, cy + gy + 30 * s);
    ctx.stroke();
  } else if (style === 'squint_x') {
    ctx.strokeStyle = INK;
    ctx.lineWidth = 36 * s;
    ctx.beginPath();
    if (!isRight) {
      ctx.moveTo(cx - 74 * s, cy - 58 * s);
      ctx.lineTo(cx + 58 * s, cy + 4 * s);
      ctx.lineTo(cx - 74 * s, cy + 58 * s);
    } else {
      ctx.moveTo(cx + 74 * s, cy - 58 * s);
      ctx.lineTo(cx - 58 * s, cy + 4 * s);
      ctx.lineTo(cx + 74 * s, cy + 58 * s);
    }
    ctx.stroke();
  } else if (style === 'neutral_lid') {
    const lidCx = cx + lidDX;
    // Arches upward when looking up, droops gently downward when looking down
    const lidCurve = ly * 22 * s;
    const lidY = cy - 38 * s + lidDY;
    const px = cx + orbDX;
    const py = cy + 4 * s + orbDY;

    ctx.save();
    ctx.beginPath();
    ctx.moveTo(lidCx - 132 * s, lidY);
    ctx.quadraticCurveTo(lidCx, lidY + lidCurve, lidCx + 132 * s, lidY);
    ctx.lineTo(lidCx + 132 * s, lidY + 290 * s);
    ctx.lineTo(lidCx - 132 * s, lidY + 290 * s);
    ctx.closePath();
    ctx.clip();
    drawGlossyOrb(ctx, px, py, 82 * s, 92 * s, s, lx, ly, 26, 11);
    ctx.restore();

    ctx.strokeStyle = INK;
    ctx.lineWidth = 32 * s;
    ctx.beginPath();
    ctx.moveTo(lidCx - 102 * s, lidY);
    ctx.quadraticCurveTo(lidCx, lidY + lidCurve, lidCx + 102 * s, lidY);
    ctx.stroke();
  } else if (style === 'smug_lid' || style === 'skeptical_lid') {
    const lidCx = cx + lidDX;
    const lidCurve = ly * 18 * s;
    const lidY = cy - 12 * s + lidDY;
    const px = cx + orbDX;
    const py = cy + 6 * s + orbDY;

    ctx.save();
    ctx.beginPath();
    ctx.moveTo(lidCx - 132 * s, lidY);
    ctx.quadraticCurveTo(lidCx, lidY + lidCurve, lidCx + 132 * s, lidY);
    ctx.lineTo(lidCx + 132 * s, lidY + 270 * s);
    ctx.lineTo(lidCx - 132 * s, lidY + 270 * s);
    ctx.closePath();
    ctx.clip();

    ctx.fillStyle = INK;
    ctx.beginPath();
    ctx.ellipse(px, py, 78 * s, 78 * s, 0, 0, Math.PI * 2);
    ctx.fill();

    ctx.fillStyle = '#FFFFFF';
    ctx.beginPath();
    ctx.arc(px - 22 * s + lx * 14 * s, py + 12 * s + ly * 20 * s, 20 * s, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();

    ctx.strokeStyle = INK;
    ctx.lineWidth = 32 * s;
    ctx.beginPath();
    ctx.moveTo(lidCx - 104 * s, lidY);
    ctx.quadraticCurveTo(lidCx, lidY + lidCurve, lidCx + 104 * s, lidY);
    ctx.stroke();
  } else if (style === 'sad_lid') {
    const tilt = isRight ? 0.30 : -0.30;
    const lidCx = cx + lidDX;
    const lidCy = cy + (ly < 0 ? ly * 46 * s : ly * 68 * s);

    ctx.save();
    ctx.translate(lidCx, lidCy);
    ctx.rotate(tilt);
    ctx.beginPath();
    ctx.rect(-125 * s, -22 * s, 250 * s, 270 * s);
    ctx.clip();
    ctx.rotate(-tilt);
    drawGlossyOrb(ctx, lx * 24 * s, 12 * s + ly * 20 * s, 80 * s, 88 * s, s, lx, ly, 25, 11);
    ctx.restore();

    ctx.save();
    ctx.translate(lidCx, lidCy);
    ctx.rotate(tilt);
    ctx.strokeStyle = INK;
    ctx.lineWidth = 30 * s;
    ctx.beginPath();
    ctx.moveTo(-98 * s, -22 * s);
    ctx.lineTo(98 * s, -22 * s);
    ctx.stroke();
    ctx.restore();
  } else if (style === 'panic_glossy') {
    drawGlossyOrb(ctx, cx + orbDX, cy + orbDY, 86 * s, 112 * s, s, lx, ly, 28, 12);
    const dir = isRight ? 1 : -1;
    const crX = cx + orbDX * 0.45;
    const crY = cy + orbDY * 0.45;
    ctx.strokeStyle = INK;
    ctx.lineWidth = 15 * s;
    ctx.beginPath();
    ctx.moveTo(crX + dir * 20 * s, crY + 128 * s);
    ctx.quadraticCurveTo(crX + dir * 82 * s, crY + 114 * s, crX + dir * 102 * s, crY + 56 * s);
    ctx.stroke();
  } else if (style === 'sparkle_joy') {
    drawGlossyOrb(ctx, cx + orbDX, cy + orbDY, 92 * s, 116 * s, s, lx, ly, 36, 16);
  } else {
    // 'big_glossy' (shock / vis_A / vis_O)
    drawGlossyOrb(ctx, cx + orbDX, cy + orbDY, 92 * s, 118 * s, s, lx, ly, 32, 14);
  }

  ctx.restore();
}

function drawBrow(ctx, cx, cy, s, style, isRight) {
  const dir = isRight ? 1 : -1;
  ctx.save();
  ctx.strokeStyle = INK;
  ctx.lineWidth = 38 * s;
  ctx.lineCap = 'round';
  ctx.beginPath();

  if (style === 'flat_neutral') {
    const y = cy + 64 * s;
    ctx.moveTo(cx - 98 * s, y + 6 * s);
    ctx.quadraticCurveTo(cx, y - 14 * s, cx + 98 * s, y + 6 * s);
  } else if (style === 'smug') {
    if (!isRight) {
      const y = cy + 40 * s;
      ctx.moveTo(cx - 90 * s, y + 12 * s);
      ctx.quadraticCurveTo(cx, y - 28 * s, cx + 90 * s, y + 6 * s);
    } else {
      const y = cy + 54 * s;
      ctx.moveTo(cx - 92 * s, y + 2 * s);
      ctx.quadraticCurveTo(cx, y - 16 * s, cx + 92 * s, y + 10 * s);
    }
  } else if (style === 'skeptical') {
    if (!isRight) {
      const y = cy + 10 * s;
      ctx.moveTo(cx - 88 * s, y + 20 * s);
      ctx.quadraticCurveTo(cx, y - 62 * s, cx + 88 * s, y + 18 * s);
    } else {
      const y = cy + 76 * s;
      ctx.moveTo(cx - 94 * s, y);
      ctx.lineTo(cx + 94 * s, y);
    }
  } else if (style === 'worried') {
    const y = cy + 32 * s;
    ctx.moveTo(cx - dir * 68 * s, y - 50 * s);
    ctx.bezierCurveTo(
      cx - dir * 24 * s, y + 10 * s,
      cx + dir * 32 * s, y - 6 * s,
      cx + dir * 92 * s, y + 36 * s
    );
  } else if (style === 'sad') {
    const y = cy + 44 * s;
    ctx.moveTo(cx - dir * 70 * s, y - 28 * s);
    ctx.quadraticCurveTo(cx, y - 4 * s, cx + dir * 88 * s, y + 32 * s);
  } else if (style === 'high_shock') {
    const y = cy - 14 * s;
    ctx.moveTo(cx - 70 * s, y + 22 * s);
    ctx.quadraticCurveTo(cx, y - 44 * s, cx + 70 * s, y + 22 * s);
  } else {
    const y = cy + 2 * s;
    ctx.moveTo(cx - 72 * s, y + 20 * s);
    ctx.quadraticCurveTo(cx, y - 40 * s, cx + 72 * s, y + 20 * s);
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
    ctx.fillStyle = '#FFFFFF';
    ctx.lineWidth = 24 * s;
    ctx.beginPath();
    ctx.moveTo(cx - 128 * s, cy + 8 * s);
    ctx.bezierCurveTo(cx - 128 * s, cy - 52 * s, cx - 44 * s, cy - 54 * s, cx, cy - 30 * s);
    ctx.bezierCurveTo(cx + 44 * s, cy - 54 * s, cx + 128 * s, cy - 52 * s, cx + 128 * s, cy + 8 * s);
    ctx.bezierCurveTo(cx + 128 * s, cy + 56 * s, cx + 44 * s, cy + 56 * s, cx, cy + 36 * s);
    ctx.bezierCurveTo(cx - 44 * s, cy + 56 * s, cx - 128 * s, cy + 56 * s, cx - 128 * s, cy + 8 * s);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();

    ctx.lineWidth = 14 * s;
    ctx.beginPath();
    ctx.moveTo(cx - 112 * s, cy + 6 * s);
    ctx.quadraticCurveTo(cx - 56 * s, cy - 10 * s, cx, cy + 6 * s);
    ctx.quadraticCurveTo(cx + 56 * s, cy + 20 * s, cx + 112 * s, cy + 6 * s);
    ctx.stroke();
  } else if (style === 'panic_open' || style === 'vis_A') {
    ctx.beginPath();
    ctx.moveTo(cx - 148 * s, cy + 26 * s);
    ctx.bezierCurveTo(cx - 144 * s, cy - 54 * s, cx - 46 * s, cy - 68 * s, cx, cy - 52 * s);
    ctx.bezierCurveTo(cx + 46 * s, cy - 68 * s, cx + 144 * s, cy - 54 * s, cx + 148 * s, cy + 26 * s);
    ctx.bezierCurveTo(cx + 148 * s, cy + 72 * s, cx + 56 * s, cy + 72 * s, cx, cy + 44 * s);
    ctx.bezierCurveTo(cx - 56 * s, cy + 72 * s, cx - 148 * s, cy + 72 * s, cx - 148 * s, cy + 26 * s);
    ctx.closePath();

    ctx.fillStyle = MOUTH_BG;
    ctx.fill();
    ctx.save();
    ctx.clip();
    ctx.fillStyle = TONGUE;
    ctx.beginPath();
    ctx.ellipse(cx, cy + 44 * s, 112 * s, 50 * s, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();

    ctx.lineWidth = 24 * s;
    ctx.stroke();
  } else if (style === 'happy_d' || style === 'laugh_d') {
    const w = style === 'laugh_d' ? 148 * s : 104 * s;
    const h = style === 'laugh_d' ? 120 * s : 96 * s;
    ctx.beginPath();
    ctx.moveTo(cx - w, cy - 34 * s);
    ctx.quadraticCurveTo(cx, cy - 20 * s, cx + w, cy - 34 * s);
    ctx.bezierCurveTo(cx + w, cy + h, cx - w, cy + h, cx - w, cy - 34 * s);
    ctx.closePath();

    ctx.fillStyle = MOUTH_BG;
    ctx.fill();
    ctx.save();
    ctx.clip();
    ctx.fillStyle = TONGUE;
    ctx.beginPath();
    ctx.ellipse(cx, cy + h * 0.60, w * 0.80, h * 0.50, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();

    ctx.lineWidth = 24 * s;
    ctx.stroke();
  } else if (style === 'open_o' || style === 'vis_O') {
    ctx.beginPath();
    ctx.ellipse(cx, cy + 10 * s, 68 * s, 92 * s, 0, 0, Math.PI * 2);
    ctx.closePath();

    ctx.fillStyle = MOUTH_BG;
    ctx.fill();
    ctx.save();
    ctx.clip();
    ctx.fillStyle = TONGUE;
    ctx.beginPath();
    ctx.ellipse(cx, cy + 70 * s, 64 * s, 50 * s, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();

    ctx.lineWidth = 24 * s;
    ctx.stroke();
  } else if (style === 'vis_E') {
    const w = 224 * s, h = 68 * s, r = 34 * s;
    ctx.fillStyle = '#FFFFFF';
    ctx.lineWidth = 22 * s;
    ctx.beginPath();
    ctx.roundRect(cx - w / 2, cy - h / 2, w, h, r);
    ctx.fill();
    ctx.stroke();
  } else if (style === 'smirk') {
    ctx.lineWidth = 28 * s;
    ctx.beginPath();
    ctx.moveTo(cx - 72 * s, cy + 14 * s);
    ctx.quadraticCurveTo(cx + 18 * s, cy + 32 * s, cx + 88 * s, cy - 12 * s);
    ctx.stroke();
  } else if (style === 'frown') {
    ctx.lineWidth = 28 * s;
    ctx.beginPath();
    ctx.moveTo(cx - 66 * s, cy + 30 * s);
    ctx.quadraticCurveTo(cx, cy - 22 * s, cx + 66 * s, cy + 30 * s);
    ctx.stroke();
  } else if (style === 'flat' || style === 'vis_M') {
    ctx.lineWidth = 28 * s;
    ctx.beginPath();
    ctx.moveTo(cx - 66 * s, cy + 12 * s);
    ctx.lineTo(cx + 66 * s, cy + 12 * s);
    ctx.stroke();
  } else {
    ctx.lineWidth = 28 * s;
    ctx.beginPath();
    ctx.moveTo(cx - 76 * s, cy - 4 * s);
    ctx.quadraticCurveTo(cx, cy + 52 * s, cx + 76 * s, cy - 4 * s);
    ctx.stroke();
  }
  ctx.restore();
}

export function drawFaceCanvas12FPS(ctx, W, H, state, cal = FACE_CALIBRATION) {
  ctx.clearRect(0, 0, W, H);
  const sBase = W / 1024;
  const s = sBase * (cal.scale || 1.32);
  const oy = (cal.offsetY || 0) * H;

  if (state.blush) {
    ctx.fillStyle = BLUSH;
    ctx.beginPath();
    ctx.ellipse(W * 0.132, H * cal.blushY + oy, 68 * sBase, 26 * sBase, 0, 0, Math.PI * 2);
    ctx.ellipse(W * 0.868, H * cal.blushY + oy, 68 * sBase, 26 * sBase, 0, 0, Math.PI * 2);
    ctx.fill();
  }

  if (state.sweat) {
    const dy = (state.sweatOffset || 0) * sBase;
    ctx.save();
    ctx.translate(W * 0.078, H * 0.415 + oy + dy);
    ctx.fillStyle = SWEAT_FILL;
    ctx.strokeStyle = INK;
    ctx.lineWidth = 17 * sBase;
    ctx.beginPath();
    ctx.moveTo(0, -58 * sBase);
    ctx.bezierCurveTo(36 * sBase, -8 * sBase, 40 * sBase, 38 * sBase, 0, 50 * sBase);
    ctx.bezierCurveTo(-40 * sBase, 38 * sBase, -36 * sBase, -8 * sBase, 0, -58 * sBase);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();

    ctx.fillStyle = '#FFFFFF';
    ctx.beginPath();
    ctx.ellipse(-10 * sBase, 8 * sBase, 7 * sBase, 15 * sBase, 0.2, 0, Math.PI * 2);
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

export function createFaceController12FPS(size = 1024, cal = FACE_CALIBRATION) {
  const canvas = document.createElement('canvas');
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext('2d');
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 8;

  let lastKey = '';
  let currentPreset = 'neutral';
  let currentOverrides = {};

  function update(presetName = 'neutral', overrides = {}) {
    currentPreset = presetName;
    currentOverrides = { ...overrides };
    const base = EXPRESSIONS[presetName] || EXPRESSIONS.neutral;
    const state = { ...base, ...currentOverrides };
    const key = JSON.stringify(state);
    if (key === lastKey) return texture;
    lastKey = key;
    drawFaceCanvas12FPS(ctx, size, size, state, cal);
    texture.needsUpdate = true;
    return texture;
  }

  function setEyeLook(lookX = 0, lookY = 0) {
    return update(currentPreset, { ...currentOverrides, lookX, lookY });
  }

  update('neutral');
  return { canvas, texture, update, setEyeLook };
}
