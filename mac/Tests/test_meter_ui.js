const fs=require('fs'),vm=require('vm'),assert=require('assert'),path=require('path');
const elements=new Map(),calls=[],pending=[];let watch,clock=1000,cleared=false;
function byId(id){
 if(!id.startsWith('meter-') && id!=='radio-tools-panel')throw Error('Meter update touched controls: '+id);
 if(!elements.has(id))elements.set(id,{textContent:'',value:0,dataset:{},attrs:{},setAttribute(k,v){this.attrs[k]=v;}});
 return elements.get(id);
}
byId('radio-tools-panel').open=true;
const selected={id:0,owner:'x',letter:'A',mhz:'14.2'};
const receiver={value:'0'};
const context=vm.createContext({window:{},radioSlices:[selected],slice:receiver,byId,connectedHost:'radio',radioGeneration:0,quitting:false,
 Date:{now:()=>clock},setInterval:fn=>{watch=fn;return 1;},clearInterval:()=>{cleared=true;},
 post:async (endpoint,data)=>{calls.push({endpoint,data});return await new Promise((resolve,reject)=>pending.push({resolve,reject}));}});
vm.runInContext(fs.readFileSync(path.join(__dirname,'../SM6YEC RadioDesk 2.1.app/Contents/Resources/radio-meters.js'),'utf8'),context);
const tx={transmitting:true,meters:{signal:{value:-73,unit:'dBm',source:'LEVEL'},power:{value:100,unit:'W',source:'FWDPWR'},level:{value:-12,unit:'dBFS',source:'MICPEAK'},compression:{value:8,unit:'dB',source:'COMPPEAK'},swr:{value:1.5,unit:'ratio',source:'SWR'}}};
(async()=>{
 let read=watch();await watch();assert.equal(calls.length,1);pending.shift().resolve(tx);await read;
 assert.equal(byId('meter-power-value').textContent,'100 W');
 assert.equal(byId('meter-level-value').textContent,'-12.0 dBFS');
 assert.equal(byId('meter-compression-value').textContent,'8.0 dB');
 assert.equal(byId('meter-swr-value').textContent,'1.50:1');
 assert.equal(byId('meter-state').textContent,'TX');
 assert.equal(byId('meter-status').hidden,true);
 assert.equal(byId('meter-power-bar').value,100/120*100);
 read=watch();pending.shift().resolve({...tx,transmitting:false});await read;
 for(const key of ['power','level','compression','swr'])assert.equal(byId(`meter-${key}-value`).textContent,'—');
 assert.equal(byId('meter-state').textContent,'RX');
 read=watch();pending.shift().resolve(tx);await read;
 read=watch();clock+=2000;await watch();
 assert.equal(byId('meter-power-value').textContent,'—');
 context.radioGeneration++;context.connectedHost='new';pending.shift().resolve(tx);await read;
 assert.equal(byId('meter-power-value').textContent,'—');
 read=watch();pending.shift().reject(new Error('No UDP data'));await read;
 assert.equal(byId('meter-status').textContent,'No UDP data');
 read=watch();pending.shift().resolve({...tx,meters:{...tx.meters,level:{value:-5,unit:'dBFS'},swr:{value:2.6,unit:'ratio'}}});await read;
 assert.equal(byId('meter-level').dataset.warning,'true');
 assert.equal(byId('meter-swr').dataset.danger,'true');
 context.connectedHost='';await watch();assert.equal(byId('meter-state').textContent,'Disconnected');
 context.quitting=true;await watch();assert.ok(cleared);
 assert.ok(calls.every(call=>call.endpoint==='/api/meters'));
 console.log('Meter UI passed: five values, RX S-meter and folded-panel polling, TX/RX, stale data, reconnect races, errors, no overlapping requests, no button updates, digital bar scales.');
})().catch(e=>{console.error(e);process.exitCode=1;});
