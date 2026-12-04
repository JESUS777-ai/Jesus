export type TrueOperation = "runtime.status" | "scripture.lookup";
export type TrueProxyResponse<T=unknown> = {ok:true;requestId:string;operation:TrueOperation;result:T} | {ok:false;error:string;requestId?:string};
export type TrueSdkOptions = {proxyUrl?:string;fetcher?:typeof fetch};
/** Browser-safe SDK: calls the host's same-origin proxy and accepts no cloud secret. */
export function createTrueClient(options:TrueSdkOptions={}) {
 const proxyUrl=options.proxyUrl||"/api/true-system/proxy", fetcher=options.fetcher||fetch;
 async function request<T=unknown>(operation:TrueOperation,query?:Record<string,unknown>):Promise<TrueProxyResponse<T>> {
  const response=await fetcher(proxyUrl,{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json"},body:JSON.stringify({operation,...(query?{query}:{})})});
  const payload=await response.json() as TrueProxyResponse<T>;
  if(!response.ok){const message=payload.ok===false?payload.error:"Host proxy request failed.";return {ok:false,error:message,requestId:payload.requestId};}
  return payload;
 }
 return {request,status:()=>request("runtime.status"),scripture:(query:Record<string,unknown>)=>request("scripture.lookup",query)};
}
