"""Self-contained interactive network page. No CDN, no build step, opens from disk."""

from __future__ import annotations

import json
from pathlib import Path

from .analyze import clusters, layers, rank
from .graph import CodeGraph

PALETTE = [
    "#d97757",
    "#7fa8b8",
    "#7fb07a",
    "#d9a55a",
    "#b98bc9",
    "#78b0ac",
    "#e79070",
    "#9cc2d1",
    "#9ac795",
    "#e8bd7f",
    "#cea6db",
    "#95c8c4",
]

PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>__TITLE__</title>
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'%3E%3Ccircle cx='50' cy='50' r='44' fill='%23d97757'/%3E%3C/svg%3E"><style>
:root{color-scheme:dark}*{box-sizing:border-box}
*{scrollbar-width:thin;scrollbar-color:#4a4844 transparent}
::-webkit-scrollbar{width:10px;height:10px}
::-webkit-scrollbar-track{background:transparent}
::-webkit-scrollbar-thumb{background:#3a3936;border-radius:6px;border:2px solid transparent;background-clip:content-box}
::-webkit-scrollbar-thumb:hover{background:#d97757;background-clip:content-box}
::-webkit-scrollbar-corner{background:transparent}
body{margin:0;background:#1f1e1d;color:#e8e6de;font-family:ui-monospace,"Cascadia Code",Consolas,monospace;overflow:hidden}
#hud{position:fixed;inset:0 0 auto 0;height:52px;padding:0 14px;display:grid;
     grid-template-columns:auto 1fr auto;align-items:center;gap:14px;
     background:rgba(31,30,29,.96);border-bottom:1px solid #3a3936;font-size:13px;z-index:3}
#hud b{color:#d97757}.dim{color:#8a8779}
#brand{display:flex;align-items:center;gap:9px;white-space:nowrap}
#brand .name{color:#d97757;font-weight:700}
#chips{display:flex;gap:5px}
.chip{background:#262624;border:1px solid #33322f;border-radius:999px;padding:2px 9px;
      font-size:11px;color:#a19e94;white-space:nowrap}
.chip b{color:#e8e6de;font-weight:600}
#tools{display:flex;align-items:center;gap:8px;justify-self:end}
#tabs::-webkit-scrollbar{display:none}
.iconbtn{display:flex;align-items:center;gap:6px;background:#262624;border:1px solid #3a3936;
         border-radius:6px;padding:4px 9px;font-size:12px;color:#8a8779;cursor:pointer}
.iconbtn:hover{border-color:#d97757;color:#c9c6ba}
.iconbtn.on{color:#d97757;border-color:#d97757}
#status{font-size:11px;color:#8a8779;max-width:230px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
input{background:#262624;border:1px solid #3a3936;color:#e8e6de;border-radius:6px;padding:4px 8px;font:inherit;font-size:12px;width:190px}
input:focus{outline:none;border-color:#d97757}
#tabs{display:flex;gap:2px;background:#232220;border:1px solid #3a3936;border-radius:8px;padding:2px;
      justify-self:center;overflow-x:auto;max-width:100%;scrollbar-width:none}
.tab{display:flex;gap:6px;align-items:center;padding:4px 9px;border-radius:6px;cursor:pointer;
     font-size:12px;color:#8a8779;user-select:none;white-space:nowrap}
.tab:hover{background:#2e2d2a;color:#c9c6ba}
.tab.on{background:#31302d;color:#d97757}
.tab svg.ph{width:14px;height:14px}
.tab kbd{background:#1f1e1d;border:1px solid #3a3936;border-radius:4px;padding:0 4px;
         font-size:10px;color:#6f6c63;font-family:inherit}
.tab.on kbd{border-color:#d97757;color:#d97757}
.dd{position:relative;user-select:none}
.dd-btn{background:#262624;border:1px solid #3a3936;border-radius:6px;padding:4px 10px;font-size:12px;
        cursor:pointer;display:flex;gap:10px;align-items:center;min-width:118px;justify-content:space-between}
.dd-btn:hover{border-color:#d97757}
.dd-btn .car{color:#8a8779;font-size:10px}
.dd-menu{position:absolute;top:calc(100% + 5px);left:0;background:#262624;border:1px solid #3a3936;
         border-radius:8px;padding:4px;min-width:190px;box-shadow:0 12px 30px rgba(0,0,0,.5);display:none;z-index:9}
.dd-menu.open{display:block}
.dd-item{padding:6px 9px;border-radius:5px;cursor:pointer;font-size:12px;display:flex;gap:8px;align-items:baseline}
.dd-item:hover{background:#31302d}
.dd-item.on{color:#d97757}
.dd-item small{color:#8a8779}
#console{position:fixed;left:0;right:0;bottom:0;height:38vh;background:#181817;border-top:1px solid #3a3936;
         display:none;flex-direction:column;z-index:5}
#console.open{display:flex}
#out{flex:1;overflow-y:auto;padding:10px 14px;font-size:12.5px;white-space:pre-wrap;line-height:1.5;color:#c9c6ba}
#out .cmd{color:#d97757}
#out .err{color:#ff6b6b}
#prompt{display:flex;gap:8px;align-items:center;padding:8px 14px;border-top:1px solid #2b2a28}
#prompt span{color:#d97757}
#cmd{flex:1;width:auto;background:transparent;border:none;padding:0;font-size:13px}
#cmd:focus{outline:none}
#legend{position:fixed;right:16px;top:68px;max-height:72vh;overflow-y:auto;background:rgba(38,38,36,.95);
        border:1px solid #3a3936;border-radius:10px;padding:12px 14px;font-size:12px;z-index:2;max-width:260px;
        box-shadow:0 10px 28px rgba(0,0,0,.35)}
#legend div{display:flex;gap:8px;align-items:center;padding:2px 0;cursor:pointer}
#legend .sw{width:10px;height:10px;border-radius:50%;flex:none}
#tip{position:fixed;background:#262624;border:1px solid #3a3936;border-radius:6px;padding:6px 9px;font-size:12px;
     pointer-events:none;opacity:0;z-index:4;max-width:460px;word-break:break-all}
canvas{display:block}
svg.ph{width:15px;height:15px;flex:none;fill:currentColor;vertical-align:-2px}
.dd-btn svg.ph,#prompt svg.ph{color:#d97757}
#hud .hint svg.ph{color:#8a8779;width:13px;height:13px}
</style></head><body>
<svg width="0" height="0" style="position:absolute" aria-hidden="true"><defs>
<symbol id="ph-graph" viewBox="0 0 256 256"><path d="M200,152a31.84,31.84,0,0,0-19.53,6.68l-23.11-18A31.65,31.65,0,0,0,160,128c0-.74,0-1.48-.08-2.21l13.23-4.41A32,32,0,1,0,168,104c0,.74,0,1.48.08,2.21l-13.23,4.41A32,32,0,0,0,128,96a32.59,32.59,0,0,0-5.27.44L115.89,81A32,32,0,1,0,96,88a32.59,32.59,0,0,0,5.27-.44l6.84,15.4a32,32,0,0,0,0,50.16l-6.84,15.4A32.59,32.59,0,0,0,96,168a32,32,0,1,0,19.89,7l6.84-15.4a32.24,32.24,0,0,0,20.58-2.16l23.11,18A31.93,31.93,0,1,0,200,152Zm0-64a16,16,0,1,1-16,16A16,16,0,0,1,200,88ZM80,56A16,16,0,1,1,96,72,16,16,0,0,1,80,56ZM96,216a16,16,0,1,1,16-16A16,16,0,0,1,96,216Zm16-88a16,16,0,1,1,16,16A16,16,0,0,1,112,128Zm88,72a16,16,0,1,1,16-16A16,16,0,0,1,200,200Z"></path></symbol>
<symbol id="ph-search" viewBox="0 0 256 256"><path d="M229.66,218.34l-50.07-50.06a88.11,88.11,0,1,0-11.31,11.31l50.06,50.07a8,8,0,0,0,11.32-11.32ZM40,112a72,72,0,1,1,72,72A72.08,72.08,0,0,1,40,112Z"></path></symbol>
<symbol id="ph-caret" viewBox="0 0 256 256"><path d="M213.66,101.66l-80,80a8,8,0,0,1-11.32,0l-80-80A8,8,0,0,1,53.66,90.34L128,164.69l74.34-74.35a8,8,0,0,1,11.32,11.32Z"></path></symbol>
<symbol id="ph-terminal" viewBox="0 0 256 256"><path d="M117.31,134l-72,64a8,8,0,1,1-10.63-12L100,128,34.69,70A8,8,0,1,1,45.32,58l72,64a8,8,0,0,1,0,12ZM216,184H120a8,8,0,0,0,0,16h96a8,8,0,0,0,0-16Z"></path></symbol>
<symbol id="ph-cursor" viewBox="0 0 256 256"><path d="M169.64,134.33,54.55,101.28a8,8,0,0,1,.36-15.47l152-40.4a8,8,0,0,1,9.79,9.55L179.05,207a8,8,0,0,1-15.44.61Z"></path></symbol>
<symbol id="ph-pulse" viewBox="0 0 256 256"><path d="M240,128a8,8,0,0,1-8,8H203l-24.79,52.63a8,8,0,0,1-14.42-.15l-38.11-88.9-22.4,47.62A8,8,0,0,1,96,152H24a8,8,0,0,1,0-16H90.91l28.72-61A8,8,0,0,1,134,75l38.65,90.19,18.14-38.51A8,8,0,0,1,198,120h34A8,8,0,0,1,240,128Z"></path></symbol>
<symbol id="ph-folder" viewBox="0 0 256 256"><path d="M216,72H131.31L104,44.69A15.86,15.86,0,0,0,92.69,40H40A16,16,0,0,0,24,56V200.62A15.4,15.4,0,0,0,39.38,216H216.89A15.13,15.13,0,0,0,232,200.89V88A16,16,0,0,0,216,72ZM40,56H92.69l16,16H40ZM216,200H40V88H216Z"></path></symbol>
<symbol id="ph-file" viewBox="0 0 256 256"><path d="M213.66,82.34l-56-56A8,8,0,0,0,152,24H56A16,16,0,0,0,40,40V216a16,16,0,0,0,16,16H200a16,16,0,0,0,16-16V88A8,8,0,0,0,213.66,82.34ZM160,51.31,188.69,80H160ZM200,216H56V40h88V88a8,8,0,0,0,8,8h48V216Z"></path></symbol>
<symbol id="ph-flow" viewBox="0 0 256 256"><path d="M213.66,181.66l-32,32a8,8,0,0,1-11.32-11.32L188.69,184H48a8,8,0,0,1,0-16H188.69l-18.35-18.34a8,8,0,0,1,11.32-11.32l32,32A8,8,0,0,1,213.66,181.66Zm-139.32-64a8,8,0,0,0,11.32-11.32L67.31,88H208a8,8,0,0,0,0-16H67.31L85.66,53.66A8,8,0,0,0,74.34,42.34l-32,32a8,8,0,0,0,0,11.32Z"></path></symbol>
<symbol id="ph-stack" viewBox="0 0 256 256"><path d="M12.16,132.16l112,64a8,8,0,0,0,7.94,0l112-64a8,8,0,0,0,0-13.9l-112-64a8,8,0,0,0-7.94,0l-112,64a8,8,0,0,0,0,13.9ZM128,70.41,223.87,125,128,179.59,32.13,125Zm115.83,89.75a8,8,0,0,1-3,10.9l-112,64a8,8,0,0,1-7.94,0l-112-64a8,8,0,0,1,7.94-13.9L128,215.59l108.1-61.77A8,8,0,0,1,243.83,160.16Z"></path></symbol>
<symbol id="ph-squares" viewBox="0 0 256 256"><path d="M104,40H56A16,16,0,0,0,40,56v48a16,16,0,0,0,16,16h48a16,16,0,0,0,16-16V56A16,16,0,0,0,104,40Zm0,64H56V56h48v48Zm96-64H152a16,16,0,0,0-16,16v48a16,16,0,0,0,16,16h48a16,16,0,0,0,16-16V56A16,16,0,0,0,200,40Zm0,64H152V56h48v48Zm-96,32H56a16,16,0,0,0-16,16v48a16,16,0,0,0,16,16h48a16,16,0,0,0,16-16V152A16,16,0,0,0,104,136Zm0,64H56V152h48v48Zm96-64H152a16,16,0,0,0-16,16v48a16,16,0,0,0,16,16h48a16,16,0,0,0,16-16V152A16,16,0,0,0,200,136Zm0,64H152V152h48v48Z"></path></symbol>
<symbol id="ph-grid" viewBox="0 0 256 256"><path d="M200,40H56A16,16,0,0,0,40,56V200a16,16,0,0,0,16,16H200a16,16,0,0,0,16-16V56A16,16,0,0,0,200,40ZM120,120H56V56h64Zm16-64h64v64H136ZM56,136h64v64H56Zm144,64H136V136h64v64Z"></path></symbol>
<symbol id="ph-target" viewBox="0 0 256 256"><path d="M232,128a8,8,0,0,1-8,8H207.6a80.11,80.11,0,0,1-71.6,71.6V224a8,8,0,0,1-16,0V207.6A80.11,80.11,0,0,1,48.4,136H32a8,8,0,0,1,0-16H48.4A80.11,80.11,0,0,1,120,48.4V32a8,8,0,0,1,16,0V48.4A80.11,80.11,0,0,1,207.6,120H224A8,8,0,0,1,232,128Zm-40,0a64,64,0,1,0-64,64A64.07,64.07,0,0,0,192,128Z"></path></symbol>
</defs></svg>
<div id="hud">
<div id="brand"><svg class="ph" style="color:#d97757"><use href="#ph-graph"/></svg>
<span class="name">__TITLE__</span><span id="chips"></span></div>
<div id="tabs">
  <div class="tab on" data-v="folder" data-key="1" title="folders: one node per directory"><svg class="ph"><use href="#ph-folder"/></svg><span>folders</span></div>
  <div class="tab" data-v="tree" data-key="2" title="file tree"><svg class="ph"><use href="#ph-file"/></svg><span>tree</span></div>
  <div class="tab" data-v="flow" data-key="3" title="platform flow: how data moves between roles"><svg class="ph"><use href="#ph-flow"/></svg><span>flow</span></div>
  <div class="tab" data-v="file" data-key="4" title="import graph"><svg class="ph"><use href="#ph-graph"/></svg><span>imports</span></div>
  <div class="tab" data-v="symbol" data-key="5" title="call graph"><svg class="ph"><use href="#ph-pulse"/></svg><span>calls</span></div>
  <div class="tab" data-v="layers" data-key="6" title="dependency depth"><svg class="ph"><use href="#ph-stack"/></svg><span>layers</span></div>
  <div class="tab" data-v="treemap" data-key="7" title="size by lines"><svg class="ph"><use href="#ph-squares"/></svg><span>treemap</span></div>
  <div class="tab" data-v="matrix" data-key="8" title="who imports whom"><svg class="ph"><use href="#ph-grid"/></svg><span>matrix</span></div>
  <div class="tab" data-v="radial" data-key="9" title="package ring"><svg class="ph"><use href="#ph-target"/></svg><span>radial</span></div>
</div>
<div id="tools">
  <span style="display:flex;gap:6px;align-items:center"><svg class="ph" style="color:#8a8779"><use href="#ph-search"/></svg><input id="q" placeholder="filter..."></span>
  <div class="iconbtn" id="consoleBtn" title="console (~): advise, impact, flow, search"><svg class="ph"><use href="#ph-terminal"/></svg><span>console</span></div>
  <span id="status" title="drag pan · scroll zoom · double-click opens in Zed · right-click runs impact"></span>
</div></div>
<div id="legend"></div><div id="tip"></div><canvas id="c"></canvas>
<div id="console"><div id="out"></div>
<div id="prompt"><svg class="ph"><use href="#ph-terminal"/></svg><input id="cmd" placeholder="type help" autocomplete="off"></div></div>
<script>
const DATA=__DATA__,OPEN_ENDPOINT="__OPEN__";
const canvas=document.getElementById("c"),ctx=canvas.getContext("2d"),tip=document.getElementById("tip");
const status=document.getElementById("status");
function setChips(pairs){
  document.getElementById("chips").innerHTML=
    pairs.map(([k,v])=>'<span class="chip"><b>'+v+'</b> '+k+'</span>').join("");
}
function openInZed(n){
  if(!OPEN_ENDPOINT){status.textContent="static file: run `codegraph view --serve` to open in Zed";return;}
  if(!n||!n.path){return;}
  const q=OPEN_ENDPOINT+"?path="+encodeURIComponent(n.path)+(n.line?"&line="+n.line:"");
  fetch(q).then(r=>r.json()).then(d=>{status.textContent=d.ok?("opened "+n.path+(n.line?":"+n.line:"")):("error: "+d.error);})
    .catch(e=>{status.textContent="error: "+e.message;});
}
let W,H,dpr=devicePixelRatio||1,mode="folder";
const FORCE_MODES=["folder","file","symbol"];
const LIST_MODES=["tree","flow"];
function isList(){return LIST_MODES.includes(mode);}
function isForce(){return FORCE_MODES.includes(mode);}
function dataFor(){return FORCE_MODES.includes(mode)?DATA[mode]:DATA.file;}
function resize(){W=innerWidth;H=innerHeight;canvas.width=W*dpr;canvas.height=H*dpr;canvas.style.width=W+"px";canvas.style.height=H+"px";}
resize();addEventListener("resize",()=>{resize();relayout();});
let nodes=[],links=[],index=new Map(),neighbours=new Map();
function relayout(){
  if(mode==="tree"){layoutTree();return;}
  if(mode==="flow"){layoutFlow();return;}
  if(!isForce())layoutStatic();
}
function load(){
  if(mode==="tree"){layoutTree();return;}
  if(mode==="flow"){layoutFlow();return;}
  const set=dataFor();
  nodes=set.nodes.map((n,i)=>({...n,x:W/2+Math.cos(i)*(50+(i%40)*9),y:H/2+Math.sin(i)*(50+(i%40)*9),vx:0,vy:0}));
  index=new Map(nodes.map(n=>[n.id,n]));
  links=set.edges.map(([a,b,t])=>({s:index.get(a),t:index.get(b),kind:t})).filter(l=>l.s&&l.t);
  neighbours=new Map(nodes.map(n=>[n.id,new Set()]));
  links.forEach(l=>{neighbours.get(l.s.id).add(l.t.id);neighbours.get(l.t.id).add(l.s.id);});
  setChips([["nodes",nodes.length],["edges",links.length],["clusters",(set.legend||set.clusters).length]]);
  if(isForce()){computeAnchors();
    nodes.forEach(n=>{const a=anchors[n.cluster]||{x:W/2,y:H/2};
      n.x=a.x+(Math.random()-.5)*90;n.y=a.y+(Math.random()-.5)*90;});
  } else layoutStatic();
  labelCut=[...nodes].map(n=>n.weight||0).sort((a,b)=>b-a)[Math.min(nodes.length-1,mode==="folder"?nodes.length:24)]||0;
  const legend=document.getElementById("legend");legend.innerHTML="";
  (set.legend||set.clusters).forEach(c=>{const row=document.createElement("div");
    row.innerHTML='<span class="sw" style="background:'+c.color+'"></span><span>'+c.label+' <span class="dim">('+c.size+')</span></span>';
    row.onclick=()=>{focusName=focusName===c.label?null:c.label;};legend.appendChild(row);});
  focus=null;focusName=null;pinned=null;
}
let view={x:0,y:0,k:1},drag=null,pan=null,hover=null,pinned=null,focus=null,focusName=null,filter="";
document.getElementById("q").oninput=e=>filter=e.target.value.toLowerCase();
document.querySelectorAll("#tabs .tab").forEach(tab=>{
  const badge=document.createElement("kbd");badge.textContent=tab.dataset.key;tab.appendChild(badge);
  tab.onclick=()=>{
  mode=tab.dataset.v;
  document.querySelectorAll("#tabs .tab").forEach(x=>x.classList.toggle("on",x===tab));
  view={x:0,y:0,k:1};wake();load();};});

const pane=document.getElementById("console"),out=document.getElementById("out"),cmd=document.getElementById("cmd");
const history=[];let hIndex=0;
function write(text,cls){const div=document.createElement("div");if(cls)div.className=cls;div.textContent=text;out.appendChild(div);out.scrollTop=out.scrollHeight;}
function toggleConsole(force){
  const open=force===undefined?!pane.classList.contains("open"):force;
  pane.classList.toggle("open",open);
  document.getElementById("consoleBtn").classList.toggle("on",open);
  if(open){cmd.focus();if(!out.childElementCount)run("help");}
}
function run(line){
  if(!line.trim())return;
  write("> "+line,"cmd");
  if(line.trim()==="clear"){out.innerHTML="";return;}
  if(!OPEN_ENDPOINT){write("static file: run `codegraph view --serve` for a live console","err");return;}
  fetch("/api/exec?cmd="+encodeURIComponent(line)).then(r=>r.text())
    .then(t=>write(t||"(no output)")).catch(e=>write("error: "+e.message,"err"));
}
cmd.addEventListener("keydown",e=>{
  if(e.key==="Enter"){const line=cmd.value;history.push(line);hIndex=history.length;cmd.value="";run(line);}
  else if(e.key==="ArrowUp"&&hIndex>0){hIndex--;cmd.value=history[hIndex]||"";}
  else if(e.key==="ArrowDown"){hIndex=Math.min(history.length,hIndex+1);cmd.value=history[hIndex]||"";}
  else if(e.key==="Escape"){toggleConsole(false);}
});
document.getElementById("consoleBtn").onclick=()=>toggleConsole();
function selectView(key){
  const tab=document.querySelector('#tabs .tab[data-key="'+key+'"]');
  if(tab)tab.click();
}
addEventListener("keydown",e=>{
  const typing=document.activeElement===document.getElementById("q")||
               document.activeElement===document.getElementById("cmd");
  if(!typing&&/^[1-9]$/.test(e.key)){e.preventDefault();selectView(e.key);return;}
  if(!typing&&e.key==="?"){e.preventDefault();toggleConsole(true);run("keys");return;}
  if((e.key==="`"||e.key==="~")&&document.activeElement!==document.getElementById("q")){e.preventDefault();toggleConsole();}
});
function world(px,py){return{x:(px-view.x)/view.k,y:(py-view.y)/view.k};}
function pick(p){
  if(!isForce()&&mode!=="radial"){
    for(const n of nodes){if(p.x>=n.x&&p.x<=n.x+n.w&&p.y>=n.y&&p.y<=n.y+n.h)return n;}
    return null;
  }
  let best=null,d0=13/view.k;for(const n of nodes){const d=Math.hypot(n.x-p.x,n.y-p.y);if(d<d0){d0=d;best=n;}}return best;}
canvas.onmousedown=e=>{wake();const n=pick(world(e.clientX,e.clientY));if(n)drag=n;else pan={x:e.clientX-view.x,y:e.clientY-view.y};};
canvas.onmousemove=e=>{const p=world(e.clientX,e.clientY);
  if(drag){drag.x=p.x;drag.y=p.y;drag.vx=drag.vy=0;}else if(pan){view.x=e.clientX-pan.x;view.y=e.clientY-pan.y;}
  hover=pick(p);
  if(hover){tip.style.opacity=1;tip.style.left=(e.clientX+14)+"px";tip.style.top=(e.clientY+14)+"px";
    tip.innerHTML="<b>"+hover.id+"</b><br><span class='dim'>"+(hover.meta||"")+
      "</span><br><span class='dim'>double-click to open in Zed</span>";}else tip.style.opacity=0;};
canvas.onmouseup=()=>{drag=null;pan=null;};
canvas.onclick=e=>{const n=pick(world(e.clientX,e.clientY));
  if(mode==="tree"&&n&&n.kind==="folder"){
    if(collapsed.has(n.id))collapsed.delete(n.id);else collapsed.add(n.id);
    layoutTree();return;}
  pinned=n&&pinned!==n?n:null;};
canvas.ondblclick=e=>{const n=pick(world(e.clientX,e.clientY));if(n)openInZed(n);};
canvas.oncontextmenu=e=>{const n=pick(world(e.clientX,e.clientY));if(!n)return;
  e.preventDefault();toggleConsole(true);run("impact "+n.id);};
canvas.onwheel=e=>{e.preventDefault();
  if(mode==="tree"||mode==="flow"){
    const span=mode==="tree"?nodes.length*ROW+200:600;
    view.y=Math.min(0,Math.max(-(span-H*0.7),view.y-e.deltaY));return;}
  const k=Math.min(6,Math.max(.12,view.k*(e.deltaY<0?1.12:.89)));
  view.x=e.clientX-(e.clientX-view.x)*(k/view.k);view.y=e.clientY-(e.clientY-view.y)*(k/view.k);view.k=k;};
let labelCut=0,settle=0;
function wake(){settle=0;}
function radius(n){
  if(mode==="folder")return 6+Math.min(26,Math.sqrt(n.files||1)*3.4);
  return 3+Math.min(10,Math.sqrt(n.weight||1)*2.2);
}

// Static layouts: each node gets a rect (x,y,w,h) so hit-testing, tooltips and
// double-click-to-open behave the same as in the force view.
function layoutStatic(){
  const pad=70,top=90,w=W-pad*2,h=H-top-40;
  if(mode==="layers"){
    const maxD=DATA.maxDepth||1,cols=maxD+1,colW=w/cols;
    const buckets=new Map();
    nodes.forEach(n=>{const d=n.depth||0;if(!buckets.has(d))buckets.set(d,[]);buckets.get(d).push(n);});
    buckets.forEach((list,d)=>{
      list.sort((a,b)=>a.cluster-b.cluster||b.weight-a.weight);
      const rowH=Math.min(19,h/Math.max(1,list.length));
      list.forEach((n,i)=>{
        n.w=Math.max(8,colW*0.72);n.h=Math.max(4,rowH-3);
        n.x=pad+d*colW+colW*0.14;n.y=top+i*rowH;
      });
    });
  } else if(mode==="treemap"){
    // Squarified-enough: directories as rows, files as width-proportional cells.
    const byDir=new Map();
    nodes.forEach(n=>{const d=n.dir||".";if(!byDir.has(d))byDir.set(d,[]);byDir.get(d).push(n);});
    const dirs=[...byDir.entries()].sort((a,b)=>
      b[1].reduce((s,n)=>s+n.lines,0)-a[1].reduce((s,n)=>s+n.lines,0));
    const total=nodes.reduce((s,n)=>s+n.lines,0)||1;
    let y=top;
    dirs.forEach(([,list])=>{
      const share=list.reduce((s,n)=>s+n.lines,0)/total;
      const rowH=Math.max(14,share*h*(dirs.length>18?1.0:1.5));
      const rowTotal=list.reduce((s,n)=>s+n.lines,0)||1;
      let x=pad;
      list.sort((a,b)=>b.lines-a.lines).forEach(n=>{
        n.w=Math.max(3,(n.lines/rowTotal)*w-2);n.h=rowH-3;n.x=x;n.y=y;x+=n.w+2;
      });
      y+=rowH;
    });
  } else if(mode==="matrix"){
    const order=[...nodes].sort((a,b)=>a.cluster-b.cluster||a.id.localeCompare(b.id));
    const cell=Math.max(2,Math.min(16,Math.min(w,h)/order.length));
    order.forEach((n,i)=>{n.w=cell;n.h=cell;n.x=pad+i*cell;n.y=top+i*cell;n.idx=i;});
    matrixCell=cell;matrixOrder=order;
  } else if(mode==="radial"){
    const groups=new Map();
    nodes.forEach(n=>{const d=n.dir||".";if(!groups.has(d))groups.set(d,[]);groups.get(d).push(n);});
    const dirs=[...groups.keys()].sort();
    const cx=W/2,cy=top+h/2,ring=Math.min(w,h)/2-40;
    let placed=0;
    dirs.forEach((d,gi)=>{
      const list=groups.get(d);
      list.forEach(n=>{
        const angle=(placed/nodes.length)*Math.PI*2-Math.PI/2;
        const depthScale=0.45+0.55*((n.depth||0)/Math.max(1,DATA.maxDepth||1));
        n.x=cx+Math.cos(angle)*ring*depthScale;n.y=cy+Math.sin(angle)*ring*depthScale;
        n.w=n.h=0;n.angle=angle;placed++;
      });
    });
  }
}
let matrixCell=6,matrixOrder=[];

const ICON={
 folder:new Path2D("M216,72H131.31L104,44.69A15.86,15.86,0,0,0,92.69,40H40A16,16,0,0,0,24,56V200.62A15.4,15.4,0,0,0,39.38,216H216.89A15.13,15.13,0,0,0,232,200.89V88A16,16,0,0,0,216,72ZM40,56H92.69l16,16H40ZM216,200H40V88H216Z"),
 file:new Path2D("M213.66,82.34l-56-56A8,8,0,0,0,152,24H56A16,16,0,0,0,40,40V216a16,16,0,0,0,16,16H200a16,16,0,0,0,16-16V88A8,8,0,0,0,213.66,82.34ZM160,51.31,188.69,80H160ZM200,216H56V40h88V88a8,8,0,0,0,8,8h48V216Z")
};
function drawIcon(kind,x,y,size,color){
  ctx.save();ctx.translate(x,y);ctx.scale(size/256,size/256);
  ctx.fillStyle=color;ctx.fill(ICON[kind]);ctx.restore();
}

const ROW=22;
let collapsed=null;
function defaultCollapsed(){
  // Everything below the second level starts folded: a 558-row wall of text is not a view.
  const set=new Set();
  DATA.tree.forEach(r=>{if(r.kind==="folder"&&r.depth>=1)set.add(r.id);});
  return set;
}
function hidden(row){
  const parts=row.id.split("/");
  for(let i=1;i<parts.length;i++){
    if(collapsed.has(parts.slice(0,i).join("/")))return true;
  }
  return false;
}
function layoutTree(){
  if(collapsed===null)collapsed=defaultCollapsed();
  const rows=DATA.tree.filter(r=>!hidden(r));
  nodes=rows.map((r,i)=>({...r,x:48+r.depth*22,y:96+i*ROW,w:Math.max(200,W-330),h:ROW-2,idx:i,
                          open:r.kind==="folder"&&!collapsed.has(r.id)}));
  links=[];neighbours=new Map(nodes.map(n=>[n.id,new Set()]));
  setChips([["files",DATA.tree.filter(r=>r.kind==="file").length],
            ["folders",DATA.tree.filter(r=>r.kind==="folder").length],
            ["shown",nodes.length]]);
}
function drawTree(){
  const active=pinned||hover;
  for(const n of nodes){
    if(filter&&!n.id.toLowerCase().includes(filter))continue;
    if(n.y*view.k+view.y<70||n.y*view.k+view.y>H+40)continue;
    if(n===active){ctx.fillStyle="#2b2a27";ctx.fillRect(50,n.y-3,W-100,ROW);}
    const isFolder=n.kind==="folder";
    if(isFolder){ctx.fillStyle="#6f6c63";ctx.font="9px ui-monospace,Consolas,monospace";
      ctx.fillText(n.open?"v":">",n.x-11,n.y+1);}
    drawIcon(isFolder?"folder":"file",n.x,n.y-11,15,isFolder?"#d9a55a":(n.color||"#8a8779"));
    ctx.fillStyle=isFolder?"#e8e6de":"#c9c6ba";
    ctx.font=(isFolder?"bold ":"")+"13px ui-monospace,Consolas,monospace";
    // Width must be measured in the label's own font, before switching to the meta font.
    const labelWidth=ctx.measureText(n.label).width;
    ctx.fillText(n.label,n.x+20,n.y+1);
    if(!isFolder){ctx.fillStyle="#6f6c63";ctx.font="11px ui-monospace,Consolas,monospace";
      ctx.fillText(n.lines+" lines · "+n.symbols+" symbols",n.x+28+labelWidth,n.y+1);}
  }
}

function layoutFlow(){
  const model=DATA.flow,cols=model.nodes.length||1;
  const boxW=Math.min(190,(W-140)/cols-24),gap=(W-140-boxW*cols)/Math.max(1,cols-1);
  nodes=model.nodes.map((n,i)=>({...n,w:boxW,h:86,x:70+i*(boxW+gap),y:H/2-120}));
  const byId=new Map(nodes.map(n=>[n.id,n]));
  links=model.edges.map(e=>({s:byId.get(e.from),t:byId.get(e.to),count:e.count})).filter(l=>l.s&&l.t);
  neighbours=new Map(nodes.map(n=>[n.id,new Set()]));
  links.forEach(l=>{neighbours.get(l.s.id).add(l.t.id);neighbours.get(l.t.id).add(l.s.id);});
  setChips([["roles",nodes.length],["flows",links.length]]);
}
function drawFlow(){
  const active=pinned||hover,maxCount=Math.max(1,...links.map(l=>l.count));
  for(const l of links){
    const on=active&&(l.s===active||l.t===active);
    const forward=l.s.x<l.t.x;
    const sx=forward?l.s.x+l.s.w:l.s.x, ex=forward?l.t.x:l.t.x+l.t.w;
    const sy=l.s.y+l.s.h/2+(forward?0:26), ey=l.t.y+l.t.h/2+(forward?0:26);
    ctx.strokeStyle=on?"rgba(217,119,87,.95)":(forward?"rgba(127,168,184,.35)":"rgba(217,119,87,.28)");
    ctx.lineWidth=Math.max(1,(l.count/maxCount)*7);
    const mx=(sx+ex)/2,bend=forward?60:120;
    ctx.beginPath();ctx.moveTo(sx,sy);ctx.bezierCurveTo(mx,sy+ (forward?0:bend),mx,ey+(forward?0:bend),ex,ey);ctx.stroke();
    const dir=ex>sx?1:-1;
    ctx.fillStyle=ctx.strokeStyle;ctx.beginPath();
    ctx.moveTo(ex,ey);ctx.lineTo(ex-8*dir,ey-5);ctx.lineTo(ex-8*dir,ey+5);ctx.fill();
    ctx.fillStyle=on?"#f5f4ee":"#8a8779";ctx.font="11px ui-monospace,Consolas,monospace";
    ctx.fillText(l.count,mx-6,(sy+ey)/2+(forward?-6:bend/2));
  }
  for(const n of nodes){
    const on=!active||n===active||neighbours.get(active.id).has(n.id);
    ctx.globalAlpha=on?1:.25;
    ctx.fillStyle="#262624";ctx.strokeStyle=n===active?"#d97757":"#3a3936";ctx.lineWidth=1.4;
    ctx.beginPath();ctx.roundRect(n.x,n.y,n.w,n.h,10);ctx.fill();ctx.stroke();
    ctx.fillStyle="#d97757";ctx.font="bold 14px ui-monospace,Consolas,monospace";
    ctx.fillText(n.label,n.x+14,n.y+26);
    ctx.fillStyle="#c9c6ba";ctx.font="11px ui-monospace,Consolas,monospace";
    ctx.fillText(n.files+" files · "+n.lines+" lines",n.x+14,n.y+46);
    ctx.fillStyle="#6f6c63";
    (n.top||[]).slice(0,2).forEach((f,i)=>ctx.fillText(f.split("/").pop().slice(0,22),n.x+14,n.y+64+i*14));
    ctx.globalAlpha=1;
  }
}
// Cluster anchors pull each community toward its own patch of canvas, so modules read as
// separate islands instead of one hairball.
let anchors=[];
function computeAnchors(){
  const set=dataFor(),count=set.clusters.length||1;
  const ring=Math.min(W,H)*0.34,cx=W/2,cy=H/2+20;
  anchors=set.clusters.map((c,i)=>{
    const a=(i/count)*Math.PI*2-Math.PI/2;
    const spread=count<=1?0:ring*(0.55+0.45*((i%3)/2));
    return {x:cx+Math.cos(a)*spread,y:cy+Math.sin(a)*spread};
  });
}
function step(){const sample=Math.min(nodes.length,90),spacing=mode==="folder"?150:70;
  for(let i=0;i<nodes.length;i++){const a=nodes[i];
    for(let s=0;s<sample;s++){const b=nodes[(i+1+s*7)%nodes.length];if(a===b)continue;
      let dx=a.x-b.x,dy=a.y-b.y,d2=dx*dx+dy*dy||1;if(d2>160000)continue;
      const f=(mode==="folder"?9000:2600)/d2;
      a.vx+=dx*f*.0016;a.vy+=dy*f*.0016;}}
  for(const l of links){let dx=l.t.x-l.s.x,dy=l.t.y-l.s.y,d=Math.hypot(dx,dy)||1;
    const f=(d-spacing)*(mode==="folder"?.0016:.0025);
    l.s.vx+=dx/d*f;l.s.vy+=dy/d*f;l.t.vx-=dx/d*f;l.t.vy-=dy/d*f;}
  let motion=0;
  for(const n of nodes){
    const anchor=anchors[n.cluster]||{x:W/2,y:H/2};
    n.vx+=(anchor.x-n.x)*.0022;n.vy+=(anchor.y-n.y)*.0022;
    n.vx*=.86;n.vy*=.86;
    motion+=Math.abs(n.vx)+Math.abs(n.vy);
    if(n!==drag){n.x+=n.vx;n.y+=n.vy;}}
  // A settled layout costs nothing to redraw; only the physics is expensive.
  settle=motion/Math.max(1,nodes.length)<0.05?settle+1:0;}
function drawStatic(){
  const active=pinned||hover,lit=active?neighbours.get(active.id):null;
  const dimmed=n=>(focusName&&DATA.file.clusters[n.cluster]?.label!==focusName)||(filter&&!n.id.toLowerCase().includes(filter))||
                  (active&&n!==active&&!lit.has(n.id));

  if(mode==="matrix"){
    const cell=matrixCell,pos=new Map(matrixOrder.map(n=>[n.id,n]));
    ctx.globalAlpha=.10;
    matrixOrder.forEach(n=>{ctx.fillStyle=DATA.file.clusters[n.cluster]?.color||"#8a8779";
      ctx.fillRect(n.x,n.y,cell-1,cell-1);});
    ctx.globalAlpha=1;
    for(const l of links){const a=pos.get(l.s.id),b=pos.get(l.t.id);if(!a||!b)continue;
      const on=active&&(l.s===active||l.t===active);
      ctx.fillStyle=on?"#d97757":(DATA.file.clusters[a.cluster]?.color||"#8a8779");
      ctx.globalAlpha=on?1:.72;
      ctx.fillRect(a.x,b.y,Math.max(1.5,cell-1),Math.max(1.5,cell-1));}
    ctx.globalAlpha=1;
    if(active){ctx.strokeStyle="#f5f4ee";ctx.lineWidth=1/view.k;
      ctx.strokeRect(active.x,70,cell,H);ctx.strokeRect(70,active.y,W,cell);}
    return;
  }

  if(mode==="radial"){
    ctx.lineWidth=.7/view.k;
    for(const l of links){const on=active&&(l.s===active||l.t===active);
      ctx.strokeStyle=on?"rgba(217,119,87,.9)":"rgba(138,135,121,.13)";
      const mx=(l.s.x+l.t.x)/2,my=(l.s.y+l.t.y)/2,cx=W/2,cy=H/2;
      ctx.beginPath();ctx.moveTo(l.s.x,l.s.y);
      ctx.quadraticCurveTo((mx+cx)/2,(my+cy)/2,l.t.x,l.t.y);ctx.stroke();}
    for(const n of nodes){ctx.globalAlpha=dimmed(n)?.12:1;
      ctx.fillStyle=DATA.file.clusters[n.cluster]?.color||"#8a8779";
      ctx.beginPath();ctx.arc(n.x,n.y,radius(n),0,6.2832);ctx.fill();
      if(n===active){ctx.strokeStyle="#f5f4ee";ctx.lineWidth=1.6/view.k;ctx.stroke();}}
    ctx.globalAlpha=1;
    return;
  }

  if(mode==="layers"){
    ctx.lineWidth=.6/view.k;
    for(const l of links){const on=active&&(l.s===active||l.t===active);
      if(!on&&active)continue;
      ctx.strokeStyle=on?"rgba(217,119,87,.85)":"rgba(138,135,121,.10)";
      ctx.beginPath();ctx.moveTo(l.s.x+l.s.w,l.s.y+l.s.h/2);
      ctx.lineTo(l.t.x,l.t.y+l.t.h/2);ctx.stroke();}
  }

  for(const n of nodes){
    ctx.globalAlpha=dimmed(n)?.12:1;
    ctx.fillStyle=DATA.file.clusters[n.cluster]?.color||"#8a8779";
    ctx.fillRect(n.x,n.y,n.w,n.h);
    if(n===active){ctx.strokeStyle="#f5f4ee";ctx.lineWidth=1.4/view.k;ctx.strokeRect(n.x,n.y,n.w,n.h);}
    if(!dimmed(n)&&n.w>54&&n.h>10){ctx.globalAlpha=.9;ctx.fillStyle="#1f1e1d";
      ctx.font=Math.min(11,n.h-3)+"px ui-monospace,Consolas,monospace";
      ctx.fillText(n.label.slice(0,Math.floor(n.w/6.2)),n.x+4,n.y+n.h/2+3);}
    ctx.globalAlpha=1;
  }
}

function draw(){ctx.setTransform(dpr,0,0,dpr,0,0);ctx.fillStyle="#1f1e1d";ctx.fillRect(0,0,W,H);
  ctx.setTransform(dpr*view.k,0,0,dpr*view.k,dpr*view.x,dpr*view.y);
  if(mode==="tree"){drawTree();return;}
  if(mode==="flow"){drawFlow();return;}
  if(!isForce()){drawStatic();return;}
  const active=pinned||hover,lit=active?neighbours.get(active.id):null;
  ctx.lineWidth=(mode==="folder"?1.1:.7)/view.k;
  for(const l of links){const on=active&&(l.s===active||l.t===active);
    if(active&&!on){continue;}
    ctx.strokeStyle=on?"rgba(217,119,87,.9)":
      (l.kind==="calls"?"rgba(127,168,184,.14)":(mode==="folder"?"rgba(138,135,121,.30)":"rgba(138,135,121,.12)"));
    ctx.beginPath();ctx.moveTo(l.s.x,l.s.y);ctx.lineTo(l.t.x,l.t.y);ctx.stroke();}
  for(const n of nodes){
    const clusterName=DATA[mode==="symbol"?"symbol":"file"].clusters[n.cluster]?.label;
    const dim=(focusName&&clusterName!==focusName)||(filter&&!n.id.toLowerCase().includes(filter))||(active&&n!==active&&!lit.has(n.id));
    ctx.globalAlpha=dim?.1:1;ctx.fillStyle=DATA[mode].clusters[n.cluster]?.color||"#8a8779";
    ctx.beginPath();ctx.arc(n.x,n.y,radius(n),0,6.2832);ctx.fill();
    if(n===active){ctx.strokeStyle="#f5f4ee";ctx.lineWidth=1.6/view.k;ctx.stroke();}
    if(!dim&&(view.k>1.4||(n.weight||0)>=labelCut||n===active)){
      const size=(mode==="folder"?12:10)/view.k;
      ctx.font=size+"px ui-monospace,Consolas,monospace";
      const text=n.label,tw=ctx.measureText(text).width,tx=n.x+radius(n)+4/view.k,ty=n.y+3.5/view.k;
      // Label plate: white-on-dark text over a dense graph is unreadable without it.
      ctx.globalAlpha=.72;ctx.fillStyle="#1f1e1d";
      ctx.fillRect(tx-2/view.k,ty-size*0.82,tw+4/view.k,size*1.15);
      ctx.globalAlpha=1;ctx.fillStyle=n===active?"#f5f4ee":"#d5d2c6";
      ctx.fillText(text,tx,ty);}
    ctx.globalAlpha=1;}}
load();(function loop(){if(isForce()&&settle<45)step();draw();requestAnimationFrame(loop);})();
if(OPEN_ENDPOINT){
  // The server re-indexes on file change and pushes a version; positions are kept so the
  // layout does not jump while you are reading it.
  const source=new EventSource("/events");
  source.onmessage=e=>{
    if(e.data==="ping")return;
    status.textContent="reindexed, refreshing graph";
    fetch("/api/graph").then(r=>r.json()).then(fresh=>{
      const keep=new Map(nodes.map(n=>[n.id,{x:n.x,y:n.y}]));
      Object.keys(fresh).forEach(k=>{DATA[k]=fresh[k];});wake();load();
      nodes.forEach(n=>{const old=keep.get(n.id);if(old){n.x=old.x;n.y=old.y;}});
      setChips([["nodes",nodes.length],["edges",links.length]]);
      status.textContent="live: updated "+new Date().toLocaleTimeString();
    });
  };
  source.onerror=()=>{status.textContent="live connection lost";};
}
</script></body></html>
"""


def payload(cg: CodeGraph) -> dict:
    scores = rank(cg)
    groups = clusters(cg)
    cluster_of = {path: i for i, group in enumerate(groups) for path in group}

    file_nodes = []
    for path in cg.files():
        data = cg.graph.nodes[path]
        dependents = sum(
            1
            for *_, d in cg.graph.in_edges(path, data=True)
            if d.get("type") == "imports"
        )
        file_nodes.append(
            {
                "id": path,
                "label": path.split("/")[-1],
                "cluster": cluster_of.get(path, 0),
                "weight": dependents + 1,
                "path": path,
                "line": 1,
                "meta": f"{data.get('language')} · {data.get('lines')} lines · {dependents} dependents",
            }
        )
    files = cg.file_graph()
    file_edges = [[a, b, d.get("type", "imports")] for a, b, d in files.edges(data=True)]

    symbol_nodes, symbol_edges = [], []
    for node, data in cg.graph.nodes(data=True):
        if data.get("type") != "symbol":
            continue
        callers = sum(
            1
            for *_, d in cg.graph.in_edges(node, data=True)
            if d.get("type") == "calls"
        )
        symbol_nodes.append(
            {
                "id": node,
                "label": data["name"],
                "cluster": cluster_of.get(data["file"], 0),
                "weight": callers + 1,
                "path": data["file"],
                "line": data["line"],
                "meta": f"{data['kind']} · {data['file']}:{data['line']} · {callers} callers · "
                f"rank {scores.get(node, 0):.5f}",
            }
        )
    for a, b, data in cg.graph.edges(data=True):
        if data.get("type") == "calls":
            symbol_edges.append([a, b, "calls"])

    def cluster_name(group: list[str]) -> str:
        """Name a cluster by the directory most of its files share, not by whichever file
        happened to sort first."""
        counts: dict[str, int] = {}
        for path in group:
            parts = path.split("/")
            key = "/".join(parts[:2]) if len(parts) > 2 else (parts[0] if len(parts) > 1 else ".")
            counts[key] = counts.get(key, 0) + 1
        return max(counts, key=counts.get)

    # Louvain often splits one directory into several communities. Colour by the directory
    # name so repeats share a colour, and collapse the legend to unique names.
    names = [cluster_name(group) for group in groups]
    totals: dict[str, int] = {}
    for name, group in zip(names, groups):
        totals[name] = totals.get(name, 0) + len(group)
    ordered = sorted(totals, key=totals.get, reverse=True)
    colour_of = {name: PALETTE[i % len(PALETTE)] for i, name in enumerate(ordered)}

    legend = [{"label": name, "size": totals[name], "color": colour_of[name]} for name in names]
    legend_unique = [{"label": name, "size": totals[name], "color": colour_of[name]}
                     for name in ordered[:16]]

    # Folder view: one node per directory. A few dozen nodes is readable where a few
    # hundred is a hairball, and it is the right altitude for architecture questions.
    folder_nodes: dict[str, dict] = {}
    for path in cg.files():
        data = cg.graph.nodes[path]
        folder = path.rsplit("/", 1)[0] if "/" in path else "."
        entry = folder_nodes.setdefault(folder, {
            "id": folder, "label": folder.split("/")[-1] or ".", "cluster": cluster_of.get(path, 0),
            "weight": 0, "files": 0, "lines": 0, "path": path, "line": 1,
        })
        entry["files"] += 1
        entry["lines"] += data.get("lines", 0)

    folder_edges: dict[tuple[str, str], int] = {}
    for a, b, data in files.edges(data=True):
        fa = a.rsplit("/", 1)[0] if "/" in a else "."
        fb = b.rsplit("/", 1)[0] if "/" in b else "."
        if fa != fb:
            folder_edges[(fa, fb)] = folder_edges.get((fa, fb), 0) + 1

    for (fa, fb), count in folder_edges.items():
        if fb in folder_nodes:
            folder_nodes[fb]["weight"] += count
    for folder, entry in folder_nodes.items():
        entry["meta"] = (f"{entry['files']} files · {entry['lines']} lines · "
                         f"{entry['weight']} incoming imports · {folder}")

    depth = layers(cg)
    for node in file_nodes:
        data = cg.graph.nodes[node["id"]]
        node["depth"] = depth.get(node["id"], 0)
        node["lines"] = data.get("lines", 1)
        node["dir"] = node["id"].rsplit("/", 1)[0] if "/" in node["id"] else ""
        node["fanOut"] = files.out_degree(node["id"])

    tree_rows = build_tree(cg, cluster_of, colour_of, names)
    flow_model = build_flow(cg, files)

    folder_list = sorted(folder_nodes.values(), key=lambda n: n["lines"], reverse=True)
    for node in folder_list:
        node["depth"] = min((depth.get(f, 0) for f in cg.files()
                             if f.startswith(node["id"] + "/") or node["id"] == "."), default=0)
        node["dir"] = node["id"]
        node["weight"] = max(1, node["weight"])

    return {
        "folder": {
            "nodes": folder_list,
            "edges": [[a, b, "imports"] for (a, b) in folder_edges],
            "clusters": legend,
            "legend": legend_unique,
        },
        "file": {"nodes": file_nodes, "edges": file_edges, "clusters": legend,
                 "legend": legend_unique},
        "symbol": {"nodes": symbol_nodes, "edges": symbol_edges, "clusters": legend,
                   "legend": legend_unique},
        "tree": tree_rows,
        "flow": flow_model,
        "maxDepth": max(depth.values(), default=0),
    }


def build_tree(cg: CodeGraph, cluster_of: dict, colour_of: dict, names: list[str]) -> list[dict]:
    """Flat rows with a depth field: a tree is easier to draw and hit-test as an ordered
    list than as a nested structure."""
    paths = sorted(cg.files())
    rows: list[dict] = []
    seen_dirs: set[str] = set()

    for path in paths:
        parts = path.split("/")
        for level in range(len(parts) - 1):
            folder = "/".join(parts[:level + 1])
            if folder in seen_dirs:
                continue
            seen_dirs.add(folder)
            rows.append({"id": folder, "label": parts[level], "kind": "folder",
                         "depth": level, "path": folder, "line": None, "sort": folder})
        data = cg.graph.nodes[path]
        symbols = sum(1 for n in cg.graph.successors(path)
                      if cg.graph.nodes[n].get("type") == "symbol")
        cluster = cluster_of.get(path, 0)
        rows.append({
            "id": path, "label": parts[-1], "kind": "file", "depth": len(parts) - 1,
            "path": path, "line": 1, "sort": path,
            "lines": data.get("lines", 0), "symbols": symbols,
            "color": colour_of.get(names[cluster] if cluster < len(names) else "", "#8a8779"),
            "meta": f"{data.get('language')} · {data.get('lines')} lines · {symbols} symbols",
        })
    rows.sort(key=lambda r: r["sort"])
    return rows


ROLES = [
    ("entry", ("main.", "index.", "cli/", "bin/", "__main__", "server.ts", "app.")),
    ("interface", ("channels/", "adapter", "routes", "api/", "controllers", "handlers", "gateway")),
    ("core", ("core/", "domain/", "services/", "agents/", "engine", "orchestr")),
    ("integration", ("integrations/", "clients/", "providers/", "connectors", "ai/", "sdk")),
    ("data", ("db/", "store", "repo", "schema", "models/", "migrations", "cache")),
    ("support", ("utils", "helpers", "lib/", "config", "types", "infra/", "shared")),
]


def load_roles(root: Path) -> list[tuple[str, tuple[str, ...]]]:
    """Roles are heuristics, and every codebase names things differently. A repo can declare
    its own in codegraph.rules.json under "roles"; otherwise the defaults apply."""
    config = Path(root) / "codegraph.rules.json"
    if not config.exists():
        return ROLES
    try:
        declared = json.loads(config.read_text(encoding="utf-8")).get("roles")
    except (json.JSONDecodeError, OSError):
        return ROLES
    if not declared:
        return ROLES
    return [(role, tuple(markers)) for role, markers in declared.items()]


def role_of(path: str, roles: list[tuple[str, tuple[str, ...]]] | None = None) -> str:
    lowered = path.lower()
    for role, markers in (roles or ROLES):
        if any(marker in lowered for marker in markers):
            return role
    return "other"


def build_flow(cg: CodeGraph, files) -> dict:
    """Aggregate the import graph into role-to-role flows: the shape of the platform rather
    than the shape of the filesystem."""
    roles = load_roles(cg.root)
    members: dict[str, list[str]] = {}
    for path in cg.files():
        members.setdefault(role_of(path, roles), []).append(path)

    flows: dict[tuple[str, str], int] = {}
    for a, b in files.edges():
        ra, rb = role_of(a, roles), role_of(b, roles)
        if ra != rb:
            flows[(ra, rb)] = flows.get((ra, rb), 0) + 1

    order = [role for role, _ in roles] + ["other"]
    nodes = []
    for role in order:
        group = members.get(role, [])
        if not group:
            continue
        ranked = sorted(group, key=lambda p: files.in_degree(p), reverse=True)[:6]
        nodes.append({
            "id": role, "label": role, "files": len(group),
            "lines": sum(cg.graph.nodes[p].get("lines", 0) for p in group),
            "top": ranked, "path": ranked[0] if ranked else "", "line": 1,
        })
    return {
        "nodes": nodes,
        "edges": [{"from": a, "to": b, "count": count} for (a, b), count in
                  sorted(flows.items(), key=lambda kv: kv[1], reverse=True)],
    }


def mermaid(cg: CodeGraph) -> str:
    """Flowchart of the same model, for docs and for anything that renders mermaid."""
    model = build_flow(cg, cg.file_graph())
    lines = ["```mermaid", "flowchart LR"]
    for node in model["nodes"]:
        lines.append(f'  {node["id"]}["{node["label"]}<br/>{node["files"]} files, '
                     f'{node["lines"]} lines"]')
    for edge in model["edges"]:
        if edge["count"] >= 2:
            lines.append(f'  {edge["from"]} -->|{edge["count"]}| {edge["to"]}')
    lines.append("```")
    return "\n".join(lines)


def build_page(cg: CodeGraph, open_endpoint: str = "") -> str:
    """open_endpoint empty means a plain file on disk: it can draw, but it cannot launch Zed."""
    return (PAGE
            .replace("__DATA__", json.dumps(payload(cg)))
            .replace("__TITLE__", f"{cg.root.name} code graph")
            .replace("__OPEN__", open_endpoint))


def render(cg: CodeGraph, out: Path) -> Path:
    out.write_text(build_page(cg), encoding="utf-8")
    return out
