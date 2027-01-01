"""Separate browser tab for the Tk projection. No third-party web dependencies."""
PAGE=r"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>AFC __VERSION__ Desktop</title><style>
:root{color-scheme:dark;font:15px "Segoe UI",system-ui,sans-serif;background:#1c1c1c;color:#eee}*{box-sizing:border-box}body{margin:0;padding:10px}header{position:sticky;top:0;background:#242424;z-index:10;padding:10px;border:1px solid #555;display:flex;gap:8px;align-items:center;flex-wrap:wrap}h1{font-size:18px;margin:0 10px 0 0}button,input,select,textarea{font:inherit;color:inherit;background:#333;border:1px solid #646464;border-radius:4px;padding:5px 9px}button:hover{background:#444}button:disabled,input:disabled,select:disabled{opacity:.5}input[type=checkbox],input[type=radio]{accent-color:#529bed}input[type=range]{padding:0}input[type=number]{width:110px}textarea{resize:vertical;min-width:150px;width:100%}a{color:#86b8f9}fieldset{border:1px solid #606060;border-radius:4px;margin:4px;padding:7px;min-width:0}legend{padding:0 6px;color:#d9e0e7}label{display:inline-flex;align-items:center;gap:5px;white-space:normal}.layout{min-width:0;gap:4px}.pack{display:flex;flex-direction:column;align-items:stretch}.packrow{flex-direction:row;align-items:center;flex-wrap:wrap}.grid{display:grid;align-items:center;grid-auto-columns:minmax(0,max-content)}.node{min-width:0;max-width:100%}.label{white-space:pre-wrap;overflow-wrap:anywhere;padding:3px;min-width:0}.tabs{display:flex;gap:2px;flex-wrap:wrap;border-bottom:1px solid #555;margin:4px 0;padding-bottom:4px}.tabs button{border-radius:4px 4px 0 0}.tabs .selected{border-bottom:2px solid #5aa3f7;background:#404040}.tabpage{padding:4px}.window{border:1px solid #626262;border-radius:4px;margin:10px 0;background:#222;padding:8px;overflow:auto}.windowbar{display:flex;align-items:center;justify-content:space-between;background:#303030;padding:6px;margin:-8px -8px 8px}.tablewrap{overflow:auto;max-height:420px;border:1px solid #666}table{border-collapse:collapse;font-size:13px;width:100%}th,td{padding:4px 8px;border-bottom:1px solid #555;white-space:nowrap;text-align:left}th{position:sticky;top:0;background:#363636}tr.selected{background:#284a6e}tr:hover{background:#333}pre{white-space:pre-wrap;margin:0}svg{display:block;max-width:100%;height:auto}#notice{color:#ffbe6f;white-space:pre-wrap}#dialog{max-width:min(700px,95vw);max-height:90vh;overflow:auto;border:1px solid #777;border-radius:8px;background:#252525;color:#eee}#dialog::backdrop{background:#0009}#dialog h2{font-size:18px}#dialog input[type=text]{width:100%}#dialog .actions{display:flex;flex-wrap:wrap;gap:6px;margin-top:12px}.row{display:flex;gap:6px;align-items:center;flex-wrap:wrap}.muted{color:#aaa}.warn{color:#ffad61}.offline{color:#ff8c8c}#ui{overflow:auto}img{max-width:100%;height:auto}.node>input[type=text]{width:100%;min-width:80px}.unsupported{color:#ffad61;font-size:12px}button.accent{background:#225582}
.calibration-choice{width:min(32rem,75vw);max-width:100%}#gameImageWrap{position:relative;display:inline-block;max-width:100%}#gameImage{display:block;width:min(960px,100%);height:auto}#calibrationOverlay{position:absolute;inset:0;width:100%;height:100%;pointer-events:none}button{min-height:36px;padding:7px 12px}header button,.tabs button{min-height:42px}progress{width:100%;height:18px;display:block;accent-color:#55aaff}.interface-scale{margin-left:auto;display:inline-flex;align-items:center;gap:7px;white-space:nowrap}.interface-scale input{width:130px}.interface-scale output{min-width:3.4em;text-align:center;font-variant-numeric:tabular-nums}.fc-quicklinks{display:inline-flex;align-items:center;gap:6px;flex-wrap:wrap;margin-right:4px}.fc-quicklink{display:inline-flex;align-items:center;gap:6px;padding:6px 9px;border:1px solid #555;border-radius:4px;text-decoration:none;white-space:nowrap;min-height:36px}.fc-quicklink:hover{background:#383838}.fc-status{display:inline-block;width:9px;height:9px;flex:0 0 9px;border-radius:50%;background:#777;box-shadow:0 0 0 1px #9995}.fc-status.active{background:#35b96b;box-shadow:0 0 0 2px #35b96b33}.fc-status.ready,.fc-status.handover,.fc-status.starting{background:#e2b83d;box-shadow:0 0 0 2px #e2b83d33}.fc-status.unresponsive,.fc-status.stopping,.fc-status.error{background:#e05252;box-shadow:0 0 0 2px #e0525233}</style><header><h1>AFC __VERSION__ · Desktop</h1><a href="/" target="_blank" rel="noopener">Compact flight view</a><label><input type="checkbox" id="images"> Live images</label><button id="restart">Restart application</button><span id="status">Connecting…</span><label class="interface-scale">Interface scale <input id="interfaceScale" type="range" min="80" max="200" step="1" value="100" aria-label="Global interface scale"><output id="interfaceScaleValue">100%</output><button type="button" id="interfaceScaleReset">Reset</button></label></header><div id="notice" role="status"></div><section id="livePanel" hidden><fieldset><legend>Live Vision · browser preview</legend><p id="liveInfo"></p><div id="liveFrames" class="row"></div><div id="gameFallback" hidden><p id="gameImageLabel">Game screenshot (not recognition image)</p><div id="gameImageWrap"><img id="gameImage" alt="Game screenshot"><svg id="calibrationOverlay" viewBox="0 0 1000 1000" preserveAspectRatio="none" hidden></svg></div></div></fieldset></section><nav class="tabs"><button id="desktopTab" class="selected">Desktop</button><button id="logsTab">Logdateien</button><span id="windowTabs" class="row"></span></nav><div id="ui"></div><section id="logsPanel" hidden><h2>Logdateien</h2><div class="row"><button id="logsRefresh">Dateiliste aktualisieren</button><a href="/diagnostics/zip" download>Alle Diagnosedateien als ZIP herunterladen</a></div><p id="logsInfo"></p><div id="logsList" class="tablewrap"></div><pre id="logsPreview" style="max-height:60vh;overflow:auto"></pre></section><dialog id="dialog"></dialog><script src="/desktop.js"></script></html>"""

SCRIPT=r"""
'use strict';
const $=id=>document.getElementById(id), ui=$('ui'), dlg=$('dialog'), images=$('images');
let epoch='',token='',connected=false,pending=false,serial=0,pendingRequest='',lastDialog='',lastSignature='',generation=0,pollTimer=null,editing=false,restartWanted=false;
images.checked=false;
let activeView='desktop',returnViews=[],knownWindows=new Set(),latestUI=null;
function anchorSide(anchor){const a=String(anchor||'center').toLowerCase();return ['w','nw','sw'].includes(a)?'left':['e','ne','se'].includes(a)?'right':'center'}
function scaleValue(value){const n=Number(value);return Number.isFinite(n)&&n>=80&&n<=200?Math.round(n):100}
function applyInterfaceScale(value,persist=true){
 const n=scaleValue(value);document.documentElement.style.zoom=String(n/100);
 $('interfaceScale').value=String(n);$('interfaceScaleValue').textContent=n+'%';
 if(persist)try{localStorage.setItem('afc-interface-scale',String(n))}catch{}
 requestAnimationFrame(()=>{for(const box of document.querySelectorAll('#ui div'))if(box._afcResize)box._afcResize()});
}
let savedScale=100;try{savedScale=localStorage.getItem('afc-interface-scale')||100}catch{}
$('interfaceScale').oninput=e=>applyInterfaceScale(e.target.value);
$('interfaceScaleReset').onclick=()=>applyInterfaceScale(100);
applyInterfaceScale(savedScale,false);
function el(t,txt,cls){const n=document.createElement(t);if(txt!==undefined)n.textContent=txt;if(cls)n.className=cls;return n}
function say(t){$('notice').textContent=t||''}
function renderFcStatus(slots){
 const states=new Map((slots||[]).map(x=>[String(x.id),String(x.state||'OFFLINE')]));
 const nav=document.querySelector?.('.fc-quicklinks');
 if(nav){
  for(const a of nav.querySelectorAll('[data-fc-slot]'))if(!states.has(a.dataset.fcSlot))a.remove();
  for(const id of states.keys()){
   if(!/^[A-Z][A-Z0-9_-]{0,15}$/.test(id))continue;
   if(!Array.from(nav.querySelectorAll('[data-fc-slot]')).some(a=>a.dataset.fcSlot===id)){
    const a=el('a',undefined,'fc-quicklink');a.dataset.fcSlot=id;a.href='/fc/'+encodeURIComponent(id);a.target='_blank';a.rel='noopener';
    const dot=el('span',undefined,'fc-status');dot.setAttribute('aria-hidden','true');a.append(dot,document.createTextNode('FC-'+id));nav.append(a);
   }
  }
 }
 for(const link of document.querySelectorAll('[data-fc-slot]')){
  const id=link.dataset.fcSlot,state=states.get(id)||'OFFLINE',dot=link.querySelector('.fc-status');
  if(!dot)continue;
  dot.className='fc-status '+state.toLowerCase().replace(/[^a-z0-9_-]/g,'');
  dot.title=state;
  link.title='FC-'+id+': '+state;
  link.setAttribute('aria-label','Flight Computer '+id+', '+state);
 }
}
async function getToken(){const r=await fetch('/session',{cache:'no-store'});if(!r.ok)throw Error('Server offline');token=(await r.json()).token}
function headers(){return {'X-AFC-Token':token,'Content-Type':'application/json'}}
async function send(p,dialog=false){
 if(!connected||(!dialog&&pending))return;
 if(!dialog)pending=true;
 const req=dialog?'dialog':String(++serial);if(!dialog)pendingRequest=req;
 try{
  const r=await fetch('/desktop/action',{method:'POST',headers:headers(),body:JSON.stringify({...p,epoch,request:req})});
  const d=await r.json();if(!r.ok)throw Error(d.message||'Command refused');say(d.message||'Accepted');
 }catch(e){say(e.message);if(!dialog)pending=false}
}
function button(txt,fn,disabled=false){const b=el('button',txt);b.disabled=disabled;b.onclick=fn;return b}
function calibrationConfirmation(label){if(label==='Calibrate Target')return 'Clear space, target centred, assists stopped?';if(label==='Reset All to Default')return 'Reset all saved calibration regions?';if(['Calibrate Pitch','Calibrate Yaw','Calibrate Roll'].includes(label))return 'Clear space, selected reference, matching throttle? Stay at controls. Roll: aim slightly away from target.';if(['Apply Pitch','Apply Yaw','Apply Roll'].includes(label))return 'Apply only this axis to the selected local profile?';return ''}
function invoke(n){const label=n.text;const restart=['Restart','Install update','Restore previous version'].includes(label);const force=label.startsWith('Force shutdown FC-');if(force&&!confirm(label+'? Unsaved FC data may be lost. No automatic handover.'))return;if(restart&&!confirm(label+'? AFC will close and restart; Elite stays open.'))return;const cal=calibrationConfirmation(label);if(cal&&!confirm(cal))return;if(n.confirm&&!restart&&!force&&!cal&&!confirm((n.tooltip||label)+'? Verify compatibility. Existing data will be backed up when transferring calibration.'))return;if(restart)restartWanted=true;send({action:'invoke',id:n.id,confirm:restart||force||!!cal||!!n.confirm})}
function edit(n,v){send({action:'set',id:n.id,value:v})}
function svgNode(tag,attrs,txt){const n=document.createElementNS('http://www.w3.org/2000/svg',tag);for(const [k,v] of Object.entries(attrs))if(v!==undefined&&v!=='')n.setAttribute(k,v);if(txt!==undefined)n.textContent=txt;return n}
window.addEventListener('resize',()=>{for(const box of document.querySelectorAll('#ui div'))if(box._afcResize)box._afcResize()});
function drawing(n){
 const box=el('div');const w=Math.max(1,n.width||1),h=Math.max(1,n.height||1);
 const responsive=!!n.responsive;
 const s=svgNode('svg',{viewBox:'0 0 '+w+' '+h,width:responsive?'100%':Math.min(1100,w),height:h,style:'background:'+(n.background||'#1c1c1c')+(responsive?';width:100%;height:'+h+'px':'')});
 const plotted=[];
 function resize(){
  const actual=Math.max(1,box.clientWidth||w),scale=actual/w;
  s.setAttribute('viewBox','0 0 '+actual+' '+h);
  for(const [v,q] of plotted){
   const c=q.coords||[];
   if(q.type==='line'||q.type==='polygon'){let pts=[];for(let i=0;i<c.length;i+=2)pts.push(c[i]*scale+','+c[i+1]);v.setAttribute('points',pts.join(' '))}
   if(q.type==='rectangle'){v.setAttribute('x',c[0]*scale);v.setAttribute('width',Math.max(0,c[2]-c[0])*scale)}
   if(q.type==='oval'){v.setAttribute('cx',(c[0]+c[2])/2*scale);v.setAttribute('rx',Math.abs(c[2]-c[0])/2*scale)}
   if(q.type==='text'||q.type==='image')v.setAttribute('x',c[0]*scale)
  }
 }
 for(const q of n.items||[]){
  const c=q.coords||[],col=q.fill||'none',stroke=q.outline||'none',width=Number(q.width)||1;
  let v=null;
  if(q.type==='line'||q.type==='polygon'){let pts=[];for(let i=0;i<c.length;i+=2)pts.push(c[i]+','+c[i+1]);v=svgNode(q.type==='line'?'polyline':'polygon',{points:pts.join(' '),fill:q.type==='line'?'none':col,stroke:q.type==='line'?col:stroke,'stroke-width':width,'stroke-dasharray':q.dash||''})}
  if(q.type==='rectangle')v=svgNode('rect',{x:c[0],y:c[1],width:Math.max(0,c[2]-c[0]),height:Math.max(0,c[3]-c[1]),fill:col,stroke,'stroke-width':width});
  if(q.type==='oval')v=svgNode('ellipse',{cx:(c[0]+c[2])/2,cy:(c[1]+c[3])/2,rx:Math.abs(c[2]-c[0])/2,ry:Math.abs(c[3]-c[1])/2,fill:col,stroke,'stroke-width':width});
  if(q.type==='text')v=svgNode('text',{x:c[0],y:c[1],fill:col,'font-size':q.font?q.font.size+q.font.unit:10,'font-family':q.font?.family||'Segoe UI','font-weight':q.font?.weight||'normal','dominant-baseline':'middle','text-anchor':anchorSide(q.anchor)==='left'?'start':anchorSide(q.anchor)==='right'?'end':'middle'},q.text);
  if(q.type==='image'&&images.checked&&q.image)v=svgNode('image',{x:c[0],y:c[1],width:q.width,height:q.height,href:'data:image/png;base64,'+q.image});
  if(v){if(q.detail)v.append(svgNode('title',{},q.detail));s.append(v);plotted.push([v,q])}
 }
 box.append(s);if(responsive){box.style.width='100%';requestAnimationFrame(resize);box._afcResize=resize}return box
}
function applyFont(v,n){if(n.font?.family){v.style.fontFamily=n.font.family;v.style.fontSize=n.font.size+n.font.unit;v.style.fontWeight=n.font.weight;v.style.fontStyle=n.font.slant==='italic'?'italic':'normal'}}
function children(n,target){
 const raw=(n.children||[]).filter(k=>!['TScrollbar','Scrollbar'].includes(k.kind));
 const kids=raw.some(k=>k.layout?.manager==='grid')?raw:[...raw.filter(k=>k.layout?.side!=='bottom'&&k.layout?.side!=='right'),...raw.filter(k=>k.layout?.side==='right').reverse(),...raw.filter(k=>k.layout?.side==='bottom').reverse()];
 const hasGrid=kids.some(k=>k.layout?.manager==='grid');
 const row=!hasGrid&&kids.some(k=>['left','right'].includes(k.layout?.side));
 const layout=el('div',undefined,'layout '+(hasGrid?'grid':'pack'+(row?' packrow':'')));
 if(hasGrid&&n.grid_columns?.length)layout.style.gridTemplateColumns=n.grid_columns.slice(0,Math.max(...kids.map(k=>Number(k.layout?.column||0)+Number(k.layout?.columnspan||1)))).map(t=>t.weight?'minmax('+t.minimum+'px,'+t.weight+'fr)':'minmax('+t.minimum+'px,max-content)').join(' ');
 if(row&&kids.some(k=>k.layout?.expand==='1'))layout.style.flexWrap='nowrap';
 if(row&&kids.some(k=>k.layout?.side==='left')&&kids.some(k=>k.layout?.side==='right')&&!kids.some(k=>k.layout?.expand==='1'))layout.style.justifyContent='space-between';
 for(const k of kids){
  const v=render(k);v.classList.add('node');
  const l=k.layout||{};
  if(hasGrid&&l.manager==='grid'){
   v.style.gridColumn=(Number(l.column||0)+1)+' / span '+Number(l.columnspan||1);
   v.style.gridRow=(Number(l.row||0)+1)+' / span '+Number(l.rowspan||1);
   if(l.sticky?.includes('e')&&l.sticky?.includes('w'))v.style.justifySelf='stretch';
   if(l.sticky?.includes('n')&&l.sticky?.includes('s'))v.style.alignSelf='stretch';
  }else if(l.manager==='place'){v.style.marginLeft=Math.max(0,Number(l.x)||0)+'px'}
  if(l.expand==='1')v.style.flex=row?'1 1 0':'1 1 auto';
  if(l.manager==='pack'&&!row&& !['x','both'].includes(l.fill))v.style.alignSelf=anchorSide(l.anchor)==='left'?'flex-start':anchorSide(l.anchor)==='right'?'flex-end':'center';
  if(l.manager==='pack'&&row&&['y','both'].includes(l.fill))v.style.alignSelf='stretch';
  if(l.manager==='grid'&&!l.sticky?.includes('e')&&!l.sticky?.includes('w'))v.style.justifySelf='center';
  if(k.tooltip)v.title=k.tooltip;applyFont(v,k);
  layout.append(v)
 }
 target.append(layout)
}
function render(n){
 const k=n.kind;let v;
 if(['Tk','Toplevel','TFrame','Frame','TLabelframe','Labelframe'].includes(k)){
  v=el(k.toLowerCase().includes('labelframe')?'fieldset':'div');
  if(k.toLowerCase().includes('labelframe'))v.append(el('legend',n.text));if(n.background?.startsWith('#'))v.style.background=n.background;if(n.border)v.style.border=n.border+'px solid '+(n.border_color||'#60646b');children(n,v);return v
 }
 if(k==='TNotebook'){
  v=el('div');const bar=el('div',undefined,'tabs');
  for(const t of n.tabs||[]){const b=button(t.text,()=>send({action:'tab',id:n.id,value:t.id}),t.state==='disabled'||pending);if(t.id===n.selected)b.classList.add('selected');bar.append(b)}
  const p=el('div',undefined,'tabpage');for(const c of n.children||[])p.append(render(c));v.append(bar,p);return v
 }
 if(['TLabel','Label','notice'].includes(k)){
  v=el('div',n.text,'label');if(n.foreground?.startsWith('#'))v.style.color=n.foreground;if(n.background?.startsWith('#'))v.style.background=n.background;
  applyFont(v,n);v.style.textAlign=anchorSide(n.anchor);
  if(images.checked&&n.image){const im=el('img');im.src='data:image/png;base64,'+n.image;v.prepend(im)}return v
 }
 if(['TButton','Button'].includes(k)){const b=button(n.text,()=>invoke(n),n.disabled||pending);if(n.background?.startsWith('#'))b.style.background=n.background;if(n.foreground==='white'||n.foreground?.startsWith('#'))b.style.color=n.foreground;applyFont(b,n);b.style.textAlign=anchorSide(n.anchor);if(n.relief==='sunken'&&n.highlight)b.style.border='2px solid '+n.highlight;if(n.tooltip)b.title=n.tooltip;if(n.static_icon){const im=el('img');im.src='data:image/png;base64,'+n.static_icon;im.style.cssText='width:22px;height:22px;object-fit:contain;vertical-align:middle;margin-right:5px';b.prepend(im)}return b}
 if(['TCheckbutton','Checkbutton','TRadiobutton','Radiobutton'].includes(k)){
  v=el('label');const inp=el('input');inp.type=k.toLowerCase().includes('radio')?'radio':'checkbox';inp.checked=n.checked;inp.disabled=n.disabled||pending;inp.onchange=()=>invoke(n);v.append(inp,el('span',n.text));return v
 }
 if(k==='TCombobox'){
  if(n.readonly){v=el('select');if(!(n.values||[]).includes(n.value)){const blank=el('option',n.value||'—');blank.value=n.value;v.append(blank)}for(const x of n.values||[]){const o=el('option',x);o.value=x;v.append(o)}v.value=n.value;v.onchange=()=>{edit(n,v.value);v.blur()};if((n.values||[]).some(x=>x.startsWith('Screen_Regions.')||x.includes('.subregion.'))){v.classList.add('calibration-choice');v.title=n.value||'Choose calibration region'}}
  else{v=el('input');v.value=n.value;const list=el('datalist');list.id='list-'+n.id;for(const x of n.values||[]){const o=el('option');o.value=x;list.append(o)}v.setAttribute('list',list.id);v.onchange=()=>edit(n,v.value);const wrap=el('div');wrap.append(v,list);v.disabled=n.disabled||pending;return wrap}
  v.disabled=n.disabled||pending;return v
 }
 if(['TEntry','Entry','TSpinbox','Spinbox'].includes(k)){
  v=el('input');v.type=k.toLowerCase().includes('spinbox')?'number':'text';v.value=n.value;
  if(v.type==='number'){if(n.min!=='')v.min=n.min;if(n.max!=='')v.max=n.max;v.step=n.step||'any'}
  v.disabled=n.disabled||pending;v.readOnly=n.readonly;v.onchange=()=>{edit(n,v.value);v.blur()};v.onkeydown=e=>{if(e.key==='Enter')v.blur()};return v
 }
 if(['Scale','TScale'].includes(k)){
  v=el('label');const input=el('input');input.type='range';input.min=n.min;input.max=n.max;input.step=n.step||.01;input.value=n.value;input.disabled=n.disabled||pending;const out=el('span',n.value);input.oninput=()=>out.textContent=input.value;input.onchange=()=>edit(n,Number(input.value));v.append(input,out);return v
 }
 if(k==='TProgressbar'){v=el('progress');v.max=n.max||100;v.value=n.value;v.style.width='100%';return v}
 if(k==='Text'&&n.log_order){v=el('div');v.dataset.logId=n.id;v.dataset.order=n.log_order;v.dataset.auto=String(n.log_auto!==false);v.style.cssText='white-space:pre-wrap;overflow:auto;overflow-wrap:anywhere;min-width:0;width:100%;height:'+Math.max(100,Math.min(400,(n.rows||5)*21))+'px;background:#161616;border:1px solid #555;padding:5px;font:13px Consolas,monospace';for(const line of n.log_lines||[]){const row=el('div',line.text);row.style.color=line.color;v.append(row)}return v}
 if(k==='Text'){v=el('textarea');v.rows=Math.max(2,Math.min(18,n.rows||5));v.value=n.value;v.readOnly=n.disabled;v.onchange=()=>edit(n,v.value);if(n.log_order){v.dataset.logId=n.id;v.dataset.order=n.log_order;v.style.fontFamily='Consolas,monospace';v.style.background='#161616'}return v}
 if(k==='Listbox'){v=el('select');v.size=Math.min(12,Math.max(3,(n.values||[]).length));for(const [i,x] of (n.values||[]).entries()){const o=el('option',x);o.value=i+(n.offset||0);o.selected=(n.selected||[]).includes(Number(o.value));v.append(o)}v.onchange=()=>send({action:'select',id:n.id,value:Number(v.value)});v.disabled=n.disabled||pending;return v}
 if(k==='Treeview'){
  v=el('div',undefined,'tablewrap');const t=el('table'),head=el('thead'),hr=el('tr');for(const c of n.headers||[])hr.append(el('th',c));head.append(hr);t.append(head);const body=el('tbody');
  for(const row of n.rows||[]){const tr=el('tr');if((n.selected||[]).includes(row.id))tr.classList.add('selected');
   for(const [i,x] of row.values.entries()){const td=el('td',x);td.onclick=()=>send({action:'select',id:n.id,value:row.id});if((n.editable||[]).includes(i)){const b=button('✎',()=>send({action:'cell',id:n.id,value:row.id,column:i}),pending);b.title='Edit / toggle cell';b.onclick=e=>{e.stopPropagation();send({action:'cell',id:n.id,value:row.id,column:i})};td.append(' ',b)}tr.append(td)}
   if(!row.values.length){const td=el('td',row.text);td.onclick=()=>send({action:'select',id:n.id,value:row.id});tr.append(td)}
   if(row.has_children&&tr.firstChild)tr.firstChild.prepend(button(row.open?'−':'+',e=>send({action:'expand',id:n.id,value:row.id})));
   body.append(tr)
  }t.append(body);v.append(t);return v
 }
 if(k==='Canvas'){if(n.children?.length){v=el('div');children(n,v);return v}return drawing(n)}
 if(k==='TSeparator'||k==='Separator')return el('hr');
 if(k==='TScrollbar'||k==='Scrollbar')return el('span');
 return el('div','Unsupported native widget: '+k+' '+n.text,'unsupported')
}
function selectView(id){
 if(activeView!==id){returnViews.push(activeView);activeView=id}
 lastSignature='';renderUI(latestUI,true);
}
function livePreviews(win){
 const group=el('fieldset');group.append(el('legend','Live Vision · browser preview'));
 if(!images.checked){group.append(el('p','Images off. Enable Live images above. Recognition continues.'));return group}
 const frames=win.web_previews||[];
 if(!frames.length){group.append(el('p','Images on · waiting for a recognition frame…'));return group}
 const grid=el('div');grid.style.cssText='display:flex;flex-wrap:wrap;gap:12px;align-items:flex-start';
 for(const frame of frames){if(!frame.image)continue;const panel=el('div');panel.append(el('p',frame.kind+' · '+frame.age+' s old'));const im=el('img');im.alt=frame.kind;im.src='data:image/jpeg;base64,'+frame.image;im.style.cssText='display:block;max-width:100%;height:auto';panel.append(im);grid.append(panel)}
 group.append(grid);return group
}
function renderUI(s,force=false){
 if(!s?.main)return;
 latestUI=s;
 const windows=s.windows||[],ids=new Set(windows.map(w=>w.id));
 const added=windows.filter(w=>!knownWindows.has(w.id));
 if(added.length){if(activeView!==added[added.length-1].id)returnViews.push(activeView);activeView=added[added.length-1].id}
 if(activeView!=='desktop'&&activeView!=='logs'&&!ids.has(activeView)){
  let previous;while(returnViews.length){const v=returnViews.pop();if(v==='desktop'||v==='logs'||ids.has(v)){previous=v;break}}
  activeView=previous||'desktop';
 }
 knownWindows=ids;
 returnViews=returnViews.filter(v=>v==='desktop'||v==='logs'||ids.has(v)).slice(-30);
 const sig=JSON.stringify(s)+'|'+pending+'|'+activeView;
 if(!force&&sig===lastSignature)return;
 const focus=document.activeElement;
 if(!force&&!added.length&&ui.contains(focus)&&['INPUT','TEXTAREA','SELECT'].includes(focus.tagName)&&!focus.readOnly&&!pending)return;
 lastSignature=sig;
 $('desktopTab').classList.toggle('selected',activeView==='desktop');
 $('logsTab').classList.toggle('selected',activeView==='logs');
 const tabs=$('windowTabs');tabs.replaceChildren();
 for(const win of windows){
  const pair=el('span',undefined,'row');
  const label=button(win.title||'Window',()=>selectView(win.id));
  label.classList.toggle('selected',activeView===win.id);
  const close=button('×',()=>send({action:'close',id:win.id}),pending);
  close.title='Close '+win.title;pair.append(label,close);tabs.append(pair)
 }
 ui.hidden=activeView==='logs';$('logsPanel').hidden=activeView!=='logs';
 if(activeView==='logs')return;
 if(activeView!=='desktop'){
  const win=windows.find(w=>w.id===activeView);
  if(win){const box=el('div',undefined,'window'),bar=el('div',undefined,'windowbar');bar.append(el('strong',win.title));box.append(bar);box.append(render(win));ui.replaceChildren(box);return}
 }
 const main=el('div',undefined,'window');
 const top=el('div',undefined,'windowbar');top.append(el('strong',s.title||'EDAutopilot'));main.append(top);
 const quick=el('div',undefined,'row');quick.append(el('span','Capture Method: '+(s.capture?.method||'—')+' | '+(s.capture?.error||'')+' | Throttle: '+(s.profile||'—')));
 const select=el('select');for(const method of ['MSS','WGC']){const o=el('option',method);o.value=method;select.append(o)}select.value=s.capture?.method||'MSS';select.disabled=!s.idle||pending;select.onchange=()=>send({action:'capture',value:select.value});quick.append(select);main.append(quick);
 const previousLogs=new Map([...ui.querySelectorAll('[data-log-id]')].map(t=>[t.dataset.logId,{order:t.dataset.order,top:t.scrollTop,height:t.scrollHeight,client:t.clientHeight,atLive:t.dataset.order==='Newest first'?t.scrollTop<4:t.scrollHeight-t.clientHeight-t.scrollTop<4}]));
 main.append(render(s.main));ui.replaceChildren(main);
 for(const t of ui.querySelectorAll('[data-log-id]')){const old=previousLogs.get(t.dataset.logId);const newest=t.dataset.order==='Newest first';if(!old||old.order!==t.dataset.order||t.dataset.auto==='true')t.scrollTop=newest?0:t.scrollHeight;else t.scrollTop=old.top}
}
function showDialog(d){
 if(!d){if(dlg.open)dlg.close();lastDialog='';return}
 if(d.id===lastDialog)return;lastDialog=d.id;dlg.replaceChildren(el('h2',d.title),el('pre',d.message));
 const actions=el('div',undefined,'actions'),reply=(v,cancel=false)=>{for(const b of dlg.querySelectorAll('button'))b.disabled=true;send({action:'dialog',id:d.id,value:v,cancel},true)};
 if(d.kind==='message'){for(const o of d.options||['ok'])actions.append(button(o,()=>reply(o)))}
 else if(d.kind==='file'){const inp=el('input');inp.type='text';inp.value=d.initial||'';dlg.append(inp);actions.append(button('OK',()=>reply(inp.value)),button('Cancel',()=>reply('',true)))}
 else if(d.kind==='link'){try{const url=new URL(d.message);if(['https:','http:'].includes(url.protocol)){const a=el('a','Open in this browser');a.href=url.href;a.target='_blank';a.rel='noopener';dlg.append(a)}}catch{}actions.append(button('Close',()=>reply('ok')))}
 else if(d.kind==='curve'){
  const rows=el('div'),plot=el('div');dlg.append(plot,rows);let vals=(d.rows||[]).map(r=>r.slice());
  function paint(){
   rows.replaceChildren();const s=svgNode('svg',{viewBox:'0 0 400 145',width:400,height:145});const maxY=Math.max(1,...vals.map(v=>v[1])),minX=Math.log10(Math.max(.01,Math.min(...vals.map(v=>v[0])))),maxX=Math.max(minX+.01,Math.log10(Math.max(.01,...vals.map(v=>v[0]))));
   const pts=vals.slice().sort((a,b)=>a[0]-b[0]).map(r=>[25+350*(Math.log10(Math.max(.01,r[0]))-minX)/(maxX-minX),125-105*r[1]/maxY]);s.append(svgNode('polyline',{points:pts.map(r=>r.join(',')).join(' '),fill:'none',stroke:'#5daaff','stroke-width':2}));for(const p of pts)s.append(svgNode('circle',{cx:p[0],cy:p[1],r:3,fill:'#ff6c6c'}));plot.replaceChildren(s);
   vals.forEach((r,i)=>{const row=el('div',undefined,'row'),x=el('input'),y=el('input');x.type=y.type='number';x.step=y.step='any';x.value=r[0];y.value=r[1];x.onchange=()=>{r[0]=Number(x.value);paint()};y.onchange=()=>{r[1]=Number(y.value);paint()};row.append(x,y,button('Delete',()=>{vals.splice(i,1);paint()},vals.length<=2));rows.append(row)})
  }paint();actions.append(button('Add point',()=>{vals.push([Math.min(180,(vals.at(-1)?.[0]||1)+1),vals.at(-1)?.[1]||1]);paint()}),button('Apply',()=>reply(vals)),button('Cancel',()=>reply(null,true)))
 }
 dlg.append(actions);if(!dlg.open)dlg.showModal();dlg.oncancel=e=>{e.preventDefault();reply(null,true)}
}
async function poll(g){
 if(g!==generation)return;
 try{
  const r=await fetch('/desktop/state?images='+(images.checked?'1':'0'),{headers:headers(),cache:'no-store'});
  if(r.status===403)throw Error('Private-network access only');
  if(!r.ok){const e=await r.json().catch(()=>({}));throw Error('HTTP '+r.status+': '+(e.message||'Desktop response failed')+(e.detail?' · '+e.detail:''))}
  const s=await r.json();
  renderFcStatus(s.slots||[]);
  if(!connected||s.epoch!==epoch||!token){if(epoch&&s.epoch!==epoch){location.reload();return}await getToken();epoch=s.epoch;pending=false;lastSignature='';restartWanted=false}
  connected=true;
  $('status').textContent=s.restarting?'Restarting…':s.error?'Desktop snapshot error':s.busy?'Working…':s.ready?'Connected':'Loading desktop…';
  if(s.result?.request&&s.result.request===pendingRequest){if(pending){pending=false;say(s.result.message||'');lastSignature=''}}
  if(s.error)say(s.error);
  if(s.restarting)restartWanted=true;
  renderUI(s.ui);showDialog(s.dialog);
 }catch(e){connected=false;$('status').textContent=restartWanted?'Restarting · reconnecting…':'Disconnected · reconnecting…';if(!restartWanted)say(e.message);pending=false}
 if(g===generation)pollTimer=setTimeout(()=>poll(g),connected?1000:2500)
}
$('restart').onclick=()=>{if(confirm('Restart AFC completely? Elite stays open.')){restartWanted=true;send({action:'restart',confirm:true})}};
function calibrationRegion(root){
 function find(n,label){if(!n)return null;if(['TLabelframe','Labelframe'].includes(n.kind)&&n.text===label)return n;for(const c of n.children||[]){const result=find(c,label);if(result)return result}return null}
 function read(group){if(!group)return null;const kids=group.children||[],combo=kids.find(n=>n.kind==='TCombobox');if(!combo||combo.disabled||!combo.value||!(combo.values||[]).includes(combo.value))return null;
 const inputs=kids.filter(n=>['Spinbox','TSpinbox'].includes(n.kind)).sort((a,b)=>Number(a.layout?.row||0)-Number(b.layout?.row||0));
 if(inputs.length!==4||inputs.some(n=>String(n.value??'').trim()===''))return null;
 const r=inputs.map(n=>Number(n.value));if(r.some(x=>!Number.isFinite(x)||x<0||x>1)||r[0]>=r[2]||r[1]>=r[3])return null;return {key:combo.value,rect:r}}
 const group=find(root,'Region Calibration'),parent=read(group);if(!parent)return null;
 const child=read(find(group,'Sub-Region Calibration'));if(!child)return parent;
 const [l,t,r,b]=parent.rect,[x,y,u,v]=child.rect;
 return {key:child.key,rect:[l+x*(r-l),t+y*(b-t),l+u*(r-l),t+v*(b-t)]}
}
function drawCalibrationRegion(selection){
 const overlay=$('calibrationOverlay');overlay.replaceChildren();overlay.hidden=!selection;
 $('gameImageLabel').textContent=selection?'Calibration preview · '+selection.key:'Game screenshot (not recognition image)';
 if(!selection)return;
 const [l,t,r,b]=selection.rect.map(v=>v*1000);
 overlay.append(svgNode('rect',{x:l,y:t,width:r-l,height:b-t,fill:'none',stroke:'#28ff66','stroke-width':2,'vector-effect':'non-scaling-stroke'}))
}
let liveBusy=false,liveEpoch=0;
async function refreshLive(){
 if(!images.checked||liveBusy)return;
 liveBusy=true;const g=liveEpoch;
 try{
  const r=await fetch('/desktop/previews',{cache:'no-store'});if(!r.ok)throw Error('HTTP '+r.status);
  const d=await r.json();if(g!==liveEpoch||!images.checked)return;
  const frames=d.frames||[],host=$('liveFrames');host.replaceChildren();
  for(const frame of frames){if(!frame.image)continue;const panel=el('div');panel.append(el('p',frame.kind+' · '+frame.age+' s old'+(frame.age>3?' (last sample)':'')));const im=el('img');im.alt=frame.kind;im.src='data:image/jpeg;base64,'+frame.image;panel.append(im);host.append(panel)}
  const selection=activeView==='desktop'?calibrationRegion(latestUI?.main):null;
  const fallback=!!selection||!frames.some(f=>f.age<=3);
  drawCalibrationRegion(null);
  $('liveInfo').textContent=(d.lighthouse?'Lighthouse: blind search · ':'')+(d.reason||'Recognition frames')+(fallback?' · showing game screenshot when available':'');
  $('gameFallback').hidden=!fallback;
  if(fallback){const shot=await fetch('/image?t='+Date.now(),{cache:'no-store'});if(g!==liveEpoch||!images.checked)return;if(!shot.ok){$('liveInfo').textContent+=' · game screenshot unavailable';$('gameFallback').hidden=true;return}const blob=await shot.blob();if(g!==liveEpoch||!images.checked)return;const im=$('gameImage'),old=im.dataset.url;im.src=im.dataset.url=URL.createObjectURL(blob);if(old)URL.revokeObjectURL(old);drawCalibrationRegion(selection)}
 }catch(e){if(g===liveEpoch&&images.checked)$('liveInfo').textContent='Live preview: '+e.message}
 finally{liveBusy=false}
}
images.onchange=()=>{liveEpoch++;$('livePanel').hidden=!images.checked;if(images.checked){$('liveInfo').textContent='Requesting frames…';refreshLive()}else{const im=$('gameImage');if(im.dataset.url)URL.revokeObjectURL(im.dataset.url);delete im.dataset.url;im.removeAttribute('src');$('liveFrames').replaceChildren();$('gameFallback').hidden=true;drawCalibrationRegion(null)}};
setInterval(refreshLive,1000);
$('desktopTab').onclick=()=>selectView('desktop');
$('logsTab').onclick=()=>{selectView('logs');refreshLogs()};
async function refreshLogs(){
 const info=$('logsInfo');info.textContent='Dateiliste wird geladen…';
 try{
 const r=await fetch('/diagnostics/list',{cache:'no-store'}),data=await r.json();
 if(!r.ok)throw Error(data.message||'Dateiliste nicht verfügbar');
 const table=el('table'),head=el('tr');
 for(const name of ['Gruppe','Dateiname','Größe','Geändert','Aktionen'])head.append(el('th',name));
 table.append(head);
 for(const f of data.files){
 const tr=el('tr');for(const val of [f.group,f.name,Math.ceil(f.size/1024).toLocaleString()+' KiB',f.modified.replace('T',' ')])tr.append(el('td',val));
 const actions=el('td'),a=el('a','Herunterladen');a.href='/diagnostics/download?id='+encodeURIComponent(f.id);a.download=f.name;
 if(f.view)actions.append(button('Anzeigen',async()=>{
 try{const res=await fetch('/diagnostics/view?id='+encodeURIComponent(f.id)),d=await res.json();if(!res.ok)throw Error(d.message);$('logsPreview').textContent=f.name+(d.truncated?' (letzte 256 KiB)':'')+'\n\n'+d.text}catch(e){info.textContent=e.message}
 }),document.createTextNode(' '));
 actions.append(a);tr.append(actions);table.append(tr)
 }
 $('logsList').replaceChildren(table);info.textContent=data.files.length+' Dateien · Vorschau maximal letzte 256 KiB'
 }catch(e){info.textContent=e.message}
}
$('logsRefresh').onclick=refreshLogs;
poll(generation);
"""
