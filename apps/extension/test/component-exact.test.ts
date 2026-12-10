import { describe, expect, it } from 'vitest';
import { ComponentSeparator } from '../../../packages/engine/src/component-separator';
import { readReferences } from '../../../packages/engine/src/reference-mask';
import { encodeExactSound } from '../src/component-reference/exact';

const rate=48000, frames=10400;

function noise(seed:number, length:number) {
  let state=seed;
  return Float32Array.from({length},()=>{
    state=(Math.imul(1664525,state)+1013904223)>>>0;
    return state/2**31-1;
  });
}

function run(left:Float32Array,right:Float32Array,ref:Float32Array,amount:number,duplicate=false) {
  const model=new ComponentSeparator(rate);
  const sound=encodeExactSound(ref);
  const entries=[{sound,amount}];
  if(duplicate) entries.push({sound,amount:.25});
  model.setLevels({});
  model.setRepeatedSounds(entries);
  const delay=model.latencySamples;
  const l=new Float32Array(left.length+delay), r=new Float32Array(l.length);
  l.set(left); r.set(right);
  const yl=new Float32Array(l.length), yr=new Float32Array(l.length);
  // Non-aligned calls also exercise the shared sample clock.
  for(let i=0;i<l.length;i+=127) model.process(l.subarray(i,i+127),r.subarray(i,i+127),yl.subarray(i,i+127),yr.subarray(i,i+127));
  return [yl.subarray(delay),yr.subarray(delay)];
}

function error(y:Float32Array,desired:Float32Array,start=0,end=y.length) {
  let sum=0;
  for(let i=start;i<end;i++) sum+=(y[i]-desired[i])**2;
  return Math.sqrt(sum/(end-start));
}

describe('aligned local repeat cancellation',()=>{
  const ref=noise(558,3120).map((v,i)=>v*Math.exp(-i/1800));
  const bed=Float32Array.from({length:frames},(_,i)=>.031*Math.sin(i*.023)+.018*Math.sin(i*.041));
  const target=new Float32Array(frames);
  for (const onset of [1307,2516,6565]) for(let i=0;i<ref.length;i++) target[onset+i]+=.17*ref[i];

  it('subtracts repeated, overlapping effects at independent stereo levels from the first attack',()=>{
    const l=target.map((v,i)=>v+bed[i]), r=target.map((v,i)=>-.5*v+bed[i]);
    for(const g of [0,.15]) {
      const [yl,yr]=run(l,r,ref,1-g,true);
      const idealL=target.map((v,i)=>bed[i]+g*v),idealR=target.map((v,i)=>bed[i]-.5*g*v);
      expect(error(yl,idealL,1307,1499)).toBeLessThan(.0005);
      expect(error(yl,idealL)).toBeLessThan(.0012);
      expect(error(yr,idealR)).toBeLessThan(.0012);
    }
  });

  it('does not copy a registered tail into silence after a truncated playback',()=>{
    const x=new Float32Array(frames);
    x.set(ref.subarray(0,768).map(v=>v*.15),2030);
    const [out]=run(x,x,ref,1);
    expect(error(out,new Float32Array(frames),2030+768+192)).toBe(0);
  });

  it('tracks a fractional sample position under the same playback delay',()=>{
    const x=bed.slice();
    const start=1803, f=.32;
    for(let i=0;i<ref.length;i++) {
      const a=ref[i-1]??0,b=ref[i],c=ref[i+1]??0,d=ref[i+2]??0;
      x[start+i]+=.18*(b+.5*f*(c-a+f*(2*a-5*b+4*c-d+f*(3*(b-c)+d-a))));
    }
    const [wet]=run(x,x,ref,1);
    expect(error(wet,bed,start,start+ref.length)).toBeLessThan(.004);
  });

  it('uses a distinctive tail to separate a slow attack and preserves an unrelated note',()=>{
    const n=7680, hiss=noise(8834,n), sample=Float32Array.from({length:n},(_,i)=>{
      const t=i/rate, envelope=(1-Math.exp(-t/.009))*Math.exp(-t/.095);
      return envelope*(Math.sin(2*Math.PI*174*t)+.12*(t>.014?hiss[i]:0));
    });
    const clean=Float32Array.from({length:frames},(_,i)=>.04*Math.sin(.017*i));
    const x=clean.slice(), sham=clean.slice(), start=825;
    for(let i=0;i<n;i++){
      x[start+i]+=.14*sample[i];
      sham[start+i]+=.12*Math.sin(2*Math.PI*174*i/rate+.22)*Math.exp(-i/(rate*.15));
    }
    const [actual]=run(x,x,sample,1),[unchanged]=run(sham,sham,sample,1);
    expect(error(actual,clean,start+960,start+n)).toBeLessThan(.003);
    expect(error(unchanged,sham)).toBe(0);
  });

  it('passes clean or unrelated noise exactly and drops malformed stored PCM',()=>{
    const other=noise(789,frames).map((v,i)=>.05*v+bed[i]);
    const [yl,yr]=run(bed,other,ref,1);
    expect(error(yl,bed)).toBe(0); expect(error(yr,other)).toBe(0);
    const settings={id:'a',name:'Local',enabled:true,level:0,spectra:[Array(257).fill(80)]};
    expect(readReferences([{...settings,exact:{pcm16:'AA==',samples:1000}}])).toHaveLength(0);
    expect(readReferences([{...settings,exact:encodeExactSound(ref)}])).toHaveLength(1);
  });
});
