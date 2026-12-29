import { evalClip, blendPoses } from './anim_clips.js';

export const FPS = 24;
export const TOTAL_FRAMES = 1440; // Exact 60.00 seconds

// 16 exact storyboard QA frames covering every shot & emotional/comedic snap
export const STORYBOARD_FRAMES = [
  24,   // Shot 1: City overhead cold-open dive
  72,   // Shot 2: Alley 900 cold open (Dutch tilt +7 deg)
  132,  // Shot 3: Cold open snap panic freeze
  172,  // Shot 4: Room double-take shock at 900
  220,  // Shot 4: Room smug realization
  288,  // Shot 5: City street small numbers
  418,  // Shot 6: Brick wall strut + snap-zoom shrug
  555,  // Shot 8: Alley cheering mob + victory arms up
  630,  // Shot 9: Dead-air freeze skeptical crowd
  690,  // Shot 10: Crowd pointing & laughing (Dutch tilt -6 deg)
  780,  // Shot 11: Hero smash-zoom shock
  848,  // Shot 11: Hero tight wide_panic + gloom + sweat
  882,  // Shot 12: Alley shock_jump + whip-spin
  1030, // Shot 13: Brick wall frantic panic sprint
  1248, // Shot 14: Rooftop sunset sparkle_joy relief
  1396, // Shot 16: Rooftop red 901 shockwave pop + cringe
];

export const VO_CUES = [
  { start: 4,    end: 46,   speaker: 'narrator', text: 'In this city, everyone wakes up with a number above their head. Nobody has ever passed one hundred.' },
  { start: 50,   end: 94,   speaker: 'narrator', text: 'Yours is nine hundred—and half the city just cornered you in an alley.' },
  { start: 98,   end: 138,  speaker: 'hero',     text: 'Wait—why are they screaming? Rewind ten minutes.' },
  { start: 150,  end: 232,  speaker: 'narrator', text: 'Ten minutes ago, you woke up to nine hundred floating over your head.' },
  { start: 246,  end: 330,  speaker: 'narrator', text: "Everyone else got thirty. Maybe fifty. You didn't know if it was IQ, luck, or raw power..." },
  { start: 342,  end: 446,  speaker: 'narrator', text: '...either way, you walked outside like the main character.' },
  { start: 460,  end: 512,  speaker: 'narrator', text: 'Word spread across the entire block in thirty seconds.' },
  { start: 520,  end: 572,  speaker: 'narrator', text: 'Suddenly a whole crowd is cheering your number: Nine hundred! Nine hundred!' },
  { start: 582,  end: 640,  speaker: 'narrator', text: 'Then someone checked what the number actually measures.' },
  { start: 652,  end: 714,  speaker: 'narrator', text: "Turns out... it's not IQ. And it's definitely not luck." },
  { start: 726,  end: 856,  speaker: 'narrator', text: "It's the exact number of embarrassing things you've ever done—and everyone just unlocked the highlight reel." },
  { start: 870,  end: 954,  speaker: 'hero',     text: "Wait—even the third-grade talent show?! Nobody look at me!" },
  { start: 966,  end: 1094, speaker: 'narrator', text: 'You sprint past every window, every streetlight, straight for the roof!' },
  { start: 1114, end: 1286, speaker: 'hero',     text: "Finally... nobody up here. Peace and quiet. At least a number like nine hundred can't go any higher..." },
  { start: 1368, end: 1430, speaker: 'hero',     text: '...make that nine hundred and one.' },
];

export const SFX_CUES = [
  { frame: 0,    sfx: 'bgm_upbeat_whistle_start' },
  { frame: 120,  sfx: 'record_rewind_zip' },
  { frame: 168,  sfx: 'sparkle_ding' },
  { frame: 616,  sfx: 'record_scratch_dead_silence' },
  { frame: 648,  sfx: 'crowd_laugh_burst' },
  { frame: 768,  sfx: 'low_cello_shock_sting' },
  { frame: 864,  sfx: 'cartoon_boing_jump' },
  { frame: 1104, sfx: 'calm_sunset_guitar_fadein' },
  { frame: 1330, sfx: 'shoe_squeak_stumble' },
  { frame: 1364, sfx: 'microwave_ding_901_trombone' },
];

const VISEME_CYCLE = ['vis_A', 'vis_O', 'vis_E', 'vis_M', 'vis_A', 'vis_E'];
const DEG = Math.PI / 180;

function easeInOut(u) {
  return u < 0.5 ? 4 * u * u * u : 1 - Math.pow(-2 * u + 2, 3) / 2;
}
function easeOut(u) {
  return 1 - Math.pow(1 - u, 3);
}
function lerp(a, b, t) {
  return a + (b - a) * t;
}
function lerpVec3(a, b, t) {
  return [lerp(a[0], b[0], t), lerp(a[1], b[1], t), lerp(a[2], b[2], t)];
}

export const SHOTS = [
  { id: 'shot_01_cold_city_dive',  start: 0,    end: 47,   scene: 'city_overhead',       camStart: [0, 27.0, 22.0],   camEnd: [0, 15.5, 5.0],     lookStart: [0, 2.0, -6.0],   lookEnd: [0, 1.5, -16.0],  fovStart: 52, fovEnd: 44, roll: 0,       ease: 'inOut' },
  { id: 'shot_02_cold_alley_mob',  start: 48,   end: 95,   scene: 'alley_back',          camStart: [0.65, 1.85, 5.1], camEnd: [0.35, 1.72, 3.8],  lookStart: [-0.1, 1.55, -5], lookEnd: [-0.1, 1.60, -6], fovStart: 44, fovEnd: 39, roll: 7 * DEG, ease: 'out'   },
  { id: 'shot_03_cold_rewind',     start: 96,   end: 143,  scene: 'brick_wall_closeup',  camStart: [0, 1.62, 2.35],   camEnd: [0, 1.64, 1.72],    lookStart: [0, 1.60, 0],     lookEnd: [0, 1.62, 0],     fovStart: 38, fovEnd: 31, roll: 0,       ease: 'out'   },
  { id: 'shot_04_room_900',        start: 144,  end: 239,  scene: 'room_sunrays',        camStart: [2.5, 1.82, 3.4],  camEnd: [1.52, 1.70, 2.25], lookStart: [-0.2, 1.48, -0.4],lookEnd: [-0.2, 1.56, -0.4],fovStart: 42, fovEnd: 35, roll: 0,      ease: 'inOut' },
  { id: 'shot_05_city_numbers',    start: 240,  end: 335,  scene: 'city_street',         camStart: [0, 4.1, 22.0],    camEnd: [0, 3.4, 10.5],     lookStart: [0, 2.1, -10.0],  lookEnd: [0, 1.9, -18.0],  fovStart: 46, fovEnd: 41, roll: 0,       ease: 'linear'},
  { id: 'shot_06_brick_strut',     start: 336,  end: 455,  scene: 'brick_wall',          camStart: [-1.4, 1.55, 3.6], camEnd: [1.45, 1.52, 2.75], lookStart: [-1.1, 1.42, 0],  lookEnd: [1.25, 1.48, 0],  fovStart: 40, fovEnd: 35, roll: 0,       ease: 'inOut' },
  { id: 'shot_07_city_swoop',      start: 456,  end: 515,  scene: 'city_overhead',       camStart: [0, 24.0, 18.0],   camEnd: [0, 13.0, 2.5],     lookStart: [0, 1.8, -8.0],   lookEnd: [0, 1.4, -18.0],  fovStart: 50, fovEnd: 43, roll: -3 * DEG,ease: 'inOut' },
  { id: 'shot_08_alley_hype',      start: 516,  end: 575,  scene: 'alley_back',          camStart: [0.45, 1.55, 4.6], camEnd: [0.25, 1.65, 3.5],  lookStart: [0, 1.60, -5.0],  lookEnd: [0, 1.68, -6.0],  fovStart: 42, fovEnd: 38, roll: 0,       ease: 'out'   },
  { id: 'shot_09_crowd_freeze',    start: 576,  end: 647,  scene: 'alley_crowd_closeup', camStart: [0, 1.68, -0.5],   camEnd: [0, 1.64, -1.35],   lookStart: [0, 1.56, -5.8],  lookEnd: [0, 1.58, -5.8],  fovStart: 42, fovEnd: 36, roll: 0,       ease: 'out'   },
  { id: 'shot_10_crowd_laugh',     start: 648,  end: 719,  scene: 'alley_crowd_closeup', camStart: [0, 1.62, -1.55],  camEnd: [0, 1.60, -2.05],   lookStart: [0, 1.58, -5.8],  lookEnd: [0, 1.58, -5.8],  fovStart: 34, fovEnd: 30, roll: -6 * DEG,ease: 'out'   },
  { id: 'shot_11_hero_smash_zoom', start: 720,  end: 863,  scene: 'brick_wall_closeup',  camStart: [0, 1.62, 2.55],   camEnd: [0, 1.66, 1.44],    lookStart: [0, 1.58, 0],     lookEnd: [0, 1.62, 0],     fovStart: 40, fovEnd: 27, roll: 0,       ease: 'out'   },
  { id: 'shot_12_alley_escape',    start: 864,  end: 959,  scene: 'alley_back',          camStart: [0.45, 1.78, 4.8], camEnd: [0.90, 1.92, 6.8],  lookStart: [0, 1.48, 1.0],   lookEnd: [0, 1.46, 4.4],   fovStart: 46, fovEnd: 52, roll: 8 * DEG, ease: 'out'   },
  { id: 'shot_13_brick_sprint',    start: 960,  end: 1103, scene: 'brick_wall',          camStart: [-2.2, 1.52, 3.5], camEnd: [2.4, 1.52, 3.3],   lookStart: [-2.0, 1.38, 0],  lookEnd: [2.6, 1.38, 0],   fovStart: 44, fovEnd: 46, roll: 4 * DEG, ease: 'linear'},
  { id: 'shot_14_rooftop_relief',  start: 1104, end: 1295, scene: 'rooftop_sunset',      camStart: [0, 1.62, 3.25],   camEnd: [0, 1.58, 2.30],    lookStart: [0, 1.52, 0],     lookEnd: [0, 1.56, 0],     fovStart: 42, fovEnd: 36, roll: 0,       ease: 'inOut' },
  { id: 'shot_15_rooftop_stumble', start: 1296, end: 1355, scene: 'rooftop_sunset',      camStart: [0, 1.58, 2.30],   camEnd: [0, 1.56, 2.05],    lookStart: [0, 1.56, 0],     lookEnd: [0, 1.58, 0],     fovStart: 36, fovEnd: 34, roll: 0,       ease: 'out'   },
  { id: 'shot_16_rooftop_901',     start: 1356, end: 1439, scene: 'rooftop_sunset',      camStart: [0, 1.58, 2.05],   camEnd: [0, 1.64, 1.58],    lookStart: [0, 1.62, 0],     lookEnd: [0, 1.72, 0],     fovStart: 34, fovEnd: 26, roll: -5 * DEG,ease: 'out'   },
];

function getHeroViseme(frame) {
  const cue = VO_CUES.find((c) => c.speaker === 'hero' && frame >= c.start && frame <= c.end);
  if (!cue) return null;
  const idx = Math.floor((frame - cue.start) / 4);
  if ((frame - cue.start) % 19 > 15) return 'vis_M';
  return VISEME_CYCLE[idx % VISEME_CYCLE.length];
}

export function evaluateFrame(frameRaw) {
  const frame = Math.max(0, Math.min(TOTAL_FRAMES - 1, Math.floor(frameRaw)));
  const time = frame / FPS;
  const shot = SHOTS.find((s) => frame >= s.start && frame <= s.end) || SHOTS[SHOTS.length - 1];
  const localFrame = frame - shot.start;
  const shotDur = Math.max(1, shot.end - shot.start);
  const localTime = localFrame / FPS;
  const u = localFrame / shotDur;
  const eu = shot.ease === 'inOut' ? easeInOut(u) : shot.ease === 'out' ? easeOut(u) : u;

  const camPos = lerpVec3(shot.camStart, shot.camEnd, eu);
  const camLook = lerpVec3(shot.lookStart, shot.lookEnd, eu);
  let fov = lerp(shot.fovStart, shot.fovEnd, eu);
  let camRoll = shot.roll || 0;

  const autoBlink = (frame % 82) >= 79;
  const viseme = getHeroViseme(frame);

  let heroPos = [0, 0, 0];
  let heroRotY = 0;
  let heroPose = evalClip('idle_breathe', time, { twos: true });
  let heroFace = { preset: 'neutral', overrides: { blink: autoBlink, viseme } };
  let crowdClip = 'crowd_cheer_wave';
  let crowdFace = { preset: 'laugh', overrides: {} };
  let badgeText = '900';
  let badgeColor = '#FFFFFF';
  let badgeScale = 1.0;

  const fx = {
    whipBlur: 0,      // 0..1 directional blur hint on whip-pan entry/exit
    shockwave: 0,     // 0..1 expanding radial white ring
    irisRewind: 0,    // 0..1 vertical shutter wipe for rewind cut
    vignette: 0.15,   // 0..1 dramatic/emotional edge vignette
    fadeBlack: frame >= 1436 ? (frame - 1435) / 4 : 0,
  };

  switch (shot.id) {
    case 'shot_02_cold_alley_mob': {
      heroPos = [0, 0, 1.8];
      heroRotY = Math.PI;
      heroPose = evalClip('idle_breathe', localTime, { twos: true });
      crowdClip = 'crowd_cheer_wave';
      crowdFace = { preset: 'laugh', overrides: {} };
      if (localFrame < 6) fx.whipBlur = 1 - localFrame / 6;
      break;
    }

    case 'shot_03_cold_rewind': {
      heroPos = [0, 0, 0];
      heroRotY = 0;
      if (localFrame < 16) {
        heroFace = { preset: 'smug', overrides: { blink: autoBlink } };
      } else {
        // 2-frame REA snap punch-in + freeze-frame panic
        fov = localFrame < 18 ? 35 : 29;
        heroPose = evalClip('cringe_flinch', (localFrame - 16) / FPS, { twos: true });
        heroFace = { preset: 'wide_panic', overrides: { viseme } };
      }
      if (localFrame > 36) fx.irisRewind = (localFrame - 36) / 7;
      break;
    }

    case 'shot_04_room_900': {
      heroPos = [-0.2, 0, -0.4];
      heroRotY = 0.35;
      if (localFrame < 6) {
        fx.whipBlur = 1 - localFrame / 6;
        camPos[0] += fx.whipBlur * 1.1;
      }
      heroPose = evalClip('double_take', localTime, { twos: true });
      if (localTime < 0.7) {
        heroFace = { preset: 'neutral', overrides: { lookY: -0.7, blink: autoBlink } };
      } else if (localTime < 1.35) {
        heroFace = { preset: 'shock', overrides: { lookY: -0.85 } };
        if (localFrame >= 24 && localFrame <= 36) fx.shockwave = (localFrame - 24) / 12;
      } else {
        heroFace = { preset: 'smug', overrides: { blink: autoBlink } };
      }
      break;
    }

    case 'shot_06_brick_strut': {
      const walkEnd = 3.2;
      const x = lerp(-1.35, 1.30, Math.min(1, localTime / walkEnd));
      heroPos = [x, 0, 0];
      heroRotY = localTime < walkEnd ? 0.48 : lerp(0.48, 0.0, Math.min(1, (localTime - walkEnd) / 0.35));
      if (localTime < walkEnd) {
        heroPose = evalClip('walk', localTime, { twos: true });
      } else {
        const st = localTime - walkEnd;
        heroPose = blendPoses(
          evalClip('walk', walkEnd, { twos: true }),
          evalClip('shrug', st, { twos: true }),
          Math.min(1, st / 0.25)
        );
        // REA 2-frame snap punch-in on confident shrug
        if (localFrame >= 80) fov = 30;
      }
      heroFace = { preset: 'smug', overrides: { blink: autoBlink, lookX: 0.25 } };
      break;
    }

    case 'shot_08_alley_hype': {
      heroPos = [0, 0, 1.8];
      heroRotY = Math.PI;
      heroPose = evalClip('victory_arms_up', localTime, { twos: true });
      crowdClip = 'crowd_cheer_wave';
      crowdFace = { preset: 'laugh', overrides: {} };
      break;
    }

    case 'shot_09_crowd_freeze': {
      if (localFrame < 40) {
        crowdClip = 'crowd_cheer_wave';
        crowdFace = { preset: 'laugh', overrides: {} };
      } else {
        // REA dead-air standoff freeze (0 dB silence)
        crowdClip = 'idle_breathe';
        crowdFace = { preset: 'skeptical', overrides: { lookX: 0.25, lookY: 0.25 } };
      }
      break;
    }

    case 'shot_10_crowd_laugh': {
      crowdClip = 'crowd_point_laugh';
      crowdFace = { preset: 'laugh', overrides: { blush: true } };
      break;
    }

    case 'shot_11_hero_smash_zoom': {
      heroPos = [0, 0, 0];
      heroRotY = 0;
      // 3-Stage REA Snap Punch-In (smug -> shock -> wide_panic)
      if (localFrame < 48) {
        fov = 40;
        heroPose = evalClip('idle_breathe', localTime, { twos: true });
        heroFace = { preset: 'smug', overrides: { blink: autoBlink } };
      } else if (localFrame < 96) {
        fov = 33;
        if (localFrame < 60) fx.shockwave = (localFrame - 48) / 12;
        heroPose = evalClip('cringe_flinch', (localFrame - 48) / FPS, { twos: true });
        heroFace = { preset: 'shock', overrides: { lookX: Math.sin(localTime * 10) * 0.45 } };
      } else {
        fov = 27;
        fx.vignette = 0.48;
        heroPose = evalClip('cringe_flinch', (localFrame - 48) / FPS, { twos: true });
        heroFace = { preset: 'wide_panic', overrides: { lookX: Math.sin(localTime * 14) * 0.25 } };
        camPos[0] += Math.sin(frame * 2.1) * 0.020;
        camPos[1] += Math.cos(frame * 2.5) * 0.015;
      }
      break;
    }

    case 'shot_12_alley_escape': {
      crowdClip = 'crowd_point_laugh';
      crowdFace = { preset: 'laugh', overrides: { blush: true } };
      if (localTime < 0.58) {
        heroPos = [0, 0, 1.8];
        heroRotY = Math.PI * (1 - localTime / 0.58);
        heroPose = evalClip('shock_jump', localTime, { twos: true });
        heroFace = { preset: 'shock', overrides: {} };
      } else {
        const rt = localTime - 0.58;
        heroPos = [0, 0, 1.8 + rt * 2.6];
        heroRotY = 0;
        heroPose = evalClip('run_panic', rt, { twos: true });
        heroFace = { preset: 'wide_panic', overrides: { viseme } };
      }
      break;
    }

    case 'shot_13_brick_sprint': {
      const x = lerp(-2.8, 3.2, u);
      heroPos = [x, 0, 0];
      heroRotY = 1.38; // Running left-to-right across the brick wall
      heroPose = evalClip('run_panic', localTime, { twos: true });
      heroFace = { preset: 'wide_panic', overrides: { lookX: 0.4 } };
      camPos[1] += Math.abs(Math.sin(localTime * 15)) * 0.04;
      if (localFrame > 136) fx.whipBlur = (localFrame - 136) / 8;
      break;
    }

    case 'shot_14_rooftop_relief': {
      heroPos = [0, 0, 0];
      heroRotY = 0;
      fx.vignette = 0.28;
      if (localTime < 3.2) {
        heroPose = evalClip('slump_defeat', localTime, { twos: true });
        heroFace = { preset: 'relieved', overrides: { viseme } };
      } else {
        const b = Math.min(1, (localTime - 3.2) / 0.6);
        heroPose = blendPoses(
          evalClip('slump_defeat', 3.2, { twos: true }),
          evalClip('idle_breathe', localTime, { twos: true }),
          b
        );
        heroFace = { preset: 'sparkle_joy', overrides: { blink: autoBlink, viseme } };
      }
      break;
    }

    case 'shot_15_rooftop_stumble': {
      heroPos = [0, 0, 0];
      heroRotY = 0;
      if (localFrame < 30) {
        heroPose = evalClip('shrug', localTime, { twos: true });
        heroFace = { preset: 'sparkle_joy', overrides: { blink: autoBlink } };
      } else {
        const st = (localFrame - 30) / FPS;
        heroPose = evalClip('trip_stumble', st, { twos: true });
        heroFace = { preset: 'shock', overrides: {} };
      }
      break;
    }

    case 'shot_16_rooftop_901': {
      heroPos = [0, 0, 0];
      heroRotY = 0;
      const popFrame = 1364; // 0:56.83 — DING! 900 -> RED 901
      if (frame < popFrame) {
        fov = 34;
        camRoll = 0;
        heroPose = evalClip('trip_stumble', 0.65, { twos: true });
        heroFace = { preset: 'shock', overrides: {} };
      } else {
        const pt = (frame - popFrame) / FPS;
        fov = frame < popFrame + 2 ? 30 : 26; // 2-frame REA snap punch-in
        badgeText = '901';
        badgeColor = '#FF3B30';
        badgeScale = 1.0 + Math.exp(-pt * 8.0) * Math.sin(pt * 26.0) * 0.48 + 0.16;
        if (frame - popFrame <= 14) fx.shockwave = (frame - popFrame) / 14;
        heroPose = evalClip('cringe_flinch', pt, { twos: true });
        heroFace = { preset: 'cringe', overrides: { viseme } };
        if (pt < 0.22) {
          camPos[0] += Math.sin(frame * 3.1) * 0.032;
          camPos[1] += Math.cos(frame * 2.7) * 0.026;
        }
      }
      break;
    }

    default:
      break;
  }

  return {
    frame,
    time,
    shotId: shot.id,
    scene: shot.scene,
    camPos,
    camLook,
    camRoll,
    fov,
    fx,
    hero: { pos: heroPos, rotY: heroRotY, pose: heroPose, face: heroFace },
    crowd: { clip: crowdClip, face: crowdFace },
    badge: { text: badgeText, color: badgeColor, scale: badgeScale },
  };
}
