import * as THREE from 'three';

const INK = '#2B164A';
const MOUTH_BG = '#6B213B';
const TONGUE = '#EB6D7F';
const BLUSH = 'rgba(241, 132, 151, 0.90)';
const SWEAT_FILL = '#7AD2FF';

// Mathematically calibrated for front spherical cap (phiLength=1.80 rad, thetaLength=1.70 rad)
export const FACE_CALIBRATION = {
  eyeOffsetX: 0.220, // Left = 0.280, Right = 0.720 -> projects to exact ±0.197 * HeadDiameter
  eyeY: 0.512,
  browY: 0.300,
  mouthY: 0.736,
  blushY: 0.642,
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

function drawGlossyOrb(ctx, cx, cy, rx, ry, s, lx, ly, mainSpec = 30, subSpec = 13) {
  const px = cx + lx * 26 * s;
  const py = cy + ly * 18 * s;

  ctx.fillStyle = INK;
  ctx.beginPath();
  ctx.ellipse(px, py, rx, ry, 0, 0, Math.PI * 2);
  ctx.fill();

  ctx.fillStyle = '#FFFFFF';
  ctx.beginPath();
  ctx.arc(px - rx * 0.28, py - ry * 0.26, mainSpec * s, 0, Math.PI * 2);
  ctx.fill();

  ctx.beginPath();
  ctx.arc(px + rx * 0.27, py + ry * 0.28, subSpec * s, 0, Math.PI * 2);
  ctx.fill();
}

function drawEye(ctx, cx, cy, s, style, isRight, lx, ly) {
  ctx.save();
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';

  if (style === 'blink') {
    ctx.strokeStyle = INK;
    ctx.lineWidth = 34 * s;
    ctx.beginPath();
    ctx.moveTo(cx - 82 * s, cy + 8 * s);
    ctx.quadraticCurveTo(cx, cy + 40 * s, cx + 82 * s, cy + 8 * s);
    ctx.stroke();
  } else if (style === 'happy_arcs') {
    ctx.strokeStyle = INK;
    ctx.lineWidth = 36 * s;
    ctx.beginPath();
    ctx.moveTo(cx - 84 * s, cy + 30 * s);
    ctx.quadraticCurveTo(cx, cy - 72 * s, cx + 84 * s, cy + 30 * s);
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
    // Bold glossy eye with top ~22% sliced clean by flat upper lid (exact Panel 01)
    const lidY = cy - 42 * s;
    ctx.save();
    ctx.beginPath();
    ctx.rect(cx - 140 * s, lidY, 280 * s, 230 * s);
    ctx.clip();
    drawGlossyOrb(ctx, cx, cy + 4 * s, 82 * s, 92 * s, s, lx, ly, 26, 11);
    ctx.restore();

    ctx.strokeStyle = INK;
    ctx.lineWidth = 32 * s;
    ctx.beginPath();
    ctx.moveTo(cx - 94 * s, lidY);
    ctx.lineTo(cx + 94 * s, lidY);
    ctx.stroke();
  } else if (style === 'smug_lid' || style === 'skeptical_lid') {
    // Sleek half-lidded eye (exact Panels 02 & 08)
    const lidY = cy - 12 * s;
    ctx.save();
    ctx.beginPath();
    ctx.rect(cx - 140 * s, lidY, 280 * s, 210 * s);
    ctx.clip();
    const px = cx + lx * 26 * s;
    ctx.fillStyle = INK;
    ctx.beginPath();
    ctx.ellipse(px, cy + 6 * s, 78 * s, 78 * s, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = '#FFFFFF';
    ctx.beginPath();
    ctx.arc(px - 22 * s, cy + 20 * s, 20 * s, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();

    ctx.strokeStyle = INK;
    ctx.lineWidth = 32 * s;
    ctx.beginPath();
    ctx.moveTo(cx - 98 * s, lidY);
    ctx.lineTo(cx + 98 * s, lidY);
    ctx.stroke();
  } else if (style === 'sad_lid') {
    // Droopy diagonally-slanted glossy sad eyes (exact Panel 09)
    const tilt = isRight ? 0.30 : -0.30;
    ctx.save();
    ctx.translate(cx, cy);
    ctx.rotate(tilt);
    ctx.beginPath();
    ctx.rect(-140 * s, -22 * s, 280 * s, 220 * s);
    ctx.clip();
    ctx.rotate(-tilt);
    drawGlossyOrb(ctx, 0, 12 * s, 80 * s, 88 * s, s, lx, ly, 25, 11);
    ctx.restore();

    ctx.save();
    ctx.translate(cx, cy);
    ctx.rotate(tilt);
    ctx.strokeStyle = INK;
    ctx.lineWidth = 30 * s;
    ctx.beginPath();
    ctx.moveTo(-92 * s, -22 * s);
    ctx.lineTo(92 * s, -22 * s);
    ctx.stroke();
    ctx.restore();
  } else if (style === 'panic_glossy') {
    // Huge glossy panic eyes + outer under-eye tension crease (exact Panel 03)
    drawGlossyOrb(ctx, cx, cy, 86 * s, 112 * s, s, lx, ly, 28, 12);
    const dir = isRight ? 1 : -1;
    ctx.strokeStyle = INK;
    ctx.lineWidth = 15 * s;
    ctx.beginPath();
    ctx.moveTo(cx + dir * 20 * s, cy + 128 * s);
    ctx.quadraticCurveTo(cx + dir * 82 * s, cy + 114 * s, cx + dir * 102 * s, cy + 56 * s);
    ctx.stroke();
  } else if (style === 'sparkle_joy') {
    // Extra-large glossy sparkle eyes (exact Panel 06)
    drawGlossyOrb(ctx, cx, cy, 92 * s, 116 * s, s, lx, ly, 36, 16);
  } else {
    // 'big_glossy' (exact Panels 04, 11, 12)
    drawGlossyOrb(ctx, cx, cy, 92 * s, 118 * s, s, lx, ly, 32, 14);
  }

  ctx.restore();
}

function drawBrow(ctx, cx, cy, s, style, isRight) {
  const dir = isRight ? 1 : -1; // -dir = inner (nose), +dir = outer (temple)
  ctx.save();
  ctx.strokeStyle = INK;
  ctx.lineWidth = 38 * s;
  ctx.lineCap = 'round';
  ctx.beginPath();

  if (style === 'flat_neutral') {
    // Thick, low, gently curved horizontal brows right over neutral lids (exact Panel 01)
    const y = cy + 68 * s;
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
      const y = cy + 12 * s;
      ctx.moveTo(cx - 88 * s, y + 20 * s);
      ctx.quadraticCurveTo(cx, y - 62 * s, cx + 88 * s, y + 18 * s);
    } else {
      const y = cy + 84 * s;
      ctx.moveTo(cx - 94 * s, y);
      ctx.lineTo(cx + 94 * s, y);
    }
  } else if (style === 'worried') {
    // Thick S-curved worried brows (exact Panels 03, 05, 11)
    const y = cy + 36 * s;
    ctx.moveTo(cx - dir * 68 * s, y - 50 * s);
    ctx.bezierCurveTo(
      cx - dir * 24 * s, y + 10 * s,
      cx + dir * 32 * s, y - 6 * s,
      cx + dir * 92 * s, y + 36 * s
    );
  } else if (style === 'sad') {
    // Thick droopy sad brows (exact Panel 09)
    const y = cy + 48 * s;
    ctx.moveTo(cx - dir * 70 * s, y - 28 * s);
    ctx.quadraticCurveTo(cx, y - 4 * s, cx + dir * 88 * s, y + 32 * s);
  } else if (style === 'high_shock') {
    // Short high surprised brows (exact Panels 04 & 12)
    const y = cy - 16 * s;
    ctx.moveTo(cx - 70 * s, y + 22 * s);
    ctx.quadraticCurveTo(cx, y - 44 * s, cx + 70 * s, y + 22 * s);
  } else {
    // 'happy' short high joyful brows (exact Panels 06, 07, 10)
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
    // Bold wide trembling wavy-bean teeth bar (exact Panels 03 & 05)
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
    // Wide inverted-arch panic scream mouth (exact Panel 11)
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
    // Joyful D-mouth (exact Panels 06 & 07)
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
    // Tall rounded egg/oval O-mouth with large coral tongue (exact Panels 04 & 12)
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
    // 'smile' (exact Panel 10)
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
  const s = (W / 1024) * (cal.scale || 1.0);
  const oy = (cal.offsetY || 0) * H;

  if (state.blush) {
    ctx.fillStyle = BLUSH;
    ctx.beginPath();
    ctx.ellipse(W * 0.165, H * cal.blushY + oy, 64 * s, 25 * s, 0, 0, Math.PI * 2);
    ctx.ellipse(W * 0.835, H * cal.blushY + oy, 64 * s, 25 * s, 0, 0, Math.PI * 2);
    ctx.fill();
  }

  if (state.sweat) {
    const dy = (state.sweatOffset || 0) * s;
    ctx.save();
    ctx.translate(W * 0.115, H * 0.415 + oy + dy);
    ctx.fillStyle = SWEAT_FILL;
    ctx.strokeStyle = INK;
    ctx.lineWidth = 17 * s;
    ctx.beginPath();
    ctx.moveTo(0, -58 * s);
    ctx.bezierCurveTo(36 * s, -8 * s, 40 * s, 38 * s, 0, 50 * s);
    ctx.bezierCurveTo(-40 * s, 38 * s, -36 * s, -8 * s, 0, -58 * s);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();

    ctx.fillStyle = '#FFFFFF';
    ctx.beginPath();
    ctx.ellipse(-10 * s, 8 * s, 7 * s, 15 * s, 0.2, 0, Math.PI * 2);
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
