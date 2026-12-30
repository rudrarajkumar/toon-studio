// .f12 ("Frame12 Score") DSL Compiler — v1.1
// PACE-inspired inheritance + TOON-style compactness + deterministic 12 FPS literal frame expansion.
// Zero Math.random() or Date.now(). Validates zero NaN values across every compiled frame.

import {
  clamp,
  lerp,
  smoothstep,
  textToVisemeAt,
  evalLocomotionPose,
  evalLieBubbleState,
  evalCameraShake,
} from './frame12_compiler.js';

const CHAR_KEYS = new Set(['hero', 'maya', 'toby', 'ped1', 'ped2', 'mayor', 'guard1', 'guard2']);
const BUBBLE_KEYS = new Set(['b1', 'b2', 'b3', 'b4']);

function mustNum(raw, ctx = '') {
  const n = Number(raw);
  if (!Number.isFinite(n)) {
    throw new Error(`[F12] Invalid number "${raw}"${ctx ? ` in ${ctx}` : ''}`);
  }
  return n;
}

function parseScalarOrRange(raw, t, ctx = '') {
  if (raw === undefined || raw === null) return undefined;
  const s = String(raw);
  if (s.includes('->')) {
    const [a, b] = s.split('->').map((v) => mustNum(v, ctx));
    return lerp(a, b, smoothstep(t));
  }
  return mustNum(s, ctx);
}

function parseEndVal(raw, ctx = '') {
  if (raw === undefined || raw === null) return undefined;
  const s = String(raw);
  return mustNum(s.includes('->') ? s.split('->')[1] : s, ctx);
}

function parsePair(raw, t, ctx = '') {
  const s = String(raw);
  if (s.includes('->')) {
    const [left, right] = s.split('->');
    const a = left.split(/[/,]/).map((v) => mustNum(v, ctx));
    const b = right.split(/[/,]/).map((v) => mustNum(v, ctx));
    const u = smoothstep(t);
    return [lerp(a[0], b[0], u), lerp(a[1], b[1], u)];
  }
  const p = s.split(/[/,]/).map((v) => mustNum(v, ctx));
  return [p[0], p[1]];
}

function parsePairEnd(raw, ctx = '') {
  const s = String(raw);
  const part = s.includes('->') ? s.split('->')[1] : s;
  const p = part.split(/[/,]/).map((v) => mustNum(v, ctx));
  return [p[0], p[1]];
}

function parseTriple(raw, t, ctx = '') {
  const s = String(raw);
  if (s.includes('->')) {
    const [left, right] = s.split('->');
    const a = left.split(/[,/]/).map((v) => mustNum(v, ctx));
    const b = right.split(/[,/]/).map((v) => mustNum(v, ctx));
    const u = smoothstep(t);
    return [lerp(a[0], b[0], u), lerp(a[1], b[1], u), lerp(a[2], b[2], u)];
  }
  const p = s.split(/[,/]/).map((v) => mustNum(v, ctx));
  return [p[0], p[1], p[2]];
}

function parseTripleEnd(raw, ctx = '') {
  const s = String(raw);
  const part = s.includes('->') ? s.split('->')[1] : s;
  const p = part.split(/[,/]/).map((v) => mustNum(v, ctx));
  return [p[0], p[1], p[2]];
}

// Accepts BOTH space-separated ("pos=0,1,2 f=37") AND comma-separated ("expr=smug,sweat=1,blush=1")
function parseKvs(str) {
  const out = {};
  const re = /([a-zA-Z0-9_]+)=("[^"]*"|[^\s]+?)(?=(?:[\s,]+[a-zA-Z0-9_]+=|$))/g;
  let m;
  while ((m = re.exec(str)) !== null) {
    const val = m[2].startsWith('"') ? m[2].slice(1, -1) : m[2].replace(/,+$/, '');
    out[m[1]] = val;
  }
  return out;
}

function evalMovePreset(move, frame, phaseOffset = 0) {
  const breath = Math.sin(frame * 0.35 + phaseOffset) * 0.005;
  switch (move) {
    case 'run':
      return evalLocomotionPose(frame, { mode: 'run', speed: 1.15, phaseOffset });
    case 'walk':
      return evalLocomotionPose(frame, { mode: 'walk', speed: 0.95, phaseOffset });
    case 'handsUp':
      return {
        hipY: breath,
        cowlickRotZ: 0,
        armL: { swingX: -0.45, swingZ: 0.56, bend: 1.12, bendOut: 0.24 },
        armR: { swingX: -0.45, swingZ: -0.56, bend: 1.12, bendOut: 0.24 },
        legL: { swingX: 0, bend: 0.08 },
        legR: { swingX: 0, bend: 0.08 },
      };
    case 'cringe':
      return {
        hipY: -0.025,
        cowlickRotZ: -0.05,
        armL: { swingX: -0.34, swingZ: 0.16, bend: 1.18, bendOut: 0.08 },
        armR: { swingX: -0.34, swingZ: -0.16, bend: 1.18, bendOut: 0.08 },
        legL: { swingX: 0, bend: 0.14 },
        legR: { swingX: 0, bend: 0.14 },
      };
    case 'confess':
      return {
        hipY: breath,
        cowlickRotZ: 0,
        armL: { swingX: -0.22, swingZ: 0.38, bend: 0.72, bendOut: 0.18 },
        armR: { swingX: -0.22, swingZ: -0.38, bend: 0.72, bendOut: 0.18 },
        legL: { swingX: 0, bend: 0.06 },
        legR: { swingX: 0, bend: 0.06 },
      };
    case 'openHands': {
      const w = Math.sin(frame * 0.6) * 0.09;
      return {
        hipY: breath,
        cowlickRotZ: 0,
        armL: { swingX: -0.24, swingZ: 0.62 + w, bend: 0.80, bendOut: 0.24 },
        armR: { swingX: -0.24, swingZ: -0.62 - w, bend: 0.80, bendOut: 0.24 },
        legL: { swingX: 0, bend: 0.06 },
        legR: { swingX: 0, bend: 0.06 },
      };
    }
    case 'pointL':
      return {
        hipY: breath,
        cowlickRotZ: 0,
        armL: { swingX: -0.22, swingZ: 1.75, bend: 0.32, bendOut: 0.16 },
        armR: { swingX: -0.14, swingZ: -0.28, bend: 0.66, bendOut: 0.14 },
        legL: { swingX: 0, bend: 0.06 },
        legR: { swingX: 0, bend: 0.06 },
      };
    case 'pointR':
      return {
        hipY: breath,
        cowlickRotZ: 0,
        armL: { swingX: -0.14, swingZ: 0.28, bend: 0.66, bendOut: 0.14 },
        armR: { swingX: -0.22, swingZ: -1.75, bend: 0.32, bendOut: 0.16 },
        legL: { swingX: 0, bend: 0.06 },
        legR: { swingX: 0, bend: 0.06 },
      };
    default:
      return {
        hipY: breath,
        cowlickRotZ: 0,
        armL: { swingX: -0.14, swingZ: 0.24, bend: 0.60, bendOut: 0.12 },
        armR: { swingX: -0.14, swingZ: -0.24, bend: 0.60, bendOut: 0.12 },
        legL: { swingX: 0, bend: 0.06 },
        legR: { swingX: 0, bend: 0.06 },
      };
  }
}

function evalShatterBubble(frame, { x, y, z = 0.23, sc = 0.90, shatterFrame }) {
  if (shatterFrame !== undefined && shatterFrame !== null) {
    const df = frame - shatterFrame;
    if (df >= 3) return { visible: false };
    if (df === 0) {
      return {
        visible: true, pos: [x, y, z], scale: [1.24 * sc, 1.24 * sc, 1.24 * sc],
        rotZ: 0.05, tailRotZ: -0.04, ringAlpha: 0.92, ringScale: 0.72, burstAlpha: 0.92, burstScale: 1.08,
      };
    }
    if (df === 1) {
      return {
        visible: true, pos: [x, y, z], scale: [0.38 * sc, 0.38 * sc, 0.38 * sc],
        rotZ: -0.04, tailRotZ: 0.04, ringAlpha: 0.56, ringScale: 1.50, burstAlpha: 0.45, burstScale: 1.40,
      };
    }
    if (df === 2) {
      return {
        visible: true, pos: [x, y, z], scale: [0.05, 0.05, 0.05],
        rotZ: 0, tailRotZ: 0, ringAlpha: 0.20, ringScale: 2.08, burstAlpha: 0, burstScale: 1.5,
      };
    }
  }
  const bob = Math.sin(frame * 0.42 + y * 2.0) * 0.018;
  return {
    visible: true, pos: [x, Number((y + bob).toFixed(3)), z], scale: [sc, sc, sc],
    rotZ: Math.sin(frame * 0.35 + y) * 0.012, tailRotZ: 0, ringAlpha: 0, burstAlpha: 0,
  };
}

export function compileF12Score({
  batchId,
  startFrame,
  endFrame,
  fps = 12,
  score,
  initState,
}) {
  const voCues = [];
  const sfxCues = [];
  const directives = [];

  for (const rawLine of score.split('\n')) {
    const line = rawLine.trim();
    if (!line || line.startsWith('#')) continue;
    const m = line.match(/^@(\d+)(?:-(\d+))?\s+(.*)$/);
    if (!m) throw new Error(`[F12] Invalid line syntax: ${line}`);
    const s = Number(m[1]);
    const e = m[2] ? Number(m[2]) : s;
    const parts = m[3].split('|').map((p) => p.trim()).filter(Boolean);
    const dir = { start: s, end: e, clauses: {} };

    for (const part of parts) {
      const ci = part.indexOf(':');
      if (ci < 0) continue;
      const key = part.slice(0, ci).trim();
      const val = part.slice(ci + 1).trim();

      if (key === 'vo') {
        const vm = val.match(/^([a-z0-9_]+)\s*=\s*"([^"]*)"$/i);
        if (!vm) throw new Error(`[F12] Invalid VO clause: ${part}`);
        const id = `VO_${String(voCues.length + 1).padStart(2, '0')}`;
        voCues.push({ id, speaker: vm[1], startFrame: s - 1, endFrame: e - 1, text: vm[2] });
      } else if (key === 'sfx') {
        const sm = val.match(/^([^\s@]+)(?:@(-?\d+(?:\.\d+)?))?(?:\s+"([^"]*)")?$/);
        if (!sm) throw new Error(`[F12] Invalid SFX clause: ${part}`);
        const id = `SFX_${String(sfxCues.length + 1).padStart(2, '0')}`;
        sfxCues.push({ id, file: sm[1], frame: s - 1, gainDb: sm[2] ? Number(sm[2]) : 0, note: sm[3] || sm[1] });
      } else if (key === 'beat') {
        dir.beat = val.startsWith('"') ? val.slice(1, -1) : val;
      } else if (key === 'stage') {
        dir.stage = val;
      } else if (key === 'cars') {
        dir.cars = val;
      } else {
        dir.clauses[key] = parseKvs(val);
      }
    }
    directives.push(dir);
  }

  const state = structuredClone(initState);
  let carClock = state.carClock ?? 372;
  const frames = [];

  for (let f = startFrame; f <= endFrame; f++) {
    const f0 = f - 1;
    const time = Number((f0 / fps).toFixed(2));
    const activeDirs = directives.filter((d) => f >= d.start && f <= d.end);

    const frameChars = {};
    for (const ck of CHAR_KEYS) frameChars[ck] = { ...state.chars[ck] };
    const frameCam = { ...state.cam };
    const frameOrb = { ...state.orb };
    const frameMayaLie = { ...state.mayaLie };
    const frameBubbles = {};
    for (const bk of BUBBLE_KEYS) frameBubbles[bk] = { ...state.bubbles[bk] };
    let beatLabel = state.beat || 'Beat';

    for (const d of activeDirs) {
      const t = d.end === d.start ? 1 : clamp((f - d.start) / (d.end - d.start), 0, 1);
      if (d.beat) beatLabel = d.beat;
      if (d.stage) state.stage = d.stage;
      if (d.cars) state.cars = d.cars;

      for (const [k, kvs] of Object.entries(d.clauses)) {
        const ctx = `f${f}:${k}`;
        if (CHAR_KEYS.has(k)) {
          const c = frameChars[k];
          if (kvs.vis_on !== undefined) c.visible = kvs.vis_on !== '0';
          if (kvs.x !== undefined) c.x = parseScalarOrRange(kvs.x, t, `${ctx}.x`);
          if (kvs.z !== undefined) c.z = parseScalarOrRange(kvs.z, t, `${ctx}.z`);
          if (kvs.rot !== undefined) c.rotY = parseScalarOrRange(kvs.rot, t, `${ctx}.rot`);
          if (kvs.move !== undefined) c.move = kvs.move;
          if (kvs.expr !== undefined) c.expr = kvs.expr;
          if (kvs.look !== undefined) c.look = parsePair(kvs.look, t, `${ctx}.look`);
          if (kvs.hr !== undefined) c.hr = parseTriple(kvs.hr, t, `${ctx}.hr`);
          if (kvs.vis !== undefined) c.vis = kvs.vis;
          if (kvs.sweat !== undefined) c.sweat = kvs.sweat === '1';
          if (kvs.blush !== undefined) c.blush = kvs.blush === '1';
          if (kvs.blink !== undefined) c.blinkAt = mustNum(kvs.blink, `${ctx}.blink`);
          if (kvs.hip !== undefined) c.hipOff = parseScalarOrRange(kvs.hip, t, `${ctx}.hip`);
        } else if (k === 'cam') {
          if (kvs.pos !== undefined) frameCam.pos = parseTriple(kvs.pos, t, `${ctx}.pos`);
          if (kvs.look !== undefined) frameCam.look = parseTriple(kvs.look, t, `${ctx}.look`);
          if (kvs.f !== undefined) frameCam.fov = parseScalarOrRange(kvs.f, t, `${ctx}.f`);
          if (kvs.r !== undefined) frameCam.rollDeg = parseScalarOrRange(kvs.r, t, `${ctx}.r`);
          if (kvs.dof !== undefined) frameCam.dof = parseScalarOrRange(kvs.dof, t, `${ctx}.dof`);
          if (kvs.spd !== undefined) frameCam.speedlines = parseScalarOrRange(kvs.spd, t, `${ctx}.spd`);
          if (kvs.ecl !== undefined) frameCam.eclipse = parseScalarOrRange(kvs.ecl, t, `${ctx}.ecl`);
          if (kvs.blk !== undefined) frameCam.fadeBlack = parseScalarOrRange(kvs.blk, t, `${ctx}.blk`);
          if (kvs.shk !== undefined) {
            const [hf, ax, ay] = kvs.shk.split('/').map((v) => mustNum(v, `${ctx}.shk`));
            frameCam.shakeSpec = [hf, ax, ay];
          }
        } else if (k === 'orb') {
          if (kvs.on !== undefined) frameOrb.visible = kvs.on === '1';
          if (kvs.x !== undefined) frameOrb.x = parseScalarOrRange(kvs.x, t, `${ctx}.x`);
          if (kvs.y !== undefined) frameOrb.y = parseScalarOrRange(kvs.y, t, `${ctx}.y`);
          if (kvs.z !== undefined) frameOrb.z = parseScalarOrRange(kvs.z, t, `${ctx}.z`);
          if (kvs.sc !== undefined) frameOrb.sc = parseScalarOrRange(kvs.sc, t, `${ctx}.sc`);
          if (kvs.shd !== undefined) frameOrb.shadowAlpha = parseScalarOrRange(kvs.shd, t, `${ctx}.shd`);
          if (kvs.bolts !== undefined) frameOrb.boltsAlpha = parseScalarOrRange(kvs.bolts, t, `${ctx}.bolts`);
        } else if (k === 'mayaLie') {
          if (kvs.pop !== undefined) frameMayaLie.popFrame = mustNum(kvs.pop, `${ctx}.pop`);
          if (kvs.x !== undefined) frameMayaLie.x = parseScalarOrRange(kvs.x, t, `${ctx}.x`);
          if (kvs.y !== undefined) frameMayaLie.y = parseScalarOrRange(kvs.y, t, `${ctx}.y`);
          if (kvs.z !== undefined) frameMayaLie.z = parseScalarOrRange(kvs.z, t, `${ctx}.z`);
          if (kvs.sc !== undefined) frameMayaLie.sc = parseScalarOrRange(kvs.sc, t, `${ctx}.sc`);
        } else if (BUBBLE_KEYS.has(k)) {
          const b = frameBubbles[k];
          if (kvs.on !== undefined) b.visible = kvs.on === '1';
          if (kvs.y !== undefined) b.y = parseScalarOrRange(kvs.y, t, `${ctx}.y`);
          if (kvs.sc !== undefined) b.sc = parseScalarOrRange(kvs.sc, t, `${ctx}.sc`);
          if (kvs.shatter !== undefined) b.shatterFrame = mustNum(kvs.shatter, `${ctx}.shatter`);
        }
      }
    }

    if (state.cars === 'run') carClock += 1;
    const car1X = -9.5 + ((carClock - 69) * 0.22) % 22.0;
    const car2X = 11.0 - ((carClock - 69) * 0.18) % 23.0;

    const voMap = {};
    for (const cue of voCues) {
      if (f0 >= cue.startFrame && f0 <= cue.endFrame) {
        voMap[cue.speaker] = textToVisemeAt(cue.text, f0 - cue.startFrame, cue.endFrame - cue.startFrame + 1);
      }
    }

    const outChars = {};
    const phaseIdx = { hero: 0, maya: 3, toby: 5, ped1: 2, ped2: 7, mayor: 1, guard1: 4, guard2: 6 };
    for (const ck of CHAR_KEYS) {
      const c = frameChars[ck];
      const pose = evalMovePreset(c.move || 'idle', f, phaseIdx[ck]);
      const viseme = voMap[ck] || c.vis || 'flat';
      outChars[ck] = {
        visible: c.visible !== false,
        pos: [Number(c.x.toFixed(3)), 0, Number(c.z.toFixed(3))],
        rotY: Number((c.rotY || 0).toFixed(3)),
        hipY: Number(((pose.hipY || 0) + (c.hipOff || 0)).toFixed(3)),
        headRot: c.hr ? [...c.hr] : [0, 0, 0],
        cowlickRotZ: ck === 'hero' ? pose.cowlickRotZ : 0,
        expr: c.expr || 'neutral',
        face: {
          viseme,
          lookX: c.look ? c.look[0] : 0,
          lookY: c.look ? c.look[1] : 0,
          blink: c.blinkAt === f,
          sweat: Boolean(c.sweat),
          sweatOffset: (f * 8) % 72,
          blush: Boolean(c.blush),
        },
        armL: pose.armL,
        armR: pose.armR,
        legL: pose.legL,
        legR: pose.legR,
      };
    }

    const hx = frameChars.hero.x;
    const outBubbles = {};
    for (const bk of BUBBLE_KEYS) {
      const b = frameBubbles[bk];
      outBubbles[bk] = b.visible
        ? evalShatterBubble(f, { x: hx, y: b.y, z: 0.23, sc: b.sc, shatterFrame: b.shatterFrame })
        : { visible: false };
    }

    const p1x = frameChars.ped1.x;
    const p2x = frameChars.ped2.x;
    const ped1Bubble = frameChars.ped1.visible !== false
      ? { visible: true, pos: [p1x, 1.92 + Math.sin(f * 0.4) * 0.015, -0.74], scale: [0.80, 0.80, 0.80], rotZ: 0.01, tailRotZ: 0, ringAlpha: 0, burstAlpha: 0 }
      : { visible: false };
    const ped2Bubble = frameChars.ped2.visible !== false
      ? { visible: true, pos: [p2x, 2.04 + Math.cos(f * 0.38) * 0.015, -0.80], scale: [0.80, 0.80, 0.80], rotZ: -0.01, tailRotZ: 0, ringAlpha: 0, burstAlpha: 0 }
      : { visible: false };

    const megaOrb = frameOrb.visible
      ? {
          visible: true,
          frame: f,
          pos: [frameOrb.x, frameOrb.y + Math.sin(f * 0.32) * 0.05, frameOrb.z ?? 0.15],
          scale: [frameOrb.sc ?? 1, frameOrb.sc ?? 1, frameOrb.sc ?? 1],
          rotZ: Math.sin(f * 0.28) * 0.024,
          boltsAlpha: frameOrb.boltsAlpha ?? 0.90,
          ringAlpha: 0,
          shadowAlpha: frameOrb.shadowAlpha ?? 0,
          shadowScale: 1.25,
          shadowPos: [frameOrb.x - 0.3, 0.018, 0.25],
        }
      : { visible: false };

    const mayaLie = frameMayaLie.popFrame
      ? evalLieBubbleState(f, {
          popFrame: frameMayaLie.popFrame,
          basePos: [frameMayaLie.x ?? frameChars.maya.x, frameMayaLie.y ?? 2.24, frameMayaLie.z ?? 0.36],
          scaleMul: frameMayaLie.sc ?? 1.15,
          followX: frameMayaLie.x ?? frameChars.maya.x,
        })
      : { visible: false };

    const shake = frameCam.shakeSpec
      ? evalCameraShake(f, frameCam.shakeSpec[0], frameCam.shakeSpec[1], frameCam.shakeSpec[2])
      : [0, 0];

    frames.push({
      frame: f,
      time,
      stage: state.stage,
      beat: beatLabel,
      ...outChars,
      bubble: outBubbles.b1,
      bubble2: outBubbles.b2,
      bubble3: outBubbles.b3,
      bubble4: outBubbles.b4,
      ped1Bubble,
      ped2Bubble,
      megaOrb,
      mayaLie,
      streetProps: {
        car1X,
        car2X,
        tray: { visible: true, pos: [-1.42, 0.025, 0.92], rot: [0, 1.6, Math.PI] },
        food1: { visible: true, pos: [-1.72, 0.01, 1.08], rot: [3.1, 1.4, 2.2] },
        food2: { visible: true, pos: [-1.14, 0.01, 0.86], rot: [4.2, 2.0, 1.5] },
        food3: { visible: true, pos: [-1.46, 0.01, 1.22], rot: [2.4, 3.0, 2.8] },
      },
      cam: {
        pos: [...frameCam.pos],
        look: [...frameCam.look],
        fov: frameCam.fov,
        rollDeg: frameCam.rollDeg || 0,
        shake,
        dof: frameCam.dof || 0,
        speedlines: frameCam.speedlines || 0,
        whipBlur: 0,
        eclipse: frameCam.eclipse || 0,
        fadeBlack: frameCam.fadeBlack || 0,
      },
    });

    for (const d of activeDirs) {
      if (f !== d.end) continue;
      if (d.beat) state.beat = d.beat;
      for (const [k, kvs] of Object.entries(d.clauses)) {
        const ctx = `end:f${f}:${k}`;
        if (CHAR_KEYS.has(k)) {
          const s = state.chars[k];
          if (kvs.vis_on !== undefined) s.visible = kvs.vis_on !== '0';
          if (kvs.x !== undefined) s.x = parseEndVal(kvs.x, `${ctx}.x`);
          if (kvs.z !== undefined) s.z = parseEndVal(kvs.z, `${ctx}.z`);
          if (kvs.rot !== undefined) s.rotY = parseEndVal(kvs.rot, `${ctx}.rot`);
          if (kvs.move !== undefined) s.move = kvs.move;
          if (kvs.expr !== undefined) s.expr = kvs.expr;
          if (kvs.look !== undefined) s.look = parsePairEnd(kvs.look, `${ctx}.look`);
          if (kvs.hr !== undefined) s.hr = parseTripleEnd(kvs.hr, `${ctx}.hr`);
          if (kvs.vis !== undefined) s.vis = kvs.vis;
          if (kvs.sweat !== undefined) s.sweat = kvs.sweat === '1';
          if (kvs.blush !== undefined) s.blush = kvs.blush === '1';
          if (kvs.hip !== undefined) s.hipOff = parseEndVal(kvs.hip, `${ctx}.hip`);
        } else if (k === 'cam') {
          if (kvs.pos !== undefined) state.cam.pos = parseTripleEnd(kvs.pos, `${ctx}.pos`);
          if (kvs.look !== undefined) state.cam.look = parseTripleEnd(kvs.look, `${ctx}.look`);
          if (kvs.f !== undefined) state.cam.fov = parseEndVal(kvs.f, `${ctx}.f`);
          if (kvs.r !== undefined) state.cam.rollDeg = parseEndVal(kvs.r, `${ctx}.r`);
          if (kvs.dof !== undefined) state.cam.dof = parseEndVal(kvs.dof, `${ctx}.dof`);
          if (kvs.spd !== undefined) state.cam.speedlines = parseEndVal(kvs.spd, `${ctx}.spd`);
          if (kvs.ecl !== undefined) state.cam.eclipse = parseEndVal(kvs.ecl, `${ctx}.ecl`);
          if (kvs.blk !== undefined) state.cam.fadeBlack = parseEndVal(kvs.blk, `${ctx}.blk`);
          state.cam.shakeSpec = null;
        } else if (k === 'orb') {
          if (kvs.on !== undefined) state.orb.visible = kvs.on === '1';
          if (kvs.x !== undefined) state.orb.x = parseEndVal(kvs.x, `${ctx}.x`);
          if (kvs.y !== undefined) state.orb.y = parseEndVal(kvs.y, `${ctx}.y`);
          if (kvs.z !== undefined) state.orb.z = parseEndVal(kvs.z, `${ctx}.z`);
          if (kvs.sc !== undefined) state.orb.sc = parseEndVal(kvs.sc, `${ctx}.sc`);
          if (kvs.shd !== undefined) state.orb.shadowAlpha = parseEndVal(kvs.shd, `${ctx}.shd`);
          if (kvs.bolts !== undefined) state.orb.boltsAlpha = parseEndVal(kvs.bolts, `${ctx}.bolts`);
        } else if (k === 'mayaLie') {
          if (kvs.pop !== undefined) state.mayaLie.popFrame = mustNum(kvs.pop, `${ctx}.pop`);
          if (kvs.x !== undefined) state.mayaLie.x = parseEndVal(kvs.x, `${ctx}.x`);
          if (kvs.y !== undefined) state.mayaLie.y = parseEndVal(kvs.y, `${ctx}.y`);
          if (kvs.z !== undefined) state.mayaLie.z = parseEndVal(kvs.z, `${ctx}.z`);
          if (kvs.sc !== undefined) state.mayaLie.sc = parseEndVal(kvs.sc, `${ctx}.sc`);
        } else if (BUBBLE_KEYS.has(k)) {
          const b = state.bubbles[k];
          if (kvs.on !== undefined) b.visible = kvs.on === '1';
          if (kvs.y !== undefined) b.y = parseEndVal(kvs.y, `${ctx}.y`);
          if (kvs.sc !== undefined) b.sc = parseEndVal(kvs.sc, `${ctx}.sc`);
          if (kvs.shatter !== undefined) b.shatterFrame = mustNum(kvs.shatter, `${ctx}.shatter`);
        }
      }
    }
  }

  const expected = endFrame - startFrame + 1;
  if (frames.length !== expected) {
    throw new Error(`[F12] Conformance failure: expected ${expected} frames, compiled ${frames.length}`);
  }
  console.log(`[F12] OK: compiled ${frames.length} literal frames (f${String(startFrame).padStart(4, '0')}..f${String(endFrame).padStart(4, '0')}), ${voCues.length} VO, ${sfxCues.length} SFX`);

  return {
    meta: { batchId, startFrame: startFrame - 1, endFrame: endFrame - 1, fps, voCues, sfxCues },
    frames,
  };
}
