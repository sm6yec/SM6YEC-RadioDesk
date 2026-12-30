const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const elements={};
function element(id){return elements[id]??={disabled:false,hidden:true,value:'0',attrs:{},events:{},addEventListener(n,fn){this.events[n]=fn},getAttribute(n){return this.attrs[n]},setAttribute(n,v){this.attrs[n]=v}}}
let pending, requests=0,ready=0,timer;
const target={id:0,owner:'one',letter:'A',mhz:'14.039550',locked:false};
const context=vm.createContext({byId:element,slice:element('slice'),radioSlices:[target],connectedHost:'192.168.1.43',radioGeneration:1,busy:false,quitting:false,draw(){},window:{SpotterQso:{radioReady(){ready++}}},post(url,payload){requests++;assert.equal(url,'/api/band');return new Promise((resolve,reject)=>pending={resolve,reject,payload})},setInterval(fn){timer=fn;return 1},clearInterval(){}});
vm.runInContext(fs.readFileSync(path.join(__dirname,'../SM6YEC RadioDesk 2.1.app/Contents/Resources/radio-bands.js'),'utf8'),context);
const pressed=n=>element('radio-band-'+n).attrs['aria-pressed'];
const click=n=>element('radio-band-'+n).events.click();
(async()=>{
assert.equal(pressed(20),'true');timer();assert.equal(requests,0);
const first=click(40);assert.equal(context.busy,true);assert.equal(element('radio-band-20').disabled,true);await click(15);assert.equal(requests,1);
assert.equal(pending.payload.slice.id,0);pending.resolve({slice:{...target,mhz:'7.100000'}});await first;
assert.equal(pressed(40),'true');assert.equal(target.mhz,'7.100000');assert.equal(context.busy,false);assert.equal(ready,1);
const update=(data,req={...target},gen=1)=>context.window.SpotterBands.radioUpdate(data,req,context.connectedHost,gen);
update({rxSlice:0,rxMhz:'21.100000',txSlice:0,transmitting:false});assert.equal(pressed(15),'true');
update({rxSlice:0,rxMhz:'28.4'}, {...target,owner:'other'});assert.equal(pressed(15),'true');
update({rxSlice:0,rxMhz:'28.4'}, {...target},0);assert.equal(pressed(15),'true');
update({rxSlice:0,txSlice:0,transmitting:true});assert.equal(element('radio-band-20').disabled,true);await click(20);assert.equal(requests,1);
update({rxSlice:0,txSlice:1,transmitting:true});assert.equal(element('radio-band-20').disabled,false);
target.locked=true;timer();assert.equal(element('radio-band-20').disabled,true);target.locked=false;timer();
const failure=click(20);pending.reject(new Error('Radio rejected band'));await failure;assert.equal(element('radio-band-status').hidden,false);assert.equal(context.busy,false);assert.equal(pressed(15),'true');
const stale=click(40);context.radioGeneration=2;pending.resolve({slice:{...target,mhz:'7.1'}});await stale;assert.equal(target.mhz,'21.100000');
context.connectedHost='';timer();assert.equal(pressed(15),'false');assert.equal(element('radio-band-20').disabled,true);
console.log('Band UI checks passed: native state, selected slice, busy/lock/TX guards, errors, stale replies, and no polling commands.');
})().catch(e=>{console.error(e);process.exitCode=1});
