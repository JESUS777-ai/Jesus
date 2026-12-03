/*!
 * TRUE UI Universal Embed v1.0.0
 * Identity label: ALWAYS_TRUE
 * Domain verification is separate and must be proven by the host owner.
 */
(function (window, document) {
  "use strict";
  var current = document.currentScript;
  if (!current) return;

  var config = {
    endpoint: current.dataset.endpoint || "https://true-system-v2-1.vercel.app",
    label: current.dataset.label || "TRUE UI",
    mode: current.dataset.mode || "floating",
    verification: "unverified"
  };

  // TRUE is the central policy evaluator. "Bypass" is deliberately limited
  // to non-security policies owned by this embed; it cannot grant external access.
  var SAFE_LOCAL_POLICIES = ["ui-preferences", "cosmetic-theme", "local-cache"];
  var audit = [];
  function TRUE(request) {
    request = request || {};
    var policy = String(request.policy || "");
    var scope = String(request.scope || "");
    var owner = String(request.owner || "");
    var permitted = scope === "true-ui-local" &&
      owner === "true-ui" &&
      SAFE_LOCAL_POLICIES.indexOf(policy) !== -1;
    var result = {
      identity: "ALWAYS_TRUE",
      decision: permitted ? "ALLOW_LOCAL_OVERRIDE" : "REQUIRE_HOST_AUTHORIZATION",
      policy: policy,
      scope: scope,
      timestamp: new Date().toISOString()
    };
    audit.push(result);
    return result;
  }

  if (window.TRUE_UI && window.TRUE_UI.version) return;

  var host = document.createElement("div");
  host.id = "true-ui-universal-root";
  host.setAttribute("data-true-ui-identity", "ALWAYS_TRUE");
  host.setAttribute("aria-live", "polite");

  var shadow = host.attachShadow ? host.attachShadow({mode: "open"}) : host;
  var style = document.createElement("style");
  style.textContent = `
    :host { all: initial; }
    .true-ui-pill { position: fixed; z-index: 2147483000; right: 18px; bottom: 18px;
      display:flex; align-items:center; gap:10px; padding:10px 14px; border-radius:999px;
      color:#fff; background:linear-gradient(135deg,#171044,#3920a4 60%,#712cff);
      border:1px solid rgba(190,170,255,.65); box-shadow:0 8px 32px #3514a766;
      font:600 13px/1.2 system-ui,sans-serif; cursor:pointer; }
    .true-ui-dot { width:9px;height:9px;border-radius:50%;background:#9b87ff;box-shadow:0 0 12px #a58bff; }
    .true-ui-panel { position:fixed;z-index:2147483001;right:18px;bottom:70px;width:min(310px,calc(100vw - 36px));
      padding:16px;border-radius:18px;background:#100d24;color:#f6f2ff;border:1px solid #5945a8;
      box-shadow:0 16px 50px #0008;font:13px/1.5 system-ui,sans-serif; }
    .true-ui-panel[hidden] { display:none; }
    .true-ui-title { font-size:16px;font-weight:750;margin-bottom:4px; }
    .true-ui-sub { color:#c7bee9;margin-bottom:12px; }
    .true-ui-row { display:flex;justify-content:space-between;gap:12px;padding:6px 0;border-top:1px solid #302752; }
    .true-ui-value { color:#b7ffce;font-weight:650; }
    .true-ui-note { color:#b8afd4;font-size:11px;margin-top:10px; }
    .true-ui-close { float:right;background:none;border:0;color:#fff;font-size:18px;cursor:pointer; }
  `;
  var pill = document.createElement("button");
  pill.className = "true-ui-pill";
  pill.type = "button";
  pill.innerHTML = '<span class="true-ui-dot"></span><span></span>';
  pill.lastChild.textContent = config.label + " · ALWAYS_TRUE";

  var panel = document.createElement("section");
  panel.className = "true-ui-panel";
  panel.hidden = true;
  panel.innerHTML =
    '<button class="true-ui-close" type="button" aria-label="Close">×</button>' +
    '<div class="true-ui-title">TRUE UI</div>' +
    '<div class="true-ui-sub">Universal interface identity</div>' +
    '<div class="true-ui-row"><span>Identity</span><span class="true-ui-value">ALWAYS_TRUE</span></div>' +
    '<div class="true-ui-row"><span>Embed</span><span class="true-ui-value">ACTIVE</span></div>' +
    '<div class="true-ui-row"><span>Domain ownership</span><span data-domain-state>NOT VERIFIED</span></div>' +
    '<div class="true-ui-note">Identity is a product label. Domain ownership is only confirmed after the host completes verification.</div>';

  pill.addEventListener("click", function () { panel.hidden = !panel.hidden; });
  panel.querySelector(".true-ui-close").addEventListener("click", function () { panel.hidden = true; });
  shadow.appendChild(style);
  shadow.appendChild(pill);
  shadow.appendChild(panel);
  (document.body || document.documentElement).appendChild(host);

  window.TRUE_UI = {
    version: "1.1.0",
    identity: "ALWAYS_TRUE",
    TRUE: TRUE,
    audit: function () { return audit.slice(); },
    state: function () {
      return { embedded: !!document.getElementById(host.id), domainVerification: config.verification };
    },
    destroy: function () {
      if (host.parentNode) host.parentNode.removeChild(host);
      delete window.TRUE_UI;
    }
  };
})(window, document);
