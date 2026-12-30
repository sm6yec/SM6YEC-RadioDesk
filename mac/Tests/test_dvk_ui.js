const fs = require('fs'), vm = require('vm'), assert = require('assert');
const elements = new Map(), events={};
const byId = id => {
  if (!elements.has(id)) {
    const element={disabled:true,value:'',attrs:{},listeners:{},disabledWrites:0,textWrites:0,pressedWrites:0,
      addEventListener(event,fn){this.listeners[event]=fn;},
      getAttribute(key){return this.attrs[key];},setAttribute(key,value){if(key==='aria-pressed')this.pressedWrites++;this.attrs[key]=value;}};
    let disabled=true, text=id.startsWith('dsp-')?id.slice(4).toUpperCase():'';
    Object.defineProperty(element,'disabled',{get:()=>disabled,set:value=>{disabled=value;element.disabledWrites++;}});
    Object.defineProperty(element,'textContent',{get:()=>text,set:value=>{text=value;element.textWrites++;}});
    elements.set(id,element);
  }
  return elements.get(id);
};
let requests=[], pending=[];
const storage={};
byId("radio-tools-panel").open=true;
const target={id:0,letter:'A',owner:'0x123',mode:'USB'};
const slice=byId('slice');slice.value='0';
const context=vm.createContext({window:{},byId, quitting:false, connectedHost:'radio',radioGeneration:0,radioSlices:[target],slice,
  post:async (path,payload)=>{requests.push({path,...payload});return await new Promise((resolve,reject)=>pending.push({resolve,reject}));},
  localStorage:{getItem:key=>storage[key]??null,setItem:(key,value)=>storage[key]=value},
  document:{addEventListener:(event,fn)=>events[event]=fn}, setTimeout:()=>1,clearTimeout(){},setInterval:()=>1,clearInterval(){}});
const source=fs.readFileSync(require('path').join(__dirname,'../SM6YEC RadioDesk 2.1.app/Contents/Resources/app.js'),'utf8');
vm.runInContext(source.slice(source.indexOf('// Radio DVK:')),context);
const invoke=(action,id)=>vm.runInContext(`refreshDvk(${JSON.stringify(action)}, ${id??'undefined'})`,context);
const dsp=control=>vm.runInContext(`refreshDsp(${control?JSON.stringify(control):''})`,context);
const state=status=>({state:{status,enabled:'1'},slots:{1:{duration:'1000',name:'CQ'},2:{duration:'0'},6:{duration:'2000',name:'Six'},12:{duration:'3000',name:'Twelve'}}});
const keys=['nb','nr','anf','nrf','nrl','nrs','rnn','anfl','anft'];
const controls=Object.fromEntries(keys.map(key=>[key,false]));
const result=values=>({slice:target,controls:{...controls,...values}});
const tick=()=>new Promise(setImmediate);
(async()=>{
  let first=invoke('status');pending.shift().resolve(state('idle'));await first;
  assert.equal(byId('dvk-1').disabled,false);assert.equal(byId('dvk-2').disabled,true);
  assert.equal(byId('dvk-12').textContent,'▶ DVK12');assert.equal(byId('dvk-12').disabled,false);assert.equal(byId('dvk-11').disabled,true);
  const play=invoke('play',12);assert.equal(byId('dvk-12').disabled,true);assert.equal(requests.at(-1).id,12);
  await invoke('play',1);assert.equal(requests.length,2);
  await invoke('stop');pending.shift().resolve(state('starting'));await play;
  assert.equal(requests.at(-1).action,'stop');pending.shift().resolve(state('idle'));await tick();
  assert.equal(byId('dvk-6').disabled,false);

  let read=dsp();pending.shift().resolve(result());await read;
  for(const key of keys){assert.equal(byId(`dsp-${key}`).textContent,key.toUpperCase());assert.equal(byId(`dsp-${key}`).disabled,false);}
  const nb=byId('dsp-nb'),nr=byId('dsp-nr');
  const before={disabled:nb.disabledWrites,text:nb.textWrites,pressed:nb.pressedWrites};
  read=dsp();const oldRead=pending.shift();
  assert.equal(nb.disabled,false);assert.equal(nb.disabledWrites,before.disabled);
  const on=dsp('nb');const onReply=pending.shift();
  assert.equal(requests.at(-1).action,'set');assert.equal(requests.at(-1).enabled,true);
  assert.equal(nb.disabled,true);assert.equal(nr.disabled,false);
  onReply.resolve(result({nb:true}));await on;
  assert.equal(nb.disabled,false);assert.equal(nb.attrs['aria-pressed'],'true');
  oldRead.resolve(result({nb:false}));await read;
  assert.equal(nb.attrs['aria-pressed'],'true');
  const off=dsp('nb');assert.equal(requests.at(-1).enabled,false);
  pending.shift().resolve(result({nb:false}));await off;
  assert.equal(nb.attrs['aria-pressed'],'false');assert.equal(nb.disabled,false);
  assert.equal(nb.textWrites,before.text);
  const count=nb.disabledWrites,pressed=nb.pressedWrites;
  for(let i=0;i<4;i++){const polling=dsp();pending.shift().resolve(result());await polling;}
  assert.equal(nb.disabledWrites,count);assert.equal(nb.pressedWrites,pressed);
  assert.equal(nb.textWrites,before.text);
  const failed=dsp('nr');pending.shift().reject(new Error('Radio rejected filter'));await failed;
  assert.equal(nb.disabled,false);assert.equal(nr.disabled,false);
  const errorText=byId('dsp-status').textContent;
  const normal=dsp();pending.shift().resolve(result());await normal;
  assert.equal(byId('dsp-status').textContent,errorText);
  assert.equal(byId('dsp-status').hidden,false);
  const retry=dsp('nr');pending.shift().resolve(result({nr:true}));await retry;
  assert.equal(nr.attrs['aria-pressed'],'true');
  assert.equal(byId('dsp-status').hidden,true);
  assert.equal(byId('dsp-status').textContent,'');
  const panel=byId('radio-tools-panel');panel.open=false;panel.listeners.toggle();
  assert.equal(storage['spotter-radio-panel-open'],'false');
  panel.open=true;panel.listeners.toggle();assert.equal(storage['spotter-radio-panel-open'],'true');
  const beforeFKeys=requests.length;
  for(const key of ['F1','F6']) events.keydown({key,preventDefault(){},target:{closest:()=>false}});
  assert.equal(requests.length,beforeFKeys);
  events.keydown({key:'Escape',preventDefault(){}});
  assert.equal(requests.at(-1).path,'/api/dvk');assert.equal(requests.at(-1).action,'stop');
  pending.shift().resolve(state('idle'));await tick();
  const old=invoke('status');context.radioGeneration++;context.connectedHost='new-radio';
  byId('dvk-1').disabled=true;pending.shift().resolve(state('idle'));await old;
  assert.equal(byId('dvk-1').disabled,true);
  context.window.SpotterLayout={stationControls:false};
  const beforeStandalone=requests.length;await invoke('status');await invoke('play',1);await dsp();
  assert.equal(requests.length,beforeStandalone);
  const stopStandalone=invoke('stop');assert.equal(requests.at(-1).action,'stop');pending.shift().resolve(state('idle'));await stopStandalone;
  console.log('UI passed: nine named filter buttons; no status polling blink or missed click; explicit ON then OFF; stale status cannot undo a click; errors preserve controls; DVK12 and Esc regression checks.');
})().catch(e=>{console.error(e);process.exitCode=1;});
