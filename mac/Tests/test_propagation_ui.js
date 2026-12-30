const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const elements={};let timer,resolve,nextData,requests=0;
const byId=id=>elements[id]??={textContent:'',className:'',title:'',value:id==='prop-station-choice'?'auto':'',addEventListener(type,fn){this[type]=fn},replaceChildren(){},append(){}};
const recent=new Date().toISOString(),old=new Date(Date.now()-86400000).toISOString();
const bands=['80–40m','30–20m','17–15m','12–10m'];
function sample(){return {solar:{available:true,updated:recent,sfi:91,a:4,k:3,bands:bands.map(band=>({band,day:'Good',night:'Fair'}))},stations:[{code:'JR055',station:'Juliusruh',latitude:54.6,longitude:13.4,available:true,updated:recent,value:18.432,confidence:80}]}}
const context=vm.createContext({byId,quitting:false,Date,AbortSignal,window:{},localStorage:{getItem(){return JSON.stringify({grid:'JO67AJ',station:'auto'})},setItem(){}},document:{hidden:false,addEventListener(){},createElement(){return {}}},fetch(){requests++;return new Promise(r=>resolve=r)},setTimeout(fn,ms){timer={fn,ms};return 1},clearTimeout(){}});
vm.runInContext(fs.readFileSync(path.join(__dirname,'../SM6YEC RadioDesk 2.1.app/Contents/Resources/propagation-model.js'),'utf8'),context);
vm.runInContext(fs.readFileSync(path.join(__dirname,'../SM6YEC RadioDesk 2.1.app/Contents/Resources/propagation.js'),'utf8'),context);
const flush=()=>new Promise(r=>setImmediate(r));
async function deliver(data){resolve({ok:true,json:async()=>data});await flush()}
async function poll(data){timer.fn();await deliver(data)}
(async()=>{
assert.equal(requests,1);await deliver(sample());assert.equal(byId('prop-sfi').textContent,'91');assert.equal(byId('prop-muf').textContent,'18.4');assert.equal(byId('prop-0-day').className,'condition-good');assert.equal(byId('prop-k').className,'condition-fair');assert.equal(timer.ms,60000);
let data=sample();data.solar.bands[0].day='<img onerror>';await poll(data);assert.equal(byId('prop-0-day').textContent,'—');
data=sample();data.solar.updated=old;data.stations[0].updated=old;await poll(data);assert.equal(byId('prop-sfi').textContent,'—');assert.equal(byId('prop-muf').textContent,'—');assert.equal(byId('prop-1-night').textContent,'—');
data=sample();data.stations[0]={...data.stations[0],available:false,confidence:40,reason:'Low measurement confidence'};await poll(data);assert.equal(byId('prop-sfi').textContent,'91');assert.equal(byId('prop-muf').textContent,'—');assert.match(byId('prop-station-info').textContent,/No fresh/);
await poll({loading:true});assert.equal(timer.ms,3000);assert.equal(byId('prop-0-day').textContent,'—');
timer.fn();resolve({ok:false});await flush();assert.equal(byId('prop-sfi').textContent,'—');assert.match(byId('prop-status').textContent,/unavailable/);
context.quitting=true;const before=requests;timer.fn();assert.equal(requests,before);
console.log('Propagation UI passed: live indices/forecast, colors, MUF, stale/missing data, independent failures, safe labels, retry and quit.');
})().catch(e=>{console.error(e);process.exitCode=1});
