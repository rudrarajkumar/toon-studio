import { BATCH_001_FRAMES, BATCH_001_META } from './batch_001_f0001_f0024.js';
import { BATCH_002_FRAMES, BATCH_002_META } from './batch_002_f0025_f0048.js';
import { SUPERBATCH_A_FRAMES, SUPERBATCH_A_META } from './superbatch_A_f0049_f0192.js';
import { SUPERBATCH_B_FRAMES, SUPERBATCH_B_META } from './superbatch_B_f0193_f0456.js';
import { SUPERBATCH_C_FRAMES, SUPERBATCH_C_META } from './superbatch_C_f0457_f0720.js';

export const FPS = 12;
export const TOTAL_FRAMES = 720;

const FRAME_MAP = new Map();
export const VO_CUES = [];
export const SFX_CUES = [];

function registerBatch(frames, meta) {
  for (const entry of frames) {
    FRAME_MAP.set(entry.frame - 1, entry);
  }
  if (meta?.voCues) VO_CUES.push(...meta.voCues);
  if (meta?.sfxCues) SFX_CUES.push(...meta.sfxCues);
}

registerBatch(BATCH_001_FRAMES, BATCH_001_META);
registerBatch(BATCH_002_FRAMES, BATCH_002_META);
registerBatch(SUPERBATCH_A_FRAMES, SUPERBATCH_A_META);
registerBatch(SUPERBATCH_B_FRAMES, SUPERBATCH_B_META);
registerBatch(SUPERBATCH_C_FRAMES, SUPERBATCH_C_META);

export function getLie60FrameState(frameIdx) {
  const idx = Math.max(0, Math.min(TOTAL_FRAMES - 1, Math.floor(frameIdx)));
  const state = FRAME_MAP.get(idx);
  if (!state) {
    throw new Error(`Lie60 frame index ${idx} (f${String(idx + 1).padStart(4, '0')}) is not authored yet.`);
  }
  return state;
}
