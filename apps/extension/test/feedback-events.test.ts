import { describe, expect, it } from 'vitest';
import { BadgeHold, GainEnvelope, playbackTarget, ReductionJournal } from '../src/feedback-events';
import { defaults, idle, sanitize } from '../src/shared';
import type { GainTarget, Reason } from '@selective-hush/engine';

const gain = (reason:Reason, value:number, timeConstantMs=15):GainTarget => ({value,reason,timeConstantMs});
const dog = gain('rule:dog_bark',0.3);
const guard = gain('transient',0);
const pass = gain('pass',1,300);
const fault = gain('fault',0.2);

describe('captured tab event journal', () => {
  it('promotes a guard once and retains actual rule gain and first media time', () => {
    const status = idle(), journal = new ReductionJournal(status);
    journal.observe(guard,false,100);
    expect(status.guardCount).toBe(1);
    expect(status.counts).toEqual({});
    journal.markVideoTime(1,13.5);
    journal.observe(dog,false,200);
    journal.observe(dog,false,300);
    journal.markVideoTime(1,20);
    expect(status.events).toEqual([{id:1,at:100,reason:'rule:dog_bark',level:0.3,videoTimeSec:13.5}]);
    expect(status.counts).toEqual({dog_bark:1});
    expect(status.guardCount).toBe(0);
  });
  it('records distinct rule transitions and only the last five rows', () => {
    const status = idle(), journal = new ReductionJournal(status);
    journal.observe(dog,false,10);
    journal.observe(gain('rule:chewing',0),false,20);
    for (let i=0;i<6;i++) {
      journal.observe(pass,false,30+i);
      journal.observe(guard,false,40+i);
    }
    expect(status.counts).toEqual({dog_bark:1,chewing:1});
    expect(status.guardCount).toBe(6);
    expect(status.events.map(e=>e.id)).toEqual([8,7,6,5,4]);
    expect(status.events.every(e=>e.reason==='transient')).toBe(true);
  });
  it('ignores unity gain, bypass-only detections and safe-level interventions', () => {
    const status = idle(), journal = new ReductionJournal(status);
    journal.observe(gain('rule:siren',1),false,0);
    journal.observe(guard,true,20);
    journal.observe(dog,true,30);
    journal.observe(fault,true,40);
    expect(status.events).toEqual([]);
    expect(status.currentEvent).toBeNull();
    expect(status.bypassed).toBe(false);
    expect(status.last?.reason).toBe('fault');
    expect(playbackTarget(fault,true,true)).toBe(fault);
  });
  it('releasing comparison restores the latest rule without duplicating an ongoing event', () => {
    const status = idle(), journal = new ReductionJournal(status);
    journal.observe(dog,false,0);
    journal.observe(dog,true,50);
    expect(status.currentEvent).toBeNull();
    expect(status.bypassed).toBe(true);
    journal.observe(dog,false,350);
    expect(status.currentEvent?.id).toBe(1);
    journal.observe(dog,true,400);
    journal.observe(pass,true,500);
    const next=gain('rule:siren',0.12);
    journal.observe(next,true,600);
    expect(playbackTarget(next,true,true)).toEqual(gain('pass',1));
    journal.observe(next,false,700);
    expect(playbackTarget(next,false,true)).toEqual(gain('rule:siren',0.12));
    expect(status.counts).toEqual({dog_bark:1,siren:1});
    expect(status.currentEvent?.at).toBe(700);
  });
  it('keeps event IDs, counters and media times isolated by capture', () => {
    const first=idle(), next=idle();
    const a=new ReductionJournal(first), b=new ReductionJournal(next);
    a.observe(dog,false,10);
    b.observe(guard,false,20);
    b.markVideoTime(1,NaN);
    b.markVideoTime(2,3);
    expect(next.events[0].videoTimeSec).toBeUndefined();
    expect(first.guardCount).toBe(0);
    expect(next.counts).toEqual({});
  });
});

describe('toolbar badge and visual preference', () => {
  it('covers short hits for 400ms after painting and the entire audible release', () => {
    const status = {...idle(),active:true,sessionId:'session'};
    const b=new BadgeHold(), env=new GainEnvelope(), journal=new ReductionJournal(status);
    expect(env.retarget(dog,0,1000)).toBe(0);
    journal.observe(dog,false,1000);
    expect(b.update(status,1000).fresh).toBe(true);
    b.paintedAt(1008);
    journal.observe(pass,false,1050);
    status.recoveryUntil=env.retarget(pass,50,1050);
    expect(status.recoveryUntil).toBeGreaterThan(1800);
    expect(b.update(status,1410).visible).toBe(true);
    expect(b.update(status,status.recoveryUntil).visible).toBe(false);
    journal.observe(dog,false,2000);
    b.update(status,2000);
    journal.observe(dog,true,2010);
    expect(b.update(status,2399).remaining).toBe(1);
    expect(b.update(status,2400).visible).toBe(false);
  });
  it('fault and stop take precedence over amber persistence and clear separately', () => {
    const status={...idle(),active:true,sessionId:'session'};
    const b=new BadgeHold(), journal=new ReductionJournal(status);
    journal.observe(dog,false,1);
    b.update(status,1);
    journal.observe(fault,false,2);
    expect(b.update(status,2).visible).toBe(false);
    journal.observe(pass,false,3);
    status.recoveryUntil=750;
    expect(b.update(status,3).visible).toBe(false);
    journal.observe(guard,false,4);
    b.update(status,4);
    expect(b.update(idle(),5).visible).toBe(false);
  });
  it('defaults the page feedback on and migrates a saved explicit off', () => {
    expect(defaults().overlay).toBe(true);
    expect(sanitize({guard:false}).overlay).toBe(true);
    expect(sanitize({overlay:false}).overlay).toBe(false);
  });
});
