import { afterEach, expect, it, vi } from 'vitest';
import { idle } from '../src/shared';

class Channel<T=void> {
  listeners: Array<(value:T)=>void> = [];
  addListener(fn:(value:T)=>void) { this.listeners.push(fn); }
  emit(value:T) { for (const fn of this.listeners) fn(value); }
}
const popupUrl='chrome-extension://capture/popup.html';
const port = () => ({name:'hush-compare',sender:{url:popupUrl},onMessage:new Channel<object>(),onDisconnect:new Channel()});

afterEach(() => { vi.unstubAllGlobals(); vi.resetModules(); });
it('binds comparison to the active tab, releases on tab/window exit and popup disconnect, and rejects stale renewals', async () => {
  const connected=new Channel<ReturnType<typeof port>>(), activated=new Channel<object>(), focus=new Channel<number>();
  const calls:boolean[]=[];
  const events=new Channel<any>();
  vi.stubGlobal('chrome',{
    runtime:{getURL:(p:string)=>'chrome-extension://capture/'+p,
      ContextType:{OFFSCREEN_DOCUMENT:'offscreen'},getContexts:async()=>[{}],
      onConnect:connected,onMessage:events,sendMessage:async(m:any)=>{
        if (m.type==='compare') calls.push(m.held);
        return {ok:true,value:{...idle(),active:true}};
      }},
    action:{onClicked:new Channel()},
    tabs:{onRemoved:new Channel(),onActivated:activated,get:async()=>({active:true,windowId:12})},
    windows:{onFocusChanged:focus},
    storage:{onChanged:new Channel()},
  });
  await import('../src/sw');
  const a=port(),b=port();
  connected.emit(a);
  connected.emit(b);
  const flush=()=>new Promise(resolve=>setTimeout(resolve,0));
  const down={tabId:5,held:true}, up={tabId:5,held:false};
  a.onMessage.emit(down);
  b.onMessage.emit(down);
  await flush();
  expect(calls).toEqual([true,true]);
  a.onDisconnect.emit();
  await flush();
  expect(calls).toEqual([true,true]);
  activated.emit({tabId:8,windowId:12});
  await flush();
  expect(calls.at(-1)).toBe(false);
  const afterSwitch=calls.length;
  b.onMessage.emit(down);
  await flush();
  expect(calls).toHaveLength(afterSwitch);
  b.onMessage.emit(up);
  b.onMessage.emit(down);
  focus.emit(33);
  await flush();
  expect(calls.slice(-2)).toEqual([true,false]);
  b.onMessage.emit(up);
  b.onMessage.emit(down);
  b.onDisconnect.emit();
  await flush();
  expect(calls.slice(-2)).toEqual([true,false]);
  const prior=calls.length;
  const unknown=port();
  unknown.sender.url='https://example.invalid/';
  connected.emit(unknown);
  unknown.onMessage.emit(down);
  await flush();
  expect(calls).toHaveLength(prior);
});
