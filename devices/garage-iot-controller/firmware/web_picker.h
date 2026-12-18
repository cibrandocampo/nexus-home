// WiFi network picker shared by the setup page (web_setup.h) and Settings (web.h): a select of the networks
// from GET /api/v1/networks, "Other network…" for a hidden one, and the password rules (README, "Choosing the WiFi network").
// JavaScript only; each page has the markup, with ids <p>net, <p>nethint, <p>other, <p>ssid, <p>pwrow,
// <p>pass, <p>passhint and <p>passerr for its prefix p, and defines $.
#pragma once

// One raw literal per line (a raw string cannot span lines inside a #define), each with its newline.
#define PICKER_JS \
  R"JS(const BARS=['\u2582\u2581\u2581\u2581','\u2582\u2583\u2581\u2581','\u2582\u2583\u2585\u2581','\u2582\u2583\u2585\u2587'],QS=[[-55,4,'excellent'],[-67,3,'good'],[-75,2,'fair'],[-200,1,'poor']];)JS" "\n" \
  R"JS(function Picker(p,ageText){)JS" "\n" \
  R"JS(  const sel=$(p+'net'),hint=$(p+'nethint'),ssid=$(p+'ssid'),pass=$(p+'pass'),err=$(p+'passerr'),ph=$(p+'passhint');)JS" "\n" \
  R"JS(  const k={cur:'',saved:false,list:null};)JS" "\n" \
  R"JS(  const opt=()=>sel.hidden?null:sel.options[sel.selectedIndex];)JS" "\n" \
  R"JS(  const other=()=>{const o=opt();return!o||o.dataset.other=='1'};)JS" "\n" \
  R"JS(  k.ssid=()=>other()?ssid.value:opt().value;)JS" "\n" \
  R"JS(  function clearErr(){err.hidden=true;pass.setAttribute('aria-invalid','false');pass.setAttribute('aria-describedby',ph.id)})JS" "\n" \
  R"JS(  function update(){)JS" "\n" \
  R"JS(    const o=opt(),oth=other(),open=!oth&&o.dataset.secure!='1';)JS" "\n" \
  R"JS(    $(p+'other').hidden=!oth;ssid.required=oth;)JS" "\n" \
  R"JS(    $(p+'pwrow').hidden=open;if(open)pass.value='';)JS" "\n" \
  R"JS(    ph.textContent=k.ssid()==k.cur&&k.saved?'Empty keeps the saved password.':oth?'Empty for an open network.':'The password of this network.';)JS" "\n" \
  R"JS(    clearErr();)JS" "\n" \
  R"JS(  })JS" "\n" \
  R"JS(  function noList(text){k.list=null;sel.hidden=true;hint.textContent=text;update()})JS" "\n" \
  R"JS(  // The current network and whether a password is stored (GET /settings).)JS" "\n" \
  R"JS(  k.start=(cur,saved)=>{k.cur=cur;k.saved=saved;if(!k.list){ssid.value=cur;update()}};)JS" "\n" \
  R"JS(  // A GET /networks answer (j), or null when the request failed: the old list then stays.)JS" "\n" \
  R"JS(  k.fill=j=>{)JS" "\n" \
  R"JS(    if(!j){if(k.list)hint.textContent='Could not search for networks';else noList('Could not search for networks');return})JS" "\n" \
  R"JS(    const want=k.list?k.ssid():k.cur;)JS" "\n" \
  R"JS(    if(!j.networks.length){ssid.value=want;noList('No networks found');return})JS" "\n" \
  R"JS(    k.list=j.networks;sel.textContent='';)JS" "\n" \
  R"JS(    for(const n of k.list){)JS" "\n" \
  R"JS(      const q=QS.find(x=>n.rssi>=x[0]),o=new Option(BARS[q[1]-1]+(n.secure?' \u{1F512} ':' ')+n.ssid+' \u00B7 '+q[2]+' \u00B7 '+(n.secure?'protected':'open'),n.ssid);)JS" "\n" \
  R"JS(      o.dataset.secure=n.secure?'1':'';sel.add(o);)JS" "\n" \
  R"JS(    })JS" "\n" \
  R"JS(    const o=new Option('Other network\u2026','');o.dataset.other='1';sel.add(o);)JS" "\n" \
  R"JS(    const i=k.list.findIndex(n=>n.ssid==want);)JS" "\n" \
  R"JS(    sel.selectedIndex=i<0?k.list.length:i;if(i<0)ssid.value=want;)JS" "\n" \
  R"JS(    sel.hidden=false;hint.textContent=ageText(j.age_s);update();)JS" "\n" \
  R"JS(  };)JS" "\n" \
  R"JS(  // Before sending: a protected network other than the current one needs its password.)JS" "\n" \
  R"JS(  k.check=()=>{)JS" "\n" \
  R"JS(    const o=opt();)JS" "\n" \
  R"JS(    if(other()||o.dataset.secure!='1'||o.value==k.cur||pass.value)return true;)JS" "\n" \
  R"JS(    err.textContent='Enter the password of '+o.value;err.hidden=false;)JS" "\n" \
  R"JS(    pass.setAttribute('aria-invalid','true');pass.setAttribute('aria-describedby',ph.id+' '+err.id);pass.focus();)JS" "\n" \
  R"JS(    return false;)JS" "\n" \
  R"JS(  };)JS" "\n" \
  R"JS(  // The password is always sent: empty keeps the saved one for the same network, and means an open network for another.)JS" "\n" \
  R"JS(  k.body=b=>{b.wifi_ssid=k.ssid();b.wifi_password=pass.value;return b};)JS" "\n" \
  R"JS(  sel.onchange=update;ssid.oninput=update;pass.oninput=clearErr;)JS" "\n" \
  R"JS(  return k;)JS" "\n" \
  R"JS(})JS" "\n" \
  ""
