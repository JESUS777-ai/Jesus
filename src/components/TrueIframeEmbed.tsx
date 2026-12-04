'use client';
import {useEffect,useMemo,useRef,useState} from "react";
const CHANNEL="TRUE_UI_EMBED_V1";
type Props={src:string;title?:string;className?:string;height?:number;onStatus?:(status:string)=>void};
/** Presentation-only iframe adapter. Privileged requests go through the host backend proxy. */
export default function TrueIframeEmbed({src,title="TRUE System",className,height=560,onStatus}:Props){
 const frame=useRef<HTMLIFrameElement>(null),[ready,setReady]=useState(false),target=useMemo(()=>new URL(src),[src]);
 useEffect(()=>{function receive(event:MessageEvent){if(event.origin!==target.origin||event.source!==frame.current?.contentWindow)return;const d=event.data;if(!d||typeof d!=="object"||d.channel!==CHANNEL||d.version!==1||typeof d.type!=="string")return;if(d.type==="ready"){setReady(true);onStatus?.("ready");}if(d.type==="status"&&typeof d.status==="string")onStatus?.(d.status);}window.addEventListener("message",receive);return()=>window.removeEventListener("message",receive);},[target.origin,onStatus]);
 function sendClose(){frame.current?.contentWindow?.postMessage({channel:CHANNEL,version:1,type:"host.close"},target.origin);}
 return <section className={className} aria-label={title}><div style={{display:"flex",justifyContent:"space-between",alignItems:"center",padding:"6px 0"}}><strong>{title}</strong><span aria-live="polite">{ready?"Connected UI":"Loading isolated UI"}</span><button type="button" onClick={sendClose}>Close panel</button></div><iframe ref={frame} src={src} title={title} height={height} loading="lazy" referrerPolicy="strict-origin" sandbox="allow-scripts allow-forms allow-same-origin" style={{width:"100%",border:"1px solid #8885",borderRadius:12}}/></section>;
}
