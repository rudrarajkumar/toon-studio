// Super-Batch C (Batches 20-30 — FINALE!) — 264 Literal 12 FPS Frames (f0457..f0720 | 38.00s..60.00s)
// Authored in .f12 Score DSL with full top headroom for the 100% LIES orb and 4-bubble stack.

import { compileF12Score } from './f12_compiler.js';

const INIT_FROM_F0456 = {
  stage: 'street',
  cars: 'freeze',
  carClock: 372,
  beat: 'Handoff from B',
  chars: {
    hero:   { visible: true, x: -1.02, z: 0.24, rotY:  0.30, move: 'idle', expr: 'shock', look: [0.45, -1.0], hr: [-0.10, 0.22, 0], vis: 'vis_O', sweat: false, blush: false },
    maya:   { visible: true, x: -0.26, z: 0.32, rotY:  0.30, move: 'idle', expr: 'shock', look: [0.42, -1.0], hr: [-0.10, 0.20, 0], vis: 'vis_O' },
    toby:   { visible: true, x: -1.82, z: 0.30, rotY:  0.36, move: 'idle', expr: 'shock', look: [0.48, -1.0], hr: [-0.14, 0.20, 0], vis: 'vis_O' },
    ped1:   { visible: true, x: -2.75, z: -0.78, rotY: 0.42, move: 'idle', expr: 'shock', look: [0.50, -1.0], hr: [-0.12, 0.24, 0], vis: 'vis_O' },
    ped2:   { visible: true, x: -3.45, z: -0.84, rotY: 0.46, move: 'idle', expr: 'shock', look: [0.52, -1.0], hr: [-0.12, 0.24, 0], vis: 'vis_O' },
    mayor:  { visible: true, x:  1.65, z: 0.28, rotY: -0.28, move: 'handsUp', expr: 'shock', look: [0.0, -1.0], hr: [-0.22, 0.0, 0], vis: 'vis_O', sweat: true, blush: true },
    guard1: { visible: true, x:  0.93, z: -0.28, rotY: -0.22, move: 'idle', expr: 'shock', look: [0.0, -1.0], hr: [-0.12, 0.0, 0], vis: 'vis_O' },
    guard2: { visible: true, x:  2.41, z: -0.28, rotY: -0.22, move: 'idle', expr: 'shock', look: [0.0, -1.0], hr: [-0.12, 0.0, 0], vis: 'vis_O' },
  },
  bubbles: {
    b1: { visible: true, y: 2.08, sc: 0.88 },
    b2: { visible: true, y: 2.48, sc: 0.88 },
    b3: { visible: true, y: 2.88, sc: 0.90 },
    b4: { visible: true, y: 3.28, sc: 0.92 },
  },
  orb: { visible: true, x: 1.65, y: 4.18, z: 0.15, sc: 1.0, shadowAlpha: 0.38, boltsAlpha: 0.92 },
  mayaLie: { popFrame: 0, x: 0.48, y: 2.24, z: 0.36, sc: 1.15 },
  cam: { pos: [0.22, 1.32, 7.65], look: [0.35, 3.00, 0.0], fov: 46.5, rollDeg: 2.2, dof: 0.0, speedlines: 0.0, eclipse: 0.28, fadeBlack: 0.0 },
};

const SCORE_C = `
# .f12 Score — Complete Ending of "What If Every Lie You Told Floated Above Your Head?" (f0457..f0720)
@457-461 beat:"Stunned eclipse hold" | mayor:expr=wide_panic,sweat=1,blush=1
@462-492 beat:"VO_10 Mayor flees" | vo:mayor="Fake news! Security, carry me!" | mayor:expr=wide_panic,move=openHands,hr=-0.06/-0.18/0,look=-0.75/0 | cam:pos=0.22,1.32,7.65->0.42,1.46,7.45 look=0.35,3.00,0->0.68,2.92,0 f=46.5->46.0 r=2.2->1.0
@493-522 beat:"Mayor bolts off! [SFX_15]" | sfx:whoosh_bolt.wav@-1 "Mayor runs off with eclipse orb" | cars:run | mayor:move=run,x=1.65->6.20,rot=1.32,hr=0.05/0/0,look=0.55/0 | guard1:move=run,x=0.93->5.45,rot=1.32,hr=0/0/0 | guard2:move=run,x=2.41->6.95,rot=1.32,hr=0/0/0 | orb:x=1.65->6.20,shd=0.38->0 | hero:look=0.92/0,hr=0/0.28/0,expr=shock | maya:look=0.90/0,hr=0/0.25/0,expr=skeptical | toby:look=0.92/0,hr=0/0.25/0 | ped1:look=0.92/0,hr=0/0.25/0 | ped2:look=0.92/0,hr=0/0.25/0 | cam:pos=0.42,1.46,7.45->0.0,1.98,6.35 look=0.68,2.92,0->0.0,2.14,0 f=46.0->42.0 r=1.0->0 ecl=0.28->0
@523-530 beat:"Sunny sky restored" | orb:on=0 | mayor:vis_on=0 | guard1:vis_on=0 | guard2:vis_on=0
@531-576 beat:"Hero & Maya center up" | hero:move=walk,x=-1.02->-0.56,rot=0.36,expr=wide_panic,sweat=1,blush=0,look=0.82/0,hr=0/0.16/0,vis=wavy_gritted | maya:move=walk,x=-0.26->0.50,rot=-0.36,expr=skeptical,look=-0.80/0,hr=0/-0.16/0,vis=flat | toby:x=-1.82->-2.35,expr=neutral,look=0.65/0,hr=0/0.22/0,vis=flat | ped1:x=-2.75->-3.35,expr=neutral,look=0.60/0,hr=0/0.20/0,vis=flat | ped2:x=-3.45->-4.10,expr=neutral,look=0.60/0,hr=0/0.20/0,vis=flat | cam:pos=0.0,1.98,6.35->0.0,1.96,5.95 look=0.0,2.14,0->0.0,2.12,0 f=42.0->41.5 dof=0->0.16
@577-583 beat:"Honest exhale" | hero:move=idle,sweat=0,expr=relieved,look=0.84/0,hr=0.04/0.16/-0.02,vis=flat | maya:move=idle,expr=skeptical,look=-0.82/0,hr=0/-0.16/0
@584-628 beat:"VO_11 Truth confession" | vo:hero="Okay... I ate your lunch. I'm really sorry." | hero:move=confess,expr=relieved,blush=1,look=0.86/0.02,hr=0.04/0.18/-0.02 | maya:expr=neutral,look=-0.84/0.02,hr=0/-0.16/0,blink=608 | cam:pos=0.0,1.96,5.95->0.0,1.92,5.75 look=0.0,2.12,0->0.0,2.08,0 f=41.5->41.0
@629-643 beat:"Quiet heartbeat" | hero:move=idle,expr=relieved,blush=0,vis=smile,look=0.85/0 | maya:expr=sparkle_joy,vis=smile,look=-0.82/0
@644-662 beat:"STACK SHATTER! [SFX_16]" | sfx:sparkle_chime.wav@0 "All 4 Lie Bubbles burst into sparkles" | b4:shatter=644 | b3:shatter=647 | b2:shatter=650 | b1:shatter=653 | hero:expr=relieved,vis=smile,move=handsUp,look=0.0/-0.85,hr=-0.10/0.08/0 | maya:expr=sparkle_joy,vis=smile,look=-0.65/-0.55 | cam:pos=0.0,1.92,5.75->0.0,1.52,4.35 look=0.0,2.08,0->0.0,1.58,0 f=41.0->37.5 spd=0.55->0
@663-669 beat:"Spotless sky above Hero" | b1:on=0 | b2:on=0 | b3:on=0 | b4:on=0 | hero:move=idle,expr=relieved,vis=smile,look=0.84/0,hr=0/0.18/0 | maya:expr=sparkle_joy,vis=smile,look=-0.84/0,hr=0/-0.16/0 | cam:pos=0.0,1.52,4.35 look=0.0,1.56,0 f=37.5 dof=0.25
@670-706 beat:"VO_12 Maya sweet reply" | vo:maya="It's okay! I'm not even mad." | maya:move=openHands,expr=sparkle_joy,look=-0.84/0,hr=0/-0.18/0.03 | hero:expr=relieved,vis=smile,look=0.84/0
@707-709 beat:"Wait... spark on Maya!" | maya:move=idle,expr=smug,vis=smirk,look=-0.82/0,hr=0/-0.18/-0.02 | hero:expr=shock,vis=vis_O,look=0.78/-0.52 | mayaLie:pop=710,x=0.50,y=2.22,z=0.38,sc=1.08 | cam:dof=0.32
@710-716 beat:"SO MAD! TWIST [SFX_17]" | sfx:pop_stack_heavy.wav@1 "Final binge-loop twist bubble above Maya" | maya:expr=smug,vis=smirk,look=-0.80/0,hr=0/-0.18/-0.04 | hero:expr=shock,vis=vis_O,move=handsUp,look=0.84/-0.72,hr=-0.10/0.22/0 | cam:pos=0.08,1.58,4.36 look=0.08,1.62,0 f=37 r=-6.2 shk=710/0.055/0.036 spd=0.92->0 dof=0.38
@717-720 beat:"BLACK END STING" | cam:blk=1.0,spd=0,dof=0
`;

const ACT_C = compileF12Score({
  batchId: 'superbatchC',
  startFrame: 457,
  endFrame: 720,
  fps: 12,
  score: SCORE_C,
  initState: INIT_FROM_F0456,
});

export const SUPERBATCH_C_META = ACT_C.meta;
export const SUPERBATCH_C_FRAMES = ACT_C.frames;
