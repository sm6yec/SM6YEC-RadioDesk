const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const elements={};function element(id){return elements[id]??={disabled:false,hidden:true,value:'0',options:[{textContent:''}],events:{},addEventListener(n,fn){this.events[n]=fn},remove(i){this.options.splice(i,1)},add(o,i){this.options.splice(i,0,o)}}}
let pending,requests=0,timer,ready=0;
const target={id:0,owner:'one',letter:'A',mhz:'14.2',mode:'USB',filterLow:'100',filterHigh:'2800'};
const context=vm.createContext({byId:element,slice:element('slice'),radioSlices:[target],connectedHost:'radio',radioGeneration:1,busy:false,quitting:false,draw(){},window:{SpotterQso:{radioReady(){ready++}}},post(url,payload){assert.equal(url,'/api/mode');requests++;return new Promise((resolve,reject)=>pending={resolve,reject,payload})},setInterval(fn){timer=fn;return 1},clearInterval(){}});
vm.runInContext(fs.readFileSync(path.join(__dirname,'../SM6YEC RadioDesk 2.1.app/Contents/Resources/radio-mode.js'),'utf8'),context);
const select=element('radio-mode');
const change=mode=>{select.value=mode;return select.events.change()};
const update=(data,req={...target},gen=1,tx=false,txSlice=0)=>context.window.SpotterMode.radioUpdate({rxSlice:0,rxFilter:data,transmitting:tx,txSlice},req,context.connectedHost,gen);
(async()=>{
assert.equal(select.value,'USB');assert.equal(select.options.length,0);timer();assert.equal(requests,0);
const first=change('CW');assert.equal(select.disabled,true);await change('FM');assert.equal(requests,1);assert.equal(pending.payload.mode,'CW');assert.equal(pending.payload.slice.id,0);
pending.resolve({slice:{...target,mode:'CW',filterLow:'-200',filterHigh:'200'}});await first;assert.equal(select.value,'CW');assert.equal(select.disabled,false);assert.equal(ready,1);
update({mode:'SAM'});assert.equal(select.value,'');assert.equal(select.options[0].textContent,'SAM');
update({mode:'LSB'});assert.equal(select.value,'LSB');assert.equal(select.options.length,0);
update({mode:'FM'},{...target,owner:'other'});assert.equal(target.mode,'LSB');
update({mode:'FM'},{...target},0);assert.equal(target.mode,'LSB');
update({mode:'LSB'},{...target},1,true);assert.equal(select.disabled,true);await change('AM');assert.equal(requests,1);
update({mode:'LSB'},{...target},1,true,1);assert.equal(select.disabled,false);
const error=change('AM');pending.reject(new Error('Radio rejected mode'));await error;assert.equal(select.value,'LSB');assert.equal(element('radio-mode-status').hidden,false);assert.equal(context.busy,false);
const stale=change('DIGU');context.radioGeneration=2;pending.resolve({slice:{...target,mode:'DIGU'}});await stale;assert.equal(target.mode,'LSB');
context.connectedHost='';timer();assert.equal(select.disabled,true);assert.equal(select.value,'');
console.log('Mode UI passed: selected slice, native mode, no duplicate placeholder, QSO refresh, TX guard, errors and stale replies.');
})().catch(e=>{console.error(e);process.exitCode=1});
