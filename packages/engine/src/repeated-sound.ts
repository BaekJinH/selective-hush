/** Registered, sample-synchronous mono effects. All processing and stored data are local. */
export const MAX_EXACT_SAMPLES = 57600;
export interface ExactSound { pcm16: string; samples: number }

export function validExactSound(value: unknown): value is ExactSound {
  if (!value || typeof value !== 'object') return false;
  const v = value as Partial<ExactSound>;
  return Number.isInteger(v.samples) && v.samples! >= 256 && v.samples! <= MAX_EXACT_SAMPLES &&
    typeof v.pcm16 === 'string' && v.pcm16.length === Math.ceil(v.samples! * 2 / 3) * 4 &&
    /^[A-Za-z0-9+/]+={0,2}$/.test(v.pcm16);
}

function decode(v: ExactSound, rate: number) {
  const bytes = new Uint8Array(v.samples * 2);
  const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/';
  let acc = 0, bits = 0, count = 0;
  for (const char of v.pcm16) {
    if (char === '=') break;
    acc = (acc << 6) | alphabet.indexOf(char);
    bits += 6;
    if (bits >= 8) { bits -= 8; bytes[count++] = (acc >>> bits) & 255; }
  }
  const view = new DataView(bytes.buffer);
  const out = new Float32Array(Math.floor(v.samples * rate / 48000));
  for (let j = 0; j < out.length; j++) {
    const t = j * 48000 / rate, i = Math.floor(t), f = t - i;
    out[j] = ((1-f)*view.getInt16(i*2,true) + f*view.getInt16(Math.min(i+1,v.samples-1)*2,true))/32768;
  }
  return out;
}

interface ProbeVariant {
  values:Float64Array;
  total:number;
  before:number;
  after:number;
}

interface SearchProbe {
  offset:number;
  length:number;
  split:number;
  energy:number;
  anchorOffsets:Uint32Array;
  anchorWeights:Float32Array;
  variants:Map<number,ProbeVariant>;
}

interface ResidualWindow {
  lo:number;
  hi:number;
  validFrom:number;
  left:Float64Array;
  right:Float64Array;
}
class Signature {
  readonly pcm: Float32Array;
  readonly white: Float32Array;
  readonly probes: SearchProbe[] = [];
  readonly prefix: number;
  readonly whitenedBlocks: {phase:number;samples:Float64Array}[] = [];
  private from: number;
  private to: number;
  private changeAt = -Infinity;
  private readonly ramp: number;
  constructor(readonly source: ExactSound, amount: number, rate: number) {
    this.from=this.to=amount; this.ramp=Math.max(1,Math.round(rate*.005));
    this.pcm = decode(source,rate);
    this.white = this.pcm.map((v,i) => v - 1.8*(this.pcm[i-1] ?? 0) + .81*(this.pcm[i-2] ?? 0));
    this.prefix = Math.min(this.pcm.length, Math.max(32,Math.round(rate * .004)));
    // Spread anchors across time so a single large click cannot certify a match.
    // A distant impact often starts below the bed. A second probe at the
    // strongest attack can identify the remaining tail when its prefix cannot.
    let strongest=0, maximum=0;
    const stride=Math.max(1,this.prefix>>2);
    const energies:number[]=[];
    for (let start=0; start+this.prefix<=this.pcm.length; start+=stride) {
      let energy=0;
      for (let i=start; i<start+this.prefix; ++i) energy+=this.white[i]**2;
      energies.push(energy);
      if (energy>maximum) { maximum=energy; strongest=start; }
    }
    const rising = Math.max(0,energies.findIndex(p=>p>=maximum*.004))*stride;
    const probes=Array.from(new Set([0,rising,strongest]),offset=>({offset,length:this.prefix}));
    const length=Math.min(this.pcm.length,Math.round(.024*rate));
    if(length>2*this.prefix) {
      probes.push({offset:0,length});
      const offset=Math.max(0,Math.min(this.pcm.length-length,strongest-(length>>1)));
      if(offset) probes.push({offset,length});
    }
    for (const {offset,length} of probes) {
      let energy=0;
      const anchors:number[]=[];
      const parts=length===this.prefix?12:24;
      for (let k = 0; k < parts; ++k) {
        const start = offset+Math.floor(k*length/parts), end=offset+Math.floor((k+1)*length/parts);
        let best=start;
        for(let i=start+1; i<end; ++i) if(Math.abs(this.white[i])>Math.abs(this.white[best])) best=i;
        anchors.push(best); energy+=this.white[best]**2;
      }
      // A narrow note can match an unrelated melody at many alignments.
      // Require information beyond a two-sample linear prediction. A later
      // burst/noisy part of the same recording can still furnish a signature.
      let aa=0,ab=0,bb=0,ax=0,bx=0,xx=0;
      for(let k=offset+2;k<offset+length;k++) {
        const a=this.white[k-1],b=this.white[k-2],x=this.white[k];
        aa+=a*a; ab+=a*b; bb+=b*b; ax+=a*x; bx+=b*x; xx+=x*x;
      }
      const det=aa*bb-ab*ab;
      const predicted=det>1e-22?(bb*ax*ax-2*ab*ax*bx+aa*bx*bx)/det:xx;
      const novelty=Math.max(0,xx-predicted);
      if(energy>1e-12 && novelty>.055*xx && novelty>maximum*.0003) {
        let split=offset, cumulative=0;
        while(split<offset+length && cumulative<xx*.5) cumulative+=this.white[split++]**2;
        split=Math.min(offset+Math.floor(.8*length),Math.max(offset+Math.ceil(.2*length),split));
        this.probes.push({offset,length,split,energy,variants:new Map(),
          anchorOffsets:Uint32Array.from(anchors,k=>k-offset),anchorWeights:Float32Array.from(anchors,k=>this.white[k])});
      }
    }
  }

  amount(time:number) {
    const f=Math.min(1,(time-this.changeAt)/this.ramp);
    return this.from + (this.to-this.from)*f;
  }

  setAmount(amount:number,time:number) {
    if (amount===this.to) return;
    this.from=this.amount(time); this.to=amount; this.changeAt=time;
  }

  shiftedWhite(block:number,phase:number) {
    // Neighboring searches inspect the same short stretch of a playing source.
    // Retain only its latest phase, computed with the original interpolation.
    let cell=this.whitenedBlocks[block];
    const begin=block*this.prefix,count=Math.min(this.prefix,this.white.length-begin);
    if(!cell) {
      cell={phase:NaN,samples:new Float64Array(count)};
      this.whitenedBlocks[block]=cell;
    }
    if(cell.phase!==phase) {
      for(let i=0;i<count;i++)cell.samples[i]=sampleAt(this.white,begin+i+phase);
      cell.phase=phase;
    }
    return cell.samples;
  }
}

interface Voice {
  ref: Signature; start: number; gainsL: number[]; gainsR: number[];
  phase: number[]; scaleL: number; scaleR: number; weight: number; support:number;
  absentL:number; absentR:number;
}

export function hasExactSignature(sound: ExactSound): boolean {
  return new Signature(sound,1,48000).probes.length>0;
}

// Third-order interpolation permits fractional-sample placement after resampling.
function sampleAt(array:Float32Array,pos:number) {
  const i=Math.floor(pos), f=pos-i;
  if(!f) return array[i] ?? 0;
  const a=array[i-1] ?? 0,b=array[i] ?? 0,c=array[i+1] ?? 0,d=array[i+2] ?? 0;
  return b+.5*f*(c-a+f*(2*a-5*b+4*c-d+f*(3*(b-c)+d-a)));
}

/** A bounded delayed-output filter. Evidence from a 4 ms prefix can affect the
 * first sample while it is still in the separator's existing dry delay. */
export class RepeatedSoundMatcher {
  private readonly left: Float32Array;
  private readonly right: Float32Array;
  private readonly leftSquare: Float64Array;
  private readonly rightSquare: Float64Array;
  private readonly wrap: number;
  private readonly block: number;
  private residualLeft: Float64Array;
  private residualRight: Float64Array;
  private readonly cachedWindows:ResidualWindow[]=[];
  private cacheCount=0;
  private cacheOrigin=0;
  private windowStart = 0;
  private keyLow = -1;
  private keyHigh = -1;
  private searchProbe?: SearchProbe;
  private fullLeftEnergy = -1;
  private fullRightEnergy = 0;
  private stereoTime = -1;
  private stereoAge = -1;
  private stereoRight = 0;
  private refs: Signature[] = [];
  private voices: Voice[] = [];
  private time = 0;
  private lastL = 0;
  private lastR = 0;
  private previousL = 0;
  private previousR = 0;
  private fitL = 0;
  private fitR = 0;
  private uncertaintyL = 0;
  private uncertaintyR = 0;
  private fitWeight = 0;
  private readonly rate: number;
  constructor(entries: {sound: ExactSound; amount: number}[], rate: number, private readonly delay: number) {
    this.rate = rate;
    this.block = Math.max(16, Math.round(rate / 750)); // 64 samples at 48 kHz
    const size = 2 ** Math.ceil(Math.log2(Math.max(4*delay,rate*.032) + this.block));
    this.wrap = size - 1;
    // Mirror the circular history so every search and fit has contiguous input.
    this.left = new Float32Array(size * 2);
    this.right = new Float32Array(size * 2);
    this.leftSquare=new Float64Array(size*2);
    this.rightSquare=new Float64Array(size*2);
    this.residualLeft = new Float64Array(size);
    this.residualRight = new Float64Array(size);
    this.configure(entries);
  }

  get finished() { return !this.refs.length && !this.voices.length; }

  get hasVoices() { return this.voices.length > 0; }

  resetStream() {
    // A worker input gap invalidates every time index. Keep compiled signatures only.
    this.left.fill(0); this.right.fill(0);
    this.leftSquare.fill(0); this.rightSquare.fill(0);
    this.voices.length = 0;
    this.time = this.lastL = this.lastR = this.previousL = this.previousR = 0;
    this.cacheCount = this.cacheOrigin = this.windowStart = 0;
    this.keyLow = this.keyHigh = this.fullLeftEnergy = this.stereoTime = -1;
    this.searchProbe = undefined;
  }


  configure(entries:{sound: ExactSound; amount:number}[]) {
    this.stereoTime=-1;
    const existing=new Map(this.refs.map(r=>[r.source.pcm16,r]));
    for(const voice of this.voices) if(!existing.has(voice.ref.source.pcm16))
      existing.set(voice.ref.source.pcm16,voice.ref);
    const unique=new Map<string,(typeof entries)[number]>();
    for(const entry of entries) {
      const stored=unique.get(entry.sound.pcm16);
      if(!stored || stored.amount<entry.amount) unique.set(entry.sound.pcm16,entry);
    }
    for(const [key,ref] of existing) if(!unique.has(key)) ref.setAmount(0,this.time);
    this.refs = Array.from(unique.values(),e => {
      const ref=existing.get(e.sound.pcm16) ?? new Signature(e.sound,e.amount,this.rate);
      ref.setAmount(e.amount,this.time);
      return ref;
    }).filter(s => s.probes.length);
  }

  push(left: number, right: number) {
    const pos=this.time & this.wrap, next=pos+this.wrap+1;
    this.left[next] = this.left[pos] = left - 1.8*this.lastL + .81*this.previousL;
    this.right[next] = this.right[pos] = right - 1.8*this.lastR + .81*this.previousR;
    this.leftSquare[next]=this.leftSquare[pos]=this.left[pos]*this.left[pos];
    this.rightSquare[next]=this.rightSquare[pos]=this.right[pos]*this.right[pos];
    this.previousL=this.lastL; this.previousR=this.lastR;
    this.lastL = left; this.lastR = right;
    ++this.time;
    if (this.time % this.block !== 0) return;
    this.cacheCount=0;
    this.cacheOrigin=Math.max(0,this.time-Math.max(32,Math.round(this.rate*.024))-this.block);
    for(let i=this.voices.length-1; i>=0; --i) {
      const v=this.voices[i];
      if(v.start+v.ref.pcm.length+2*this.delay<this.time || v.ref.amount(this.time)<=0) this.voices.splice(i,1);
    }
    for (const ref of this.refs) this.search(ref);
    for (const voice of this.voices) this.extend(voice);
  }

  private search(ref: Signature) {
    let best = 0, bestStart = 0, left = 0, right = 0, weight = 0, phase = 0;
    for (const probe of ref.probes) {
      this.searchProbe=probe;
      const long=probe.length>ref.prefix, end=this.time-probe.length-probe.offset;
      this.windowStart=Math.max(0,end-this.block+1)+probe.offset;
      this.keyLow=this.keyHigh=-1;
      const offsets=probe.anchorOffsets, weights=probe.anchorWeights;
      const L=this.left,R=this.right,LL=this.leftSquare,RR=this.rightSquare;
      const threshold=(long ? .20 : .48)*probe.energy;
      for (let start = Math.max(0,end-this.block+1); start <= end; ++start) {
        let crossL=0,crossR=0,energyL=0,energyR=0;
        const origin=(start+probe.offset)&this.wrap;
        for(let j=0;j<offsets.length;++j) {
          const p=origin+offsets[j], x=weights[j];
          crossL+=x*L[p]; crossR+=x*R[p]; energyL+=LL[p]; energyR+=RR[p];
        }
        if (Math.max(crossL*crossL/(energyL+1e-18),crossR*crossR/(energyR+1e-18)) < threshold) continue;
        const to=probe.offset+probe.length;
        this.prepareWindow(ref,start);
        this.fullLeftEnergy=-1;
        let quality = this.fit(ref,start,probe.offset,to,true);
        if (quality < (long ? .16 : .58)) continue;
        {
          let shift=0;
          if(quality<.997) {
            for(const offset of [-.5,-.25,.25,.5]) {
              const q=this.fit(ref,start,probe.offset,to,true,offset);
              if(q>quality+.002) { quality=q; shift=offset; }
            }
            if(shift && quality>.80) {
              for(const step of [.08,.025]) {
                const center=shift;
                for(const offset of [center-step,center+step]) {
                  const q=this.fit(ref,start,probe.offset,to,true,offset);
                  if(q>quality+.0001) { quality=q; shift=offset; }
                }
              }
            }
            this.fit(ref,start,probe.offset,to,true,shift);
          }
          const support=quality*(this.fitL**2+this.fitR**2)*this.fitWeight;
          if(support<=best) continue;
          // A single edit or click can resemble one edge of a recording.
          // Two disjoint pieces must support the same polarity and level.
          const gL=this.fitL,gR=this.fitR, w=this.fitWeight, seL=this.uncertaintyL, seR=this.uncertaintyR;
          const consistent=(observed:number,gain:number) =>
            observed*gain>0 && Math.abs(observed-gain)<.65*Math.abs(gain);
          const q1=this.fit(ref,start,probe.offset,probe.split,true,shift);
          const l1=consistent(this.fitL,gL), r1=consistent(this.fitR,gR);
          const q2=this.fit(ref,start,probe.split,to,true,shift);
          if(Math.min(q1,q2)<(long ? .045 : .18) ||
            !((l1 && consistent(this.fitL,gL)) || (r1 && consistent(this.fitR,gR)))) continue;
          best=support; bestStart=start; weight=w; phase=shift;
          left=Math.abs(gL)>3.5*seL ? Math.max(-1,Math.min(1,gL)) : 0;
          right=Math.abs(gR)>3.5*seR ? Math.max(-1,Math.min(1,gR)) : 0;
        }
      }
    }
    if (!best || this.voices.length >= 48) return;
    const rival=this.voices.findIndex(v=>v.ref===ref && Math.abs(v.start-bestStart)<this.rate*.017);
    if(rival>=0) {
      const previous=this.voices[rival];
      if(Math.abs(previous.start-bestStart)<=1) {
        if(best>previous.support && previous.start===bestStart) {
          const frac=weight/(previous.weight+weight);
          previous.scaleL+=frac*(left-previous.scaleL); previous.scaleR+=frac*(right-previous.scaleR);
          previous.support=best;
          this.cacheCount=0;
        }
        return;
      }
      if(best<2*previous.support) return;
      this.voices.splice(rival,1);
      this.cacheCount=0;
    }
    const initial=Math.max(1,Math.floor((this.time-bestStart)/ref.prefix));
    this.voices.push({ref,start:bestStart,gainsL:Array(initial).fill(left),gainsR:Array(initial).fill(right),
      phase:Array(initial).fill(phase),scaleL:left,scaleR:right,weight,support:best,absentL:0,absentR:0});
  }

  private prepareWindow(ref:Signature,start:number) {
    // All probes in this update end at the same sample. Their different
    // lengths therefore cover suffixes of one shared input interval.
    // A near-aligned voice of the same sound is the only start-dependent
    // exclusion. The two masks describe the exact set of up to 48 voices.
    let low=0,high=0;
    let end=this.time;
    for(let j=0;j<this.voices.length;j++) {
      const v=this.voices[j];
      if(v.start>=end || v.start+v.ref.white.length<=this.cacheOrigin ||
          (v.ref===ref && Math.abs(start-v.start)<this.rate*.017)) continue;
      if(j<32) low|=1<<j;
      else high|=1<<(j-32);
    }
    if(low===this.keyLow && high===this.keyHigh) return;
    this.keyLow=low; this.keyHigh=high;
    if(!(low||high)) return;
    let c=0;
    while(c<this.cacheCount && (this.cachedWindows[c].lo!==low || this.cachedWindows[c].hi!==high)) c++;
    // Bound scratch for pathological input with many competing alignments.
    // Evicting a scratch window changes only the amount of recomputation.
    if (c===16) {
      c=15;
      this.cachedWindows[c].lo=low;
      this.cachedWindows[c].hi=high;
      this.cachedWindows[c].validFrom=end;
    }
    if(!this.cachedWindows[c]) {
      const size=this.wrap+1;
      this.cachedWindows[c]={lo:0,hi:0,validFrom:0,left:new Float64Array(size),right:new Float64Array(size)};
    }
    const window=this.cachedWindows[c];
    if(c===this.cacheCount) {
      window.lo=low; window.hi=high; window.validFrom=end; this.cacheCount++;
    }
    this.residualLeft=window.left; this.residualRight=window.right;
    if(window.validFrom<=this.windowStart) return;
    // Only fill the as-yet-unseen prefix. Apply voice subtractions in their
    // original order in double precision, exactly as a per-sample fit does.
    end=window.validFrom; window.validFrom=this.windowStart;
    const base=this.windowStart & this.wrap;
    const L=this.residualLeft, R=this.residualRight;
    const begin=this.windowStart-this.cacheOrigin, count=end-this.windowStart;
    L.set(this.left.subarray(base,base+count),begin);
    R.set(this.right.subarray(base,base+count),begin);
    for(let j=0;j<this.voices.length;j++) {
      if(!((j<32 ? low : high) & (1<<(j&31)))) continue;
      const v=this.voices[j], w=v.ref.white, prefix=v.ref.prefix;
      const begin=Math.max(this.windowStart,v.start), stop=Math.min(end,v.start+w.length);
      let t=begin;
      while(t<stop) {
        const at=t-v.start;
        const block=Math.floor(at/prefix);
        const shift=v.phase[Math.min(v.phase.length-1,block)];
        const chunkStop=Math.min(stop,v.start+(block+1)*prefix);
        const sourceArray=shift ? v.ref.shiftedWhite(block,shift) : w;
        const sourceOrigin=shift ? v.start+block*prefix : v.start;
        for(;t<chunkStop;++t) {
          const source=sourceArray[t-sourceOrigin];
          L[t-this.cacheOrigin]-=v.scaleL*source;
          R[t-this.cacheOrigin]-=v.scaleR*source;
        }
      }
    }
  }

  private fit(ref: Signature,start: number,from: number,to: number,excludePlaying=false,shift=0) {
    let template=0,el=0,er=0,cl=0,cr=0;
    const residual=excludePlaying && !!(this.keyLow||this.keyHigh);
    const left=residual ? this.residualLeft : this.left;
    const right=residual ? this.residualRight : this.right;
    let p0=residual ? start+from-this.cacheOrigin : (start+from)&this.wrap;
    if(excludePlaying) {
      const probe=this.searchProbe!;
      let pre=probe.variants.get(shift);
      if(!pre) {
        // Search tests a finite grid of shifts. Precompute each template
        // and its full/half energies using the original summation order.
        const values=new Float64Array(probe.length);
        let total=0,before=0,after=0;
        for(let j=0;j<probe.length;++j) {
          const k=probe.offset+j,x=shift ? sampleAt(ref.white,k+shift) : ref.white[k];
          values[j]=x; const power=x*x; total+=power;
          if(k<probe.split) before+=power; else after+=power;
        }
        pre={values,total,before,after}; probe.variants.set(shift,pre);
      }
      const x=pre.values;
      const begin=from-probe.offset,end=to-probe.offset, full=begin===0 && end===probe.length;
      template=full ? pre.total : begin===0 ? pre.before : pre.after;
      if(full && this.fullLeftEnergy>=0) {
        el=this.fullLeftEnergy; er=this.fullRightEnergy;
        for(let k=begin;k<end;++k,++p0) { const a=x[k]; cl+=left[p0]*a; cr+=right[p0]*a; }
      } else {
        for(let k=begin;k<end;++k,++p0) {
          const a=x[k],l=left[p0],r=right[p0];
          el+=l*l; er+=r*r; cl+=l*a; cr+=r*a;
        }
        if(full) {this.fullLeftEnergy=el;this.fullRightEnergy=er;}
      }
    } else {
      for (let k=from;k<to;++k,++p0) {
        const x=shift ? sampleAt(ref.white,k+shift) : ref.white[k];
        const l=left[p0],r=right[p0];
        template+=x*x; el+=l*l; er+=r*r; cl+=l*x; cr+=r*x;
      }
    }
    const p=Math.max(template,1e-16);
    this.fitL=cl/p; this.fitR=cr/p;
    this.fitWeight=p;
    this.uncertaintyL=Math.sqrt(Math.max(0,el-cl*this.fitL)/Math.max(1,to-from-1)/p);
    this.uncertaintyR=Math.sqrt(Math.max(0,er-cr*this.fitR)/Math.max(1,to-from-1)/p);
    return Math.max(cl*cl/(p*el+1e-18),cr*cr/(p*er+1e-18));
  }

  private extend(v: Voice) {
    // Confirm level and continued presence every prefix. A cropped or changed
    // source must not cause the full reference tail to be synthesized.
    const width = v.ref.prefix;
    while (v.gainsL.length * width < v.ref.pcm.length) {
      const from=v.gainsL.length*width, to=Math.min(v.ref.pcm.length,from+width);
      if (v.start+to > this.time) break;
      let shift=v.phase[v.phase.length-1], score=this.fit(v.ref,v.start,from,to,false,shift);
      if(score>.28 && score<.999 && to-from>=this.block) {
        const previous=shift;
        for(const offset of [-.10,.10]) {
          const next=previous+offset;
          const q=this.fit(v.ref,v.start,from,to,false,next);
          if(q>score+.002) { score=q; shift=next; }
        }
        this.fit(v.ref,v.start,from,to,false,shift);
      }
      // Fit a single playback gain while the measurements are consistent.
      // Near-silent tails provide weak level evidence; strong contradictory
      // observations (including a truncated file) suppress cancellation.
      const coherent=(prior:number,measured:number,se:number) =>
        Math.abs(measured-prior)<=Math.max(.08*Math.abs(prior),5*se) ||
        (measured*prior>0 && Math.abs(measured)>12*se && Math.abs(measured-prior)<.30*Math.abs(prior));
      const confidenceL=coherent(v.scaleL,this.fitL,this.uncertaintyL);
      const confidenceR=coherent(v.scaleR,this.fitR,this.uncertaintyR);
      // Pool repeated evidence of an absent tail. A single weak 4 ms window
      // need not amputate an otherwise consistent decay.
      const absence=(state:number,g:number,observed:number,se:number) => {
        const margin=(.5*g-observed)*Math.sign(g)/Math.max(1e-7,se);
        return Math.max(-4,Math.min(10,.8*state+Math.max(-4,Math.min(5,margin))));
      };
      v.absentL=absence(v.absentL,v.scaleL,this.fitL,this.uncertaintyL);
      v.absentR=absence(v.absentR,v.scaleR,this.fitR,this.uncertaintyR);
      const fraction=this.fitWeight/(v.weight+this.fitWeight);
      if(confidenceL) v.scaleL+=fraction*(this.fitL-v.scaleL);
      if(confidenceR) v.scaleR+=fraction*(this.fitR-v.scaleR);
      if(confidenceL || confidenceR) v.weight+=this.fitWeight;
      v.gainsL.push(confidenceL && v.absentL<4 ? v.scaleL : 0);
      v.gainsR.push(confidenceR && v.absentR<4 ? v.scaleR : 0);
      v.phase.push(shift);
    }
  }

  /** Position counted backwards from the next incoming sample. */
  estimate(age: number, right: boolean) {
    // The renderer asks for left and right at the same instant, including
    // its historical FFT inputs. Compute the shared source interpolation once.
    if(right && this.stereoTime===this.time && this.stereoAge===age) return this.stereoRight;
    let sumL=0,sumR=0;
    for (const v of this.voices) {
      const i=this.time-age-v.start;
      if (i<0 || i>=v.ref.pcm.length) continue;
      const block=Math.floor(i/v.ref.prefix);
      const chunk=Math.min(v.phase.length-1,block);
      const s=sampleAt(v.ref.pcm,i+v.phase[chunk]), amount=v.ref.amount(this.time);
      sumL+=amount*v.gainsL[chunk]*s;
      sumR+=amount*v.gainsR[chunk]*s;
    }
    this.stereoTime=this.time; this.stereoAge=age; this.stereoRight=sumR;
    return right ? sumR : sumL;
  }
}
