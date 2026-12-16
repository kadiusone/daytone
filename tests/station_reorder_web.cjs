const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
class Element{constructor(){this.children=[];this.attrs={};this.disabled=false;this.open=false;}append(...children){this.children.push(...children);}replaceChildren(){this.children=[];}setAttribute(k,v){this.attrs[k]=v;}querySelectorAll(){return this.children.at(-1).children.slice(0,2);}focus(){this.focused=true;}close(){this.open=false;}}
const elements=new Map(),get=s=>{if(!elements.has(s))elements.set(s,new Element());return elements.get(s);};
const context=vm.createContext({Blob,document:{querySelector:get,createElement:()=>new Element(),querySelectorAll:()=>[]},setTimeout:()=>1,clearTimeout:()=>{}});
vm.runInContext(fs.readFileSync('kadius_clock/web_assets/app.js','utf8').split('async function loadSettings()')[0],context);
(async()=>{
 await vm.runInContext(`stations={revision:7,stations:[{id:'a',name:'Alpha',url:'a'},{id:'b',name:'Beta',url:'b'},{id:'c',name:'Gamma',url:'c'}]};renderStations();`,context);
 assert.equal(get('#station-list').children[0].children[2].children[0].disabled,true);
 assert.equal(get('#station-list').children[2].children[2].children[1].disabled,true);
 assert.match(get('#station-list').children[1].children[2].children[0].attrs['aria-label'],/Beta/);
 vm.runInContext("language='en';renderStations();",context);
 assert.equal(get('#station-list').children[1].children[2].children[0].attrs['aria-label'],'Move up: Beta');
 assert.equal(vm.runInContext("pick(apiMessage({code:'password_invalid',error:'Nieprawidłowe hasło'}))",context),'Incorrect password.');
 vm.runInContext("language='pl';renderStations();",context);

 let resolve,requests=[];context.fetch=(path,options)=>{requests.push([path,options]);return new Promise(r=>resolve=r);};
 const pending=vm.runInContext(`moveStation('b',-1)`,context);
 assert.equal(get('#add').disabled,true);
 assert.match(get('#notice').textContent,/Zapisywanie kolejności/);
 await vm.runInContext(`moveStation('c',-1);openStation(null)`,context);
 assert.equal(requests.length,1);
 assert.deepEqual(JSON.parse(requests[0][1].body),{revision:7,ids:['b','a','c']});
 resolve({ok:true,json:async()=>({revision:8,stations:[{id:'b',name:'Beta',url:'b'},{id:'a',name:'Alpha',url:'a'},{id:'c',name:'Gamma',url:'c'}]})});await pending;
 assert.equal(get('#add').disabled,false);
 context.fetch=async(path,options)=>{requests.push([path,options]);return options.method==='PUT'?{ok:false,status:409,json:async()=>({error:'Conflict'})}:{ok:true,json:async()=>({revision:9,stations:[{id:'a',name:'Alpha',url:'a'},{id:'b',name:'Beta',url:'b'}]})};};
 await vm.runInContext(`moveStation('b',1)`,context);
 assert.equal(requests.at(-1)[0],'/api/stations');assert.match(get('#notice').textContent,/innym urządzeniu/);assert.equal(get('#add').disabled,false);
 assert.equal(vm.runInContext('stations.revision',context),9);
 get('#station-dialog').open=true;
 context.fetch=async()=>({ok:false,status:500,json:async()=>({error:'Reload failed'})});
 const failure=await vm.runInContext(`stationConflict({status:409})`,context);
 assert.equal(get('#station-dialog').open,false);assert.match(failure[0],/Nie udało się/);
 get('#station-dialog').open=true;
 context.fetch=async()=>({ok:true,json:async()=>({revision:10,stations:[]})});
 const success=await vm.runInContext(`stationConflict({status:409})`,context);
 assert.equal(get('#station-dialog').open,false);assert.match(success[0],/Odczytano aktualną/);
 console.log('PASS: boundary buttons, accessible names, complete revisioned order, concurrent guard, success unlock, 409 refresh and dialog close before reload.');
})().catch(error=>{console.error(error);process.exit(1);});
