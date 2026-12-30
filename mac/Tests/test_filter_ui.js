const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const elements={};function element(id){return elements[id]??={disabled:false,hidden:true,value:'0',options:[{textContent:''}],events:{},addEventListener(n,fn){this.events[n]=fn},remove(i){this.options.splice(i,1)},add(o,i){this.options.splice(i,0,o)}}}
let pending,requests=0,timer;
const target={id:0,owner:'one',letter:'A',mhz:'14.2',mode:'USB',filterLow:'100',filterHigh:'2800'};
const context=vm.createContext({byId:element,slice:element('slice'),radioSlices:[target],connectedHost:'radio',radioGeneration:1,busy:false,quitting:false,draw(){},window:{},post(url,payload){assert.equal(url,'/api/filter-width');requests++;return new Promise((resolve,reject)=>pending={resolve,reject,payload})},setInterval(fn){timer=fn;return 1},clearInterval(){}});
vm.runInContext(fs.readFileSync(path.join(__dirname,'../SM6YEC RadioDesk 2.1.app/Contents/Resources/radio-filter.js'),'utf8'),context);
const select=element('radio-filter-width');
const change=width=>{select.value=String(width);return select.events.change()};
const update=(data,req={...target},gen=1)=>context.window.SpotterFilter.radioUpdate({rxSlice:0,rxFilter:data},req,context.connectedHost,gen);
(async()=>{
assert.equal(select.value,'2700');assert.equal(select.options.length,0);timer();assert.equal(requests,0);
const first=change(3300);assert.equal(select.disabled,true);await change(1800);assert.equal(requests,1);assert.equal(pending.payload.width,3300);assert.equal(pending.payload.slice.id,0);
pending.resolve({slice:{...target,filterHigh:'3400'}});await first;assert.equal(select.value,'3300');assert.equal(select.disabled,false);
update({mode:'USB',filterLow:'100',filterHigh:'2600'});assert.equal(select.value,'');assert.equal(select.options[0].textContent,'2.5 kHz');assert.equal(select.options.length,1);assert.equal(select.options[0].disabled,true);
update({mode:'FM'});assert.equal(select.disabled,true);update({mode:'USB'});assert.equal(select.disabled,false);
update({filterHigh:'3400'},{...target,owner:'other'});assert.equal(target.filterHigh,'2600');
update({filterHigh:'3400'},{...target},0);assert.equal(target.filterHigh,'2600');
const error=change(1800);pending.reject(new Error('Radio rejected filter'));await error;assert.equal(select.value,'');assert.equal(element('radio-filter-status').hidden,false);assert.equal(context.busy,false);
const stale=change(2400);context.radioGeneration=2;pending.resolve({slice:{...target,filterHigh:'2500'}});await stale;assert.equal(target.filterHigh,'2600');
context.connectedHost='';timer();assert.equal(select.disabled,true);assert.equal(select.value,'');
console.log('Filter UI passed: six preset handling, native/custom widths, selected slice, mode guard, busy/error and stale-reply handling.');
})().catch(e=>{console.error(e);process.exitCode=1});
