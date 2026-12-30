"use strict";
(() => {
  if (!window.GridStack) return;
  const KEY = "spotter-workspaces-v7";
  function defaultsFor(workspace,controls=true) {
    if(!controls)return [
      {id:"spots",title:"Spots",x:6,y:0,w:6,h:30},
      {id:"radio",title:"FlexRadio",x:6,y:0,w:6,h:12,hidden:true},
      {id:"dvk",title:"DVK playback",x:6,y:12,w:6,h:5,hidden:true},
      {id:"filters",title:"Filters",x:6,y:17,w:6,h:4,hidden:true},
      {id:"map",title:"Activation map",x:0,y:0,w:6,h:30},
      {id:"qso",title:"Log QSO",x:6,y:30,w:6,h:12,hidden:true},
      {id:"qrz",title:"Selected station · QRZ",x:6,y:30,w:6,h:9,hidden:true},
      {id:"propagation",title:"HF conditions",x:0,y:30,w:6,h:10,hidden:true}
    ];
    return [
      {id:"spots",title:"Spots",x:0,y:workspace==="dx"?0:18,w:6,h:30},
      {id:"radio",title:"FlexRadio",x:6,y:0,w:6,h:12},
      {id:"dvk",title:"DVK playback",x:6,y:12,w:6,h:5,hidden:true},
      {id:"filters",title:"Filters",x:6,y:17,w:6,h:4,hidden:true},
      {id:"map",title:"Activation map",x:0,y:workspace==="dx"?30:0,w:6,h:18},
      {id:"qso",title:"Log QSO",x:6,y:12,w:6,h:12},
      {id:"qrz",title:"Selected station · QRZ",x:6,y:24,w:3,h:9,hidden:true},
      {id:"propagation",title:"HF conditions",x:9,y:24,w:3,h:10,hidden:true},
    ];
  }
  const definitions=defaultsFor("pota");
  const integer = (value,fallback,min,max) => Math.max(min,Math.min(max,Number.isInteger(value)?value:fallback));
  function normalize(raw,workspace=active) {
    return defaultsFor(workspace,stationControls).map(def => {
      const saved = raw?.version === 1 && Array.isArray(raw.panels) ? raw.panels.find(p => p && p.id === def.id) : null;
      const w = integer(saved?.w,def.w,3,12);
      const collapsed = typeof saved?.collapsed === "boolean" ? saved.collapsed : !!def.collapsed;
      const expandedH = integer(saved?.expandedH,def.h,3,60);
      return {id:def.id,x:integer(saved?.x,def.x,0,12-w),y:integer(saved?.y,def.y,0,300),w,
        h:collapsed ? 2 : integer(saved?.h,def.h,3,60),expandedH,...(def.id==="spots"?{preferredH:integer(saved?.preferredH,0,0,60),defaultRows:saved?.defaultRows===0?0:10}:{}),...(["radio","qso","qrz","propagation","dvk","filters"].includes(def.id)?{preferredH:integer(saved?.preferredH,["radio","qrz","propagation","dvk","filters"].includes(def.id)?3:def.h,3,60)}:{}),freePosition:saved?.freePosition===true,collapsed,hidden:typeof saved?.hidden === "boolean"?saved.hidden:!!def.hidden};
    });
  }
  let saved=null,previousLayout=null,badSaved=false;
  try {
    const text=localStorage.getItem(KEY);if(text)saved=JSON.parse(text);
    // Apply the new clean defaults once; subsequent choices remain per workspace.
    if(!saved){
      const oldText=localStorage.getItem("spotter-workspaces-v6")||localStorage.getItem("spotter-workspaces-v5")||localStorage.getItem("spotter-workspaces-v4"),older=oldText?JSON.parse(oldText):null;
      if([4,5,6].includes(older?.version)){
        saved=JSON.parse(JSON.stringify(older));saved.version=7;
        for(const layout of Object.values(saved.layouts||{})){
          for(const panel of layout?.panels||[]){
            if(["dvk","filters","qrz","propagation"].includes(panel.id)){panel.hidden=true;panel.collapsed=false;}
            if(panel.id==="spots"){panel.collapsed=false;panel.preferredH=0;panel.defaultRows=10;panel.h=30;panel.expandedH=30;}
          }
        }
      }
    }
    const previous=localStorage.getItem("spotter-workspaces-v6")||localStorage.getItem("spotter-workspaces-v5")||localStorage.getItem("spotter-workspaces-v4")||localStorage.getItem("spotter-workspaces-v3")||localStorage.getItem("spotter-workspaces-v2");
    if(previous){const older=JSON.parse(previous);if([2,3,4,5,6].includes(older?.version))previousLayout=older.layouts?.[older.active];}
    if(!previousLayout){const oldest=localStorage.getItem("spotter-workspace-v1");if(oldest)previousLayout=JSON.parse(oldest);}
  } catch(_){badSaved=true;}
  let active=saved?.version===7&&saved.active==="dx"?"dx":"pota";
  let stationControls=saved?.stationControls!==false;
  const layouts={pota:saved?.layouts?.pota,dx:saved?.layouts?.dx,potaStandalone:saved?.layouts?.potaStandalone,dxStandalone:saved?.layouts?.dxStandalone};
  const layoutSlot=()=>active+(stationControls?"":"Standalone");
  let lastActivation=["","POTA","WWFF","SOTA"].includes(saved?.lastActivation)?saved.lastActivation:"";
  let states=normalize(layouts[layoutSlot()]),applying=true,editing=false,maximized=null,storageFailed=false;
  const items = new Map(), menuChecks = new Map();
  const main = document.querySelector("main"), intro = document.querySelector(".intro");
  const gridElement = byId("workspace-grid"), parking = byId("workspace-hidden");
  const status = byId("layout-status"), edit = byId("layout-edit"), menu = byId("layout-menu");
  const stateFor = id => states.find(s => s.id===id);
  const button = (text,title,action) => {
    const b = document.createElement("button");b.type="button";b.className="panel-action";
    b.textContent=text;b.title=title;b.setAttribute("aria-label",title);b.addEventListener("click",action);return b;
  };
  const sources = {
    propagation: [document.querySelector(".propagation")],
    spots: [document.querySelector(".spots")],
    radio: [byId("radio-connection-panel"),byId("radio-tools-panel")],
    dvk: [byId("dvk-1").closest(".radio-control-row"),byId("dvk-status")],
    filters: [byId("dsp-nb").closest(".radio-control-row"),byId("dsp-status")],
    map: [byId("activation-panel")],
    qso: [byId("qso-panel")],
    qrz: [byId("qrz-profile"),byId("qrz-result"),byId("qrz-settings")],
  };
  // Move the existing live elements, preserving form values, event handlers,
  // radio state and the map instance. No cloned controls or radio commands.
  document.body.classList.add("workspace-mode");
  for (const def of definitions) {
    const item=document.createElement("section");item.className=`grid-stack-item workspace-${def.id}`;
    item.dataset.panel=def.id;item.id=`workspace-${def.id}`;
    const content=document.createElement("div");content.className="grid-stack-item-content workspace-panel";
    const header=document.createElement("header");header.className="panel-header";
    const handle=button("⠿",`Move ${def.title}. In Arrange mode use arrows to move; Shift and arrows to resize.`,()=>{});
    handle.classList.add("panel-drag");
    handle.addEventListener("keydown",event=>{
      if (!editing || narrow() || maximized || !["ArrowUp","ArrowDown","ArrowLeft","ArrowRight"].includes(event.key)) return;
      event.preventDefault();const node=item.gridstackNode;if(!node)return;
      const dx=event.key==="ArrowLeft"?-1:event.key==="ArrowRight"?1:0;
      const dy=event.key==="ArrowUp"?-1:event.key==="ArrowDown"?1:0;
      if(event.shiftKey&&!stateFor(def.id).collapsed) grid.update(item,{w:Math.max(3,Math.min(12-node.x,node.w+dx)),h:Math.max(3,Math.min(60,node.h+dy))});
      else if(!event.shiftKey) grid.update(item,{x:Math.max(0,Math.min(12-node.w,node.x+dx)),y:Math.max(0,node.y+dy)});
      if(["spots","radio","qso","qrz","propagation","dvk","filters"].includes(def.id))stateFor(def.id).preferredH=item.gridstackNode.h;
      if(["qrz","propagation"].includes(def.id))detachCompanionPanels();
      if(["dvk","filters"].includes(def.id))stateFor(def.id).freePosition=true;
      if(def.id==="spots"&&event.shiftKey)stateFor("spots").defaultRows=0;
      save();notify();
    });
    const title=document.createElement("strong");title.className="panel-title";title.id=`workspace-title-${def.id}`;title.textContent=def.title;
    item.setAttribute("aria-labelledby",title.id);
    const minimize=button("−",`Minimize ${def.title}`,()=>toggleCollapse(def.id));minimize.classList.add("panel-minimize");minimize.setAttribute("aria-controls",`workspace-body-${def.id}`);
    const maximize=button("⤢",`Maximize ${def.title}`,()=>toggleMaximize(def.id));maximize.classList.add("panel-maximize");
    const hide=button("×",`Hide ${def.title}`,()=>setVisible(def.id,false));
    header.append(handle,title,minimize,maximize,hide);
    const body=document.createElement("div");body.className="workspace-body";body.id=`workspace-body-${def.id}`;
    sources[def.id].forEach(node=>body.append(node));
    if(def.id==="propagation"){
      const propagation=body.querySelector(".propagation");
      const credits=propagation.querySelector(".propagation-credit"),details=document.createElement("details"),summary=document.createElement("summary");
      details.className="propagation-sources";summary.textContent="Sources & forecast information";details.append(summary,credits);propagation.append(details);
    }
    if(def.id==="qso")header.insertBefore(body.querySelector("#qso-clock"),minimize);
    if(def.id==="qrz") {
      const history=document.createElement("div");history.id="workspace-call-history";body.append(history);
      const note=document.createElement("p");note.className="qrz-workspace-note";note.textContent="Look up a callsign from Log QSO to see the station profile here.";body.prepend(note);
    }
    if(["radio","qrz","propagation","dvk","filters"].includes(def.id)){
      const intrinsic=document.createElement("div");intrinsic.id=`workspace-intrinsic-${def.id}`;intrinsic.className="workspace-intrinsic";
      intrinsic.append(...body.childNodes);body.append(intrinsic);
    }
    content.append(header,body);item.append(content);parking.append(item);items.set(def.id,item);
    const label=document.createElement("label"),check=document.createElement("input");check.type="checkbox";
    check.addEventListener("change",()=>setVisible(def.id,check.checked));label.append(check,` ${def.title}`);
    byId("layout-panels").append(label);menuChecks.set(def.id,check);
  }
  const readout=document.createElement("div");readout.id="workspace-radio-readout";readout.setAttribute("aria-label","Selected receiver frequency");
  byId("radio-tools-panel").prepend(readout);
  const quick=document.createElement("div");quick.className="radio-quick-panels";
  for(const [id,label] of [["dvk","DVK 1–12"],["filters","Filters"],["qrz","Selected station"],["propagation","HF conditions"]]) {
    const control=button(label,`Show or hide ${label}`,()=>{
      if(isVisible(id))setVisible(id,false);else reveal(id);
    });control.id=`quick-${id}`;control.className="quiet";quick.append(control);
  }
  const radioHeader=items.get("radio").querySelector(".panel-header");
  radioHeader.insertBefore(quick,radioHeader.querySelector(".panel-minimize"));
  const radioSelectors=document.createElement("div");radioSelectors.className="workspace-radio-selects";
  for(const id of ["radio-mode","radio-filter-width"]) {
    const select=byId(id),label=document.querySelector(`label[for="${id}"]`),group=document.createElement("div");
    group.className="workspace-radio-select-group";group.append(label,select);radioSelectors.append(group);
  }
  document.querySelector(".radio-band-row").append(radioSelectors);
  const mapTitle=byId("map-title"),workspaceMapTitle=byId("workspace-title-map");
  new MutationObserver(()=>{workspaceMapTitle.textContent=mapTitle.textContent;}).observe(mapTitle,{childList:true,characterData:true,subtree:true});
  // Panel folding is managed by the workspace header. Existing details stay
  // as the underlying nodes so the radio, QSO and map code keeps its handles.
  for(const id of ["radio-tools-panel","qso-panel","activation-panel"]) byId(id).open=true;
  gridElement.hidden=false;
  byId("qso-panel").addEventListener("toggle",()=>{if(!byId("qso-panel").open)byId("qso-panel").open=true;});
  const grid=GridStack.init({column:12,cellHeight:24,margin:5,float:false,animate:false,
    draggable:{handle:".panel-drag",cancel:"input,textarea,button:not(.panel-drag),select,option,[contenteditable=true],.no-drag"},resizable:{handles:"se,e,s"},alwaysShowResizeHandle:true,disableDrag:true,disableResize:true,
    nonce:token,styleInHead:true},gridElement);
  const narrow=()=>window.innerWidth<860;
  let fitFrame=null,autoSizing=false,interacting=false;
  function notify(){window.dispatchEvent(new Event("spotter-layout"));scheduleQsoFit();}
  function syncMeta(id) {
    const item=items.get(id),state=stateFor(id),isMax=maximized===id;
    item.classList.toggle("is-minimized",state.collapsed);item.classList.toggle("is-maximized",isMax);
    const body=item.querySelector(".workspace-body");body.inert=state.collapsed&&!isMax;
    const min=item.querySelector(".panel-minimize"),max=item.querySelector(".panel-maximize");
    min.textContent=state.collapsed&&!isMax?"+":"−";min.setAttribute("aria-expanded",String(!state.collapsed||isMax));
    min.title=`${state.collapsed&&!isMax?"Expand":"Minimize"} ${definitions.find(d=>d.id===id).title}`;
    min.setAttribute("aria-label",min.title);
    max.title=`${isMax?"Restore":"Maximize"} ${definitions.find(d=>d.id===id).title}`;max.setAttribute("aria-label",max.title);
    max.setAttribute("aria-pressed",String(isMax));max.textContent=isMax?"⤡":"⤢";
    menuChecks.get(id).checked=!state.hidden;
    menuChecks.get(id).disabled=!stationControls&&["radio","dvk","filters"].includes(id);
    if(id==="qso")byId("layout-logging").checked=!state.hidden;
    byId("workspace-empty").hidden=states.some(panel=>!panel.hidden);
    const quick=byId(`quick-${id}`);if(quick)quick.setAttribute("aria-expanded",String(!state.hidden&&!state.collapsed));
    if(item.gridstackNode) {grid.movable(item,editing&&!narrow()&&!isMax);grid.resizable(item,editing&&!narrow()&&!state.collapsed&&!isMax);}
  }
  function capture() {
    if(applying || grid.getColumn()!==12) return;
    // GridStack.save omits dimensions equal to library defaults. Capture actual
    // nodes so small moved cards retain their exact width/height after reload.
    for(const item of grid.getGridItems()) {
      const node=item.gridstackNode,state=stateFor(node?.id);if(!state||!node)continue;
      Object.assign(state,{x:node.x,y:node.y,w:node.w,h:node.h});
      if(!state.collapsed)state.expandedH=node.h;
    }
  }
  function save() {
    if(applying)return;
    capture();
    layouts[layoutSlot()]={version:1,panels:states.map(state=>({...state}))};
    try {localStorage.setItem(KEY,JSON.stringify({version:7,active,lastActivation,stationControls,layouts}));storageFailed=false;}
    catch(_){storageFailed=true;}
    status.textContent=storageFailed?"Layout works for this session; browser storage is unavailable.":editing?"Drag the dotted handles; resize from a panel edge. Changes save automatically.":`${active==="dx"?"DX":"Activations"} layout saved automatically`;
  }
  function renderAll() {
    applying=true;
    const previousColumn=grid.getColumn();if(previousColumn!==12)grid.column(12,"moveScale");
    grid.batchUpdate();grid.removeAll(false,false);
    for(const state of [...states].sort((a,b)=>a.y-b.y||a.x-b.x)) {
      const item=items.get(state.id);item.hidden=state.hidden;
      if(state.hidden)parking.append(item);
      else {gridElement.append(item);grid.makeWidget(item,{id:state.id,x:state.x,y:state.y,w:state.w,h:state.collapsed?2:state.h,minW:3,minH:state.collapsed?2:3,maxH:60});}
    }
    grid.batchUpdate(false);if(previousColumn!==12)grid.column(previousColumn,"moveScale");
    for(const state of states)syncMeta(state.id);applying=false;notify();
  }
  function toggleCollapse(id) {
    if(maximized)restoreMaximize();
    const state=stateFor(id),item=items.get(id);
    if(!state.collapsed)state.expandedH=item.gridstackNode?.h||state.h;
    state.collapsed=!state.collapsed;state.h=state.collapsed?2:state.expandedH;
    if(item.gridstackNode)grid.update(item,{minH:state.collapsed?2:3,h:state.h});
    syncMeta(id);save();notify();
  }
  function restoreMaximize() {
    if(!maximized)return;
    const old=maximized;maximized=null;document.body.classList.remove("panel-maximized");syncMeta(old);notify();
  }
  function toggleMaximize(id) {
    if(maximized===id){restoreMaximize();return;}
    restoreMaximize();maximized=id;document.body.classList.add("panel-maximized");syncMeta(id);notify();
    items.get(id).querySelector(".panel-maximize").focus();
  }
  function setVisible(id,visible) {
    const state=stateFor(id),item=items.get(id);if(!state || state.hidden===!visible)return;
    if(maximized===id)restoreMaximize();capture();
    if(visible&&!stationControls&&["radio","dvk","filters"].includes(id))return;
    state.hidden=!visible;
    if(visible&&stationControls&&["dvk","filters"].includes(id)&&!state.freePosition){
      const radio=items.get("radio").gridstackNode,other=items.get("dvk").gridstackNode;
      if(radio)Object.assign(state,{x:radio.x,w:radio.w,y:radio.y+radio.h+(id==="filters"&&other&&other.x===radio.x?other.h:0)});
    }
    if(visible){item.hidden=false;gridElement.append(item);grid.makeWidget(item,{id,x:state.x,y:state.y,w:state.w,h:state.collapsed?2:state.h,minW:3,minH:state.collapsed?2:3,maxH:60});}
    else{grid.removeWidget(item,false,false);item.hidden=true;parking.append(item);}
    syncMeta(id);save();notify();
    if(!visible)menu.focus();
  }
  function adjustColumns() {
    const column=narrow()?1:12;
    if(grid.getColumn()!==column){applying=true;grid.column(column,"moveScale");applying=false;notify();}
    grid.enableMove(editing&&!narrow());grid.enableResize(editing&&!narrow());
    document.body.classList.toggle("layout-editing",editing&&!narrow());edit.disabled=narrow();
    for(const def of definitions)syncMeta(def.id);
  }
  function syncStationControls(){
    document.body.classList.toggle("workspace-standalone",!stationControls);
    byId("layout-station-controls").value=stationControls?"on":"off";
    byId("layout-station-toggle").textContent=`Station controls: ${stationControls?"On":"Off"}`;
    byId("layout-station-toggle").setAttribute("aria-pressed",String(stationControls));
    byId("panadapter").closest("label").hidden=!stationControls;
    const lookup=document.querySelector('label[for="maclogger"]');if(lookup)lookup.closest(".spot-option").hidden=!stationControls;
  }
  function setStationControls(enabled){
    if(enabled===stationControls)return;
    if(busy){status.textContent="Wait for the current radio action to finish before changing layout.";syncStationControls();return;}
    restoreMaximize();save();stationControls=enabled;states=normalize(layouts[layoutSlot()]);
    if(!enabled)for(const id of ["radio","dvk","filters"])stateFor(id).hidden=true;
    renderAll();adjustColumns();syncStationControls();save();draw();
    window.dispatchEvent(new Event("radiodesk-station-controls"));
  }
  byId("layout-station-controls").addEventListener("change",()=>setStationControls(byId("layout-station-controls").value==="on"));
  byId("layout-station-toggle").addEventListener("click",()=>setStationControls(!stationControls));
  byId("layout-logging").addEventListener("change",()=>setVisible("qso",byId("layout-logging").checked));
  function syncWorkspaceButtons(){
    byId("layout-pota").setAttribute("aria-pressed",String(active==="pota"));
    byId("layout-dx").setAttribute("aria-pressed",String(active==="dx"));
  }
  function syncProgram(){
    const desired=active==="dx"?"DX":lastActivation;
    if(program.value!==desired){program.value=desired;program.dispatchEvent(new Event("change",{bubbles:true}));}
  }
  function switchWorkspace(next,changeProgram=true){
    if(next!==active){
      restoreMaximize();save();active=next;states=normalize(layouts[layoutSlot()]);renderAll();adjustColumns();save();
    }
    syncWorkspaceButtons();if(changeProgram)syncProgram();
  }
  byId("layout-pota").addEventListener("click",()=>switchWorkspace("pota"));
  byId("layout-dx").addEventListener("click",()=>switchWorkspace("dx"));
  program.addEventListener("change",()=>{
    if(program.value!=="DX")lastActivation=program.value;
    switchWorkspace(program.value==="DX"?"dx":"pota",false);save();
  });
  byId("reset").addEventListener("click",()=>{if(program.value!=="DX")lastActivation=program.value;save();});
  byId("layout-previous").hidden=previousLayout?.version!==1;
  byId("layout-previous").addEventListener("click",()=>{
    restoreMaximize();states=normalize(previousLayout);renderAll();save();status.textContent="Previous layout restored for this workspace.";
  });
  function scheduleQsoFit(){
    if(fitFrame!==null)return;
    fitFrame=requestAnimationFrame(()=>{fitFrame=null;fitQso();});
  }
  function fitIntrinsic(id){
    const state=stateFor(id),item=items.get(id),node=item?.gridstackNode;
    if(applying||autoSizing||interacting||!node||state.hidden||state.collapsed||maximized===id||quitting)return;
    const body=item.querySelector(".workspace-body"),content=id==="qso"?byId("qso-panel"):byId(`workspace-intrinsic-${id}`);
    if(!body.clientWidth||!content)return;
    const padding=getComputedStyle(body),header=item.querySelector(".panel-header").offsetHeight;
    const required=Math.max(3,Math.ceil((content.scrollHeight+header+parseFloat(padding.paddingTop)+parseFloat(padding.paddingBottom)+14)/24));
    const height=Math.max(state.preferredH||3,required);
    if(node.h!==height||node.minH!==required){
      autoSizing=true;grid.update(item,{h:height,minH:required,maxH:Math.max(60,height)});autoSizing=false;
      state.h=height;state.expandedH=height;save();
    }
  }
  function balanceColumns(){
    if(narrow()||maximized||applying||autoSizing||interacting)return;
    const spots=items.get("spots"),map=items.get("map"),sn=spots?.gridstackNode,mn=map?.gridstackNode,state=stateFor("spots");
    if(!sn||state.collapsed)return;
    let height=state.preferredH||sn.h;
    if(state.defaultRows){
      const wrap=byId("spot-table"),table=wrap.querySelector("table"),rows=[...byId("rows").children].filter(row=>row.querySelectorAll("td").length>1);
      // Measure rendered rows, including wrapped cells and the existing toolbar.
      // Padding rounds the card to the grid while keeping ten complete rows visible.
      if(rows.length){
        const count=Math.min(10,rows.length),rowHeight=rows.slice(0,count).reduce((sum,row)=>sum+row.getBoundingClientRect().height,0);
        const chrome=spots.getBoundingClientRect().height-wrap.clientHeight;
        const required=Math.ceil((chrome+table.querySelector("thead").getBoundingClientRect().height+rowHeight*10/count+2)/24);
        height=Math.max(8,required);state.preferredH=height;
      }
    }
    // Size only: never force Spots or the map back to the top of a column.
    // GridStack owns positions, so another panel can be dropped above either.
    if(sn.h===height)return;
    autoSizing=true;grid.update(spots,{h:height,minH:8,maxH:Math.max(60,height)});autoSizing=false;
    state.h=height;save();
  }
  function detachCompanionPanels(){
    for(const id of ["qrz","propagation"])stateFor(id).freePosition=true;
  }
  // These two optional cards share the logging half: 25/25 together, 50 alone.
  function fitCompanionPanels(){
    if(!stationControls||applying||autoSizing||interacting||narrow()||maximized||quitting||["qrz","propagation"].some(id=>stateFor(id).freePosition))return;
    const pair=["qrz","propagation"].filter(id=>!stateFor(id).hidden);
    if(!pair.length||pair.some(id=>{const n=items.get(id).gridstackNode;return !n||n.x<6;}))return;
    const others=grid.getGridItems().filter(item=>!["qrz","propagation","spots","map"].includes(item.dataset.panel)).map(item=>item.gridstackNode);
    if(others.some(n=>n.x<6||n.x+n.w>12))return;
    const y=Math.max(0,...others.map(n=>n.y+n.h)),w=pair.length===2?3:6;
    const targets=pair.map((id,i)=>({id,x:6+i*w,y,w,h:items.get(id).gridstackNode.h}));
    if(targets.every(t=>{const n=items.get(t.id).gridstackNode;return n.x===t.x&&n.y===t.y&&n.w===t.w;}))return;
    autoSizing=true;grid.batchUpdate();
    // Remove both temporarily to avoid pushing one card down while widening the other.
    for(const t of targets)grid.removeWidget(items.get(t.id),false,false);
    for(const t of targets){const state=stateFor(t.id);Object.assign(state,t);grid.makeWidget(items.get(t.id),{...t,minW:3,minH:state.collapsed?2:3,maxH:Math.max(60,t.h)});syncMeta(t.id);}
    grid.batchUpdate(false);autoSizing=false;save();
  }
  function dockRadioPanels(){
    if(!stationControls||applying||autoSizing||interacting||narrow()||maximized||quitting)return;
    const radio=items.get("radio").gridstackNode;if(!radio)return;
    let y=radio.y+radio.h;
    for(const id of ["dvk","filters"]){
      const item=items.get(id),state=stateFor(id),node=item.gridstackNode;
      if(!node||state.hidden||state.freePosition)continue;
      if(node.x!==radio.x||node.w!==radio.w||node.y!==y){autoSizing=true;grid.update(item,{x:radio.x,w:radio.w,y});autoSizing=false;save();}
      y=node.y+node.h;
    }
  }
  function fitQso(){
    dockRadioPanels();
    fitCompanionPanels();
    for(const id of ["radio","qso","qrz","propagation","dvk","filters"])fitIntrinsic(id);
    dockRadioPanels();balanceColumns();
  }
  renderAll();adjustColumns();syncWorkspaceButtons();syncStationControls();
  grid.on("change",()=>{save();notify();});
  grid.on("resizestart dragstart",()=>{interacting=true;});
  grid.on("resizestop",(_event,element)=>{
    interacting=false;
    if(["spots","radio","qso","qrz","propagation","dvk","filters"].includes(element?.dataset.panel))stateFor(element.dataset.panel).preferredH=element.gridstackNode.h;
    if(element?.dataset.panel==="spots")stateFor("spots").defaultRows=0;
    if(["qrz","propagation"].includes(element?.dataset.panel))detachCompanionPanels();
    if(["dvk","filters"].includes(element?.dataset.panel))stateFor(element.dataset.panel).freePosition=true;
    save();notify();
  });
  grid.on("dragstop",(_event,element)=>{interacting=false;if(["qrz","propagation"].includes(element?.dataset.panel))detachCompanionPanels();if(["dvk","filters"].includes(element?.dataset.panel))stateFor(element.dataset.panel).freePosition=true;save();notify();});
  edit.addEventListener("change",()=>{editing=edit.checked;adjustColumns();save();});
  byId("layout-reset").addEventListener("click",()=>{
    restoreMaximize();states=normalize(null);renderAll();save();status.textContent=`Default ${active==="dx"?"DX":"Activations"} layout restored. Radio and QSO values kept.`;
  });
  document.addEventListener("keydown",event=>{if(event.key==="Escape"&&maximized)restoreMaximize();});
  window.addEventListener("resize",adjustColumns);
  if(window.ResizeObserver){
    new ResizeObserver(notify).observe(items.get("map").querySelector(".workspace-body"));
    const observer=new ResizeObserver(scheduleQsoFit);
    for(const id of ["radio","qso","qrz","propagation","dvk","filters"]){
      observer.observe(id==="qso"?byId("qso-form"):byId(`workspace-intrinsic-${id}`));
      observer.observe(items.get(id).querySelector(".workspace-body"));
    }
  }
  new MutationObserver(scheduleQsoFit).observe(byId("rows"),{childList:true});
  byId("prop-settings").addEventListener("toggle",scheduleQsoFit);
  byId("qrz-profile-photo").addEventListener("load",scheduleQsoFit);
  byId("qso-form").querySelectorAll("details").forEach(details=>details.addEventListener("toggle",scheduleQsoFit));
  byId("qrz-lookup").addEventListener("click",()=>{setVisible("qrz",true);if(stateFor("qrz").collapsed)toggleCollapse("qrz");});
  // Opening Log QSO from a spot also reveals a previously hidden panel.
  byId("spotter-log").addEventListener("change",()=>{if(byId("spotter-log").checked)reveal("qso");});
  function reveal(id){if(!stateFor(id))return;setVisible(id,true);if(stateFor(id).collapsed)toggleCollapse(id);}
  function isVisible(id){const state=stateFor(id);return !!state&&!state.hidden&&(!state.collapsed||maximized===id);}
  window.SpotterLayout={reveal,isVisible,get stationControls(){return stationControls;}};
  let previousReadout="",previousHistory="";
  function refreshReadouts(){
    if(quitting){clearInterval(readoutTimer);return;}
    const selected=radioSlices.find(entry=>slice.value===String(entry.id));
    const value=connectedHost&&selected?`${selected.letter||selected.id} · ${selected.mhz||"—"} MHz · ${selected.mode||"—"}`:"Radio disconnected";
    if(value!==previousReadout){readout.textContent=value;previousReadout=value;}
    const chosen=spots.find(spot=>spot.id===selectedDX)||spots.find(spot=>spot.id===lastTuned);
    const call=(document.querySelector('#qso-form [name="call"]').value||chosen?.call||"").trim().toUpperCase();
    const history={call,worked:dxHistory?.[call]||null,confirmed:qslHistory?.[call]?.bands||[],supported:qslSupported};
    const key=JSON.stringify(history);
    if(key!==previousHistory){
      previousHistory=key;const area=byId("workspace-call-history");area.replaceChildren();
      if(call){
        const entries=Object.entries(history.worked||{}).filter(([band])=>band!=="Unknown band");
        if(entries.length){const note=document.createElement("p");note.textContent="Worked / confirmed bands";area.append(note);}
        const badges=document.createElement("div");badges.className="selected-band-history";
        for(const [band,count] of entries){
          const badge=document.createElement("span"),confirmed=history.confirmed.includes(band);
          badge.className=confirmed?"selected-confirmed":"selected-worked";badge.textContent=band;
          badge.title=`${count} QSOs · ${confirmed?"Confirmed":history.supported?"Worked, unconfirmed":"Worked; confirmation data unavailable"}`;badges.append(badge);
        }
        area.append(badges);
      }
    }
  }
  refreshReadouts();const readoutTimer=setInterval(refreshReadouts,500);
  syncProgram();
  byId("layout-toolbar").hidden=false;gridElement.hidden=false;intro.classList.add("workspace-intro");
  // Reuse the existing identity, live feed and Quit control in one compact header.
  const logo=document.querySelector(".brand img"),website=document.querySelector(".brand a"),quit=byId("quit");
  const identity=intro.firstElementChild;identity.classList.add("compact-identity");
  logo.classList.add("compact-logo");logo.alt="SM6YEC ON AIR";intro.prepend(logo);
  const meta=document.createElement("div");meta.className="compact-header-meta";
  const actions=document.createElement("div");actions.className="compact-header-actions";actions.append(website,quit);
  meta.append(intro.querySelector(".feed"),actions);intro.append(meta);
  const artwork=document.createElement("img");artwork.src="/antenna.webp";artwork.alt="";artwork.className="compact-header-art";artwork.width=170;artwork.height=90;intro.append(artwork);
  intro.classList.add("compact-header");document.querySelector(".top").hidden=true;
  if(badSaved)status.textContent="Saved layout could not be read; defaults restored.";
  else save();
})();
