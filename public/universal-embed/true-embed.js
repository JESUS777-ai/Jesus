/*!
 * TRUE UI Universal Embed v1.2.0
 * Script adapter: host-approved pages only.
 * Browser code never receives a cloud grant or API secret.
 */
(function (window, document) {
  "use strict";
  var current=document.currentScript;
  if(!current||window.TRUE_UI&&window.TRUE_UI.version)return;
  var proxy=current.dataset.proxy||"/api/true-system/proxy";
  var label=current.dataset.label||"TRUE UI";
  var mode=current.dataset.mode||"floating";
  var root=document.createElement("div");root.id="true-ui-universal-root";
  var shadow=root.attachShadow?root.attachShadow({mode:"open"}):root;
  var style=document.createElement("style");
  style.textContent=".pill{position:fixed;z-index:2147483000;right:18px;bottom:18px;border:1px solid #8068d8;border-radius:999px;padding:11px 15px;background:#21134e;color:#fff;font:600 13px system-ui;cursor:pointer}.panel{position:fixed;z-index:2147483001;right:18px;bottom:70px;width:min(320px,calc(100vw - 36px));padding:16px;border-radius:18px;background:#100d24;color:#f6f2ff;border:1px solid #5945a8;font:13px/1.5 system-ui}.panel[hidden]{display:none}.muted{color:#c7bee9}.row{padding:7px 0;border-top:1px solid #302752}.action{border:0;border-radius:9px;padding:8px 12px;background:#6741d9;color:#fff;font-weight:650;cursor:pointer}";
  var button=document.createElement("button");button.className="pill";button.type="button";button.textContent=label+" · ALWAYS_TRUE";
  var panel=document.createElement("section");panel.className="panel";panel.hidden=true;
  var title=document.createElement("strong");title.textContent="TRUE UI";
  var description=document.createElement("p");description.className="muted";description.textContent="Host-authorized interface · "+mode+" mode";
  var state=document.createElement("div");state.className="row";state.textContent="Connection: not checked";
  var note=document.createElement("div");note.className="row";note.textContent="No host credentials are stored in this browser.";
  var check=document.createElement("button");check.className="action";check.type="button";check.textContent="Check host connection";
  var close=document.createElement("button");close.className="action";close.type="button";close.textContent="Close";
  panel.append(title,description,state,note,check,close);
  button.addEventListener("click",function(){panel.hidden=!panel.hidden;});close.addEventListener("click",function(){panel.hidden=true;});
  check.addEventListener("click",async function(){check.disabled=true;state.textContent="Connection: checking…";try{var r=await fetch(proxy,{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json"},body:JSON.stringify({operation:"runtime.status"})});if(!r.ok)throw new Error("Host proxy rejected request ("+r.status+").");var d=await r.json();state.textContent=d&&d.ok?"Connection: host proxy authorized":"Connection: response not recognized";}catch(e){state.textContent="Connection: disconnected";note.textContent=e&&e.message?e.message:"Host proxy unavailable.";}finally{check.disabled=false;}});
  shadow.append(style,button,panel);(document.body||document.documentElement).appendChild(root);
  window.TRUE_UI={version:"1.2.0",identity:"ALWAYS_TRUE",mode:mode,state:function(){return{embedded:!!root.isConnected,connection:"host-proxy-only"};},destroy:function(){root.remove();delete window.TRUE_UI;}};
})(window,document);
