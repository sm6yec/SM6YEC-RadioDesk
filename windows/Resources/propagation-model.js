"use strict";
// Regional reference selection, not a path-propagation or QSO probability model.
(() => {
  function locator(value){
    const grid=String(value||"").trim().toUpperCase();
    if(!/^[A-R]{2}[0-9]{2}(?:[A-X]{2}(?:[0-9]{2})?)?$/.test(grid))return null;
    let latitude=-90,longitude=-180,width=20,height=10;
    const scales=[[20,10],[2,1],[1/12,1/24],[1/120,1/240]];
    for(let i=0;i<grid.length/2;i++){
      [width,height]=scales[i];const base=i%2===0?65:48;
      longitude+=(grid.charCodeAt(i*2)-base)*width;
      latitude+=(grid.charCodeAt(i*2+1)-base)*height;
    }
    return {grid,latitude:latitude+height/2,longitude:longitude+width/2};
  }
  function distance(a,b){
    if(![a?.latitude,a?.longitude,b?.latitude,b?.longitude].every(Number.isFinite))return null;
    if(Math.abs(a.latitude)>90||Math.abs(b.latitude)>90||Math.abs(a.longitude)>180||Math.abs(b.longitude)>180)return null;
    const rad=Math.PI/180,p1=a.latitude*rad,p2=b.latitude*rad,dp=p2-p1,dl=(b.longitude-a.longitude)*rad;
    const h=Math.sin(dp/2)**2+Math.cos(p1)*Math.cos(p2)*Math.sin(dl/2)**2;
    return 6371*2*Math.asin(Math.sqrt(Math.max(0,Math.min(1,h))));
  }
  function usable(record,now=Date.now()){
    const age=(now-new Date(record?.updated).getTime())/1000;
    return record?.available===true&&Number.isFinite(age)&&age>=-300&&age<=3600&&Number.isFinite(record.value)&&record.value>0&&Number.isFinite(record.confidence)&&record.confidence>=50;
  }
  function select(stations,grid,code="auto",now=Date.now()){
    const home=locator(grid),list=Array.isArray(stations)?stations:[];
    if(code!=="auto"){
      const station=list.find(s=>s.code===code);
      return {station:station||null,distance:home&&station?distance(home,station):null,reason:!station?"Selected station is not reporting":usable(station,now)?"":station.reason||"Measurement unavailable or stale"};
    }
    if(!home)return {station:null,distance:null,reason:"Set your locator for automatic station selection"};
    const candidates=list.filter(s=>usable(s,now)).map(station=>({station,distance:distance(home,station)})).filter(s=>s.distance!==null).sort((a,b)=>a.distance-b.distance||a.station.code.localeCompare(b.station.code));
    if(!candidates.length)return {station:null,distance:null,reason:"No fresh, usable station measurements"};
    if(candidates[0].distance>2000)return {station:null,distance:candidates[0].distance,reason:"No usable station within 2,000 km · choose a manual reference if needed"};
    return {...candidates[0],reason:""};
  }
  window.SpotterPropagation={locator,distance,usable,select};
})();
