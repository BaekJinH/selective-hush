import { describe, expect, it } from 'vitest';
import golden from './selective/components-quantized-v3.json';
import { ComponentSeparator, componentLatencySamples } from '../src/component-separator';

function signal(length:number, right=false) {
  return Float32Array.from({length},(_,i)=>{
    let x=.034*Math.sin((right ? .043 : .019)*i)+.016*Math.cos(.082*i);
    for (const at of [431,1292,1967,5317,5442]) {
      if (i<at) continue;
      const j=i-at;
      x+=(Math.cos(.151*j+.0003*j*j)+Math.sin(.587*j)+Math.cos(2.17*j))*Math.exp(-j/150)*(right ? .09 : .16);
    }
    return x;
  });
}

describe('causal component estimates',()=>{
  it('keeps the original stereo samples and channel spacing at unity at native device rates',()=>{
    for (const rate of [8000,16000,44100,48000,96000,192000]) {
      const dsp=new ComponentSeparator(rate), n=dsp.latencySamples;
      expect(n/rate).toBeLessThan(.016);
      const l=signal(n*2), r=signal(n*2,true), outL=new Float32Array(l.length), outR=new Float32Array(l.length);
      dsp.process(l,r,outL,outR);
      expect(outL.subarray(0,n)).toEqual(new Float32Array(n));
      expect(outL.subarray(n)).toEqual(l.subarray(0,n));expect(outR.subarray(n)).toEqual(r.subarray(0,n));
    }
  });

  it('matches independently evaluated quantized stereo outputs with four interacting selections',()=>{
    const dsp=new ComponentSeparator(48000);
    dsp.setLevels(golden.levels);
    const l=signal(8192), r=signal(8192,true);
    // In-place odd blocks also exercise the overlap history crossing callback boundaries.
    for (let at=0;at<l.length;at+=177) {
      const left=l.subarray(at,at+177), right=r.subarray(at,at+177);
      dsp.process(left,right,left,right);
    }
    for (let j=0;j<golden.indices.length;j++) {
      const i=golden.indices[j];
      expect(l[i]).toBeCloseTo(golden.left[j],5);expect(r[i]).toBeCloseTo(golden.right[j],5);
    }
    const rms=(x:Float32Array)=>Math.sqrt(x.reduce((p,v)=>p+v*v,0)/x.length);
    expect(rms(l)).toBeCloseTo(golden.rmsLeft,6);
    expect(rms(r)).toBeCloseTo(golden.rmsRight,6);
  });

  it('combines a custom spectral mask with the complementary signal without summing overlaps twice',()=>{
    const dsp=new ComponentSeparator(48000);
    let calls=0;
    dsp.setLevels({gunshot:.15,explosion:.2,fragment:0});
    dsp.setResidualMask((m,r)=>{
      expect(m.length).toBe(257);
      expect(r.every(v=>v===0)).toBe(true);
      r.fill(1);
      calls++;
    });
    const l=signal(8192),r=signal(8192,true),outL=new Float32Array(l.length),outR=new Float32Array(l.length);
    dsp.process(l,r,outL,outR);
    expect(calls).toBe(l.length/(dsp.fftSize/2));
    expect(Math.max(...outL.map(Math.abs))).toBeLessThan(1e-6);
    expect(Math.max(...outR.map(Math.abs))).toBeLessThan(1e-6);
    dsp.setResidualMask();dsp.setLevels({});
    dsp.process(l,r,outL,outR);
    expect(outL.subarray(dsp.fftSize*2)).toEqual(l.subarray(dsp.fftSize,l.length-dsp.fftSize));
  });

  it('matches the signed onset reference after many silent worklet callbacks',()=>{
    const dsp=new ComponentSeparator(48000), ref=golden.warmedStart;
    dsp.setLevels({gunshot:.15,explosion:.15,fragment:.15});
    const source=new Float32Array(ref.leadingZeros+4096);
    source.set(signal(4096),ref.leadingZeros);
    const left=new Float32Array(source.length),right=new Float32Array(source.length);
    dsp.process(source,source,left,right);
    for(let i=0;i<ref.indices.length;i++) expect(left[ref.indices[i]]).toBeCloseTo(ref.output[i],5);
    const start=ref.leadingZeros+dsp.latencySamples;
    const rms=Math.sqrt(left.subarray(start,start+960).reduce((p,v)=>p+v*v,0)/960);
    expect(rms).toBeCloseTo(ref.first20Rms,6);
  });

  it('rejects invalid sample rates, mismatched buffers and nonfinite or out-of-range levels',()=>{
    expect(()=>componentLatencySamples(1000)).toThrow();
    const dsp=new ComponentSeparator(48000), block=new Float32Array(1);
    expect(()=>dsp.setLevels({siren:NaN})).toThrow();
    expect(()=>dsp.setLevels({gunshot:-1})).toThrow();
    expect(()=>dsp.process(block,block,block,new Float32Array(2))).toThrow();
  });
});
