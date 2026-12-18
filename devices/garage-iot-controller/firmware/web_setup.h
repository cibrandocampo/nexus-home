// Setup page, served on "/" in setup mode (jumper on the setup pin at boot, own open network).
#pragma once
#include "config.h"  // SCAN_AGAIN
#include "web_picker.h"

static const char SETUP_PAGE[] = R"HTML(<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#11151c">
<title>Garage setup</title>
<style>
:root{color-scheme:dark;--bg:#11151c;--card:#1b222d;--line:#2a3442;--fg:#e8edf4;--mut:#8b98aa;--ok:#3ecf8e;--bad:#ef5350;--acc:#4c9aff}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.4 system-ui,sans-serif}
main{max-width:460px;margin:0 auto;padding:16px}
h1{font-size:20px;margin:4px 2px 4px}
.intro{color:var(--mut);font-size:14px;margin:0 2px 14px}
section{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px;margin-bottom:14px}
h2{font-size:13px;margin:0 0 10px;color:var(--mut);text-transform:uppercase;letter-spacing:.08em;font-weight:600}
label{display:block;font-size:14px;color:var(--mut);margin:12px 0 4px}
label:first-of-type{margin-top:0}
[hidden],label:has(+select[hidden]){display:none!important}
input,select{width:100%;font:inherit;color:var(--fg);background:#253041;border:1px solid var(--line);border-radius:10px;padding:11px 12px}
.row{display:flex;gap:8px}
.row input{flex:1}
.hint{font-size:13px;color:var(--mut);margin-top:4px}
.err{font-size:13px;color:var(--bad);margin-top:4px}
button{font:inherit;font-weight:600;color:var(--fg);background:#253041;border:1px solid var(--line);border-radius:10px;padding:11px 14px;min-height:46px;cursor:pointer}
button.p{background:var(--acc);border-color:var(--acc);color:#fff;width:100%}
button:disabled{opacity:.4;cursor:default}
#msg{font-size:14px;padding:10px 12px;border-radius:10px;margin-bottom:14px}
#msg.ok{background:#173a2b;border:1px solid var(--ok)}
#msg.bad{background:#3a1d22;border:1px solid var(--bad)}
</style></head><body><main>
<h1>Garage setup</h1>
<p class="intro">Setup mode: the jumper on pin 7 is in place. The door, the button and the automatic light keep working.</p>
<div id="msg" hidden></div>
<form id="f">
<section><h2>Device</h2>
<label for="name">Name</label><input id="name" maxlength="32" required>
<div class="hint">Shown on the web page and in Home Assistant.</div>
</section>
<section><h2>WiFi</h2>
<label for="net">Network</label><select id="net" hidden></select>
<div class="hint" id="nethint">Reading the networks found at start-up…</div>
)HTML"
#if SCAN_AGAIN
R"HTML(<div class="row" style="margin-top:8px"><button type="button" id="rescan">Scan again</button></div>
)HTML"
#endif
R"HTML(<div id="other"><label for="ssid">Network name</label><input id="ssid" maxlength="32" autocapitalize="none" autocomplete="off" autocorrect="off" spellcheck="false"></div>
<div id="pwrow"><label for="pass">Password</label>
<div class="row"><input id="pass" type="password" maxlength="63" autocomplete="off" aria-describedby="passhint"><button type="button" id="show" aria-pressed="false">Show</button></div>
<div class="hint" id="passhint">Empty for an open network.</div><div class="err" id="passerr" hidden></div></div>
</section>
<section><h2>Access token</h2>
<label for="token">Token</label>
<div class="row"><input id="token" minlength="8" maxlength="64" required autocapitalize="none" autocomplete="off" spellcheck="false"><button type="button" id="gen">New</button></div>
<div class="hint">Needed to use the buttons on the web page and the API. Write it down: the normal page never shows it.</div>
</section>
<section><h2>Door timings</h2>
<label for="open">Opening time (seconds)</label><input id="open" type="number" min="5" max="100" required>
<div class="hint">How long the door takes to open fully, plus a small margin.</div>
<label for="close">Close confirmation (seconds)</label><input id="close" type="number" min="10" max="100" required>
<div class="hint">If the closed sensor has not confirmed a close in this time, an alert is raised. Allow for slow closes.</div>
</section>
<button class="p" id="save">Save</button>
</form>
<section id="done" hidden><h2>Next step</h2>
<p style="margin:0 0 12px">Remove the jumper from pin 7, then restart. The controller will join the WiFi network.</p>
<button class="p" id="restart">Restart</button>
</section>
</main><script>
const $=id=>document.getElementById(id),API='/api/v1/';
)HTML" PICKER_JS R"HTML(
const pk=Picker('',a=>a==null?'':a>60?'Found at start-up':'Found '+a+' s ago');
function msg(t,ok){const m=$('msg');m.textContent=t;m.className=ok?'ok':'bad';m.hidden=false;m.scrollIntoView({block:'nearest'})}
function token(){const a=new Uint8Array(18);crypto.getRandomValues(a);return btoa(String.fromCharCode(...a)).replace(/\+/g,'-').replace(/\//g,'_')}
const nets=q=>fetch(API+'networks'+(q||'')).then(r=>r.ok?r.json():null).catch(()=>null);
fetch(API+'settings').then(r=>r.json()).then(s=>{
  $('name').value=s.name;$('token').value=s.token||token();
  $('open').value=s.open_s;$('close').value=s.close_s;
  pk.start(s.wifi_ssid,s.wifi_password_set);
  return nets().then(pk.fill);
}).catch(()=>msg('Cannot read the current settings'));
$('show').onclick=()=>{const p=$('pass');const h=p.type=='password';p.type=h?'text':'password';$('show').textContent=h?'Hide':'Show';$('show').setAttribute('aria-pressed',h)};
$('gen').onclick=()=>{$('token').value=token()};
)HTML"
#if SCAN_AGAIN
R"HTML(// The board scans again with this network up (about 7 s, the page waits).
$('rescan').onclick=async()=>{
  const b=$('rescan');b.disabled=true;b.textContent='Searching\u2026';
  pk.fill(await nets('?scan=1'));
  b.disabled=false;b.textContent='Scan again';
};
)HTML"
#endif
R"HTML($('f').onsubmit=async ev=>{
  ev.preventDefault();
  if(!pk.check())return;
  $('save').disabled=true;
  const b=pk.body({name:$('name').value.trim(),token:$('token').value.trim(),open_s:+$('open').value,close_s:+$('close').value});
  try{
    const r=await fetch(API+'setup',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)}),j=await r.json();
    if(r.ok){msg('Settings saved.',true);$('done').hidden=false;$('done').scrollIntoView()}
    else msg((j.error&&j.error.message)||'Error '+r.status);
  }catch(e){msg('Cannot reach the controller')}
  $('save').disabled=false;
};
$('restart').onclick=async()=>{
  $('restart').disabled=true;
  try{const r=await fetch(API+'restart',{method:'POST'}),j=await r.json();
    if(r.ok)msg('Restarting. Connect back to your home WiFi and open the controller at its new address.',true);
    else{msg((j.error&&j.error.message)||'Error '+r.status);$('restart').disabled=false}
  }catch(e){msg('Restarting…',true)}
};
</script></body></html>
)HTML";
