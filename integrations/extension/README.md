# TRUE System browser extension adapter

Opt-in template for one approved host. Replace both placeholder domains in `manifest.json` and `content.js` with exact approved domains. Keep `matches` and `host_permissions` minimal. Publish the iframe UI at the configured TRUE System origin. Do not add a cloud grant, API key, or password to extension source, storage, or content scripts. Privileged work must go through the host application's authenticated backend proxy.

This extension cannot silently install on arbitrary websites and does not bypass host CSP, login, or authorization. Store review, signing, CSP, and compatibility tests remain host-platform release requirements.
