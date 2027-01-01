"""Browser-rendered advanced panel. No image fetches or polling until opened."""
SCRIPT = r"""
(() => {
'use strict';
const el=id=>document.getElementById(id), panel=el('advancedPanel'), login=el('advancedLogin'), body=el('advancedBody'), content=el('advancedContent'), tab=el('advancedTab'), message=el('advancedMessage'), err=el('advancedError');
if(!panel)return;
const tabs=['Settings','Live Vision','Calibration','AFC Learning','Statistics','Waypoints','Colonization','TCE','Debug / Test','Updates'];
let code='',epoch=0,timer=null,inflight=false;
for(const name of tabs){const o=document.createElement('option');o.value=o.textContent=name;tab.append(o)}
function node(tag,text,parent=content){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;parent.append(n);return n}
function button(label,fn,parent=content,disabled=false){const b=node('button',label,parent);b.disabled=disabled;b.onclick=fn;return b}
function pre(value,parent=content){node('pre',typeof value==='string'?value:JSON.stringify(value,null,2),parent)}
function heading(label){node('h3',label)}
function field(label,value,kind,fn,disabled=false,limits={}){
  const row=node('div');row.style.cssText='display:flex;align-items:center;flex-wrap:wrap;gap:8px;border-bottom:1px solid #414b60;padding:6px 0';
  const l=node('label',label,row);l.style.flex='1 1 180px';
  let input;
  if(Array.isArray(kind)){
    input=node('select',undefined,row);
    for(const opt of kind){const o=node('option',String(opt),input);o.value=String(opt)}
    input.value=String(value);
  }else{
    input=node('input',undefined,row);input.type=kind;
    if(kind==='checkbox')input.checked=Boolean(value);else{input.value=value??'';input.style.width='95px'}
    for(const [k,v] of Object.entries(limits))input[k]=v;
  }
  input.disabled=disabled;
  l.onclick=()=>input.focus();
  button('Apply',()=>fn(kind==='checkbox'?input.checked:kind==='number'?input.valueAsNumber:input.value),row,disabled);
}
async function api(path,data){
  const headers={'X-AFC-Admin':code,'X-AFC-Token':token};
  if(data!==undefined)headers['Content-Type']='application/json';
  const r=await fetch(path,{method:data===undefined?'GET':'POST',headers,cache:'no-store',body:data===undefined?undefined:JSON.stringify(data)});
  const result=await r.json();
  if(!r.ok)throw Error(result.message||'Request rejected');
  return result;
}
async function write(data){
  if(!panel.open||!code||inflight)return;
  inflight=true;message.textContent='Übernehmen …';
  try{const r=await api('/advanced',data);message.textContent=r.message||'Saved'}
  catch(e){message.textContent=e.message}
  finally{inflight=false;load(false)}
}
function curves(d){
  heading('RPY – Reference / Raw / Active');
  for(const [axis,series] of Object.entries(d||{})){
    node('b',axis==='pit'?'Pitch':axis==='yaw'?'Yaw':'Roll');
    const all=Object.values(series).flatMap(s=>Object.entries(s||{}).map(([x,y])=>[Number(x),Number(y)]).filter(p=>p.every(Number.isFinite)));
    if(!all.length){node('p','No profile');continue}
    const mx=Math.max(60,...all.map(p=>p[0])),my=Math.max(10,...all.map(p=>p[1]))*1.12,ns='http://www.w3.org/2000/svg';
    const svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox','0 0 320 140');svg.style.width='100%';content.append(svg);
    function shape(tag,attrs){const n=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))n.setAttribute(k,v);svg.append(n);return n}
    for(let i=0;i<=4;i++){const x=28+i*70;shape('line',{x1:x,y1:8,x2:x,y2:118,stroke:'#414b60'});shape('text',{x,y:133,'text-anchor':'middle','font-size':9,fill:'#ddd'}).textContent=Math.round(mx*i/4)+'°'}
    for(const [k,color] of [['reference','#929ba7'],['raw','#ffab53'],['active','#55db91']]){
      const pts=Object.entries(series[k]||{}).map(([x,y])=>[Number(x),Number(y)]).filter(p=>p.every(Number.isFinite)).sort((a,b)=>a[0]-b[0]);
      if(pts.length)shape('polyline',{points:pts.map(([x,y])=>[28+x/mx*280,118-y/my*110].join(',')).join(' '),fill:'none',stroke:color,'stroke-width':2});
    }
  }
}
function render(d){
  content.replaceChildren();const blocked=!d.idle;
  if(blocked)node('p','Änderungen erst nach Stopp aller Assists. Anzeigen bleiben verfügbar.');
  if(d.tab==='Settings'){
    for(const f of d.fields||[])field(f.label,f.value,'number',v=>write({action:'field',group:f.group,label:f.label,value:v}),blocked,{min:f.min,max:f.max,step:f.integer?1:'any'});
    heading('Desktop options');
    for(const [key,value] of Object.entries(d.checks||{}))field(key,value,'checkbox',v=>write({action:'check',key,value:v}),blocked);
    heading('Windows-Oberfläche');
    button('Desktop öffnen',()=>write({action:'desktop'}));button('In Tray verschieben',()=>write({action:'tray'}));
  }else if(d.tab==='Live Vision'){
    heading('FSD / AFC Settings');
    const bounds={activation_angle:[1,10,.5],star_threshold:[0,255,1],star_area:[1,100,1],watchdog_seconds:[30,300,15],recovery_timeout_seconds:[1,3600,1],warning_radius:[6,24,1],auto_recovery_limit:[0,10,1]};
    for(const [key,value] of Object.entries(d.options||{})){
      let kind=typeof value==='boolean'?'checkbox':'number';
      if(key==='preview_percent')kind=[25,50,75,100];if(key==='preview_fps')kind=[1,2.5,5];
      const range=bounds[key],limits=range?{min:range[0],max:range[1],step:range[2]}:{step:'any'};
      field(key,value,kind,v=>write({action:'option',key,value:Array.isArray(kind)?Number(v):v}),blocked,limits);
    }
    heading('Adaptive Performance Control');
    const cfg=d.performance_config||{};
    for(const [key,value] of Object.entries(cfg)){
      const kind=key==='mode'?['Standard','Manual','Adaptive']:typeof value==='boolean'?'checkbox':'number';
      const lim={hz:{min:2,max:10,step:.5},preview:{min:1,max:5,step:.5},failures:{min:1,max:5,step:1},jumps:{min:1,max:10,step:1}}[key]||{};
      field(key,value,kind,v=>write({action:'performance',key,value:v}),blocked,lim);
    }
    heading('Live status');pre(d.detail||'');pre(d.recovery);pre(d.performance);
  }else if(d.tab==='Calibration'||d.tab==='AFC Learning'){
    pre({ship:d.ship,profile:d.profile,calibration:d.calibration,star_reference:d.star_reference});
    const p=node('p','Automatische Erstkalibrierung und Sternlernen sind bereits in der kompakten Ansicht vorhanden.');
    button('Zu den Kalibrierungsfunktionen',()=>{panel.open=false;el('calProfile').scrollIntoView({block:'center'})});
    curves(d.curves);
    if(d.tab==='Calibration')node('p','HUD-/OCR-Kalibrierung und manuelle Kurvenbearbeitung weiterhin im Desktop.');
  }else if(d.tab==='Statistics'){pre(d.stats)}
  else if(d.tab==='Debug / Test'){heading('Health');pre(d.health);heading('Letzte 60 Logzeilen');pre((d.logs||[]).join('\n'))}
  else if(d.tab==='Updates'){
    const u=d.update||{};pre({installed:u.installed,available:u.available,previous:u.previous,status:u.status});
    button('Check for updates',()=>write({action:'update',operation:'check'}),content,blocked||u.busy);
    button('Install update',()=>{if(confirm('Install verified update? AFC will close and restart.'))write({action:'update',operation:'install',confirm:true})},content,!u.can_install);
    button('Restore previous version',()=>{if(confirm('Restore previous program files? Local settings remain.'))write({action:'update',operation:'rollback',confirm:true})},content,!u.can_rollback);
    pre(u.notes||'');
  }else{node('p',d.notice||'Desktop editor');pre(d.route);button('Desktop öffnen',()=>write({action:'desktop'}))}
}
async function load(quiet=false){
  if(!panel.open||!code||inflight)return;
  const current=++epoch,name=tab.value;inflight=true;
  try{
    const data=await api('/advanced?tab='+encodeURIComponent(name));
    if(current!==epoch||!panel.open||name!==tab.value)return;
    body.hidden=false;login.hidden=true;err.textContent='';render(data);
  }catch(e){if(current===epoch){err.textContent=e.message;if(!quiet){body.hidden=true;login.hidden=false}}}
  finally{inflight=false;if(current!==epoch&&panel.open&&code)load(false)}
}
function lock(){epoch++;code='';el('advancedCode').value='';body.hidden=true;login.hidden=false;content.replaceChildren();err.textContent='';message.textContent=''}
el('advancedUnlock').onclick=()=>{code=el('advancedCode').value.trim();if(code)load(false)};
el('advancedCode').onkeydown=e=>{if(e.key==='Enter')el('advancedUnlock').click()};
el('advancedLock').onclick=lock;
el('advancedReload').onclick=()=>load(false);
tab.onchange=()=>{epoch++;content.replaceChildren();load(false)};
panel.ontoggle=()=>{panel.querySelector('summary').textContent=panel.open?'Erweiterte Oberfläche ausblenden':'Erweiterte Oberfläche einblenden';if(!panel.open){epoch++;return}if(code)load(false)};
function tick(){
  // Refresh only live read-only tabs and update progress. Do not overwrite in-progress form edits.
  if(panel.open&&code&&!body.hidden&&['Statistics','Debug / Test','Updates','AFC Learning','Calibration'].includes(tab.value)&&!content.contains(document.activeElement))load(true);
  timer=setTimeout(tick,3000);
}
tick();
})();
"""
