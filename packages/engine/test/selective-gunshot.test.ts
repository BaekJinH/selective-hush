import { describe, expect, it } from 'vitest';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { SelectiveGunshot } from '../src/selective-gunshot';
import { GunshotMaskNet } from '../src/gunshot-mask-net';
import { LayeredGunshotNet } from '../src/layered-gunshot-net';
import { componentMixerLatencySamples } from '../src/component-mixer';
import parity from './selective/mask-parity.json';
import contextualParity from './selective/context-mask-parity.json';

const rate = 16000;

function burstMix() {
  const left = new Float32Array(rate);
  const bed = new Float32Array(rate);
  const right = new Float32Array(rate);
  let state = 44217;
  for (let i = 0; i < rate; i++) {
    const time = i / rate, burstTime = (i % 1600) / rate;
    state = (Math.imul(state,1664525) + 1013904223) >>> 0;
    const noise = 2 * state / 2 ** 32 - 1;
    const burst = time >= .3 && time < .9 && burstTime <= .037
      ? .75 * noise * Math.exp(-burstTime / .012) : 0;
    bed[i] = .18 * Math.sin(440 * 2 * Math.PI * time);
    right[i] = .21 * Math.sin(615 * 2 * Math.PI * time);
    left[i] = bed[i] + burst;
  }
  return {left, right, bed};
}

function render(left: Float32Array, right: Float32Array, setting: number, armed: boolean, chunk = 128) {
  const dsp = new SelectiveGunshot(rate);
  dsp.setArmed(armed);
  dsp.setTargetGain(setting);
  const pad = (x: Float32Array) => {
    const result = new Float32Array(x.length + dsp.latencySamples);
    result.set(x);
    return result;
  };
  const l = pad(left), r = pad(right);
  for (let off = 0; off < l.length; off += chunk) {
    const a = l.subarray(off,off+chunk), b = r.subarray(off,off+chunk);
    dsp.process(a,b,a,b);
  }
  return {left:l.subarray(dsp.latencySamples), right:r.subarray(dsp.latencySamples)};
}

function rmsDelta(a: Float32Array, b: Float32Array, start: number, end: number) {
  let sum = 0;
  for (let i = start; i < end; i++) sum += (a[i] - b[i]) ** 2;
  return Math.sqrt(sum / (end-start));
}

describe('selective gunshot component', () => {
  it('matches the signed int8 PyTorch export at training and native playback rates', () => {
    const bytes = readFileSync(new URL('../src/gunshot-mask-v2.json',import.meta.url));
    expect(createHash('sha256').update(bytes).digest('hex')).toBe(parity.modelSha256);
    for (const {sampleRate,fftSize,indices,expected,confidence} of parity.cases) {
      const net = new GunshotMaskNet(sampleRate,fftSize);
      for (let t = 0; t < 12; t++) {
        for (let k = 0; k < net.magnitude.length; k++) {
          const hz = k*sampleRate/fftSize;
          net.magnitude[k] = .002*fftSize*(1+Math.sin(k*.17+t*.4))**2 +
            .016*fftSize*(1+Math.cos(t*.2))*Math.exp(-(((hz-600-50*t)/190)**2));
        }
        net.predict();
      }
      expect(net.frameConfidence).toBeCloseTo(confidence,5);
      indices.forEach((k,i)=>expect(net.mask[k]).toBeCloseTo(expected[i],5));
    }
  });

  it('aligns four-hop contextual masks to the independent signed-int8 model output', () => {
    const bytes = readFileSync(new URL('../src/gunshot-mask-v4.json',import.meta.url));
    expect(createHash('sha256').update(bytes).digest('hex')).toBe(contextualParity.modelSha256);
    for (const c of contextualParity.cases) {
      const net = new LayeredGunshotNet(c.rate,c.n);
      for (let t = 0; t < c.inputFrames; t++) {
        const attack = t >= 13 ? Math.exp(-(t%13)/1.8) : 0;
        const fragmentAttack = t >= 15 && c.pattern === 'fullband' ? Math.exp(-((t-2)%13)/3.1) : 0;
        for (let k = 0; k < net.magnitude.length; k++) {
          const hz = k*c.rate/c.n;
          const background = .008*Math.exp(-(((hz-(430+24*Math.sin(t*.15)))/80)**2))+.00007;
          const burst = attack*(.042*Math.exp(-hz/850)+.006*Math.exp(-(((hz-2700)/1900)**2)))*
            (.45+.55*Math.sin(.23*k+.39*t)**2);
          const fragments = fragmentAttack*(.011*Math.exp(-(((hz-10500)/1800)**2))+
            .008*Math.exp(-(((hz-15700)/2200)**2))+.004*Math.exp(-(((hz-20500)/1700)**2)))*
            (.35+.65*Math.sin(.131*k+.27*t)**2);
          net.magnitude[k] = c.n*(background+burst+fragments);
        }
        net.predict();
      }
      c.indices.forEach((k,j)=>expect(net.mask[k]).toBeCloseTo(c.expected[j],5));
    }
  });

  it('leaves frequencies beyond the trained 24 kHz bandwidth unchanged', () => {
    const net = new LayeredGunshotNet(96000,2048);
    for (let frame=0; frame<90; frame++) {
      for (let k=0; k<net.magnitude.length; k++) net.magnitude[k]=20*(1+Math.sin(k*.12+frame*.17))**2;
      net.predict();
    }
    expect(net.mask.slice(513).every(value=>value===0)).toBe(true);
    expect(net.mask.every(value=>Number.isFinite(value) && value>=0 && value<=1)).toBe(true);
  });

  it('delivers unmodified samples in original channel order at its advertised fixed latency', () => {
    const {left,right} = burstMix();
    const clean = render(left,right,0,false,147);
    expect(rmsDelta(clean.left,left,0,rate)).toBe(0);
    expect(rmsDelta(clean.right,right,0,rate)).toBe(0);
    const unity = render(left,right,1,true,511);
    expect(rmsDelta(unity.left,left,0,rate)).toBe(0);
    expect(rmsDelta(unity.right,right,0,rate)).toBe(0);
    expect(new SelectiveGunshot(48000).latencySamples).toBe(1024 + 4*512 + 120);
  });

  it('attenuates or boosts a recorded gun burst and preserves the opposite tonal channel', () => {
    // First held-back development firearm in the registered training inventory.
    // The preceding broadband-noise control is intentionally a different signal.
    const source = readFileSync(new URL('../../../fixtures/dev/audio/gunshot-160590.wav',import.meta.url));
    const dataOffset = source.indexOf(Buffer.from('data')) + 8;
    const {left,right,bed} = burstMix();
    const begin = 1290*16, count = 420*16;
    left.set(bed);
    for (let i = 0; i < count; i++) {
      left[.3*rate+i] += .72*source.readInt16LE(dataOffset+2*(begin+i))/32768;
    }
    const mute = render(left,right,0,true);
    const reduce = render(left,right,.5,true);
    const lift = render(left,right,2,true);
    const start = .3*rate, end = .9*rate;
    const dry = rmsDelta(left,bed,start,end);
    // Verify control direction here. The multi-source attenuation and preservation
    // thresholds are measured in the separate paired-stem evaluation.
    expect(rmsDelta(mute.left,bed,start,end)).toBeLessThan(dry);
    expect(rmsDelta(reduce.left,bed,start,end)).toBeGreaterThan(rmsDelta(mute.left,bed,start,end));
    expect(rmsDelta(reduce.left,bed,start,end)).toBeLessThan(dry);
    expect(rmsDelta(lift.left,bed,start,end)).toBeGreaterThan(dry);
    expect(rmsDelta(mute.right,right,start,end)).toBeLessThan(.001);
    expect(rmsDelta(lift.right,right,start,end)).toBeLessThan(.001);
    expect(Math.max(...lift.left.map(Math.abs))).toBeLessThanOrEqual(1);
  });

  it('keeps repeated synthetic snare-like noise close to its original level', () => {
    const {left,right,bed} = burstMix();
    const mute = render(left,right,0,true);
    const ratio = rmsDelta(mute.left,bed,.3*rate,.9*rate) / rmsDelta(left,bed,.3*rate,.9*rate);
    expect(20*Math.log10(ratio)).toBeGreaterThan(-1);
  });

  it('produces the same attenuated and headroom-limited waveforms across arbitrary block boundaries', () => {
    const {left,right} = burstMix();
    for (const setting of [0,2]) {
      const a = render(left,right,setting,true,97);
      const b = render(left,right,setting,true,256);
      expect(rmsDelta(a.left,b.left,0,rate)).toBe(0);
      expect(rmsDelta(a.right,b.right,0,rate)).toBe(0);
    }
  });

  it('ramps each live control change through the same separated component', () => {
    const {left,right} = burstMix();
    // Use a genuine earlier-development report for the control ramp. The
    // unpitched noise-only percussion regression above separately checks that
    // an armed processor leaves that ambiguous signal substantially unchanged.
    const source = readFileSync(new URL('../../../fixtures/dev/audio/gunshot-160590.wav',import.meta.url));
    const dataOffset = source.indexOf(Buffer.from('data')) + 8;
    const begin = 1290*16;
    for (let i=0; i<left.length; i++) {
      left[i]=.11*Math.sin(2*Math.PI*440*i/rate);
      if (i>=.35*rate) left[i]+=.65*source.readInt16LE(dataOffset+2*(begin+(i-.35*rate)%3200))/32768;
    }
    const dsp = new SelectiveGunshot(rate);
    const fullyReduced = render(left,right,0,true).left;
    const attack = Math.round(.50 * rate) + dsp.latencySamples;
    const release = Math.round(.70 * rate) + dsp.latencySamples;
    dsp.setTargetGain(0);
    const out = new Float32Array(rate);
    const other = new Float32Array(rate);
    const renderPart = (a: number, b: number) => {
      dsp.process(left.subarray(a,b),right.subarray(a,b),out.subarray(a,b),other.subarray(a,b));
    };
    renderPart(0,attack);
    dsp.setArmed(true);
    renderPart(attack,release);
    dsp.setTargetGain(1);
    renderPart(release,rate);
    let worst = 0, observedEffect = 0;
    const attackAmount = -Math.expm1(-(release-attack) / (rate * .008));
    const mixerDelay=componentMixerLatencySamples(rate);
    for (let i = attack+mixerDelay; i < rate; i++) {
      const at = i - dsp.latencySamples;
      const controlTime=i-mixerDelay;
      const ratio = controlTime < release ? -Math.expm1(-(controlTime-attack+1)/(rate*.008))
        : attackAmount * Math.exp(-(controlTime-release+1)/(rate*.008));
      const component = fullyReduced[at] - left[at];
      worst = Math.max(worst,Math.abs(out[i] - (left[at] + ratio*component)));
      observedEffect = Math.max(observedEffect,Math.abs(component));
    }
    expect(observedEffect).toBeGreaterThan(.1);
    expect(worst).toBeLessThan(1e-6);
  });

  it('rejects invalid controls without poisoning its running audio state', () => {
    const dsp = new SelectiveGunshot(rate);
    for (const invalid of [NaN,Infinity,2.01,-.1]) expect(() => dsp.setTargetGain(invalid)).toThrow();
    expect(() => new SelectiveGunshot(NaN)).toThrow();
    const data = new Float32Array(32);
    expect(() => dsp.process(data,data,data,data.subarray(1))).toThrow();
    expect(() => dsp.process(data,data,data,data)).not.toThrow();
  });
});
