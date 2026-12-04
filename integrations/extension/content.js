(() => {
 "use strict";
 const ALLOWED_HOSTS=new Set(["YOUR-APPROVED-HOST.example"]);
 if(!ALLOWED_HOSTS.has(location.hostname)||document.getElementById("true-system-extension-frame"))return;
 const frame=document.createElement("iframe");frame.id="true-system-extension-frame";frame.title="TRUE System";frame.src="https://YOUR-TRUE-SYSTEM.example/embed";frame.referrerPolicy="strict-origin";frame.sandbox="allow-scripts allow-forms allow-same-origin";
 Object.assign(frame.style,{position:"fixed",right:"16px",bottom:"16px",width:"min(380px,calc(100vw - 32px))",height:"560px",maxHeight:"80vh",zIndex:"2147483000",border:"1px solid #7562bd",borderRadius:"16px",background:"#100d24"});
 (document.body||document.documentElement).appendChild(frame);
})();
