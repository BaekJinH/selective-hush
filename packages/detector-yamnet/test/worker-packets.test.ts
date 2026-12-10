import { describe, expect, it } from 'vitest';
import { WindowStream } from '../src/index';
import { WorkerPackets } from '../src/worker-packets';

describe('worker packet boundaries', () => {
  it('delivers exactly the same windows at the first available capture block', () => {
    const packets=new WorkerPackets(), direct=new WindowStream(), remote=new WindowStream();
    const audio=Float32Array.from({length:32_000}, (_,i)=>Math.sin(i/13));
    const reference=[], received=[];
    for(let i=0;i<audio.length;i+=160) {
      const block=audio.subarray(i,i+160), now=(i+block.length)/16;
      reference.push(...direct.push(block,now));
      packets.push(block,now,(chunk,end)=>{
        for(const window of remote.push(chunk,end)) {
          expect(now-window.tEndMs).toBe(5); // 975 ms becomes available at the 980 ms tap.
          received.push(window);
        }
        return true;
      });
    }
    expect(received).toEqual(reference);
  });
  it('discards a partial packet at a gap and realigns after a dropped packet', () => {
    const packets=new WorkerPackets(), stream=new WindowStream();
    packets.push(new Float32Array(320).fill(-1),20,()=>true);
    const ends:number[]=[];
    let first=true;
    for(let i=0;i<220;i++) {
      const now=1000+(i+1)*10;
      packets.push(new Float32Array(160).fill(1),now,(chunk,end)=>{
        expect(chunk[0]).toBe(1);
        if(first){first=false;return false;}
        for(const window of stream.push(chunk,end)){
          ends.push(window.tEndMs);
          expect(now-window.tEndMs).toBeLessThan(10);
        }
        return true;
      });
    }
    expect(ends[0]).toBe(2050); // 1000 + dropped 75 + new 975 ms window.
    expect(ends[1]-ends[0]).toBe(100);
  });
});
