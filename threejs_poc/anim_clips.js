export const NEUTRAL_POSE = {
  bobY: 0, squashY: 1, leanX: 0, leanZ: 0, twistY: 0,
  headX: 0, headY: 0, headZ: 0,
  armLX: 0, armLZ: 0.14, armRX: 0, armRZ: -0.14,
  forearmLX: 0, forearmRX: 0,
  legLX: 0, legRX: 0, kneeLX: 0, kneeRX: 0,
};

export function quantizeTwos(t, fps = 24) {
  const step = 2 / fps;
  return Math.floor(t / step) * step;
}

export function blendPoses(a, b, alpha) {
  const t = Math.max(0, Math.min(1, alpha));
  const out = {};
  for (const k of Object.keys(NEUTRAL_POSE)) {
    const va = a[k] ?? NEUTRAL_POSE[k];
    const vb = b[k] ?? NEUTRAL_POSE[k];
    out[k] = va + (vb - va) * t;
  }
  return out;
}

export function evalClip(name, tRaw, opts = {}) {
  const phase = opts.phase || 0;
  const t = (opts.twos ? quantizeTwos(tRaw) : tRaw) + phase;
  const p = { ...NEUTRAL_POSE };

  switch (name) {
    case 'idle_breathe': {
      const s = Math.sin(t * 2.4);
      p.bobY = s * 0.014;
      p.squashY = 1 + s * 0.016;
      p.armLZ = 0.14 + s * 0.03;
      p.armRZ = -0.14 - s * 0.03;
      p.headZ = Math.sin(t * 1.1) * 0.03;
      break;
    }

    case 'walk': {
      const w = t * 7.2;
      const s = Math.sin(w);
      const c = Math.cos(w);
      p.bobY = Math.abs(c) * 0.06;
      p.squashY = 1 + (Math.abs(c) - 0.5) * 0.045;
      p.leanX = 0.06;
      p.twistY = s * 0.14;
      p.headZ = -s * 0.045;
      p.legLX = s * 0.62;
      p.legRX = -s * 0.62;
      p.kneeLX = Math.max(0, -c) * 0.44;
      p.kneeRX = Math.max(0, c) * 0.44;
      p.armLX = -s * 0.55;
      p.armRX = s * 0.55;
      p.armLZ = 0.16;
      p.armRZ = -0.16;
      break;
    }

    case 'run_panic': {
      const w = t * 15.0;
      const s = Math.sin(w);
      const c = Math.cos(w);
      p.bobY = Math.abs(c) * 0.12;
      p.squashY = 1 + (Math.abs(c) - 0.5) * 0.10;
      p.leanX = 0.30;
      p.twistY = s * 0.24;
      p.headX = -0.16;
      p.headZ = s * 0.13;
      p.legLX = s * 1.08;
      p.legRX = -s * 1.08;
      p.kneeLX = Math.max(0, -c) * 0.92;
      p.kneeRX = Math.max(0, c) * 0.92;
      p.armLX = -1.65 + s * 0.65;
      p.armRX = -1.65 - s * 0.65;
      p.armLZ = 0.80 + Math.sin(w * 0.5) * 0.18;
      p.armRZ = -0.80 - Math.sin(w * 0.5) * 0.18;
      break;
    }

    case 'shrug': {
      const u = Math.min(1, Math.max(0, t * 2.4));
      const w = Math.sin(u * Math.PI);
      p.bobY = w * 0.045;
      p.squashY = 1 - w * 0.045;
      p.headZ = 0.17 * w;
      p.headY = -0.09 * w;
      p.armLX = -0.68 * w;
      p.armRX = -0.68 * w;
      p.armLZ = 0.18 + 0.64 * w;
      p.armRZ = -0.18 - 0.64 * w;
      p.forearmLX = -0.82 * w;
      p.forearmRX = -0.82 * w;
      break;
    }

    case 'double_take': {
      if (t < 0.7) {
        p.headX = -0.46 * (t / 0.7);
        p.bobY = 0.02;
      } else if (t < 1.15) {
        const u = (t - 0.7) / 0.45;
        const arc = Math.sin(u * Math.PI);
        p.headX = -0.46 - arc * 0.20;
        p.bobY = arc * 0.14;
        p.squashY = 1 + arc * 0.12;
        p.armLZ = 0.48;
        p.armRZ = -0.48;
      } else {
        const u = Math.min(1, (t - 1.15) / 0.55);
        p.headX = -0.46 * (1 - u) + 0.05 * u;
        p.armLZ = 0.22;
        p.armRZ = -0.22;
        p.leanX = -0.06 * u;
      }
      break;
    }

    case 'victory_arms_up': {
      const s = Math.sin(t * 5.6);
      p.bobY = Math.max(0, s) * 0.07;
      p.squashY = 1 + s * 0.045;
      p.leanX = -0.08;
      p.headX = -0.08;
      p.armLX = -2.48 + s * 0.16;
      p.armRX = -2.48 - s * 0.16;
      p.armLZ = 0.44;
      p.armRZ = -0.44;
      break;
    }

    case 'crowd_cheer_wave': {
      const w = t * 7.8;
      const s = Math.sin(w);
      p.bobY = Math.max(0, Math.sin(w * 0.5)) * 0.095;
      p.headZ = s * 0.09;
      p.armLX = -2.35 + s * 0.26;
      p.armRX = -2.35 - s * 0.26;
      p.armLZ = 0.50 + s * 0.22;
      p.armRZ = -0.50 + s * 0.22;
      break;
    }

    case 'crowd_point_laugh': {
      const w = t * 11.4;
      const s = Math.sin(w);
      p.bobY = Math.abs(s) * 0.055;
      p.leanX = 0.17 + s * 0.06;
      p.headX = -0.14 + s * 0.10;
      p.headZ = Math.cos(w * 0.5) * 0.09;
      p.armRX = -1.48 + s * 0.08;
      p.armRZ = -0.12;
      p.armLX = -0.65;
      p.armLZ = -0.25;
      break;
    }

    case 'shock_jump': {
      const u = Math.min(1, Math.max(0, t / 0.52));
      const arc = Math.sin(u * Math.PI);
      p.bobY = arc * 0.42;
      p.squashY = 1 + (arc - 0.35) * 0.24;
      p.leanX = -0.15 * arc;
      p.armLX = -2.15 * arc;
      p.armRX = -2.15 * arc;
      p.armLZ = 0.74 * arc;
      p.armRZ = -0.74 * arc;
      p.legLX = 0.48 * arc;
      p.legRX = -0.48 * arc;
      break;
    }

    case 'trip_stumble': {
      const u = Math.min(1, Math.max(0, t / 0.75));
      const s = Math.sin(u * Math.PI);
      p.bobY = s * 0.16 - (1 - s) * 0.04;
      p.squashY = 1 - s * 0.08;
      p.leanX = -0.24 * s;
      p.leanZ = 0.22 * Math.sin(u * Math.PI * 2);
      p.headZ = -0.18 * s;
      p.armLX = -1.85 * s;
      p.armRX = -1.25 * s;
      p.armLZ = 0.85 * s;
      p.armRZ = -0.75 * s;
      p.legLX = -0.65 * s;
      p.legRX = 0.35 * s;
      break;
    }

    case 'cringe_flinch': {
      const shake = Math.sin(t * 28.0) * 0.045;
      p.bobY = -0.05;
      p.squashY = 0.92;
      p.leanX = 0.14;
      p.headZ = 0.14 + shake;
      p.headX = 0.12;
      p.armLX = -0.95;
      p.armRX = -0.95;
      p.armLZ = 0.42;
      p.armRZ = -0.42;
      break;
    }

    case 'slump_defeat': {
      const s = Math.sin(t * 2.8);
      p.bobY = -0.06 + s * 0.018;
      p.squashY = 0.94 + s * 0.02;
      p.leanX = 0.18;
      p.headX = 0.16;
      p.armLX = 0.12;
      p.armRX = 0.12;
      p.armLZ = 0.22;
      p.armRZ = -0.22;
      break;
    }

    default:
      break;
  }
  return p;
}

export function resolveRig(charObj, customMap = null) {
  if (customMap) return customMap;
  const src = charObj.userData?.rig || charObj.userData?.joints || charObj.parts || charObj;
  const find = (...names) => {
    for (const n of names) {
      if (src[n]) return src[n];
      const byName = charObj.getObjectByName?.(n);
      if (byName) return byName;
    }
    return null;
  };
  return {
    root: charObj,
    body: find('body', 'torso', 'torsoGroup', 'pelvis', 'hips'),
    head: find('head', 'headGroup', 'headPivot'),
    armL: find('armL', 'leftArm', 'armLeft', 'lArm', 'leftShoulder'),
    armR: find('armR', 'rightArm', 'armRight', 'rArm', 'rightShoulder'),
    forearmL: find('forearmL', 'leftForearm', 'elbowL'),
    forearmR: find('forearmR', 'rightForearm', 'elbowR'),
    legL: find('legL', 'leftLeg', 'legLeft', 'lLeg', 'leftHip'),
    legR: find('legR', 'rightLeg', 'legRight', 'rLeg', 'rightHip'),
    kneeL: find('kneeL', 'leftKnee', 'shinL'),
    kneeR: find('kneeR', 'rightKnee', 'shinR'),
  };
}

export function applyPose(rig, pose, baseY = 0) {
  if (!rig) return;
  if (rig.root) {
    rig.root.position.y = baseY + pose.bobY;
    const invXZ = 1 / Math.sqrt(Math.max(0.7, pose.squashY));
    rig.root.scale.set(invXZ, pose.squashY, invXZ);
  }
  if (rig.body) {
    rig.body.rotation.x = pose.leanX;
    rig.body.rotation.y = pose.twistY;
    rig.body.rotation.z = pose.leanZ;
  }
  if (rig.head) {
    rig.head.rotation.x = pose.headX;
    rig.head.rotation.y = pose.headY;
    rig.head.rotation.z = pose.headZ;
  }
  if (rig.armL) { rig.armL.rotation.x = pose.armLX; rig.armL.rotation.z = pose.armLZ; }
  if (rig.armR) { rig.armR.rotation.x = pose.armRX; rig.armR.rotation.z = pose.armRZ; }
  if (rig.forearmL) rig.forearmL.rotation.x = pose.forearmLX;
  if (rig.forearmR) rig.forearmR.rotation.x = pose.forearmRX;
  if (rig.legL) rig.legL.rotation.x = pose.legLX;
  if (rig.legR) rig.legR.rotation.x = pose.legRX;
  if (rig.kneeL) rig.kneeL.rotation.x = pose.kneeLX;
  if (rig.kneeR) rig.kneeR.rotation.x = pose.kneeRX;
}
