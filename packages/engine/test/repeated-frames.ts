import type {ExactSound, RepeatedSoundMatcher} from '../src/repeated-sound';

// Deterministic, independently mixed digital signals. This fixture exercises
// the exact matcher without any model, source recording or browser API.
export function repeatedFrames(Matcher:typeof RepeatedSoundMatcher,rate:number) {
  const references=Array.from({length:5},(_,index)=>{
    let seed=0xf791aa7+index*9173;
    const pcm=new Int16Array(4800+index*43);
    for(let i=0;i<pcm.length;i++) {
      seed=(Math.imul(seed,1664525)+1013904223)>>>0;
      pcm[i]=Math.trunc(((seed>>>8)/8388608-1)*17000*(1-i/pcm.length));
    }
    const sound:ExactSound={samples:pcm.length,pcm16:Buffer.from(pcm.buffer).toString('base64')};
    return {pcm,sound,amount:1};
  });
  const delay=rate>64000 ? 1024 : rate>=32000 ? 512 : 256;
  const matcher=new Matcher(references,rate,delay);
  const positions=[.039,.117,.146,.23,.365].map(s=>Math.round(s*rate));
  const samples=Math.round(.51*rate);
  const result:number[]=[];
  for(let t=0;t<samples;t++) {
    if(t===Math.round(.16*rate))matcher.configure([references[4],...references.slice(0,3).map(r=>({...r,amount:.35}))]);
    if(t===Math.round(.237*rate))matcher.configure([]);
    if(t===Math.round(.333*rate))matcher.configure(references);
    let left=((t*21%47)-23)*.000021,right=((t*13%41)-20)*.000027;
    for(let onset=0;onset<positions.length;onset++) {
      const time=t-positions[onset];
      if(time<0)continue;
      const position=time*48000/rate,index=Math.floor(position),fraction=position-index;
      for(let j=0;j<references.length;j++) {
        const pcm=references[j].pcm;
        if(index+1>=pcm.length || (onset+j)%3===2)continue;
        const signal=(pcm[index]*(1-fraction)+pcm[index+1]*fraction)/32768;
        left+=signal*(.15+j*.013);
        right+=signal*(j%2 ? -.19 : .12);
      }
    }
    result.push(matcher.estimate(delay,false),matcher.estimate(delay,true));
    matcher.push(Math.fround(left),Math.fround(right));
    if(t%257===0) {
      for(let age=delay;age>0;age-=17)result.push(matcher.estimate(age,false),matcher.estimate(age,true));
    }
  }
  // Quantize only this portable checksum; the performance comparison also
  // checks every raw float32 output of the 0/1/4/8-reference stereo renderer.
  return Int32Array.from(result,x=>Math.round(x*1e6));
}
