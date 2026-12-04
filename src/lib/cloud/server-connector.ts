import "server-only";
export type TrueCloudOperation = "runtime.status" | "scripture.lookup";
export type TrueCloudResult<T=unknown> = {ok:true;requestId:string;host:string;operation:TrueCloudOperation;result:T};
/** Server-only connector. Grant is read from the host backend environment. */
export async function callTrueCloud<T=unknown>(operation:TrueCloudOperation,query?:Record<string,unknown>) {
 const endpoint=process.env.TRUE_SYSTEM_CLOUD_ENDPOINT,grant=process.env.TRUE_SYSTEM_HOST_GRANT,host=process.env.TRUE_SYSTEM_VERIFIED_HOST;
 if(!endpoint||!grant||!host)throw new Error("TRUE System host connector is not configured.");
 const url=new URL("/api/cloud/execute",endpoint);
 const response=await fetch(url,{method:"POST",cache:"no-store",headers:{"Authorization":"Bearer "+grant,"X-True-Host":host,"Content-Type":"application/json"},body:JSON.stringify({operation,...(query?{query}:{})})});
 const data=await response.json();if(!response.ok)throw new Error(typeof data?.error==="string"?data.error:"TRUE System cloud request failed.");
 return data as TrueCloudResult<T>;
}
