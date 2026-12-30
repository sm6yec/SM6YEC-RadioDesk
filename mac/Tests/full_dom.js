const {JSDOM, VirtualConsole}=require('jsdom');
const assert=require('assert');
const errors=[];const logs=new VirtualConsole();logs.on('jsdomError',e=>{if(!e.message.includes('CSS'))errors.push(String(e));});
const wait=async(fn,ms=8000)=>{const end=Date.now()+ms;while(Date.now()<end){if(fn())return;await new Promise(r=>setTimeout(r,25));}throw new Error('DOM test timed out');};
(async()=>{
const dom=await JSDOM.fromURL(process.env.RADIODESK_TEST_URL,{resources:'usable',runScripts:'dangerously',pretendToBeVisual:true,virtualConsole:logs,beforeParse(w){
 w.fetch=(url,options={})=>fetch(new URL(url,process.env.RADIODESK_TEST_URL),{...options,headers:{...(options.headers||{}),...(options.method==='POST'?{Origin:process.env.RADIODESK_TEST_URL}:{})}});
 w.localStorage.setItem('radioDeskSpotLimit','50');
 w.HTMLCanvasElement.prototype.getContext=()=>null; // jsdom has no pixel renderer
 w.ResizeObserver=class{observe(){}unobserve(){}disconnect(){}};
 w.matchMedia=()=>({matches:false,addEventListener(){},removeEventListener(){}});
 w.scrollTo=()=>{};w.HTMLElement.prototype.scrollIntoView=()=>{};
 w.CSS={escape:s=>s};w.AbortController=AbortController;
 w.addEventListener('error',e=>errors.push(String(e.error)));
}});
const w=dom.window,d=w.document,el=id=>d.getElementById(id);
async function waitRadioCount(expected) {
  const end=Date.now()+12000;
  while (Date.now()<end) {
    const reply=await fetch(new URL('/api/test-radio-state',process.env.RADIODESK_TEST_URL));
    const state=await reply.json();
    if (state.count===expected) return;
    await new Promise(resolve=>setTimeout(resolve,25));
  }
  throw new Error('Radio count did not reach '+expected);
}
assert.equal(el('panadapter-status').closest('.spot-summary'),el('count').parentElement);
assert.equal(el('panadapter-status').hidden,true);
assert.ok(d.querySelector('footer').textContent.includes('v2.1 · build 81'));

await wait(()=>d.querySelectorAll('#rows tr').length>0);
assert.equal(el('panadapter-limit'),null);
assert.equal(el('spot-age').value,'1800');
assert.deepEqual([...el('spot-age').options].map(x=>x.value),['900','1800','2700','3600']);
el('host').value='127.0.0.1';el('radio-form').dispatchEvent(new w.Event('submit',{bubbles:true,cancelable:true}));
await wait(()=>!el('panadapter').disabled);
el('panadapter').checked=true;el('panadapter').dispatchEvent(new w.Event('change',{bubbles:true}));
assert.equal(el('panadapter-status').textContent,'Sending spots…');
await wait(()=>el('panadapter-status').textContent==='Spots synced' && !el('panadapter-status').hidden,12000);
await waitRadioCount(120);
assert.equal(d.querySelectorAll('#rows tr').length,120); // raw feed has 121 reports, one duplicate
assert.ok(![...d.querySelectorAll('[data-spot]')].some(x=>x.dataset.spot==='POTA:0'));
el('spot-age').value='900';el('spot-age').dispatchEvent(new w.Event('change',{bubbles:true}));
await wait(()=>el('panadapter-status').textContent==='Spots synced' && !el('panadapter-status').hidden,12000);
await waitRadioCount(80);
assert.equal(d.querySelectorAll('#rows tr').length,80);
el('spot-age').value='2700';el('spot-age').dispatchEvent(new w.Event('change',{bubbles:true}));
await wait(()=>el('panadapter-status').textContent==='Spots synced' && !el('panadapter-status').hidden,12000);
await waitRadioCount(120);
assert.equal(d.querySelectorAll('#rows tr').length,120);
assert.equal(w.localStorage.getItem('radioDeskCommonSpotAge'),'2700');
el('layout-dx').click();await wait(()=>el('program').value==='DX');
await wait(()=>el('panadapter-status').textContent==='Spots synced' && !el('panadapter-status').hidden,12000);
await waitRadioCount(120);
el('panadapter').checked=false;el('panadapter').dispatchEvent(new w.Event('change',{bubbles:true}));
assert.equal(el('panadapter-status').hidden,true);
await waitRadioCount(0);
el('panadapter').checked=true;el('panadapter').dispatchEvent(new w.Event('change',{bubbles:true}));
await wait(()=>el('panadapter-status').textContent==='Spots synced' && !el('panadapter-status').hidden,12000);
await waitRadioCount(120);
el('layout-station-toggle').click();await wait(()=>w.SpotterLayout.stationControls===false);
assert.ok(el('spot-age'));assert.equal(el('spot-age').value,'2700');
assert.equal(el('panadapter-status').hidden,true);
await waitRadioCount(0);
el('layout-station-toggle').click();await wait(()=>w.SpotterLayout.stationControls===true);
await wait(()=>el('panadapter-status').textContent==='Spots synced' && !el('panadapter-status').hidden,12000);
await waitRadioCount(120);
assert.deepEqual(errors,[]);
el('panadapter').checked=false;el('panadapter').dispatchEvent(new w.Event('change',{bubbles:true}));
assert.equal(el('panadapter-status').hidden,true);
await waitRadioCount(0);
dom.window.close();console.log('PASS full HTML and JavaScript DOM integration against real HTTP/TCP simulator: connect, no count selector, common 15/30/45/60 minute age, 80/120 selection in both app/radio, duplicate replacement, small status beside count, Sending/Spots synced, no numeric radio counter, hidden when off, version/build metadata, view switch, disable cleanup, station controls off/on, no JS exceptions. Pixel rendering not covered by jsdom.');
})().catch(e=>{console.error(e,errors);process.exit(1);});
