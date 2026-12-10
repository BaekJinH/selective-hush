// Experimental repeat estimator. The caller blends its estimate with the primary
// estimator: primary + weight*(repeated-primary). Samples refer to the delayed dry clock.
interface Event { at: number; confidence: number; }
interface Match { at: number; rho: number; gain: number; }

function smooth(x: number, low: number, high: number): number {
  const u=Math.min(1,Math.max(0,(x-low)/(high-low)));
  return u*u*(3-2*u);
}

export class RepeatedGunshot {
  weight=0;
  left=0;
  right=0;
  matches=0;
  private readonly l:Float32Array;
  private readonly r:Float32Array;
  private readonly wrap:number;
  private readonly hop:number;
  private readonly measure:number;
  private readonly radius:number;
  private readonly stride:number;
  private readonly check:number;
  private readonly cooldown:number;
  private readonly maxAge:number;
  private readonly tail:number;
  private readonly ramp:number;
  private tick=0;
  private power=0;
  private baseline=0;
  private previousPower=0;
  private lastOnset=-1e9;
  private pending:Event|undefined;
  private history:Event[]=[];
  private refs:Match[]=[];
  private origin=-1e9;
  private targetWeight=0;
  private trackAt=-1e9;
  private period=0;
  private trackChannel:Float32Array|undefined;

  constructor(rate:number,private readonly latency:number) {
    const cap=2**Math.ceil(Math.log2(rate*2.4));
    this.l=new Float32Array(cap);this.r=new Float32Array(cap);this.wrap=cap-1;
    this.hop=Math.max(1,Math.round(rate*.002));
    this.check=Math.max(1,Math.round(rate*.003));
    this.measure=Math.round(rate*.012);
    this.radius=Math.round(rate*.005);
    this.stride=Math.max(1,Math.round(rate/9000));
    this.cooldown=Math.round(rate*.035);this.maxAge=Math.round(rate*1.8);
    this.tail=Math.round(rate*.165);this.ramp=-Math.expm1(-1/(rate*.0018));
  }

  private compare(at:number, previous:number, channel:Float32Array):Match {
    let best=-1, lag=0, gain=1;
    const s=this.stride, mask=this.wrap, n=this.measure;
    for(let d=-this.radius;d<=this.radius;d++) {
      let xy=0,xx=0,yy=0;
      for(let i=0;i<n;i+=s) {
        const a=at+i,b=previous+d+i;
        const x=channel[a&mask]-.65*channel[(a-s)&mask];
        const y=channel[b&mask]-.65*channel[(b-s)&mask];
        xy+=x*y;xx+=x*x;yy+=y*y;
      }
      const rho=xy/Math.sqrt(xx*yy+1e-16);
      if(rho>best){best=rho;lag=d;gain=xy/(yy+1e-16);}
    }
    return {at:previous+lag,rho:best,gain};
  }

  private recognize(cur:Event):void {
    const candidates:Match[]=[];
    let el=0,er=0;
    for(let i=0;i<this.measure;i+=this.stride) {
      el+=this.l[(cur.at+i)&this.wrap]**2;er+=this.r[(cur.at+i)&this.wrap]**2;
    }
    const channel = el>=er ? this.l : this.r;
    // Exclude a repeated note or voiced vowel whose 12 ms signature also
    // strongly matches a displaced copy within that very same onset.
    for(let lag=this.hop*.5|0;lag<=this.radius*1.35;lag+=Math.max(1,this.stride)) {
      let xx=0,yy=0,xy=0;
      for(let i=lag;i<this.measure;i+=this.stride) {
        const x=channel[(cur.at+i)&this.wrap],y=channel[(cur.at+i-lag)&this.wrap];
        xx+=x*x; yy+=y*y; xy+=x*y;
      }
      if(xx>1e-9 && yy>1e-9 && Math.abs(xy)>.91*Math.sqrt(xx*yy)) return;
    }
    let corroborated=cur.confidence>=.65;
    for(let j=this.history.length-1;j>=0 && j>=this.history.length-7;j--) {
      const p=this.history[j];
      if(cur.at-p.at>this.maxAge) break;
      const m=this.compare(cur.at,p.at,channel);
      if(m.rho>=.68 && m.gain>=.25 && m.gain<=4) {
        candidates.push(m);corroborated ||= p.confidence>=.65;
      }
    }
    const latest=candidates[0];
    if(corroborated && latest && latest.rho>=.74) {
      const gap=cur.at-latest.at;
      if(gap>=this.cooldown && gap<=this.cooldown*11) {
        this.period=gap;this.trackAt=cur.at;this.trackChannel=channel;
      }
    }
    if(corroborated && candidates.length>=2 && candidates.some(m=>m.rho>=.77)) {
      this.refs=candidates.sort((a,b)=>b.rho-a.rho).slice(0,3);
      this.origin=cur.at;
      this.matches++;
    }
    this.history.push(cur);
    if(this.history.length>14) this.history.shift();
  }

  private template(channel:Float32Array, offset:number):number {
    const refs=this.refs, mask=this.wrap;
    const a=channel[(refs[0].at+offset)&mask]*refs[0].gain;
    const b=channel[(refs[1].at+offset)&mask]*refs[1].gain;
    if(refs.length===2) return (a+b)*.5;
    const c=channel[(refs[2].at+offset)&mask]*refs[2].gain;
    return Math.max(Math.min(a,b),Math.min(c,Math.max(a,b)));
  }

  private agreement(start:number):number {
    let xx=0,yy=0,xy=0;
    for(let i=0;i<this.check;i+=this.stride) {
      const off=start+i-this.origin, k=(start+i)&this.wrap;
      const a=this.template(this.l,off), b=this.template(this.r,off);
      const l=this.l[k],r=this.r[k];
      xy+=a*l+b*r;xx+=l*l+r*r;yy+=a*a+b*b;
    }
    return smooth(xy/Math.sqrt(xx*yy+1e-16),.48,.86)*smooth(yy/(xx+1e-16),.04,.38);
  }

  /** confidence is the latest causal learned model output, before its soft gate. */
  step(left:number,right:number,confidence:number):void {
    const t=this.tick, k=t&this.wrap;
    this.l[k]=left;this.r[k]=right;this.power+=.5*(left*left+right*right);
    if(this.pending) this.pending.confidence=Math.max(this.pending.confidence,confidence);
    const recent=this.history[this.history.length-1];
    if(recent && t-recent.at<this.cooldown*1.7) recent.confidence=Math.max(recent.confidence,confidence);
    if((t+1)%this.hop===0) {
      const p=this.power/this.hop;
      if(!this.pending && t-this.lastOnset>=this.cooldown && p>2e-6 &&
         p>2.5*this.baseline && p>1.5*this.previousPower) {
        this.lastOnset=t-this.hop+1;
        this.pending={at:this.lastOnset,confidence};
      }
      this.previousPower=p;
      this.baseline+=.065*(p-this.baseline);
      this.power=0;
    }
    if(this.pending && t-this.pending.at>=this.measure) {
      this.recognize(this.pending);this.pending=undefined;
    }
    if(!this.pending && this.trackChannel && t%this.check===0 && t-this.lastOnset>this.cooldown+this.measure) {
      const window=t-this.measure, age=window-this.trackAt, cycle=Math.round(age/this.period);
      if(cycle>=1 && cycle<=4 && Math.abs(age-cycle*this.period)<.35*this.period) {
        const hit=this.compare(window,this.trackAt,this.trackChannel);
        if(hit.rho>=.74 && hit.gain>=.25 && hit.gain<=4) {
          const aligned=window-(hit.at-this.trackAt);
          // If aligning required later samples, wait for them to enter the ring.
          if(aligned+this.measure<=t) {
            this.lastOnset=aligned;this.recognize({at:aligned,confidence});
          }
        }
      }
    }
    const emitted=t-this.latency, offset=emitted-this.origin;
    if(this.refs.length>=2 && offset>=0 && offset<this.tail) {
      if(t%this.check===0) this.targetWeight=this.agreement(emitted);
      this.weight+=this.ramp*(this.targetWeight-this.weight);
      this.left=this.template(this.l,offset);this.right=this.template(this.r,offset);
    } else {
      this.targetWeight=0;this.weight=0;this.left=0;this.right=0;
    }
    this.tick++;
  }
}
