// Deterministic 12 FPS Choreography Compiler (zero Math.random / Date.now)
// Compiles compact multi-batch Act blueprints into literal integer frame objects (0..TOTAL_FRAMES-1)
// with exact per-frame micro-overrides, phonetic lip-sync, walk/run cycles, bubble pops & camera shakes.

export function clamp(v, lo, hi) {
  return Math.max(lo, Math.min(hi, v));
}

export function lerp(a, b, t) {
  return a + (b - a) * t;
}

export function smoothstep(t) {
  const c = clamp(t, 0, 1);
  return c * c * (3 - 2 * c);
}

export function lerpArr(a, b, t) {
  return a.map((v, i) => lerp(v, b[i], t));
}

export function deepMerge(base, patch) {
  if (!patch || typeof patch !== 'object') return structuredClone(base);
  const out = Array.isArray(base) ? [...base] : { ...base };
  for (const [k, v] of Object.entries(patch)) {
    if (v && typeof v === 'object' && !Array.isArray(v) && out[k] && typeof out[k] === 'object' && !Array.isArray(out[k])) {
      out[k] = deepMerge(out[k], v);
    } else {
      out[k] = Array.isArray(v) ? [...v] : v;
    }
  }
  return out;
}

// Deterministic text -> 12 FPS mouth viseme mapper (syncs cleanly to VO_CUES frame windows)
export function textToVisemeAt(text, localFrame, totalFrames) {
  if (!text || totalFrames <= 0) return 'flat';
  const clean = text.toLowerCase().replace(/[^a-z\s']/g, '').trim();
  if (!clean) return 'flat';
  const idx = clamp(Math.floor((localFrame / Math.max(1, totalFrames)) * clean.length), 0, clean.length - 1);
  const ch = clean[idx];
  if (ch === ' ') return 'vis_M';
  if ('mbp'.includes(ch)) return 'vis_M';
  if ('ouqw'.includes(ch)) return 'vis_O';
  if ('eiytcsz'.includes(ch)) return 'vis_E';
  return 'vis_A';
}

// Deterministic 12 FPS run/walk limb & hip-bounce solver
export function evalLocomotionPose(frame, { mode = 'run', speed = 1.0, phaseOffset = 0 } = {}) {
  const cycle = ((frame * speed) + phaseOffset) * (mode === 'run' ? 1.15 : 0.72);
  const s = Math.sin(cycle);
  const c = Math.cos(cycle);
  if (mode === 'run') {
    return {
      hipY: -0.025 + Math.abs(c) * 0.048,
      cowlickRotZ: -s * 0.14,
      armL: { swingX: -s * 0.82, swingZ: 0.30, bend: 1.05 + Math.max(0, s) * 0.25, bendOut: 0.16 },
      armR: { swingX:  s * 0.82, swingZ: -0.30, bend: 1.05 + Math.max(0, -s) * 0.25, bendOut: 0.16 },
      legL: { swingX:  s * 0.68, bend: 0.18 + Math.max(0, -c) * 0.38 },
      legR: { swingX: -s * 0.68, bend: 0.18 + Math.max(0,  c) * 0.38 },
    };
  }
  return {
    hipY: Math.abs(c) * 0.018,
    cowlickRotZ: -s * 0.04,
    armL: { swingX: -s * 0.32, swingZ: 0.20, bend: 0.42, bendOut: 0.10 },
    armR: { swingX:  s * 0.32, swingZ: -0.20, bend: 0.42, bendOut: 0.10 },
    legL: { swingX:  s * 0.34, bend: 0.08 + Math.max(0, -c) * 0.18 },
    legR: { swingX: -s * 0.34, bend: 0.08 + Math.max(0,  c) * 0.18 },
  };
}

// Deterministic 12 FPS Lie Bubble pop, overshoot, squash rebound & hover bob solver
export function evalLieBubbleState(frame, {
  popFrame,
  basePos = [0, 2.22, 0.10],
  hoverAmp = 0.024,
  scaleMul = 1.0,
  followX = null,
} = {}) {
  const df = frame - popFrame;
  if (df < -2) return { visible: false };
  const x = followX !== null ? followX : basePos[0];
  const y = basePos[1];
  const z = basePos[2];

  if (df === -2) {
    return { visible: true, pos: [x, y - 0.18, z], scale: [0.14 * scaleMul, 0.12 * scaleMul, 0.14 * scaleMul], rotZ: 0, tailRotZ: 0, ringAlpha: 0, burstAlpha: 0 };
  }
  if (df === -1) {
    return { visible: true, pos: [x, y - 0.09, z], scale: [0.48 * scaleMul, 0.32 * scaleMul, 0.48 * scaleMul], rotZ: -0.03, tailRotZ: 0, ringAlpha: 0.18, ringScale: 0.38, burstAlpha: 0 };
  }
  if (df === 0) {
    return {
      visible: true, pos: [x, y + 0.04, z], scale: [1.26 * scaleMul, 1.30 * scaleMul, 1.26 * scaleMul], rotZ: 0.05, tailRotZ: -0.06,
      ringAlpha: 0.96, ringScale: 0.72, burstAlpha: 0.96, burstScale: 1.08,
    };
  }
  if (df === 1) {
    return {
      visible: true, pos: [x, y - 0.03, z], scale: [1.08 * scaleMul, 0.90 * scaleMul, 1.08 * scaleMul], rotZ: -0.04, tailRotZ: 0.04,
      ringAlpha: 0.62, ringScale: 1.52, burstAlpha: 0.52, burstScale: 1.40,
    };
  }
  if (df === 2) {
    return {
      visible: true, pos: [x, y + 0.02, z], scale: [0.97 * scaleMul, 1.06 * scaleMul, 0.97 * scaleMul], rotZ: 0.02, tailRotZ: -0.02,
      ringAlpha: 0.24, ringScale: 2.15, burstAlpha: 0, burstScale: 1.5,
    };
  }
  const bob = Math.sin(df * 0.65) * hoverAmp;
  const sway = Math.sin(df * 0.50) * 0.014;
  return {
    visible: true,
    pos: [x, Number((y + bob).toFixed(3)), z],
    scale: [scaleMul, scaleMul, scaleMul],
    rotZ: Number(sway.toFixed(4)),
    tailRotZ: Number((sway * 1.4).toFixed(4)),
    ringAlpha: 0,
    burstAlpha: 0,
  };
}

// Deterministic 3-frame impact camera shake decay
export function evalCameraShake(frame, hitFrame, ampX = 0.036, ampY = 0.024) {
  const df = frame - hitFrame;
  if (df === 0) return [ampX, -ampY];
  if (df === 1) return [-ampX * 0.76, ampY * 0.76];
  if (df === 2) return [ampX * 0.34, -ampY * 0.34];
  return [0, 0];
}

// Compile an Act spec (multi-batch, e.g. 96–360 frames) into literal integer 12 FPS frames
export function compileAct12FPS({
  batchId,
  startFrame, // 1-based inclusive (e.g. 49)
  endFrame,   // 1-based inclusive (e.g. 144)
  fps = 12,
  voCues = [],
  sfxCues = [],
  buildFrame, // (frame1Based, timeSec, helpers) => full frame object
  frameOverrides = {}, // optional exact per-frame micro-overrides keyed by 1-based frame number
}) {
  const frames = [];
  for (let f = startFrame; f <= endFrame; f++) {
    const f0 = f - 1;
    const time = Number((f0 / fps).toFixed(2));

    // Resolve active VO viseme per speaker automatically from voCues
    const activeVoBySpeaker = {};
    for (const cue of voCues) {
      if (f0 >= cue.startFrame && f0 <= cue.endFrame) {
        activeVoBySpeaker[cue.speaker] = {
          id: cue.id,
          text: cue.text,
          viseme: textToVisemeAt(cue.text, f0 - cue.startFrame, cue.endFrame - cue.startFrame + 1),
        };
      }
    }

    const activeSfx = sfxCues.filter((s) => s.frame === f0);
    let state = buildFrame(f, time, {
      f0,
      activeVoBySpeaker,
      activeSfx,
      clamp,
      lerp,
      smoothstep,
      lerpArr,
      evalLocomotionPose,
      evalLieBubbleState,
      evalCameraShake,
    });

    if (frameOverrides[f]) {
      state = deepMerge(state, frameOverrides[f]);
    }
    state.frame = f;
    state.time = time;
    frames.push(state);
  }

  return {
    meta: {
      batchId,
      startFrame: startFrame - 1,
      endFrame: endFrame - 1,
      fps,
      voCues,
      sfxCues,
    },
    frames,
  };
}
