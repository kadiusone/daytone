'use strict';
const $=s=>document.querySelector(s);
const englishCopy={
 "Sprawdzam aktualizacje w GitHubie…": "Checking GitHub for updates…",
 "Masz aktualną wersję.": "You have the latest version.",
 "Brak paczki aktualizacji w najnowszym wydaniu GitHuba.": "The latest GitHub release has no update package.",
 "Nie udało się sprawdzić aktualizacji w GitHubie. Daytone spróbuje ponownie.": "Could not check for updates on GitHub. Daytone will try again.",
 "Dostępna aktualizacja {version}.": "Update {version} is available.",
 "Pobrać i zainstalować {version}? Ekran i panel na chwilę się uruchomią ponownie.": "Download and install {version}? The touchscreen and panel will briefly restart.",
 "Pobieranie paczki z GitHuba…": "Downloading the package from GitHub…",
 "Nie udało się wykonać operacji.": "The operation failed.",
 "Brak połączenia z panelem. Spróbuj ponownie.": "Could not connect to the panel. Try again.",
 "Edytuj": "Edit",
 "Usuń": "Delete",
 "Edytuj: {name}": "Edit: {name}",
 "Usuń: {name}": "Delete: {name}",
 "Przesuń wyżej: {name}": "Move up: {name}",
 "Przesuń niżej: {name}": "Move down: {name}",
 "Ulubiona stacja: {name}": "Favorite station: {name}",
 "Edytuj stację": "Edit station",
 "Dodaj stację": "Add station",
 "Na liście": "On your list",
 "Wybierz": "Select",
 "Wpisz co najmniej 2 znaki.": "Enter at least 2 characters.",
 "Szukam w katalogu…": "Searching the directory…",
 "Liczba wyników: {count}.": "Results: {count}.",
 "Lista stacji jest pełna.": "The station list is full.",
 "Brak stacji pasujących do wyszukiwania.": "No stations match your search.",
 "Brak poprawnych wpisów na tej stronie.": "No usable results on this page.",
 "Lista zmieniła się na innym urządzeniu. Odczytano aktualną kolejność. Spróbuj ponownie.": "The list changed on another device. The latest order is loaded. Try again.",
 "Lista zmieniła się na innym urządzeniu. Nie udało się jej odświeżyć. Odśwież stronę przed ponownym zapisem.": "The list changed on another device and could not be reloaded. Refresh the page before saving again.",
 "Formularz zamknięty; otwórz go ponownie.": "The form was closed. Open it again.",
 "Zapisywanie kolejności…": "Saving station order…",
 "Kolejność zapisana.": "Station order saved.",
 "Urządzenie odpowiada": "Device online",
 "Brak świeżych danych odtwarzacza": "Playback data is out of date",
 "Czekam na odtwarzacz": "Waiting for playback",
 "TERAZ GRA": "NOW PLAYING",
 "PAUZA": "PAUSED",
 "ODTWARZANIE ZATRZYMANE": "PLAYBACK STOPPED",
 "TWÓJ ODTWARZACZ": "YOUR PLAYER",
 "Brak danych": "No data",
 "Zegar i odtwarzacz": "Clock and player",
 "Radio": "Radio",
 "Działa": "Running",
 "Nieaktywna": "Inactive",
 "Wymaga sprawdzenia": "Check this service",
 "Uruchamianie": "Starting",
 "Zmiany zapisane.": "Changes saved.",
 "Stacja dodana.": "Station added.",
 "Stacja usunięta.": "Station deleted.",
 "Ustawienia ekranu zapisane.": "Touchscreen settings saved.",
 "Wczytano zapisane ustawienia ekranu.": "Saved touchscreen settings loaded.",
 "Wygląd zegara zapisany.": "Clock appearance saved.",
 "Język odtwarzacza zapisany.": "Player language saved.",
 "Motyw kolorystyczny zapisany.": "Color theme saved.",
 "Brak": "None",
 "Instalacja sprzed OTA": "Installation before OTA",
 "Aktualizator gotowy.": "Updater ready.",
 "Żądanie przyjęte. Trwa sprawdzanie i instalacja; panel może się rozłączyć. Po powrocie sprawdź wynik tutaj; zaloguj się, jeśli hasło jest włączone.": "Request accepted. The device will process it and the panel may disconnect. Check the result here when it returns. Sign in again if a password is required.",
 "Aktualizacja przyjęta. Wynik zobaczysz w sekcji Urządzenie.": "Update accepted. Check Device for the result.",
 "Pozostaw puste, aby zachować dotychczasowe hasło.": "Leave blank to keep the current password.",
 "Ustaw hasło od 12 do 128 znaków.": "Choose a password of 12 to 128 characters.",
 "Połączenie HTTP w domowej sieci.": "HTTP connection on your home network.",
 "Połączenie HTTPS.": "HTTPS connection.",
 "Wyłączyć logowanie? Urządzenia w domowej sieci uzyskają dostęp do panelu.": "Turn off password protection? Devices on your home network will be able to access the panel.",
 "Dostęp zapisany. Zaloguj się hasłem.": "Access settings saved. Sign in with your password.",
 "Hasło wyłączone. Panel otwiera się bez logowania.": "Password protection is off. The panel opens without signing in.",
 "Wybierz paczkę o rozmiarze od 1 bajta do 16 MiB.": "Choose a package between 1 byte and 16 MiB.",
 "Zainstalować nową wersję? Ekran i panel na chwilę się uruchomią ponownie.": "Install the new release? The touchscreen and panel will briefly restart.",
 "Przesyłanie paczki do urządzenia…": "Uploading the package…",
 "Nie udało się przesłać paczki.": "Could not upload the package.",
 "Przywrócić: {version}? Ekran i panel uruchomią się ponownie.": "Restore {version}? The touchscreen and panel will restart.",
 "Brak połączenia": "Disconnected",
 "Czekam na powrót urządzenia. Zaloguj się ponownie po restarcie panelu.": "Waiting for the device. Sign in again after the panel restarts.",
 "Aktualizacje wymagają pierwszej instalacji mechanizmu na urządzeniu.": "Install the updater on the device to use app updates.",
 "Przywrócono poprzednią wersję po przerwaniu aktualizacji.": "The previous release was restored after the update was interrupted.",
 "Uruchamianie wersji i sprawdzanie ekranu.": "Starting the release and checking the display.",
 "Przywrócono instalację sprzed OTA. Panel aktualizacji może być niedostępny.": "The installation before OTA was restored. The update section may be unavailable.",
 "Aktualizacja zakończona. Ekran i panel odpowiadają.": "Update complete. The touchscreen and panel are responding.",
 "Nowa wersja nie wystartowała. Przywrócono poprzednią.": "The new release failed to start. The previous release was restored.",
 "Sprawdzanie paczki i podpisu.": "Checking the package and signature.",
 "Aktualizacja zatrzymana. Sprawdź usługę aktualizatora.": "The update stopped. Check the updater service.",
 "Paczka jest pusta lub przekracza 16 MiB.": "The package is empty or exceeds 16 MiB.",
 "Paczka zawiera niedozwolone pliki lub ścieżki.": "The package contains unsupported files or paths.",
 "Paczka przekracza dopuszczalny rozmiar.": "The package exceeds the size limit.",
 "Nieprawidłowy podpis paczki.": "The package signature is invalid.",
 "Podpis nie pasuje do zaufanego klucza urządzenia.": "The signature does not match the trusted device key.",
 "Paczka nie jest zgodna z tym urządzeniem lub protokołem.": "This package is incompatible with the device or update protocol.",
 "Suma kontrolna pliku nie pasuje do manifestu.": "A file checksum does not match the manifest.",
 "Nie można zweryfikować paczki aktualizacji.": "Could not verify the update package.",
 "Nieprawidłowa wersja w dzienniku.": "The update journal has an invalid release identifier.",
 "Brak zachowanego wydania.": "The saved release is missing.",
 "Za mało wolnego miejsca na bezpieczną aktualizację.": "Not enough free space to update safely.",
 "Zapisane wydanie jest niespójne. Wymagana kontrola administratora.": "The saved release is inconsistent. Ask an administrator to check it.",
 "To wydanie jest już uruchomione.": "This release is already running.",
 "Nowa wersja nie potwierdziła gotowości ekranu i panelu.": "The new release did not confirm that the touchscreen and panel were ready.",
 "Wymagane odzyskanie poprzedniej wersji przed kolejną operacją.": "Recover the previous release before trying another operation.",
 "Brak poprzedniej wersji do przywrócenia.": "There is no previous release to restore.",
};
const englishErrors={
 photo_too_large:'The photo must be 8 MiB or smaller.',
 photo_invalid:'Choose a valid JPEG or PNG of up to 16 megapixels.',
 photo_album_full:'The album holds 50 photos. Remove one to add another.',
 photo_busy:'A photo is being added. Try again.',
 photo_timeout:'The photo upload took too long.',
 photo_missing:'This photo is no longer in the album.',
 "host_forbidden": "This device address is not allowed.",
 "https_required": "HTTPS is required.",
 "origin_forbidden": "This request origin is not allowed.",
 "session_required": "Sign in again.",
 "csrf_invalid": "The session could not be verified. Reload the page and try again.",
 "settings_conflict": "Settings changed on another device. Reload and try again.",
 "login_throttled": "Too many attempts. Try again in 10 minutes.",
 "password_invalid": "Incorrect password.",
 "access_changed": "Access settings changed. Try again.",
 "catalog_query_invalid": "Enter a station name of 2 to 100 characters and select a valid country.",
 "catalog_busy": "A search is running. Try again shortly.",
 "catalog_unavailable": "The directory is temporarily unavailable. Try again or add the station manually.",
 "upload_busy": "Another update operation is running or the updater is unavailable.",
 "github_offer_changed": "The available update has changed. Check the latest version.",
 "github_download_failed": "Could not download the package from GitHub. Try again.",
 "upload_timeout": "The package upload timed out.",
 "request_invalid": "Check the form fields and reload the latest values.",
 "save_failed": "Could not save the changes. Check that the device is available.",
 "service_error": "The service is unavailable. Try again.",
 "http_404": "This page or operation was not found.",
 "http_405": "This operation is not supported.",
 "http_413": "The request exceeds the size limit.",
 "http_415": "The request uses an unsupported format.",
};
const localized=new WeakMap();
let language='pl';
try{if(localStorage.getItem('daytone-panel-language')==='en')language='en';}catch{}
function translate(message,values={}){
 const english=Object.hasOwn(englishCopy,message)?englishCopy[message]:message;
 return [message,english].map(text=>text.replace(/\{(\w+)\}/g,(field,key)=>Object.hasOwn(values,key)?values[key]:field));
}
function pick(message){return Array.isArray(message)?message[language==='en'?1:0]:message;}
function writeCopy(element,message,attribute='textContent'){
 let fields=localized.get(element);
 if(!fields){fields=new Map();localized.set(element,fields);element.setAttribute('data-localized','');}
 fields.set(attribute,message);
 applyCopy(element,attribute,message);
}
function applyCopy(element,attribute,message){
 if(attribute==='textContent')element.textContent=pick(message);
 else element.setAttribute(attribute,pick(message));
}
function joinCopy(...messages){
 return [0,1].map(index=>messages.map(message=>Array.isArray(message)?message[index]:message).join(' '));
}
function apiMessage(value,fallback='Nie udało się wykonać operacji.'){
 const polish=value.error||fallback;
 const english=Object.hasOwn(englishErrors,value.code)?englishErrors[value.code]:translate(fallback)[1];
 return [polish,english];
}
function failureCopy(error){return error.copy||translate('Brak połączenia z panelem. Spróbuj ponownie.');}
function updateLanguage(selected){
 language=selected;
 document.documentElement.lang=language;
 for(const element of document.querySelectorAll('[data-localized]')){
  for(const [attribute,message] of localized.get(element))applyCopy(element,attribute,message);
 }
 for(const button of document.querySelectorAll('[data-language]')){
  button.setAttribute('aria-pressed',String(button.dataset.language===language));
 }
}
function initLanguage(){
 for(const [data,attribute] of [['data-en','textContent'],['data-en-aria-label','aria-label'],['data-en-placeholder','placeholder']]){
  for(const element of document.querySelectorAll(`[${data}]`)){
   const polish=attribute==='textContent'?element.textContent:element.getAttribute(attribute);
   writeCopy(element,[polish,element.getAttribute(data)],attribute);
  }
 }
 for(const button of document.querySelectorAll('[data-language]')){
  button.onclick=()=>{
   try{localStorage.setItem('daytone-panel-language',button.dataset.language);}catch{}
   updateLanguage(button.dataset.language);
  };
 }
 updateLanguage(language);
}

let csrf='', stations={revision:0,stations:[]}, preferences={}, editing=null, deleting=null, formRevision=0, timer;
let ota={available:false,busy:false}, otaSending=false;
let access={}, panelPasswordRequired=true, stationSaving=false;
let saverAppearance;
async function api(path,method='GET',body,retry=true,signal){
 const binary=body instanceof Blob;
 const headers={};if(body!==undefined)headers['Content-Type']=binary?'application/octet-stream':'application/json';if(csrf)headers['X-CSRF-Token']=csrf;
 const response=await fetch(path,{method,headers,body:binary||body===undefined?body:JSON.stringify(body),credentials:'same-origin',signal});
 const value=await response.json();
 if(!response.ok){if(response.status===401&&path!=='/api/login'){if(!panelPasswordRequired&&retry&&path!=='/api/session'){const fresh=await api('/api/session','GET',undefined,true,signal);csrf=fresh.csrf;panelPasswordRequired=fresh.password_required;return api(path,method,body,false,signal);}showLogin();}const error=new Error(value.error);error.copy=apiMessage(value);error.status=response.status;throw error;}return value;
}
function notice(message){writeCopy($('#notice'),message);$('#notice').hidden=false;clearTimeout(timer);timer=setTimeout(()=>$('#notice').hidden=true,4500);}
function showLogin(){csrf='';$('#login').hidden=false;$('#panel').hidden=true;for(const d of document.querySelectorAll('dialog[open]'))d.close();}
async function openPanel(){
 $('#login').hidden=true;$('#panel').hidden=false;
 try{await Promise.all([loadStations(),loadSettings(),loadPhotos(),loadSaverAppearance(),loadTouchscreenLanguage(),loadColorTheme(),loadStatus(),loadOta(),loadAccess()]);}catch(error){notice(failureCopy(error));}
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
  const edit=document.createElement('button');edit.className='quiet';writeCopy(edit,translate('Edytuj'));writeCopy(edit,translate('Edytuj: {name}',{name:station.name}),'aria-label');edit.onclick=()=>openStation(station);
  const remove=document.createElement('button');remove.className='quiet remove';writeCopy(remove,translate('Usuń'));writeCopy(remove,translate('Usuń: {name}',{name:station.name}),'aria-label');remove.onclick=()=>openDelete(station);
  const moves=[[-1,'↑','Przesuń wyżej: {name}'],[1,'↓','Przesuń niżej: {name}']].map(([direction,label,description])=>{const button=document.createElement('button');button.className='quiet station-move';button.textContent=label;writeCopy(button,translate(description,{name:station.name}),'aria-label');button.disabled=stationSaving||index+direction<0||index+direction>=stations.stations.length;button.onclick=()=>moveStation(station.id,direction);return button;});
  const favorite=document.createElement('button');favorite.className='quiet';
  favorite.textContent=station.favorite?'★':'☆';
  writeCopy(favorite,translate('Ulubiona stacja: {name}',{name:station.name}),'aria-label');
  favorite.setAttribute('aria-pressed',String(Boolean(station.favorite)));
  favorite.disabled=stationSaving;
  favorite.onclick=()=>toggleFavorite(station);
  edit.disabled=remove.disabled=stationSaving;actions.append(...moves,favorite,edit,remove);row.append(number,info,actions);list.append(row);
 });
}
function openStation(station, fields=station){if(stationSaving)return;editing=station;formRevision=stations.revision;$('#station-form').reset();writeCopy($('#station-error'),'');writeCopy($('#dialog-title'),translate(station?'Edytuj stację':'Dodaj stację'));for(const key of ['name','url','cover'])$('#station-form').elements[key].value=fields?fields[key]:'';$('#station-dialog').showModal();}

const catalogDialog=$('#catalog-dialog'), catalogResults=$('#catalog-results');
const catalogStatus=$('#catalog-status'), catalogMore=$('#catalog-more');
let catalogRequest, catalogOffset=null;

function resetCatalog() {
 catalogRequest?.abort();
 catalogRequest=null;
 catalogOffset=null;
 writeCopy(catalogStatus,'');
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
 const label=translate(saved?'Na liście':'Wybierz');
 writeCopy(choose,label);
 writeCopy(choose,label.map(text=>`${text}: ${station.name}, ${metadata.textContent}`),'aria-label');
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
 if(query.length<2){writeCopy(catalogStatus,translate('Wpisz co najmniej 2 znaki.'));return;}
 catalogRequest?.abort();
 const request=new AbortController();
 catalogRequest=request;
 writeCopy(catalogStatus,translate('Szukam w katalogu…'));
 catalogMore.disabled=true;
 const params=new URLSearchParams({q:query,country:$('#catalog-country').value,offset});
 try {
  const page=await api(`/api/station-search?${params}`,'GET',undefined,true,request.signal);
  if(request.signal.aborted || !catalogDialog.open)return;
  catalogResults.append(...page.stations.map(catalogRow));
  catalogOffset=page.next_offset;
  catalogMore.hidden=catalogOffset===null;
  const count=catalogResults.children.length;
  const result=translate(count?'Liczba wyników: {count}.':catalogOffset===null?'Brak stacji pasujących do wyszukiwania.':'Brak poprawnych wpisów na tej stronie.',{count});
  writeCopy(catalogStatus,count&&stations.stations.length>=100?joinCopy(result,translate('Lista stacji jest pełna.')):result);
 } catch(error) {
  if(!request.signal.aborted && catalogDialog.open)
   writeCopy(catalogStatus,failureCopy(error));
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
function openDelete(station){if(stationSaving)return;deleting=station;formRevision=stations.revision;$('#delete-name').textContent=station.name;writeCopy($('#delete-error'),'');$('#delete-dialog').showModal();}
function setStationSaving(saving){
 stationSaving=saving;renderStations();
 for(const control of document.querySelectorAll('#station-form input, #station-form button, #delete-form button'))control.disabled=saving;
}
async function stationConflict(error){
 if(error.status!==409)return failureCopy(error);
 $('#station-dialog').close();$('#delete-dialog').close();
 try{await loadStations();return translate('Lista zmieniła się na innym urządzeniu. Odczytano aktualną kolejność. Spróbuj ponownie.');}
 catch{return translate('Lista zmieniła się na innym urządzeniu. Nie udało się jej odświeżyć. Odśwież stronę przed ponownym zapisem.');}
}
async function moveStation(id,direction){
 if(stationSaving||$('#station-dialog').open||$('#delete-dialog').open)return;
 const ids=stations.stations.map(station=>station.id),index=ids.indexOf(id),target=index+direction;
 if(index<0||target<0||target>=ids.length)return;
 [ids[index],ids[target]]=[ids[target],ids[index]];
 setStationSaving(true);
 notice(translate('Zapisywanie kolejności…'));
 try{stations=await api('/api/stations/order','PUT',{revision:stations.revision,ids});notice(translate('Kolejność zapisana.'));}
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
async function loadSettings(){preferences=await api('/api/settings');const form=$('#settings-form');for(const key of ['station_layout','night_start','night_end','night_mode','saver_mode','photo_interval','photo_transition','photo_transition_seconds','saver_seconds','day_percent','night_percent','saver_day_percent','saver_night_percent','blank_after_minutes'])form.elements[key].value=preferences[key];form.elements.saver_enabled.checked=preferences.saver_enabled;form.elements.photo_shuffle.checked=preferences.photo_shuffle;form.elements.protection_enabled.checked=preferences.protection_enabled;saverProtectionFields();writeCopy($('#settings-error'),'');}
const playbackCopy={
 spotify_select:'Select Daytone in Spotify',
 radio_select:'Choose a station',
 radio_empty:'No radio stations',
 playback_stopped:'Playback stopped',
 internet_radio:'Internet radio',
 demo_artist:'Daytone / interface demo',
};
function playbackText(value,key){
 return Object.hasOwn(playbackCopy,key)?[value,playbackCopy[key]]:value;
}
async function loadStatus(){
 const state=await api('/api/status');writeCopy($('#connection-label'),translate(state.fresh?'Urządzenie odpowiada':'Brak świeżych danych odtwarzacza'));
 writeCopy($('#track-title'),state.title?playbackText(state.title,state.title_key):translate('Czekam na odtwarzacz'));writeCopy($('#track-artist'),playbackText(state.artist||'',state.artist_key));$('#source').textContent=(state.source||'—').toUpperCase();
 const labels={playing:'TERAZ GRA',paused:'PAUZA',stopped:'ODTWARZANIE ZATRZYMANE'};writeCopy($('#playback-label'),translate(labels[state.state]||'TWÓJ ODTWARZACZ'));$('#version').textContent=state.version;writeCopy($('#player-state'),translate(labels[state.state]||'Brak danych'));$('#volume').textContent=Number.isFinite(state.volume)?`${state.volume}%`:'—';
 const services=$('#services');services.replaceChildren();const names={'kadius-clock':'Zegar i odtwarzacz',mpd:'Radio','kadius-soloist':'Spotify'};
 for(const [name,value] of Object.entries(state.services)){const row=document.createElement('div');row.className='service';const a=document.createElement('span'),b=document.createElement('span');writeCopy(a,names[name]?translate(names[name]):name);writeCopy(b,translate(({active:'Działa',inactive:'Nieaktywna',failed:'Wymaga sprawdzenia',activating:'Uruchamianie'})[value]||'Brak danych'));row.append(a,b);services.append(row);}
}
$('#login-form').onsubmit=async event=>{event.preventDefault();const button=event.submitter;button.disabled=true;writeCopy($('#login-error'),'');try{const result=await api('/api/login','POST',{password:$('#password').value});$('#password').value='';csrf=result.csrf;await openPanel();}catch(error){writeCopy($('#login-error'),failureCopy(error));}finally{button.disabled=false;}};
$('#logout').onclick=async()=>{try{await api('/api/logout','POST',{});showLogin();}catch(error){notice(failureCopy(error));}};
$('#add').onclick=()=>openStation(null);$('#cancel').onclick=()=>$('#station-dialog').close();$('#delete-cancel').onclick=()=>$('#delete-dialog').close();
$('#station-form').onsubmit=async event=>{event.preventDefault();if(stationSaving)return;const form=event.currentTarget;const body={revision:formRevision};for(const key of ['name','url','cover'])body[key]=form.elements[key].value.trim();setStationSaving(true);try{stations=await api(editing?`/api/stations/${editing.id}`:'/api/stations',editing?'PATCH':'POST',body);renderStations();$('#station-dialog').close();notice(translate(editing?'Zmiany zapisane.':'Stacja dodana.'));}catch(error){const message=await stationConflict(error);if(error.status===409)notice(joinCopy(message,translate('Formularz zamknięty; otwórz go ponownie.')));else writeCopy($('#station-error'),message);}finally{setStationSaving(false);}};
$('#delete-form').onsubmit=async event=>{event.preventDefault();if(stationSaving)return;setStationSaving(true);try{stations=await api(`/api/stations/${deleting.id}`,'DELETE',{revision:formRevision,confirm:deleting.id});renderStations();$('#delete-dialog').close();notice(translate('Stacja usunięta.'));}catch(error){const message=await stationConflict(error);if(error.status===409)notice(joinCopy(message,translate('Formularz zamknięty; otwórz go ponownie.')));else writeCopy($('#delete-error'),message);}finally{setStationSaving(false);}};
const settingsForm=$('#settings-form');
const settingsSave=settingsForm.querySelector('button[type=submit]');
const settingsReload=$('#settings-reload');
settingsForm.onsubmit=async event=>{
 event.preventDefault();
 if(!preferences||settingsSave.disabled)return;
 const fields=settingsForm.elements;
 const body={
  revision:preferences.revision,
  saver_enabled:fields.saver_enabled.checked,
  photo_shuffle:fields.photo_shuffle.checked,
  protection_enabled:fields.protection_enabled.checked,
 };
 for(const key of ['station_layout','night_start','night_end','night_mode','saver_mode','photo_transition'])body[key]=fields[key].value;
 for(const key of ['blank_after_minutes','photo_interval','saver_seconds','day_percent','night_percent','saver_day_percent','saver_night_percent'])body[key]=Number(fields[key].value);
 if(!fields.photo_transition_seconds.disabled)body.photo_transition_seconds=fields.photo_transition_seconds.valueAsNumber;
 settingsSave.disabled=settingsReload.disabled=true;
 try{
  preferences=await api('/api/settings','PUT',body);
  writeCopy($('#settings-error'),'');
  notice(translate('Ustawienia ekranu zapisane.'));
 }catch(error){writeCopy($('#settings-error'),failureCopy(error));}
 finally{settingsSave.disabled=settingsReload.disabled=false;}
};
function selectionPreference(name, field, savedMessage){
 const form=$(`#${name}-form`),select=form.elements[field];
 const button=form.querySelector('button'),error=$(`#${name}-error`);
 const path=`/api/${name}`;
 let document;
 async function load(){
  document=null;
  select.disabled=button.disabled=true;
  try{
   document=await api(path);
   select.value=document[field];
   writeCopy(error,'');
   select.disabled=button.disabled=false;
  }catch(failure){writeCopy(error,failureCopy(failure));}
 }
 form.onsubmit=async event=>{
  event.preventDefault();
  if(!document||select.disabled)return;
  select.disabled=button.disabled=true;
  try{
   document=await api(path,'PUT',{revision:document.revision,[field]:select.value});
   writeCopy(error,'');
   notice(translate(savedMessage));
  }catch(failure){
   if(failure.status===409)await load();
   writeCopy(error,failureCopy(failure));
  }finally{select.disabled=button.disabled=!document;}
 };
 return load;
}
const loadTouchscreenLanguage=selectionPreference('touchscreen-language','language','Język odtwarzacza zapisany.');
const loadColorTheme=selectionPreference('color-theme','theme','Motyw kolorystyczny zapisany.');
async function loadSaverAppearance(){
 const form=$('#saver-appearance-form'),error=$('#saver-appearance-error');
 try{
  saverAppearance=await api('/api/saver-appearance');
  form.elements.style.value=saverAppearance.style;
  form.elements.night_amber.checked=saverAppearance.night_amber;
  writeCopy(error,'');
 }catch(failure){writeCopy(error,failureCopy(failure));}
}
$('#saver-appearance-form').onsubmit=async event=>{
 event.preventDefault();if(!saverAppearance)return;
 const form=event.currentTarget,button=event.submitter,error=$('#saver-appearance-error');
 button.disabled=true;
 try{
  saverAppearance=await api('/api/saver-appearance','PUT',{revision:saverAppearance.revision,
   style:form.elements.style.value,night_amber:form.elements.night_amber.checked});
  writeCopy(error,'');notice(translate('Wygląd zegara zapisany.'));
 }catch(failure){writeCopy(error,failureCopy(failure));}
 finally{button.disabled=false;}
};
async function loadPhotos(){
 const {ids}=await api('/api/photos');
 const list=$('#photo-list');
 list.replaceChildren(...ids.map((id,index)=>{
  const item=document.createElement('li');
  const image=document.createElement('img');
  const remove=document.createElement('button');
  const number=index+1;
  image.src=`/api/photos/${id}`;
  image.loading='lazy';
  writeCopy(image,[`Zdjęcie ${number}`,`Photo ${number}`],'alt');
  remove.type='button';
  remove.className='quiet';
  writeCopy(remove,['Usuń','Remove']);
  writeCopy(remove,[`Usuń zdjęcie ${number}`,`Remove photo ${number}`],'aria-label');
  remove.onclick=()=>changePhoto(remove,async()=>{
   if(!window.confirm(pick([`Usunąć zdjęcie ${number} z albumu?`,`Remove photo ${number} from the album?`])))return;
   await api(`/api/photos/${id}`,'DELETE',{confirm:id});
   await loadPhotos();
  });
  item.append(image,remove);
  return item;
 }));
 writeCopy($('#album-status'),ids.length?[`${ids.length} / 50`,`${ids.length} / 50`]:['Album jest pusty.','The album is empty.']);
}

let photoBusy=false;
async function changePhoto(button,action){
 if(photoBusy)return;
 photoBusy=true;
 button.disabled=true;
 const errorBox=$('#photo-error');
 writeCopy(errorBox,'');
 try{await action();}
 catch(error){writeCopy(errorBox,failureCopy(error));}
 finally{photoBusy=false;button.disabled=false;}
}

$('#photo-form').onsubmit=event=>{
 event.preventDefault();
 const {photo,fit}=event.currentTarget.elements;
 changePhoto(event.submitter,async()=>{
  const files=Array.from(photo.files);
  const url=`/api/photos?fit=${fit.value}`;
  const status=$('#photo-upload-status');
  const errorBox=$('#photo-error');
  const remaining=new DataTransfer();
  let added=0,firstError;
  photo.disabled=fit.disabled=true;
  try{
   for(let index=0;index<files.length;index++){
    const file=files[index];
    writeCopy(status,[`Przesyłanie zdjęć: ${index+1} z ${files.length}.`,`Uploading photos: ${index+1} of ${files.length}.`]);
    try{
     if(!file.size||file.size>8*1024*1024){
      throw {status:413,copy:['Plik musi mieć od 1 bajta do 8 MiB.','The file must be between 1 byte and 8 MiB.']};
     }
     await api(url,'POST',file);
     added++;
    }catch(error){
     const perFile=error.status===400||error.status===413;
     const detail=failureCopy(error).map(message=>`${file.name} — ${message}`);
     if(!error.status){
      // A lost response can follow a successful save. Keep this file out of automatic retries.
      firstError=joinCopy(detail,['Sprawdź album przed ponownym wybraniem tego pliku.','Check the album before selecting this file again.']);
     }else{
      remaining.items.add(file);
      if(!firstError||!perFile)firstError=detail;
     }
     if(!perFile){
      for(const pending of files.slice(index+1))remaining.items.add(pending);
      break;
     }
    }
   }
   photo.files=remaining.files;
   writeCopy(status,[`Dodano ${added} z ${files.length} zdjęć.`,`Added ${added} of ${files.length} photos.`]);
   try{await loadPhotos();}
   catch(error){firstError=firstError||failureCopy(error);}
   if(firstError)writeCopy(errorBox,firstError);
  }finally{photo.disabled=fit.disabled=false;}
 });
};

function saverProtectionFields(){
 const fields=$('#settings-form').elements;
 fields.blank_after_minutes.disabled=!fields.protection_enabled.checked;
 fields.photo_shuffle.disabled=fields.photo_interval.disabled=fields.photo_transition.disabled=fields.saver_mode.value!=='photos';
 fields.photo_transition_seconds.disabled=fields.photo_transition.disabled||fields.photo_transition.value!=='crossfade';
}
$('#settings-form').elements.protection_enabled.onchange=saverProtectionFields;
$('#settings-form').elements.saver_mode.onchange=saverProtectionFields;
$('#settings-form').elements.photo_transition.onchange=saverProtectionFields;
settingsReload.onclick=async()=>{
 settingsSave.disabled=settingsReload.disabled=true;
 try{
  await loadSettings();
  notice(translate('Wczytano zapisane ustawienia ekranu.'));
 }catch(error){writeCopy($('#settings-error'),failureCopy(error));}
 finally{settingsSave.disabled=settingsReload.disabled=false;}
};
function releaseLabel(identifier){return !identifier?translate('Brak'):identifier.startsWith('baseline-')?translate('Instalacja sprzed OTA'):identifier.replace(/-[0-9a-f]{16}$/,'');}
function otaStatusCopy(message){
 if(!message)return translate('Aktualizator gotowy.');
 return Object.hasOwn(englishCopy,message)?translate(message):[message,'Check the update status on the device.'];
}
function renderOta(){
 const github=ota.github||{};
 const messages={
  checking:'Sprawdzam aktualizacje w GitHubie…',
  current:'Masz aktualną wersję.',
  no_package:'Brak paczki aktualizacji w najnowszym wydaniu GitHuba.',
  offline:'Nie udało się sprawdzić aktualizacji w GitHubie. Daytone spróbuje ponownie.',
  available:'Dostępna aktualizacja {version}.',
 };
 writeCopy($('#ota-github-status'),translate(messages[github.status]||messages.checking,{version:github.tag}));
 $('#ota-github-actions').hidden=github.status!=='available';
 writeCopy($('#ota-status'),otaStatusCopy(ota.message));
 writeCopy($('#ota-current'),releaseLabel(ota.current));writeCopy($('#ota-previous'),releaseLabel(ota.previous));
 const disabled=!ota.available||ota.busy||otaSending;
 $('#ota-github-install').disabled=disabled;
 $('#ota-file').disabled=disabled;$('#ota-install').disabled=disabled;
 $('#ota-rollback').disabled=disabled||!ota.can_rollback;
 $('#ota-baseline-note').hidden=!(ota.previous||'').startsWith('baseline-');
}
async function loadOta(){const result=await api('/api/ota');if(!otaSending){ota=result;renderOta();}}
function otaAccepted(){ota.busy=true;ota.message='Żądanie przyjęte. Trwa sprawdzanie i instalacja; panel może się rozłączyć. Po powrocie sprawdź wynik tutaj; zaloguj się, jeśli hasło jest włączone.';renderOta();notice(translate('Aktualizacja przyjęta. Wynik zobaczysz w sekcji Urządzenie.'));}
function accessFields(){const enabled=$('#access-password-required').checked;$('#access-password-fields').hidden=!enabled;$('#access-open-note').hidden=enabled;for(const id of ['#access-password','#access-password-confirm']){$(id).required=enabled&&!access.password_set;$(id).disabled=!enabled;}writeCopy($('#access-password-note'),translate(access.password_set?'Pozostaw puste, aby zachować dotychczasowe hasło.':'Ustaw hasło od 12 do 128 znaków.'));}
async function loadAccess(){access=await api('/api/access');panelPasswordRequired=access.password_required;$('#logout').hidden=!panelPasswordRequired;$('#access-password-required').checked=panelPasswordRequired;$('#access-password').value='';$('#access-password-confirm').value='';writeCopy($('#access-transport'),translate(access.transport==='http'?'Połączenie HTTP w domowej sieci.':'Połączenie HTTPS.'));writeCopy($('#access-error'),'');accessFields();}
$('#access-password-required').onchange=accessFields;
$('#access-reload').onclick=()=>loadAccess().catch(error=>writeCopy($('#access-error'),failureCopy(error)));
$('#access-form').onsubmit=async event=>{
 event.preventDefault();const enabled=$('#access-password-required').checked;
 if(!enabled&&access.password_required&&!window.confirm(pick(translate('Wyłączyć logowanie? Urządzenia w domowej sieci uzyskają dostęp do panelu.'))))return;
 const body={revision:access.revision,password_required:enabled};
 if(enabled&&($('#access-password').value||$('#access-password-confirm').value)){body.password=$('#access-password').value;body.password_confirm=$('#access-password-confirm').value;}
 const button=event.submitter;button.disabled=true;writeCopy($('#access-error'),'');
 try{access=await api('/api/access','PUT',body);csrf='';panelPasswordRequired=access.password_required;$('#access-password').value='';$('#access-password-confirm').value='';if(panelPasswordRequired){showLogin();notice(translate('Dostęp zapisany. Zaloguj się hasłem.'));}else{const fresh=await api('/api/session');csrf=fresh.csrf;await openPanel();notice(translate('Hasło wyłączone. Panel otwiera się bez logowania.'));}}
 catch(error){writeCopy($('#access-error'),failureCopy(error));}
 finally{button.disabled=false;}
};
$('#ota-github-install').onclick=async()=>{
 const tag=ota.github?.tag;
 if(!tag||!window.confirm(pick(translate('Pobrać i zainstalować {version}? Ekran i panel na chwilę się uruchomią ponownie.',{version:tag}))))return;
 otaSending=true;renderOta();writeCopy($('#ota-error'),'');
 writeCopy($('#ota-status'),translate('Pobieranie paczki z GitHuba…'));
 try{await api('/api/ota/install-github','POST',{tag});otaAccepted();}
 catch(error){writeCopy($('#ota-error'),failureCopy(error));}
 finally{otaSending=false;renderOta();}
};
$('#ota-form').onsubmit=async event=>{
 event.preventDefault();const file=$('#ota-file').files[0];writeCopy($('#ota-error'),'');
 if(!file||!file.size||file.size>16*1024*1024){writeCopy($('#ota-error'),translate('Wybierz paczkę o rozmiarze od 1 bajta do 16 MiB.'));return;}
 if(!window.confirm(pick(translate('Zainstalować nową wersję? Ekran i panel na chwilę się uruchomią ponownie.'))))return;
 otaSending=true;renderOta();writeCopy($('#ota-status'),translate('Przesyłanie paczki do urządzenia…'));
 try{
  const response=await fetch('/api/ota/install',{method:'POST',headers:{'Content-Type':'application/octet-stream','X-CSRF-Token':csrf},body:file,credentials:'same-origin'});
  const value=await response.json();if(!response.ok){if(response.status===401)showLogin();const error=new Error(value.error);error.copy=apiMessage(value,'Nie udało się przesłać paczki.');throw error;}
  otaAccepted();$('#ota-form').reset();
 }catch(error){writeCopy($('#ota-error'),failureCopy(error));}
 finally{otaSending=false;renderOta();}
};
$('#ota-rollback').onclick=async()=>{
 if(!ota.can_rollback||!window.confirm(pick(translate('Przywrócić: {version}? Ekran i panel uruchomią się ponownie.',{version:pick(releaseLabel(ota.previous))}))))return;
 otaSending=true;renderOta();writeCopy($('#ota-error'),'');
 try{await api('/api/ota/rollback','POST',{confirm:ota.previous});otaAccepted();}
 catch(error){writeCopy($('#ota-error'),failureCopy(error));}
 finally{otaSending=false;renderOta();}
};
for(const button of document.querySelectorAll('[data-tab]'))button.onclick=()=>{for(const b of document.querySelectorAll('[data-tab]')){b.classList.toggle('active',b===button);if(b===button)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current');}for(const section of document.querySelectorAll('main.content>section'))section.hidden=section.id!==`tab-${button.dataset.tab}`;};
initLanguage();
(async()=>{try{const result=await api('/api/session');csrf=result.csrf;panelPasswordRequired=result.password_required;await openPanel();}catch{showLogin();}})();
setInterval(()=>{if(csrf)loadStatus().catch(()=>writeCopy($('#connection-label'),translate('Brak połączenia')));},10000);
setInterval(()=>{if(csrf&&!$('#tab-device').hidden&&!otaSending)loadOta().catch(()=>{writeCopy($('#ota-status'),translate('Czekam na powrót urządzenia. Zaloguj się ponownie po restarcie panelu.'));});},3000);
