const fs=require('fs'),vm=require('vm'),assert=require('assert'),path=require('path');
const base=path.join(__dirname,'..');
const resources=fs.existsSync(path.join(base,'Resources')) ? path.join(base,'Resources') : path.join(base,'SM6YEC RadioDesk 2.1.app/Contents/Resources');
const ctx=vm.createContext({});vm.runInContext(fs.readFileSync(path.join(resources,'spot-sync.js'),'utf8'),ctx);
const tick=()=>new Promise(setImmediate);
(async()=>{
 let calls=[],waiting=[],statuses=[];
 const sync=ctx.createRadioDeskSpotSync({request:body=>{calls.push(body);return new Promise((resolve,reject)=>waiting.push({resolve,reject}));},status:(result,body)=>statuses.push({result,body})});
 const update=body=>sync.update({host:'radio',enabled:true,program:'DX',...body});
 let run=update({});await tick();assert.equal(calls.length,1);
 update({program:'POTA'});update({enabled:false});
 waiting.shift().resolve({count:100});await tick();
 assert.equal(statuses.length,0,'old on reply must not repaint the newer off intent');
 assert.equal(calls.length,2);assert.equal(calls[1].enabled,false);
 waiting.shift().resolve({count:0});await run;assert.equal(statuses.length,1);assert.equal(statuses[0].body.enabled,false);
 run=update({program:'POTA'});await tick();waiting.shift().reject(new Error('offline'));await run;
 assert.equal(statuses.at(-1).result.error,'offline');
 run=update({program:'DX'});await tick();waiting.shift().resolve({count:50});await run;
 assert.equal(statuses.at(-1).body.program,'DX');
 // No-host startup and immediate connect in the same event turn cannot drop a request.
 calls=[];waiting=[];statuses=[];
 const fresh=ctx.createRadioDeskSpotSync({request:body=>{calls.push(body);return Promise.resolve({count:1});},status:(r,b)=>statuses.push(b)});
 fresh.update({host:'',enabled:false});await fresh.update({host:'new-radio',enabled:true});assert.equal(calls.length,1);
 await fresh.update({host:'',enabled:false});assert.equal(calls.at(-1).host,'new-radio');assert.equal(calls.at(-1).enabled,false);
 console.log('Spot sync UI passed: serialized requests, latest intent, stale replies, explicit off, error recovery, view changes, startup and retained-host cleanup.');
})().catch(error=>{console.error(error);process.exit(1);});
