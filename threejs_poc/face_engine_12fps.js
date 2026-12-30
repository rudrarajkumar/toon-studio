import * as THREE from 'three';

const INK = '#2B164A';
const MOUTH_BG = '#6B213B';
const TONGUE = '#EB6D7F';
const BLUSH = 'rgba(241, 132, 151, 0.90)';
const SWEAT_FILL = '#7AD2FF';

// LOCKED Studio Master Calibration (v1 — approved for Hero, all NPCs, crowd & females)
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

// Sculpted tapered curved lash flick (thick root -> razor-clean pointed tip)
function drawTaperedLash(ctx, x0, y0, cx, cy, x1, y1, baseHalfW) {
  const dx = cx - x0;
  const dy = cy - y0;
  const len = Math.hypot(dx, dy) || 1;
  const nx = -dy / len;
  const ny = dx / len;

  ctx.fillStyle = INK;
  ctx.beginPath();
  ctx.moveTo(x0 + nx * baseHalfW, y0 + ny * baseHalfW);
  ctx.quadraticCurveTo(
    cx + nx * baseHalfW * 0.42,
    cy + ny * baseHalfW * 0.42,
    x1,
    y1
  );
  ctx.quadraticCurveTo(
    cx - nx * baseHalfW * 0.36,
    cy - ny * baseHalfW * 0.36,
    x0 - nx * baseHalfW,
    y0 - ny * baseHalfW
  );
  ctx.closePath();
  ctx.fill();
}

// Long expressive feminine lashes anchored cleanly to open glossy eyes
function drawOpenFemaleLashes(ctx, px, py, rx, ry, s, isRight) {
  const dir = isRight ? 1 : -1;
  ctx.save();
  ctx.strokeStyle = INK;
  ctx.lineCap = 'round';

  // Sleek upper-outer mascara rim hugging top of orb
  ctx.lineWidth = 24 * s;
  ctx.beginPath();
  ctx.moveTo(px - dir * rx * 0.48, py - ry * 0.88);
  ctx.quadraticCurveTo(
    px + dir * rx * 0.42,
    py - ry * 1.06,
    px + dir * (rx * 0.98),
    py - ry * 0.38
  );
  ctx.stroke();

  // Lash 1: Primary long sweeping upper-outer wing
  drawTaperedLash(
    ctx,
    px + dir * rx * 0.66, py - ry * 0.72,
    px + dir * (rx + 18 * s), py - ry * 0.92,
    px + dir * (rx + 50 * s), py - ry * 1.04,
    14.5 * s
  );

  // Lash 2: Secondary curved mid-outer lash
  drawTaperedLash(
    ctx,
    px + dir * rx * 0.86, py - ry * 0.38,
    px + dir * (rx + 20 * s), py - ry * 0.48,
    px + dir * (rx + 42 * s), py - ry * 0.56,
    11.5 * s
  );

  // Lash 3: Delicate outer corner accent flick
  drawTaperedLash(
    ctx,
    px + dir * rx * 0.90, py - ry * 0.02,
    px + dir * (rx + 14 * s), py - ry * 0.06,
    px + dir * (rx + 28 * s), py - ry * 0.14,
    8.5 * s
  );

  ctx.restore();
}

// Long expressive winged lashes anchored cleanly to straight/arched eyelids
function drawLidFemaleLashes(ctx, lidCx, lidY, lidCurve, s, isRight, outerX = 96) {
  const dir = isRight ? 1 : -1;
  const edgeX = lidCx + dir * outerX * s;
  const edgeY = lidY + lidCurve * 0.12;

  ctx.save();
  // Lash 1: Long sweeping winged cat-eye top lash
  drawTaperedLash(
    ctx,
    edgeX - dir * 18 * s, edgeY - 2 * s,
    edgeX + dir * 24 * s, edgeY - 16 * s,
    edgeX + dir * 56 * s, edgeY - 50 * s,
    15 * s
  );
  // Lash 2: Mid-outer upward-sweeping lash
  drawTaperedLash(
    ctx,
    edgeX - dir * 4 * s, edgeY + 6 * s,
    edgeX + dir * 24 * s, edgeY - 2 * s,
    edgeX + dir * 48 * s, edgeY - 18 * s,
    11.5 * s
  );
  // Lash 3: Lower-outer flutter lash
  drawTaperedLash(
    ctx,
    edgeX - dir * 4 * s, edgeY + 18 * s,
    edgeX + dir * 16 * s, edgeY + 16 * s,
    edgeX + dir * 32 * s, edgeY + 8 * s,
    8.5 * s
  );
  ctx.restore();
}

function drawGlossyOrb(ctx, px, py, rx, ry, s, lx, ly, mainSpec = 30, subSpec = 13) {
  ctx.fillStyle = INK;
  ctx.beginPath();
  ctx.ellipse(px, py, rx, ry, 0, 0, Math.PI * 2);
  ctx.fill();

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

function drawEye(ctx, cx, cy, s, style, isRight, lx, ly, isFemale = false) {
  const dir = isRight ? 1 : -1;
  ctx.save();
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';

  // Full 4-way eye-only travel (locked v5 ranges)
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

    if (isFemale) {
      const ex = cx + dir * 78 * s;
      const ey = cy + 10 * s;
      drawTaperedLash(ctx, ex - dir * 10 * s, ey + 4 * s, ex + dir * 18 * s, ey + 18 * s, ex + dir * 46 * s, ey + 34 * s, 13 * s);
      drawTaperedLash(ctx, ex - dir * 2 * s,  ey - 2 * s, ex + dir * 20 * s, ey + 2 * s,  ex + dir * 42 * s, ey + 10 * s, 10 * s);
      drawTaperedLash(ctx, ex - dir * 22 * s, ey + 12 * s, ex + dir * 2 * s, ey + 26 * s, ex + dir * 24 * s, ey + 46 * s, 9 * s);
    }
  } else if (style === 'happy_arcs') {
    const gx = lx * 24 * s;
    const gy = ly < 0 ? ly * 32 * s : ly * 44 * s;
    ctx.strokeStyle = INK;
    ctx.lineWidth = 36 * s;
    ctx.beginPath();
    ctx.moveTo(cx + gx - 84 * s, cy + gy + 30 * s);
    ctx.quadraticCurveTo(cx + gx, cy + gy - 72 * s, cx + gx + 84 * s, cy + gy + 30 * s);
    ctx.stroke();

    if (isFemale) {
      const ex = cx + gx + dir * 74 * s;
      const ey = cy + gy + 18 * s;
      drawTaperedLash(ctx, ex - dir * 14 * s, ey - 14 * s, ex + dir * 16 * s, ey - 24 * s, ex + dir * 48 * s, ey - 42 * s, 13.5 * s);
      drawTaperedLash(ctx, ex - dir * 4 * s,  ey + 2 * s,  ex + dir * 20 * s, ey - 4 * s,  ex + dir * 44 * s, ey - 14 * s, 10.5 * s);
      drawTaperedLash(ctx, ex + dir * 2 * s,  ey + 12 * s, ex + dir * 18 * s, ey + 14 * s, ex + dir * 32 * s, ey + 10 * s, 8 * s);
    }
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

    if (isFemale) {
      const tx = cx + dir * 68 * s;
      const ty = cy - 52 * s;
      drawTaperedLash(ctx, tx - dir * 10 * s, ty + 6 * s, tx + dir * 18 * s, ty - 14 * s, tx + dir * 46 * s, ty - 34 * s, 13 * s);
      drawTaperedLash(ctx, tx - dir * 2 * s,  ty + 18 * s, tx + dir * 20 * s, ty + 8 * s,  tx + dir * 40 * s, ty - 4 * s,  10 * s);
    }
  } else if (style === 'neutral_lid') {
    const lidCx = cx + lidDX;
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

    if (isFemale) {
      drawLidFemaleLashes(ctx, lidCx, lidY, lidCurve, s, isRight, 98);
    }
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

    if (isFemale) {
      drawLidFemaleLashes(ctx, lidCx, lidY, lidCurve, s, isRight, 100);
    }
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

    if (isFemale) {
      drawLidFemaleLashes(ctx, 0, -22 * s, 0, s, isRight, 94);
    }
    ctx.restore();
  } else if (style === 'panic_glossy') {
    const px = cx + orbDX;
    const py = cy + orbDY;
    drawGlossyOrb(ctx, px, py, 86 * s, 112 * s, s, lx, ly, 28, 12);
    if (isFemale) {
      drawOpenFemaleLashes(ctx, px, py, 86 * s, 112 * s, s, isRight);
    }
    const crX = cx + orbDX * 0.45;
    const crY = cy + orbDY * 0.45;
    ctx.strokeStyle = INK;
    ctx.lineWidth = 15 * s;
    ctx.beginPath();
    ctx.moveTo(crX + dir * 20 * s, crY + 128 * s);
    ctx.quadraticCurveTo(crX + dir * 82 * s, crY + 114 * s, crX + dir * 102 * s, crY + 56 * s);
    ctx.stroke();
  } else if (style === 'sparkle_joy') {
    const px = cx + orbDX;
    const py = cy + orbDY;
    drawGlossyOrb(ctx, px, py, 92 * s, 116 * s, s, lx, ly, 36, 16);
    if (isFemale) {
      drawOpenFemaleLashes(ctx, px, py, 92 * s, 116 * s, s, isRight);
    }
  } else {
    // 'big_glossy' (shock / vis_A / vis_O)
    const px = cx + orbDX;
    const py = cy + orbDY;
    drawGlossyOrb(ctx, px, py, 92 * s, 118 * s, s, lx, ly, 32, 14);
    if (isFemale) {
      drawOpenFemaleLashes(ctx, px, py, 92 * s, 118 * s, s, isRight);
    }
  }

  ctx.restore();
}

function drawBrow(ctx, cx, cy, s, style, isRight, isFemale = false) {
  const dir = isRight ? 1 : -1;
  ctx.save();
  ctx.strokeStyle = INK;
  // Slightly sleeker brows on female so long lashes pop cleanly without crowding
  ctx.lineWidth = (isFemale ? 30 : 38) * s;
  ctx.lineCap = 'round';
  ctx.beginPath();

  const lift = isFemale ? -10 * s : 0;

  if (style === 'flat_neutral') {
    const y = cy + 64 * s + lift;
    ctx.moveTo(cx - 98 * s, y + 6 * s);
    ctx.quadraticCurveTo(cx, y - 14 * s, cx + 98 * s, y + 6 * s);
  } else if (style === 'smug') {
    if (!isRight) {
      const y = cy + 40 * s + lift;
      ctx.moveTo(cx - 90 * s, y + 12 * s);
      ctx.quadraticCurveTo(cx, y - 28 * s, cx + 90 * s, y + 6 * s);
    } else {
      const y = cy + 54 * s + lift;
      ctx.moveTo(cx - 92 * s, y + 2 * s);
      ctx.quadraticCurveTo(cx, y - 16 * s, cx + 92 * s, y + 10 * s);
    }
  } else if (style === 'skeptical') {
    if (!isRight) {
      const y = cy + 10 * s + lift;
      ctx.moveTo(cx - 88 * s, y + 20 * s);
      ctx.quadraticCurveTo(cx, y - 62 * s, cx + 88 * s, y + 18 * s);
    } else {
      const y = cy + 76 * s + lift;
      ctx.moveTo(cx - 94 * s, y);
      ctx.lineTo(cx + 94 * s, y);
    }
  } else if (style === 'worried') {
    const y = cy + 32 * s + lift;
    ctx.moveTo(cx - dir * 68 * s, y - 50 * s);
    ctx.bezierCurveTo(
      cx - dir * 24 * s, y + 10 * s,
      cx + dir * 32 * s, y - 6 * s,
      cx + dir * 92 * s, y + 36 * s
    );
  } else if (style === 'sad') {
    const y = cy + 44 * s + lift;
    ctx.moveTo(cx - dir * 70 * s, y - 28 * s);
    ctx.quadraticCurveTo(cx, y - 4 * s, cx + dir * 88 * s, y + 32 * s);
  } else if (style === 'high_shock') {
    const y = cy - 14 * s + lift;
    ctx.moveTo(cx - 70 * s, y + 22 * s);
    ctx.quadraticCurveTo(cx, y - 44 * s, cx + 70 * s, y + 22 * s);
  } else {
    const y = cy + 2 * s + lift;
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

// Optional script-driven facial structure details (freckles, mustache, beard, ageLines, beautyMark, scar, lipColor)
function drawScriptFaceDetails(ctx, W, H, sBase, oy, details) {
  if (!details) return;
  ctx.save();
  ctx.strokeStyle = INK;
  ctx.fillStyle = INK;
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';

  if (details.freckles) {
    ctx.fillStyle = 'rgba(130, 74, 92, 0.58)';
    const pts = [
      [0.19, 0.62], [0.23, 0.64], [0.26, 0.61],
      [0.81, 0.62], [0.77, 0.64], [0.74, 0.61],
    ];
    for (const [fx, fy] of pts) {
      ctx.beginPath();
      ctx.arc(W * fx, H * fy + oy, 7.5 * sBase, 0, Math.PI * 2);
      ctx.fill();
    }
  }

  if (details.beautyMark) {
    ctx.fillStyle = INK;
    ctx.beginPath();
    ctx.arc(W * 0.68, H * 0.67 + oy, 8.5 * sBase, 0, Math.PI * 2);
    ctx.fill();
  }

  if (details.scar) {
    ctx.strokeStyle = '#9D4B66';
    ctx.lineWidth = 10 * sBase;
    ctx.beginPath();
    ctx.moveTo(W * 0.72, H * 0.34 + oy);
    ctx.lineTo(W * 0.78, H * 0.58 + oy);
    ctx.stroke();
  }

  if (details.ageLines) {
    ctx.strokeStyle = 'rgba(43, 22, 74, 0.45)';
    ctx.lineWidth = 10 * sBase;
    // Forehead + under-eye laugh creases
    ctx.beginPath();
    ctx.moveTo(W * 0.38, H * 0.16 + oy);
    ctx.quadraticCurveTo(W * 0.50, H * 0.14 + oy, W * 0.62, H * 0.16 + oy);
    ctx.moveTo(W * 0.15, H * 0.58 + oy);
    ctx.quadraticCurveTo(W * 0.22, H * 0.61 + oy, W * 0.28, H * 0.59 + oy);
    ctx.moveTo(W * 0.85, H * 0.58 + oy);
    ctx.quadraticCurveTo(W * 0.78, H * 0.61 + oy, W * 0.72, H * 0.59 + oy);
    ctx.stroke();
  }

  if (details.nose === 'button') {
    ctx.strokeStyle = INK;
    ctx.lineWidth = 14 * sBase;
    ctx.beginPath();
    ctx.arc(W * 0.50, H * 0.61 + oy, 16 * sBase, 0.15 * Math.PI, 0.85 * Math.PI);
    ctx.stroke();
  } else if (details.nose === 'pointed') {
    ctx.strokeStyle = INK;
    ctx.lineWidth = 14 * sBase;
    ctx.beginPath();
    ctx.moveTo(W * 0.50, H * 0.56 + oy);
    ctx.lineTo(W * 0.47, H * 0.64 + oy);
    ctx.lineTo(W * 0.52, H * 0.65 + oy);
    ctx.stroke();
  }

  if (details.facialHair === 'mustache' || details.facialHair === 'beard') {
    ctx.fillStyle = details.hairColor || INK;
    ctx.strokeStyle = INK;
    ctx.lineWidth = 11 * sBase;
    // Clean cartoon handlebar/classic mustache sitting neatly above mouth
    ctx.beginPath();
    ctx.moveTo(W * 0.50, H * 0.685 + oy);
    ctx.bezierCurveTo(W * 0.42, H * 0.645 + oy, W * 0.34, H * 0.68 + oy, W * 0.33, H * 0.72 + oy);
    ctx.bezierCurveTo(W * 0.38, H * 0.735 + oy, W * 0.45, H * 0.72 + oy, W * 0.50, H * 0.71 + oy);
    ctx.bezierCurveTo(W * 0.55, H * 0.72 + oy, W * 0.62, H * 0.735 + oy, W * 0.67, H * 0.72 + oy);
    ctx.bezierCurveTo(W * 0.66, H * 0.68 + oy, W * 0.58, H * 0.645 + oy, W * 0.50, H * 0.685 + oy);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
  }

  if (details.facialHair === 'goatee' || details.facialHair === 'beard') {
    ctx.fillStyle = details.hairColor || INK;
    ctx.strokeStyle = INK;
    ctx.lineWidth = 11 * sBase;
    const bw = details.facialHair === 'beard' ? 0.24 : 0.10;
    ctx.beginPath();
    ctx.moveTo(W * (0.50 - bw), H * 0.82 + oy);
    ctx.quadraticCurveTo(W * 0.50, H * 0.96 + oy, W * (0.50 + bw), H * 0.82 + oy);
    ctx.quadraticCurveTo(W * 0.50, H * 0.86 + oy, W * (0.50 - bw), H * 0.82 + oy);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
  }

  ctx.restore();
}

export function drawFaceCanvas12FPS(ctx, W, H, state, cal = FACE_CALIBRATION) {
  ctx.clearRect(0, 0, W, H);
  const sBase = W / 1024;
  const s = sBase * (cal.scale || 1.32);
  const oy = (cal.offsetY || 0) * H;
  const isFemale = state.gender === 'female' || state.lashes === true;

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

  drawEye(ctx, leftX,  H * cal.eyeY  + oy, s, eyeStyle, false, lx, ly, isFemale);
  drawEye(ctx, rightX, H * cal.eyeY  + oy, s, eyeStyle, true,  lx, ly, isFemale);

  drawBrow(ctx, leftX,  H * cal.browY + oy, s, state.brows || 'flat_neutral', false, isFemale);
  drawBrow(ctx, rightX, H * cal.browY + oy, s, state.brows || 'flat_neutral', true,  isFemale);

  drawMouth(ctx, W * 0.5, H * cal.mouthY + oy, s, state.viseme || state.mouth || 'flat');
  if (state.faceDetails) {
    drawScriptFaceDetails(ctx, W, H, sBase, oy, state.faceDetails);
  }
}

export function createFaceController12FPS(size = 1024, cal = FACE_CALIBRATION, defaultGender = 'male') {
  const canvas = document.createElement('canvas');
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext('2d');
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 8;

  let lastKey = '';
  let currentPreset = 'neutral';
  let currentOverrides = { gender: defaultGender };

  function update(presetName = 'neutral', overrides = {}) {
    currentPreset = presetName;
    currentOverrides = { gender: defaultGender, ...overrides };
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
