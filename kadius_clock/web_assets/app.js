'use strict';
const $=s=>document.querySelector(s);
let csrf='', stations={revision:0,stations:[]}, preferences={}, editing=null, deleting=null, formRevision=0, timer;
async function api(path,method='GET',body){
 const headers={};if(body!==undefined)headers['Content-Type']='application/json';if(csrf)headers['X-CSRF-Token']=csrf;
 const response=await fetch(path,{method,headers,body:body===undefined?undefined:JSON.stringify(body),credentials:'same-origin'});
 const value=await response.json();
 if(!response.ok){if(response.status===401&&path!=='/api/login')showLogin();throw new Error(value.error||'Nie udało się wykonać operacji.');}return value;
}
function notice(message){$('#notice').textContent=message;$('#notice').hidden=false;clearTimeout(timer);timer=setTimeout(()=>$('#notice').hidden=true,4500);}
function showLogin(){csrf='';$('#login').hidden=false;$('#panel').hidden=true;for(const d of document.querySelectorAll('dialog[open]'))d.close();}
async function openPanel(){
 $('#login').hidden=true;$('#panel').hidden=false;
 try{await Promise.all([loadStations(),loadSettings(),loadStatus()]);}catch(error){notice(error.message);}
}
async function loadStations(){stations=await api('/api/stations');renderStations();}
function renderStations(){
 const list=$('#station-list');list.replaceChildren();$('#station-count').textContent=stations.stations.length;$('#station-total').textContent=`${stations.stations.length} / 100`;
 $('#empty').hidden=stations.stations.length>0;$('#add').disabled=stations.stations.length>=100;
 stations.stations.forEach((station,index)=>{
  const row=document.createElement('article');row.className='station';
  const number=document.createElement('span');number.className='ordinal';number.textContent=String(index+1).padStart(2,'0');
  const info=document.createElement('div'), title=document.createElement('h3'),url=document.createElement('p');title.textContent=station.name;url.textContent=station.url;url.className='station-url';info.append(title,url);
  const actions=document.createElement('div');actions.className='station-actions';
  const edit=document.createElement('button');edit.className='quiet';edit.textContent='Edytuj';edit.setAttribute('aria-label',`Edytuj: ${station.name}`);edit.onclick=()=>openStation(station);
  const remove=document.createElement('button');remove.className='quiet remove';remove.textContent='Usuń';remove.setAttribute('aria-label',`Usuń: ${station.name}`);remove.onclick=()=>openDelete(station);
  actions.append(edit,remove);row.append(number,info,actions);list.append(row);
 });
}
function openStation(station){editing=station;formRevision=stations.revision;$('#station-form').reset();$('#station-error').textContent='';$('#dialog-title').textContent=station?'Edytuj stację':'Dodaj stację';for(const key of ['name','url','cover'])$('#station-form').elements[key].value=station?station[key]:'';$('#station-dialog').showModal();}
function openDelete(station){deleting=station;formRevision=stations.revision;$('#delete-name').textContent=station.name;$('#delete-error').textContent='';$('#delete-dialog').showModal();}
async function loadSettings(){preferences=await api('/api/settings');const form=$('#settings-form');for(const key of ['night_start','night_end','night_mode','saver_seconds'])form.elements[key].value=preferences[key];form.elements.saver_enabled.checked=preferences.saver_enabled;$('#settings-error').textContent='';}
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
$('#station-form').onsubmit=async event=>{event.preventDefault();const button=event.submitter;button.disabled=true;const form=event.currentTarget;const body={revision:formRevision};for(const key of ['name','url','cover'])body[key]=form.elements[key].value.trim();try{stations=await api(editing?`/api/stations/${editing.id}`:'/api/stations',editing?'PATCH':'POST',body);renderStations();$('#station-dialog').close();notice(editing?'Zmiany zapisane.':'Stacja dodana.');}catch(error){$('#station-error').textContent=error.message+' W razie konfliktu zamknij formularz i odśwież stronę.';}finally{button.disabled=false;}};
$('#delete-form').onsubmit=async event=>{event.preventDefault();const button=event.submitter;button.disabled=true;try{stations=await api(`/api/stations/${deleting.id}`,'DELETE',{revision:formRevision,confirm:deleting.id});renderStations();$('#delete-dialog').close();notice('Stacja usunięta.');}catch(error){$('#delete-error').textContent=error.message;}finally{button.disabled=false;}};
$('#settings-form').onsubmit=async event=>{event.preventDefault();const button=event.submitter;button.disabled=true;const form=event.currentTarget;const body={revision:preferences.revision,saver_enabled:form.elements.saver_enabled.checked,saver_seconds:Number(form.elements.saver_seconds.value)};for(const key of ['night_start','night_end','night_mode'])body[key]=form.elements[key].value;try{preferences=await api('/api/settings','PUT',body);$('#settings-error').textContent='';notice('Ustawienia zapisane.');}catch(error){$('#settings-error').textContent=error.message;}finally{button.disabled=false;}};
$('#settings-reload').onclick=()=>loadSettings().catch(error=>notice(error.message));
for(const button of document.querySelectorAll('[data-tab]'))button.onclick=()=>{for(const b of document.querySelectorAll('[data-tab]')){b.classList.toggle('active',b===button);if(b===button)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current');}for(const section of document.querySelectorAll('main.content>section'))section.hidden=section.id!==`tab-${button.dataset.tab}`;};
(async()=>{try{const result=await api('/api/session');csrf=result.csrf;await openPanel();}catch{showLogin();}})();
setInterval(()=>{if(csrf)loadStatus().catch(()=>$('#connection-label').textContent='Brak połączenia');},10000);
