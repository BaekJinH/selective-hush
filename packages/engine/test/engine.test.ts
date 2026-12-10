import { readFileSync, readdirSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { defaultConfig, Engine, GuardAnalyzer, sensitivityThreshold } from '../src/index';
import type { Detection, EngineConfig, GainTarget, OnsetFrame } from '../src/index';

interface GoldenVector {
  sampleRate: number;
  blockMs: number;
  config: EngineConfig;
  framesRle: Array<{ count: number; value: number } | { count: number; pattern: number[] }>;
  events: Array<{ atMs: number; workerError?: boolean; detection?: Detection }>;
  expectedCommands: Array<GainTarget & { atMs: number }>;
  expectedGainEvery10Ms: number[];
  tolerance: number;
}

const golden = new URL('./golden/', import.meta.url);
describe('portable 10 ms gain vectors', () => {
  for (const name of readdirSync(golden).filter(file => file.endsWith('.json'))) {
    it(name, () => {
      const vector: GoldenVector = JSON.parse(readFileSync(new URL(name, golden), 'utf8'));
      const engine = new Engine(vector.config);
      const pcm = new Float32Array(vector.framesRle.reduce((length, run) => length + run.count, 0));
      let cursor = 0;
      for (const run of vector.framesRle) {
        if ('pattern' in run) {
          for (let i = 0; i < run.count; i++) pcm[cursor + i] = run.pattern[i % run.pattern.length];
        } else {
          pcm.fill(run.value, cursor, cursor + run.count);
        }
        cursor += run.count;
      }
      const blockSamples = vector.blockMs * vector.sampleRate / 1000;
      expect(pcm.length / blockSamples + 1).toBe(vector.expectedGainEvery10Ms.length);
      let gain = 1;
      let current = engine.gainTarget();
      let expected = vector.expectedCommands[0];
      for (let tick = 0; tick < vector.expectedGainEvery10Ms.length; tick++) {
        const time = tick * vector.blockMs;
        if (tick) {
          gain = current.value + (gain - current.value) * Math.exp(-vector.blockMs / current.timeConstantMs);
          engine.pushFrames(pcm.subarray((tick - 1) * blockSamples, tick * blockSamples),
            vector.sampleRate, time - vector.blockMs);
        }
        for (const e of vector.events.filter(e => e.atMs === time)) {
          if (e.workerError) engine.workerError();
          if (e.detection) engine.pushDetection(e.detection);
        }
        current = engine.gainTarget();
        expected = vector.expectedCommands.find(c => c.atMs === time) ?? expected;
        expect(current, `command at ${time} ms`).toEqual({
          value: expected.value, reason: expected.reason, timeConstantMs: expected.timeConstantMs,
        });
        expect(Math.abs(gain - vector.expectedGainEvery10Ms[tick]), `gain at ${time} ms`).toBeLessThanOrEqual(vector.tolerance);
      }
    });
  }
});

describe('native guard features', () => {
  it('computes the rise from a background quieter than the fault-watchdog floor', () => {
    const analyzer = new GuardAnalyzer();
    const frames: OnsetFrame[] = [];
    analyzer.push(new Float32Array(160).fill(0.0001), 16000, 0, f => frames.push(f));
    analyzer.push(new Float32Array(160).fill(0.001), 16000, 10, f => frames.push(f));
    expect(frames[1].riseDb).toBeCloseTo(20, 5);
  });

  it('enters guard when a continuous speech onset crosses the stronger rise threshold', () => {
    const config = defaultConfig();
    config.transientGuard = { enabled:true, riseDb:12, hfRatio:0.35, minDbfs:-30, holdUntilClassifiedMs:1100 };
    const engine = new Engine(config);
    engine.pushFrames(new Float32Array(1600).fill(0.01), 16000, 0);
    engine.pushDetection({tStartMs:0,tEndMs:100,scores:{},topFamily:'speech'});
    const tone = (level:number) => Float32Array.from({length:160}, (_,i) => i % 2 ? -level : level);
    engine.pushFrames(tone(0.05), 16000, 100);
    expect(engine.gainTarget().reason).toBe('pass');
    engine.pushFrames(tone(0.10), 16000, 110);
    expect(engine.gainTarget().reason).toBe('transient');
  });
  it.each([16000, 22050, 44100, 48000])('preserves 10 ms frames across arbitrary chunks at %i Hz', rate => {
    const samples = Float32Array.from({length:rate}, (_, i) => {
      const t = i / rate;
      return 0.1 * Math.sin(2 * Math.PI * 400 * t) + 0.2 * Math.sin(2 * Math.PI * 4000 * t);
    });
    const one: OnsetFrame[] = [];
    new GuardAnalyzer().push(samples, rate, 0, f => one.push(f));
    const split: OnsetFrame[] = [];
    const analyzer = new GuardAnalyzer();
    for (let i = 0; i < rate; i += 137) {
      analyzer.push(samples.subarray(i, i+137), rate, i * 1000 / rate, f => split.push(f));
    }
    expect(one.length).toBe(100);
    for (const [i, frame] of split.entries()) {
      expect(frame.endMs).toBeCloseTo(one[i].endMs, 7);
      expect(frame.hfRatio).toBeCloseTo(0.8, 3);
      expect(frame.riseDb).toBeCloseTo(one[i].riseDb, 7);
    }
  });

  it('replays cached features with the same targets and reasons as streaming PCM', () => {
    const config = defaultConfig();
    config.transientGuard = { enabled:true, riseDb:12, hfRatio:0.35, minDbfs:-30, holdUntilClassifiedMs:1100 };
    const live = new Engine(config);
    const replay = new Engine(config);
    const analyzer = new GuardAnalyzer();
    const reached = new Set<string>();
    for (let t = 0; t < 1400; t += 5) {
      const pcm = Float32Array.from({length:80}, (_, i) => t >= 50 && t < 100 ? (i % 2 ? 0.2 : -0.2) : 0);
      const frames: OnsetFrame[] = [];
      analyzer.push(pcm, 16000, t, frame => frames.push(frame));
      replay.pushAnalyzedFrames(frames, t, t+5);
      live.pushFrames(pcm, 16000, t);
      expect(replay.gainTarget()).toEqual(live.gainTarget());
      reached.add(live.gainTarget().reason);
    }
    expect([...reached]).toEqual(['pass','transient']);
  });
});

it('derives each sensitivity from the calibrated class threshold and clamps the endpoints', () => {
  const cfg = defaultConfig();
  for (const [name, rule] of Object.entries(cfg.rules)) {
    const id = name as keyof typeof cfg.rules;
    expect(sensitivityThreshold(id, 'med')).toBe(rule.threshold);
    expect(sensitivityThreshold(id, 'low')).toBeCloseTo(Math.max(.05, Math.min(.9, rule.threshold + .1)), 7);
    expect(sensitivityThreshold(id, 'high')).toBeCloseTo(Math.max(.05, Math.min(.9, rule.threshold - .1)), 7);
  }
});

describe('low-frequency impact guard', () => {
  it.each([8000,16000,22050,44100,48000])('finds the first impact on an audible bed at %i Hz', rate => {
    const cfg=defaultConfig();
    const engine=new Engine(cfg);
    let commandMs=Infinity;
    const input=Float32Array.from({length:Math.round(.36*rate)},(_,i)=>{
      const t=i/rate;
      const bed=.012*Math.sin(2*Math.PI*1000*t);
      return t>=.2 && t<.24 ? bed+.70*Math.sin(2*Math.PI*100*t) : bed;
    });
    for(let p=0;p<input.length;p+=137) {
      const part=input.subarray(p,p+137);
      engine.pushFrames(part,rate,p*1000/rate);
      if(engine.gainTarget().reason==='transient') commandMs=Math.min(commandMs,(p+part.length)*1000/rate);
    }
    expect(commandMs).toBeGreaterThanOrEqual(200);
    expect(commandMs).toBeLessThan(230);
  });

  it('requires the extra 6 dB in speech/music and carries the correct output on reconfiguration', () => {
    const cfg=defaultConfig();
    const engine=new Engine(cfg);
    const f:OnsetFrame={endMs:10,rmsDbfs:-6,riseDb:2,hfRatio:.02,localRiseDb:35,highRiseDb:0,
      impactDbfs:-10,impactRiseDb:cfg.transientGuard.impact!.riseDb+3};
    engine.pushAnalyzedFrames([],0,5);
    engine.pushDetection({tStartMs:0,tEndMs:5,scores:{},topFamily:'music'});
    engine.pushAnalyzedFrames([f],5,10);
    expect(engine.gainTarget().reason).toBe('pass');
    engine.pushAnalyzedFrames([{...f,endMs:20,impactRiseDb:cfg.transientGuard.impact!.riseDb+6}],10,20);
    expect(engine.gainTarget()).toEqual({reason:'transient',value:.15,timeConstantMs:7});
    cfg.rules.gunshot.enabled=cfg.rules.explosion.enabled=false;
    engine.configure(cfg);
    expect(engine.gainTarget().reason).toBe('pass');
  });
});

describe('contextual classification confirmation', () => {
  const cfg = defaultConfig();
  const weak = cfg.rules.scream.threshold + .02;
  const send = (engine:Engine, end:number, score=weak, family:Detection['topFamily']='speech') => {
    engine.pushDetection({tStartMs:Math.max(0,end-975),tEndMs:end,topFamily:family,scores:{scream:score}});
  };
  function advance(engine:Engine, from:number, end:number, score=weak) {
    engine.pushAnalyzedFrames([],from,end);
    send(engine,end,score);
  }

  it('retains a pending and admitted run when unrelated settings change', () => {
    const config=defaultConfig(), engine=new Engine(config);
    for (let i=1;i<=4;i++) advance(engine,(i-1)*100,i*100);
    expect(engine.gainTarget().reason).toBe('pass');
    config.releaseMs=350;
    engine.configure(config);
    advance(engine,400,500);
    expect(engine.gainTarget().reason).toBe('rule:scream');
    config.rules.chewing.enabled=true;
    engine.configure(config);
    advance(engine,500,600);
    expect(engine.gainTarget().reason).toBe('rule:scream');
  });

  it('restarts after changing a rule threshold or the confirmation policy', () => {
    const config=defaultConfig(), engine=new Engine(config);
    for (let i=1;i<=4;i++) advance(engine,(i-1)*100,i*100);
    config.rules.scream.threshold+=.01;
    engine.configure(config);
    advance(engine,400,500);
    expect(engine.gainTarget().reason).toBe('pass');
    for(let i=6;i<=8;i++)advance(engine,(i-1)*100,i*100);
    config.confirmation!.instantMargin=.18;
    engine.configure(config);
    advance(engine,800,900);
    expect(engine.gainTarget().reason).toBe('pass');
  });

  it('ignores repeated window IDs and restarts on worker or PCM discontinuities', () => {
    const engine=new Engine();
    for(let i=1;i<=4;i++)advance(engine,(i-1)*100,i*100);
    send(engine,400);
    expect(engine.gainTarget().reason).toBe('pass');
    advance(engine,400,600); // skipped classifier window
    expect(engine.gainTarget().reason).toBe('pass');
    for(let i=7;i<=9;i++)advance(engine,(i-1)*100,i*100);
    advance(engine,910,1000); // 10 ms capture gap, normal classifier spacing
    expect(engine.gainTarget().reason).toBe('pass');
    engine.workerError();
    advance(engine,1000,1100);
    expect(engine.gainTarget().reason).toBe('fault');
    advance(engine,1100,1200);
    expect(engine.gainTarget().reason).toBe('pass');
  });

  it('accepts a strong conflicting score or a weak unconflicted one immediately', () => {
    for(const [family,score] of [['speech',cfg.rules.scream.threshold+.2],['other',weak]] as const) {
      const engine=new Engine();
      engine.pushAnalyzedFrames([],0,100);
      send(engine,100,score,family);
      expect(engine.gainTarget().reason).toBe('rule:scream');
    }
  });
});

describe('r5 optional research configuration', () => {
  const config=()=>{
    const cfg=defaultConfig();
    cfg.transientGuard.spectralImpulse={minDbfs:-24,immediateShare:.90,decayShare:.70,decayDb:6};
    cfg.confirmation!.priorSupport={fraction:.5,required:5};
    return cfg;
  };
  const frame=(endMs:number,share:number,db:number):OnsetFrame=>({
    endMs,rmsDbfs:db,riseDb:0,hfRatio:0,impactRiseDb:0,impactDbfs:-80,novelBinShare:share
  });
  it('waits for a measured decay and rejects an expired or disabled candidate',()=>{
    const cfg=config(); const engine=new Engine(cfg);
    engine.pushAnalyzedFrames([frame(10,.72,-10)],0,10);
    expect(engine.gainTarget().reason).toBe('pass');
    engine.pushAnalyzedFrames([frame(50,.10,-20)],10,50);
    expect(engine.gainTarget().reason).toBe('pass');
    engine.pushAnalyzedFrames([frame(60,.72,-10),frame(80,.10,-17)],50,80);
    expect(engine.gainTarget().reason).toBe('transient');
    for(const id of ['gunshot','explosion','glass_break'] as const)cfg.rules[id].enabled=false;
    engine.configure(cfg);
    engine.pushAnalyzedFrames([frame(90,1,-5)],80,90);
    expect(engine.gainTarget().reason).toBe('pass');
  });
  it('keeps r4 settings as the normal defaults and admits only an actual threshold crossing',()=>{
    expect(defaultConfig().confirmation!.priorSupport).toBeUndefined();
    expect(defaultConfig().transientGuard.spectralImpulse).toBeUndefined();
    const cfg=config(),engine=new Engine(cfg),med=cfg.rules.scream.threshold;
    const send=(time:number,score:number)=>{
      engine.pushAnalyzedFrames([],time-100,time);
      engine.pushDetection({tStartMs:0,tEndMs:time,scores:{scream:score},topFamily:'speech'});
    };
    for(const t of [100,200,300,400,500])send(t,med*.7);
    expect(engine.gainTarget().reason).toBe('pass');
    send(600,med);
    expect(engine.gainTarget().reason).toBe('rule:scream');
  });
  it('discards half-threshold votes across disabled rules, changed sensitivity and gaps',()=>{
    for(const mutation of ['rule','sensitivity','gap']) {
      const cfg=config(),engine=new Engine(cfg),med=cfg.rules.scream.threshold;
      for(let i=1;i<=4;i++) {
        engine.pushAnalyzedFrames([],(i-1)*100,i*100);
        engine.pushDetection({tStartMs:0,tEndMs:i*100,scores:{scream:med*.8},topFamily:'music'});
      }
      if(mutation==='rule'){cfg.rules.scream.enabled=false;engine.configure(cfg);cfg.rules.scream.enabled=true;}
      if(mutation==='sensitivity')cfg.rules.scream.threshold=med+.01;
      engine.configure(cfg);
      const end=mutation==='gap'?600:500;
      engine.pushAnalyzedFrames([],400,end);
      engine.pushDetection({tStartMs:0,tEndMs:end,scores:{scream:med+.02},topFamily:'music'});
      expect(engine.gainTarget().reason).toBe('pass');
    }
  });
  it.each([16000,44100,48000])('distinguishes a broadband attack from an established tone at %i Hz',rate=>{
    const a=new GuardAnalyzer(), frames:OnsetFrame[]=[];
    let seed=2123441;
    const x=Float32Array.from({length:Math.round(rate*.25)},(_,i)=>{
      seed=(Math.imul(1664525,seed)+1013904223)>>>0;
      const t=i/rate;
      return .03*Math.sin(2*Math.PI*900*t)+(t>=.18&&t<.21?.7*(seed/2**31-1):0);
    });
    for(let i=0;i<x.length;i+=113)a.push(x.subarray(i,i+113),rate,i*1000/rate,f=>frames.push(f));
    expect(Math.max(...frames.filter(f=>f.endMs>=50&&f.endMs<=170).map(f=>f.novelBinShare!))).toBeLessThan(.05);
    expect(Math.max(...frames.filter(f=>f.endMs>180&&f.endMs<211).map(f=>f.novelBinShare!))).toBeGreaterThan(.90);
  });
  it('requires a short high-band rise during speech and admits the independently loud spectral case',()=>{
    const cfg=config();
    cfg.transientGuard.contextEvidence={brightHighRiseDb:12,impactNovelShare:.25};
    cfg.transientGuard.spectralImpulse!.loud={minDbfs:-15,share:.75};
    const engine=new Engine(cfg);
    engine.pushDetection({tStartMs:0,tEndMs:0,topFamily:'speech',scores:{}});
    const originalBright={...frame(10,.10,-14),hfRatio:.95,riseDb:36,highRiseDb:9};
    engine.pushAnalyzedFrames([originalBright],0,10);
    expect(engine.gainTarget().reason).toBe('pass');
    engine.pushAnalyzedFrames([frame(20,.76,-15)],10,20);
    expect(engine.gainTarget().reason).toBe('transient');
    const other=new Engine(cfg);
    other.pushAnalyzedFrames([originalBright],0,10);
    expect(other.gainTarget().reason).toBe('transient');
  });
  it('does not re-use a pending spectral observation after altering the loudness policy',()=>{
    const cfg=config(),engine=new Engine(cfg);
    engine.pushAnalyzedFrames([frame(10,.71,-11)],0,10);
    cfg.transientGuard.spectralImpulse!.loud={minDbfs:-15,share:.75};
    engine.configure(cfg);
    engine.pushAnalyzedFrames([frame(20,.05,-20)],10,20);
    expect(engine.gainTarget().reason).toBe('pass');
  });
});

describe('16 kHz classifier stream', () => {
  it.each([8000, 16000, 44100, 48000, 96000])('preserves sample count and phase across chunks at %i Hz', rate => {
    const input = Float32Array.from({ length: rate }, (_, i) => Math.sin(2 * Math.PI * 440 * i / rate));
    const stream = new Engine();
    const chunks: number[] = [];
    for (let i = 0; i < input.length; i += 127) {
      chunks.push(...stream.pushFrames(input.subarray(i, i + 127), rate, i * 1000 / rate));
    }
    expect(chunks.length).toBe(16000);
    const oneBlock = new Engine().pushFrames(input, rate, 0);
    expect(new Float32Array(chunks)).toEqual(oneBlock);
    const steady = oneBlock.subarray(100);
    const rms = Math.sqrt(steady.reduce((s, x) => s + x * x, 0) / steady.length);
    expect(rms).toBeCloseTo(Math.SQRT1_2, 2);
  });

  it('attenuates 12 kHz energy before decimation', () => {
    const input = Float32Array.from({length: 48000}, (_, i) => Math.sin(Math.PI * i / 2));
    const pcm = new Engine().pushFrames(input, 48000, 0).subarray(100);
    const rms = Math.sqrt(pcm.reduce((s, x) => s + x * x, 0) / pcm.length);
    expect(rms).toBeLessThan(0.005);
  });
});

it('applies live configuration immediately to held rules', () => {
  const config = defaultConfig();
  config.rules.scream.threshold = 0.45;
  const engine = new Engine(config);
  engine.pushDetection({ tStartMs: 0, tEndMs: 0, scores: { scream: 0.5 } });
  config.rules.scream.level = 0.1;
  engine.configure(config);
  expect(engine.gainTarget().value).toBe(0.1);
  config.rules.scream.enabled = false;
  engine.configure(config);
  expect(engine.gainTarget().reason).toBe('pass');
});

it('reaches the safe level within 0.02 after a worker error before 1.5 seconds', () => {
  const config = defaultConfig();
  const engine = new Engine(config);
  engine.workerError();
  const { value, timeConstantMs, reason } = engine.gainTarget();
  const settlingMs = timeConstantMs * Math.log((1 - config.safeLevel) / 0.02);
  expect(value).toBe(config.safeLevel);
  expect(reason).toBe('fault');
  expect(settlingMs).toBeCloseTo(55.3332, 3);
  expect(settlingMs).toBeLessThan(1500);
});

it('also approaches the safe level promptly when the worker dies during a mute', () => {
  const config = defaultConfig();
  config.rules.scream.action = 'mute';
  const engine = new Engine(config);
  engine.pushDetection({tStartMs:0, tEndMs:0, scores:{scream:1}});
  expect(engine.gainTarget().value).toBe(0);
  engine.workerError();
  expect(engine.gainTarget()).toEqual({value:config.safeLevel,timeConstantMs:config.attackMs,reason:'fault'});
});
