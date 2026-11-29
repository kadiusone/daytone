'use strict';
const $=s=>document.querySelector(s);
let csrf='', stations={revision:0,stations:[]}, preferences={}, editing=null, deleting=null, formRevision=0, timer;
let ota={available:false,busy:false}, otaSending=false;
let access={}, panelPasswordRequired=true, stationSaving=false;
let saverAppearance;
async function api(path,method='GET',body,retry=true,signal){
 const headers={};if(body!==undefined)headers['Content-Type']='application/json';if(csrf)headers['X-CSRF-Token']=csrf;
 const response=await fetch(path,{method,headers,body:body===undefined?undefined:JSON.stringify(body),credentials:'same-origin',signal});
 const value=await response.json();
 if(!response.ok){if(response.status===401&&path!=='/api/login'){if(!panelPasswordRequired&&retry&&path!=='/api/session'){const fresh=await api('/api/session','GET',undefined,true,signal);csrf=fresh.csrf;panelPasswordRequired=fresh.password_required;return api(path,method,body,false,signal);}showLogin();}const error=new Error(value.error||'Nie udało się wykonać operacji.');error.status=response.status;throw error;}return value;
}
function notice(message){$('#notice').textContent=message;$('#notice').hidden=false;clearTimeout(timer);timer=setTimeout(()=>$('#notice').hidden=true,4500);}
function showLogin(){csrf='';$('#login').hidden=false;$('#panel').hidden=true;for(const d of document.querySelectorAll('dialog[open]'))d.close();}
async function openPanel(){
 $('#login').hidden=true;$('#panel').hidden=false;
 try{await Promise.all([loadStations(),loadSettings(),loadStatus(),loadOta(),loadAccess()]);}catch(error){notice(error.message);}
}
async function loadStations(){stations=await api('/api/stations');renderStations();}
function renderStations(){
 const list=$('#station-list');list.replaceChildren();$('#station-count').textContent=stations.stations.length;$('#station-total').textContent=`${stations.stations.length} / 100`;
 $('#empty').hidden=stations.stations.length>0;$('#add').disabled=stationSaving||stations.stations.length>=100;list.setAttribute('aria-busy',String(stationSaving));
 stations.stations.forEach((station,index)=>{
  const row=document.createElement('article');row.className='station';
  const number=document.createElement('span');number.className='ordinal';number.textContent=String(index+1).padStart(2,'0');
  const info=document.createElement('div'), title=document.createElement('h3'),url=document.createElement('p');title.textContent=station.name;url.textContent=station.url;url.className='station-url';info.append(title,url);
  const actions=document.createElement('div');actions.className='station-actions';
  const edit=document.createElement('button');edit.className='quiet';edit.textContent='Edytuj';edit.setAttribute('aria-label',`Edytuj: ${station.name}`);edit.onclick=()=>openStation(station);
  const remove=document.createElement('button');remove.className='quiet remove';remove.textContent='Usuń';remove.setAttribute('aria-label',`Usuń: ${station.name}`);remove.onclick=()=>openDelete(station);
  const moves=[[-1,'↑','wyżej'],[1,'↓','niżej']].map(([direction,label,description])=>{const button=document.createElement('button');button.className='quiet station-move';button.textContent=label;button.setAttribute('aria-label',`Przesuń ${description}: ${station.name}`);button.disabled=stationSaving||index+direction<0||index+direction>=stations.stations.length;button.onclick=()=>moveStation(station.id,direction);return button;});
  const favorite=document.createElement('button');favorite.className='quiet';
  favorite.textContent=station.favorite?'★':'☆';
  favorite.setAttribute('aria-label',`Ulubiona stacja: ${station.name}`);
  favorite.setAttribute('aria-pressed',String(Boolean(station.favorite)));
  favorite.disabled=stationSaving;
  favorite.onclick=()=>toggleFavorite(station);
  edit.disabled=remove.disabled=stationSaving;actions.append(...moves,favorite,edit,remove);row.append(number,info,actions);list.append(row);
 });
}
function openStation(station, fields=station){if(stationSaving)return;editing=station;formRevision=stations.revision;$('#station-form').reset();$('#station-error').textContent='';$('#dialog-title').textContent=station?'Edytuj stację':'Dodaj stację';for(const key of ['name','url','cover'])$('#station-form').elements[key].value=fields?fields[key]:'';$('#station-dialog').showModal();}

const catalogDialog=$('#catalog-dialog'), catalogResults=$('#catalog-results');
const catalogStatus=$('#catalog-status'), catalogMore=$('#catalog-more');
let catalogRequest, catalogOffset=null;

function resetCatalog() {
 catalogRequest?.abort();
 catalogRequest=null;
 catalogOffset=null;
 catalogStatus.textContent='';
 catalogResults.replaceChildren();
 catalogMore.hidden=true;
 catalogMore.disabled=false;
}

function catalogRow(station) {
 const row=document.createElement('li'), info=document.createElement('div');
 const title=document.createElement('h3'), metadata=document.createElement('p');
 const choose=document.createElement('button');
 row.className='catalog-result';
 title.textContent=station.name;
 const encoding=[station.codec, station.bitrate ? `${station.bitrate} kb/s` : ''].filter(Boolean).join(' ');
 metadata.textContent=[station.country, encoding, station.host].filter(Boolean).join(' · ');
 choose.className='quiet';
 const saved=stations.stations.some(item=>item.url===station.url);
 choose.textContent=saved ? 'Na liście' : 'Wybierz';
 choose.setAttribute('aria-label', `${choose.textContent}: ${station.name}, ${metadata.textContent}`);
 choose.disabled=saved || stations.stations.length>=100;
 choose.onclick=()=>{
  if(stationSaving)return;
  catalogDialog.close();
  openStation(null, station);
 };
 info.append(title, metadata);
 row.append(info, choose);
 return row;
}

async function searchCatalog(offset) {
 const query=$('#catalog-query').value.trim();
 if(query.length<2){catalogStatus.textContent='Wpisz co najmniej 2 znaki.';return;}
 catalogRequest?.abort();
 const request=new AbortController();
 catalogRequest=request;
 catalogStatus.textContent='Szukam w katalogu…';
 catalogMore.disabled=true;
 const params=new URLSearchParams({q:query,country:$('#catalog-country').value,offset});
 try {
  const page=await api(`/api/station-search?${params}`,'GET',undefined,true,request.signal);
  if(request.signal.aborted || !catalogDialog.open)return;
  catalogResults.append(...page.stations.map(catalogRow));
  catalogOffset=page.next_offset;
  catalogMore.hidden=catalogOffset===null;
  catalogStatus.textContent=catalogResults.children.length
   ? `Liczba wyników: ${catalogResults.children.length}.${stations.stations.length>=100 ? ' Lista stacji jest pełna.' : ''}`
   : (catalogOffset===null ? 'Brak stacji pasujących do wyszukiwania.' : 'Brak poprawnych wpisów na tej stronie.');
 } catch(error) {
  if(!request.signal.aborted && catalogDialog.open)
   catalogStatus.textContent=error.status ? error.message : 'Brak połączenia z panelem. Spróbuj ponownie.';
 } finally {
  if(catalogRequest===request)catalogMore.disabled=false;
 }
}

$('#catalog-open').onclick=()=>catalogDialog.showModal();
$('#catalog-close').onclick=()=>catalogDialog.close();
catalogDialog.onclose=resetCatalog;
$('#catalog-form').oninput=resetCatalog;
$('#catalog-form').onsubmit=event=>{event.preventDefault();resetCatalog();searchCatalog(0);};
catalogMore.onclick=()=>searchCatalog(catalogOffset);
function openDelete(station){if(stationSaving)return;deleting=station;formRevision=stations.revision;$('#delete-name').textContent=station.name;$('#delete-error').textContent='';$('#delete-dialog').showModal();}
function setStationSaving(saving){
 stationSaving=saving;renderStations();
 for(const control of document.querySelectorAll('#station-form input, #station-form button, #delete-form button'))control.disabled=saving;
}
async function stationConflict(error){
 if(error.status!==409)return error.message;
 $('#station-dialog').close();$('#delete-dialog').close();
 try{await loadStations();return 'Lista zmieniła się na innym urządzeniu. Odczytano aktualną kolejność. Spróbuj ponownie.';}
 catch{return 'Lista zmieniła się na innym urządzeniu. Nie udało się jej odświeżyć. Odśwież stronę przed ponownym zapisem.';}
}
async function moveStation(id,direction){
 if(stationSaving||$('#station-dialog').open||$('#delete-dialog').open)return;
 const ids=stations.stations.map(station=>station.id),index=ids.indexOf(id),target=index+direction;
 if(index<0||target<0||target>=ids.length)return;
 [ids[index],ids[target]]=[ids[target],ids[index]];
 setStationSaving(true);
 notice('Zapisywanie kolejności…');
 try{stations=await api('/api/stations/order','PUT',{revision:stations.revision,ids});notice('Kolejność zapisana.');}
 catch(error){notice(await stationConflict(error));}
 finally{setStationSaving(false);const row=$('#station-list').children[stations.stations.findIndex(station=>station.id===id)];if(row){const buttons=row.querySelectorAll('.station-move');const button=buttons[direction<0?0:1];(button.disabled?buttons[direction<0?1:0]:button).focus();}else $('#add').focus();}
}
async function toggleFavorite(station){
 if(stationSaving)return;
 setStationSaving(true);
 try{stations=await api(`/api/stations/${station.id}`,'PATCH',{revision:stations.revision,favorite:!station.favorite});}
 catch(error){notice(await stationConflict(error));}
 finally{
  setStationSaving(false);
  const row=$('#station-list').children[stations.stations.findIndex(item=>item.id===station.id)];
  if(row)row.querySelector('[aria-pressed]').focus();else $('#add').focus();
 }
}
async function loadSettings(){preferences=await api('/api/settings');const form=$('#settings-form');for(const key of ['station_layout','night_start','night_end','night_mode','saver_seconds','day_percent','night_percent','saver_day_percent','saver_night_percent','blank_after_minutes'])form.elements[key].value=preferences[key];form.elements.saver_enabled.checked=preferences.saver_enabled;form.elements.protection_enabled.checked=preferences.protection_enabled;saverProtectionFields();$('#settings-error').textContent='';await loadSaverAppearance();}
async function loadStatus(){
 const state=await api('/api/status');$('#connection-label').textContent=state.fresh?'Urządzenie odpowiada':'Brak świeżych danych odtwarzacza';
 $('#track-title').textContent=state.title||'Czekam na odtwarzacz';$('#track-artist').textContent=state.artist||'';$('#source').textContent=(state.source||'—').toUpperCase();
 const labels={playing:'TERAZ GRA',paused:'PAUZA',stopped:'ODTWARZANIE ZATRZYMANE'};$('#playback-label').textContent=labels[state.state]||'TWÓJ ODTWARZACZ';$('#version').textContent=state.version;$('#player-state').textContent=labels[state.state]||'Brak danych';$('#volume').textContent=Number.isFinite(state.volume)?`${state.volume}%`:'—';
 const services=$('#services');services.replaceChildren();const names={'kadius-clock':'Zegar i odtwarzacz',mpd:'Radio','kadius-soloist':'Spotify'};
 for(const [name,value] of Object.entries(state.services)){const row=document.createElement('div');row.className='service';const a=document.createElement('span'),b=document.createElement('span');a.textContent=names[name]||name;b.textContent=({active:'Działa',inactive:'Nieaktywna',failed:'Wymaga sprawdzenia',activating:'Uruchamianie'})[value]||'Brak danych';row.append(a,b);services.append(row);}
}
$('#login-form').onsubmit=async event=>{event.preventDefault();const button=event.submitter;button.disabled=true;$('#login-error').textContent='';try{const result=await api('/api/login','POST',{password:$('#password').value});$('#password').value='';csrf=result.csrf;await openPanel();}catch(error){$('#login-error').textContent=error.message;}finally{button.disabled=false;}};
$('#logout').onclick=async()=>{try{await api('/api/logout','POST',{});showLogin();}catch(error){notice(error.message);}};
$('#add').onclick=()=>openStation(null);$('#cancel').onclick=()=>$('#station-dialog').close();$('#delete-cancel').onclick=()=>$('#delete-dialog').close();
$('#station-form').onsubmit=async event=>{event.preventDefault();if(stationSaving)return;const form=event.currentTarget;const body={revision:formRevision};for(const key of ['name','url','cover'])body[key]=form.elements[key].value.trim();setStationSaving(true);try{stations=await api(editing?`/api/stations/${editing.id}`:'/api/stations',editing?'PATCH':'POST',body);renderStations();$('#station-dialog').close();notice(editing?'Zmiany zapisane.':'Stacja dodana.');}catch(error){const message=await stationConflict(error);if(error.status===409)notice(message+' Formularz zamknięty; otwórz go ponownie.');else $('#station-error').textContent=message;}finally{setStationSaving(false);}};
$('#delete-form').onsubmit=async event=>{event.preventDefault();if(stationSaving)return;setStationSaving(true);try{stations=await api(`/api/stations/${deleting.id}`,'DELETE',{revision:formRevision,confirm:deleting.id});renderStations();$('#delete-dialog').close();notice('Stacja usunięta.');}catch(error){const message=await stationConflict(error);if(error.status===409)notice(message+' Formularz zamknięty; otwórz go ponownie.');else $('#delete-error').textContent=message;}finally{setStationSaving(false);}};
$('#settings-form').onsubmit=async event=>{event.preventDefault();const button=event.submitter;button.disabled=true;const form=event.currentTarget;const body={revision:preferences.revision,saver_enabled:form.elements.saver_enabled.checked,protection_enabled:form.elements.protection_enabled.checked,blank_after_minutes:Number(form.elements.blank_after_minutes.value),saver_seconds:Number(form.elements.saver_seconds.value)};for(const key of ['station_layout','night_start','night_end','night_mode'])body[key]=form.elements[key].value;for(const key of ['day_percent','night_percent','saver_day_percent','saver_night_percent'])body[key]=Number(form.elements[key].value);try{preferences=await api('/api/settings','PUT',body);$('#settings-error').textContent='';notice('Ustawienia zapisane.');}catch(error){$('#settings-error').textContent=error.message;}finally{button.disabled=false;}};
async function loadSaverAppearance(){
 const form=$('#saver-appearance-form'),error=$('#saver-appearance-error');
 try{
  saverAppearance=await api('/api/saver-appearance');
  form.elements.style.value=saverAppearance.style;
  form.elements.night_amber.checked=saverAppearance.night_amber;
  error.textContent='';
 }catch(failure){error.textContent=failure.message;}
}
$('#saver-appearance-form').onsubmit=async event=>{
 event.preventDefault();if(!saverAppearance)return;
 const form=event.currentTarget,button=event.submitter,error=$('#saver-appearance-error');
 button.disabled=true;
 try{
  saverAppearance=await api('/api/saver-appearance','PUT',{revision:saverAppearance.revision,
   style:form.elements.style.value,night_amber:form.elements.night_amber.checked});
  error.textContent='';notice('Wygląd zegara zapisany.');
 }catch(failure){error.textContent=failure.message;}
 finally{button.disabled=false;}
};
function saverProtectionFields(){$('#settings-form').elements.blank_after_minutes.disabled=!$('#settings-form').elements.protection_enabled.checked;}
$('#settings-form').elements.protection_enabled.onchange=saverProtectionFields;
$('#settings-reload').onclick=()=>loadSettings().catch(error=>notice(error.message));
function releaseLabel(identifier){return !identifier?'Brak':identifier.startsWith('baseline-')?'Instalacja sprzed OTA':identifier.replace(/-[0-9a-f]{16}$/,'');}
function renderOta(){
 $('#ota-status').textContent=ota.message||'Aktualizator gotowy.';
 $('#ota-current').textContent=releaseLabel(ota.current);$('#ota-previous').textContent=releaseLabel(ota.previous);
 const disabled=!ota.available||ota.busy||otaSending;
 $('#ota-file').disabled=disabled;$('#ota-install').disabled=disabled;
 $('#ota-rollback').disabled=disabled||!ota.can_rollback;
 $('#ota-baseline-note').hidden=!(ota.previous||'').startsWith('baseline-');
}
async function loadOta(){ota=await api('/api/ota');renderOta();}
function otaAccepted(){ota.busy=true;ota.message='Żądanie przyjęte. Trwa sprawdzanie i instalacja; panel może się rozłączyć. Po powrocie sprawdź wynik tutaj; zaloguj się, jeśli hasło jest włączone.';renderOta();notice('Aktualizacja przyjęta. Wynik zobaczysz w sekcji Urządzenie.');}
function accessFields(){const enabled=$('#access-password-required').checked;$('#access-password-fields').hidden=!enabled;$('#access-open-note').hidden=enabled;for(const id of ['#access-password','#access-password-confirm']){$(id).required=enabled&&!access.password_set;$(id).disabled=!enabled;}$('#access-password-note').textContent=access.password_set?'Pozostaw puste, aby zachować dotychczasowe hasło.':'Ustaw hasło od 12 do 128 znaków.';}
async function loadAccess(){access=await api('/api/access');panelPasswordRequired=access.password_required;$('#logout').hidden=!panelPasswordRequired;$('#access-password-required').checked=panelPasswordRequired;$('#access-password').value='';$('#access-password-confirm').value='';$('#access-transport').textContent=access.transport==='http'?'Połączenie HTTP w domowej sieci.':'Połączenie HTTPS.';$('#access-error').textContent='';accessFields();}
$('#access-password-required').onchange=accessFields;
$('#access-reload').onclick=()=>loadAccess().catch(error=>$('#access-error').textContent=error.message);
$('#access-form').onsubmit=async event=>{
 event.preventDefault();const enabled=$('#access-password-required').checked;
 if(!enabled&&access.password_required&&!window.confirm('Wyłączyć logowanie? Urządzenia w domowej sieci uzyskają dostęp do panelu.'))return;
 const body={revision:access.revision,password_required:enabled};
 if(enabled&&($('#access-password').value||$('#access-password-confirm').value)){body.password=$('#access-password').value;body.password_confirm=$('#access-password-confirm').value;}
 const button=event.submitter;button.disabled=true;$('#access-error').textContent='';
 try{access=await api('/api/access','PUT',body);csrf='';panelPasswordRequired=access.password_required;$('#access-password').value='';$('#access-password-confirm').value='';if(panelPasswordRequired){showLogin();notice('Dostęp zapisany. Zaloguj się hasłem.');}else{const fresh=await api('/api/session');csrf=fresh.csrf;await openPanel();notice('Hasło wyłączone. Panel otwiera się bez logowania.');}}
 catch(error){$('#access-error').textContent=error.message;}
 finally{button.disabled=false;}
};
$('#ota-form').onsubmit=async event=>{
 event.preventDefault();const file=$('#ota-file').files[0];$('#ota-error').textContent='';
 if(!file||!file.size||file.size>16*1024*1024){$('#ota-error').textContent='Wybierz paczkę o rozmiarze od 1 bajta do 16 MiB.';return;}
 if(!window.confirm('Zainstalować nową wersję? Ekran i panel na chwilę się uruchomią ponownie.'))return;
 otaSending=true;renderOta();$('#ota-status').textContent='Przesyłanie paczki do urządzenia…';
 try{
  const response=await fetch('/api/ota/install',{method:'POST',headers:{'Content-Type':'application/octet-stream','X-CSRF-Token':csrf},body:file,credentials:'same-origin'});
  const value=await response.json();if(!response.ok){if(response.status===401)showLogin();throw new Error(value.error||'Nie udało się przesłać paczki.');}
  otaAccepted();$('#ota-form').reset();
 }catch(error){$('#ota-error').textContent=error.message;}
 finally{otaSending=false;renderOta();}
};
$('#ota-rollback').onclick=async()=>{
 if(!ota.can_rollback||!window.confirm(`Przywrócić: ${releaseLabel(ota.previous)}? Ekran i panel uruchomią się ponownie.`))return;
 otaSending=true;renderOta();$('#ota-error').textContent='';
 try{await api('/api/ota/rollback','POST',{confirm:ota.previous});otaAccepted();}
 catch(error){$('#ota-error').textContent=error.message;}
 finally{otaSending=false;renderOta();}
};
for(const button of document.querySelectorAll('[data-tab]'))button.onclick=()=>{for(const b of document.querySelectorAll('[data-tab]')){b.classList.toggle('active',b===button);if(b===button)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current');}for(const section of document.querySelectorAll('main.content>section'))section.hidden=section.id!==`tab-${button.dataset.tab}`;};
(async()=>{try{const result=await api('/api/session');csrf=result.csrf;panelPasswordRequired=result.password_required;await openPanel();}catch{showLogin();}})();
setInterval(()=>{if(csrf)loadStatus().catch(()=>$('#connection-label').textContent='Brak połączenia');},10000);
setInterval(()=>{if(csrf&&!$('#tab-device').hidden&&!otaSending)loadOta().catch(()=>{$('#ota-status').textContent='Czekam na powrót urządzenia. Zaloguj się ponownie po restarcie panelu.';});},3000);
