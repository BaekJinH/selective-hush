import { describe, expect, it } from 'vitest';
import { ComponentFFT } from '../../../packages/engine/src/component-fft';
import { configureReferences, readReferences } from '../../../packages/engine/src/reference-mask';
import { extractReference } from '../src/component-reference/extract';

const N=512, rate=48000;
const sine = (bin:number) => Float32Array.from({length:rate/4},(_,i)=>0.12*Math.sin(2*Math.PI*bin*i/N));

function spectrum(wave:Float32Array) {
  const fft=new ComponentFFT(N);
  for(let i=0;i<N;i++) fft.real[i]=wave[i]*Math.sin(Math.PI*(i+0.5)/N);
  fft.run(false);
  return Float32Array.from({length:N/2+1},(_,k)=>Math.hypot(fft.real[k],fft.imag[k])/N);
}

function example(bin:number,level:number) {
  const signal=sine(bin);
  return {id:'tone-'+bin,name:'tone '+bin,level,enabled:true,spectra:extractReference(signal,signal)};
}

describe('local isolated sound examples',()=>{
  it('keeps two independent example gains on a simultaneous three-tone mixture',()=>{
    const a=sine(16), b=sine(30), bed=sine(47);
    const mixture=a.map((x,i)=>x+b[i]+bed[i]);
    const run=configureReferences([example(16,0),example(30,0.5)],rate,N)!;
    const removal=new Float32Array(N/2+1);
    run(spectrum(mixture),removal);
    expect(removal[16]).toBeGreaterThan(0.90);
    expect(removal[30]).toBeGreaterThan(0.45);
    expect(removal[30]).toBeLessThanOrEqual(0.5);
    expect(removal[47]).toBeLessThan(0.01);
  });

  it('extracts anti-phase stereo examples without destructive channel summing',()=>{
    const a=sine(32), templates=extractReference(a,a.map(v=>-v));
    expect(templates.some(s=>s[32]===255)).toBe(true);
    expect(()=>extractReference(new Float32Array(480),new Float32Array(480))).toThrow('silent');
  });

  it('ignores disabled, malformed, duplicate and unity settings',()=>{
    const x=example(12,0);
    expect(readReferences([null,{...x,spectra:[[]]},x,x])).toHaveLength(1);
    expect(configureReferences([{...x,enabled:false},{...x,id:'pass',level:1}],rate,N)).toBeUndefined();
  });

  it('maps the stored frequencies to the playback sample rate',()=>{
    const r=configureReferences([example(16,0)],96000,1024)!;
    const mag=spectrum(sine(16));
    const runtime=new Float32Array(513); runtime.set(mag);
    const mask=new Float32Array(513); r(runtime,mask);
    expect(mask[16]).toBeGreaterThan(0.9);
    expect(mask[320]).toBe(0);
  });
});
