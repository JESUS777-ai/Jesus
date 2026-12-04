'use client';
import {useEffect,useState} from "react";
const CHANNEL="TRUE_UI_EMBED_V1";
export default function EmbedPage(){
 const [open,setOpen]=useState(true),[parent,setParent]=useState("unverified");
 useEffect(()=>{
  let targetOrigin="";
  try{if(document.referrer){const ref=new URL(document.referrer);if(ref.protocol==="https:"){targetOrigin=ref.origin;setParent(ref.host);}}}catch{}
  if(targetOrigin&&window.parent!==window)window.parent.postMessage({channel:CHANNEL,version:1,type:"ready"} ,targetOrigin);
  function receive(event:MessageEvent){
   if(!targetOrigin||event.origin!==targetOrigin||event.source!==window.parent)return;
   const d=event.data;if(!d||typeof d!=="object"||d.channel!==CHANNEL||d.version!==1)return;
   if(d.type==="host.close")setOpen(false);
  }
  window.addEventListener("message",receive);return()=>window.removeEventListener("message",receive);
 },[]);
 if(!open)return <main style={{padding:24,fontFamily:"system-ui"}}><p>TRUE UI panel closed by host.</p><button onClick={()=>setOpen(true)}>Reopen</button></main>;
 return <main style={{minHeight:"100vh",boxSizing:"border-box",padding:24,background:"#100d24",color:"#f6f2ff",fontFamily:"system-ui",borderRadius:16}}>
  <p style={{fontSize:12,color:"#c7bee9"}}>TRUE SYSTEM · UNIVERSAL EMBED</p>
  <h1 style={{fontSize:24}}>TRUE UI</h1>
  <p>Isolated interface shell. Host: {parent}</p>
  <p style={{padding:12,border:"1px solid #5945a8",borderRadius:12}}>Connection is presentation-only until the host backend proxy authenticates and authorizes a request.</p>
  <p style={{fontSize:12,color:"#c7bee9"}}>No cloud grant or host password is stored in this frame.</p>
 </main>;
}
