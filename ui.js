"use strict";
const $=s=>document.querySelector(s), all=s=>Array.from(document.querySelectorAll(s));
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const paths={
 allapps:'M4 3h16v5H4zM4 11h16v10H4zM9 11v10m5-10v10M4 16h16',
 home:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
 phone:'M7 2h10q2 0 2 2v16q0 2-2 2H7q-2 0-2-2V4q0-2 2-2ZM10 5h4m-3 14h2',
 history:'M3 5v5h5m-5 0a9 9 0 1 1 1 7m8-10v5l3 2',
 note:'M14 3H5q-2 0-2 2v14q0 2 2 2h14q2 0 2-2v-8M18 3l3 3-10 10-4 1 1-4Z',
 help:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M9 9c0-4 6-4 6 0 0 2-3 2-3 5m0 3v.1',
 add:'M5 12h14M12 5v14', close:'M5 5l14 14M5 19 19 5',
 play:'M6 4v16l14-8Z', stop:'M6 6h12v12H6Z',
 clock:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M12 6v6l4 2',
 scan:'M21 4v6h-6M3 20v-6h6M3 10a9 9 0 0 1 17-2m1 6a9 9 0 0 1-17 2',
 set:'M3 7h4m4 0h10M3 17h10m4 0h4M11 7a2 2 0 1 1-4 0 2 2 0 1 1 4 0M17 17a2 2 0 1 1-4 0 2 2 0 1 1 4 0',
 info:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M12 11v6m0-10v.2',
 cal:'M5 5h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V7q0-2 2-2M8 3v4m8-4v4M3 10h18',
 export:'M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5',
 folder:'M3 5h7l2 3h9v12H3Z', down:'m6 9 6 6 6-6',up:'m6 15 6-6 6 6',
 check:'m4 12 5 5L20 6',
 photo:'M3 4h18v16H3Zm0 12 5-5 6 6 3-3 4 4M16 9h.2',
 file:'M5 3h9l5 5v13H5ZM9 12h6m-6 4h6M14 3v5h5'
};
const icon=(key,size=17)=>`<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"><path d="${paths[key]}"/></svg>`;
function btn(act,text,key='',cls='',attr=''){
 return `<button type="button" data-act="${act}" class="${cls}" ${attr}>${key?icon(key):''}${text}</button>`;
}
const mini=(act,key,title)=>btn(act,'',key,'icon',`title="${title}" aria-label="${title}"`);
const dateText=s=>s.slice(0,10).split('-').reverse().join('/');
const when=s=>dateText(s)+' · '+s.slice(11,19);
const pad=n=>String(n).padStart(2,'0');
const named=n=>state.profiles[n]?.name||'Máy '+n;
const who=n=>esc(named(n));
const no=n=>state.profiles[n]?.no||pad(n);
const isMuMu=n=>state.profiles[n]?.kind==='mumu';
const hadMuMu=()=>Object.keys(state.profiles).some(isMuMu);  // only on PCs that used the emulator version
const titles={home:'Tổng quan',allapps:'Tất cả app',phone:'Thiết bị',history:'Lịch sử',note:'Ghi chú',help:'Hướng dẫn'};
const states={pass:'Đạt',fail:'Lỗi',skip:'Bỏ qua',cancel:'Đã dừng',running:'Đang chạy',interrupted:'Gián đoạn',blank:'Chưa chạy',unknown:'Chưa rõ',partial:'Chưa đủ máy'};
const sourceNames={all:'Chạy chung',retry:'Chạy bù',schedule:'Theo lịch',manual:'Chạy tay'};
const activeApps=()=>state.projects.filter(p=>!p.archived);
const dayOf=(id)=>state.today?.[id];
const machineStatus=(id,n)=>dayOf(id)?.slots[n]?.status||'blank';
function matchesMode(status,mode){
 return mode==='all'||(status!=='pass'&&(mode==='pending'||status!=='blank'));
}
// Slots of the phones that can take a run right now.
const usable=()=>state.devices.filter(d=>d.slot&&d.ready).map(d=>d.slot);
const needed=(id,mode='pending',slots=state.slots)=>slots.filter(n=>matchesMode(machineStatus(id,n),mode));
const pill=(s,label)=>`<span class="pill ${s}"><i class="dot"></i>${label||states[s]}</span>`;
const hint=msg=>`<div class="reminder">${icon('info',16)}<span>${msg}</span></div>`;
let state={slots:[],profiles:{},goal:12,devices:[],waiting:[],busy:[],projects:[],notes:[],history:[]},page='home',pid=null,ready=false;
let loading=0, stamp=0, rendering='', noteDraft='', maxHistory=15, timer;
const current=()=>state.projects.find(p=>p.id===pid);
const locked=()=>state.activity||state.busy.length?'disabled':'';
const dialog=$('#dialog');
function openDialog(){
 clearTimeout(timer);
 $('#toast').hidden=true;
 dialog.showModal();
}
function toast(msg){
 if(dialog.open){$('#formError').textContent=msg;return}
 const t=$('#toast'); t.hidden=false;t.textContent=msg;clearTimeout(timer);
 timer=setTimeout(()=>t.hidden=true,4700);
}
window.closeWarning=()=>{toast('Hãy dừng lượt kiểm thử hoặc đợi tác vụ kết thúc trước khi đóng.');return true};
window.smokeInfo=()=>({ready,scanned:!!state.scanned,count:state.devices.length,error:state.connection||''});
async function api(action,data={}){
 let result=await window.pywebview.api.invoke(action,data);
 if(!result?.ok)throw Error(result?.error||'Không kết nối được với Moss QA.');
 return result.value;
}
async function loadData(id=pid){
 const n=++stamp;loading++;
 try{
  const data=await api('data',{pid:id});
  if(n!==stamp)return;
  if(pid!==data.pid){noteDraft='';maxHistory=15}
  state=data;pid=state.pid;
  if(!ready&&activeApps().length>1)page='allapps';
  render(true);ready=true;
 }finally{loading--}
}
async function poll(){
 try{
  if(!loading && ready){
   const version=stamp, status=await api('status');
   if(version===stamp){
    const finished=state.activity&&!status.activity;
    if(state.revision!==status.revision||state.day!==status.day)await loadData();
    else{Object.assign(state,status);render(false)}
    // A phone may be plugged in or pulled out while the user is choosing.
    if(dialog.open&&!saving&&$('#slots'))updateSlots();
    if(dialog.open&&mode==='profile')showPhoneState();
    if(dialog.open&&mode==='cell'&&$('#pairRun'))$('#pairRun').disabled=!!locked();
    if(finished&&state.last&&!dialog.open)toast(state.last);
   }
  }
 }catch(e){toast(e.message)}
 finally{setTimeout(poll,state.activity?1100:2400)}
}
function navTo(key){
 page=key;maxHistory=15;$('#scroll').scrollTop=0;render(true);
}
function render(force){
 const p=current(),a=state.activity;
 const done=a?.many?a.completed:Object.keys(a?.done||{}).length, total=a?.many?a.total:a?.slots.length;
 $('#online').innerHTML=`<i class="dot ${usable().length?'pass':''}"></i>${usable().length}${state.slots.length?'/'+state.slots.length:''} máy sẵn sàng`;
 $('#activity').innerHTML=a?`<div class="panel live"><div class="between">
 <h3 class="ellipsis">${a.cancelling?'Đang dừng':a.many&&a.mode==='retry'?'Đang chạy bù':'Đang chạy'} · ${a.many?a.pids.length+' ứng dụng':esc(a.name)}</h3>
 <div class="row"><span class="sub live-limit">Tối đa ${a.batch} máy cùng lúc</span><b>${done}/${total} ${a.many?'lượt':'máy'}</b>
 ${btn('stop','Dừng lượt','stop','danger small',a.cancelling?'disabled':'')}</div></div>
 <div class="progress"><div style="width:${100*done/total}%"></div></div>
 <div class="live-list">${a.slots.map(n=>`<div class="row"><b class="ellipsis" title="${who(n)}">${who(n)}</b>${a.done[n]?pill(a.done[n]):''}<span class="ellipsis" title="${esc(a.steps[n])}">${esc(a.steps[n])}</span></div>`).join('')}</div></div>`:state.waiting.length?`<div class="panel waiting row">${icon('clock')}
 <div>${state.waiting.map(w=>`<p>Đến giờ chạy <b>${esc(w.apps)}</b>. ${esc(w.reason)}</p>`).join('')}</div></div>`:'';
 const fingerprint=JSON.stringify([page,pid,state.revision,!!a,state.busy,state.slots, ...(['home','phone','allapps'].includes(page)?[state.devices,state.scanned,state.connection]:[])]);
 if(!force && rendering===fingerprint)return;
 rendering=fingerprint;
 const nav=k=>btn('nav',titles[k]+(k==='phone'?'<b>'+state.slots.length+'</b>':''),k,'nav '+(page===k?'active':''),'data-page="'+k+'"');
 $('#nav').innerHTML=['home','allapps','phone','history','note'].map(nav).join('');
 $('#support').innerHTML=nav('help');
 $('#title').textContent=titles[page];
 const choose=page==='allapps'?btn('common','Cấu hình chung','set','',locked()):p?`<select aria-label="Chọn ứng dụng" id="chooser">${state.projects.map(v=>`<option value="${v.id}" ${v.id===pid?'selected':''}>${v.archived?'[Lưu trữ] ':''}${esc(v.name)}</option>`).join('')}</select>`:'';
 $('#toolbar').innerHTML=p||page!=='home'?choose+btn('new','Thêm ứng dụng','add','primary',locked()):
 `<span class="row sub">${icon('cal')}${new Date(state.day+'T12:00:00').toLocaleDateString('vi-VN',{weekday:'long',day:'numeric',month:'long',year:'numeric'}).replace(/^./,c=>c.toUpperCase())}</span>`;
 const content=$('#body');
 const open=all('details[open]').map(d=>d.id);
 if(page==='note' && content.querySelector('textarea') && content.dataset.owner===String(pid)){
  $('#noteList').innerHTML=noteList();return;
 }
 content.dataset.owner=String(pid);
 if(page==='allapps'){
  const left=$('.table-scroll')?.scrollLeft||0;
  content.innerHTML=allAppsPage();
  if($('.table-scroll'))$('.table-scroll').scrollLeft=left;
  matrixHint();
 }
 else if(page==='home'){
  content.innerHTML=(p?dashboard(p):welcome())+devices(false)
    +hint('Kết quả ở đây chỉ phản ánh các lượt kiểm thử của Moss QA. Việc tham gia thử nghiệm kín được quản lý riêng trên Google Play.');
 }else if(page==='phone')content.innerHTML=devices(true);
 else if(page==='help')content.innerHTML=help();
 else if(!p)content.innerHTML=`<div class="panel empty">${icon(page,32)}<h3>Chưa có ứng dụng</h3>Thêm ứng dụng để lưu kết quả và ghi chú theo từng gói Android.<br>${btn('new','Thêm ứng dụng','add','primary',locked())}</div>`;
 else if(page==='history'){
  content.innerHTML=history();
  for(const key of open){const item=document.getElementById(key);if(item)item.open=true}
 }else content.innerHTML=notes();
}
function welcome(){
 return `<div class="hero">${$('#landscape').innerHTML}<div>
 <h2>Bắt đầu kiểm thử 14 ngày</h2>
 <p>Cắm điện thoại Android vào máy tính, thêm ứng dụng và theo dõi kết quả từng ngày. Bạn có thể chạy ngay hoặc đặt lịch.</p>
 ${btn('new','Thêm ứng dụng','add','',locked())}</div></div>`;
}
const tones=[['#e3f4eb','#218663'],['#e4eefa','#3877ac'],['#f1eafd','#8562ae'],['#fdf0d9','#ae792d'],['#fce9e3','#b86446'],['#def2f3','#32818b']];
const phonePill=d=>d.ready?pill('pass','Sẵn sàng'):!d.online?pill('',d.state==='unknown'?'Chưa rõ':'Đang rút'):
 pill(...({unauthorized:['skip','Chưa cấp quyền'],authorizing:['running','Đang kết nối'],connecting:['running','Đang kết nối'],
  device:['running','Đang khởi động']}[d.state]||['fail','Lỗi']));
const connectSteps=[
 ['Bật Tùy chọn nhà phát triển','Trong Cài đặt, mở Giới thiệu điện thoại rồi bấm 7 lần vào Số bản dựng. Xiaomi, Redmi và POCO thì bấm vào Phiên bản MIUI hoặc Phiên bản HyperOS.'],
 ['Bật Gỡ lỗi USB','Trong Tùy chọn nhà phát triển. Xiaomi, Redmi và POCO cần bật thêm Gỡ lỗi USB (Cài đặt bảo mật).'],
 ['Cắm cáp và chọn Cho phép','Mở khóa điện thoại, cắm vào máy tính rồi chọn Cho phép khi máy hỏi về gỡ lỗi USB.']];
function connectGuide(){
 if(!state.scanned)return '<div class="panel empty">Đang tìm điện thoại…</div>';
 return `<div class="panel connect"><h3>Chưa thấy điện thoại nào</h3>
 <ol>${connectSteps.map(([t,d],i)=>`<li><b>${i+1}. ${t}</b><p class="sub">${d}</p></li>`).join('')}</ol>
 ${hiddenPhones().length?'<p class="hint">Máy đã ẩn không hiện ở đây. Bấm Hiện lại ở cuối trang Thiết bị để dùng tiếp.</p>':''}</div>`;
}
const hiddenPhones=()=>Object.values(state.profiles).filter(p=>p.kind==='usb'&&p.hidden);
function devices(full){
 const p=current();
 const cards=state.devices.map((d,i)=>{
  const [bg,fg]=tones[(d.slot?d.slot-1:i)%tones.length],name=(d.slot?d.no+' · ':'')+esc(d.name),attrs='data-slot="'+d.slot+'"';
  const specs=esc([d.model!==d.name&&d.model,d.android&&'Android '+d.android].filter(Boolean).join(' · ')||d.serial);
  const top=`<div class="top"><div class="mini" style="--bg:${bg};--fg:${fg}">${icon('phone')}</div>
    <div class="who"><h3 class="ellipsis" title="${name}">${name}</h3>${full?`<small class="ellipsis" title="${specs}">${specs}</small>`:phonePill(d)}</div></div>
   ${d.error?`<p class="detail">${esc(d.error)}</p>`:''}`;
  if(!full)return d.slot?`<button type="button" class="device" data-act="profile" ${attrs} title="Mở hồ sơ ${name}">${top}</button>`:`<div class="device">${top}</div>`;
  return `<div class="device" role="group" aria-label="${name}">${top}
   <div class="actions">${phonePill(d)}<div class="spacer"></div>${d.slot?btn('profile','Hồ sơ','file','small',attrs):''}
   ${d.ready&&activeApps().length?runButton(d.slot):''}</div>
  </div>`;
 }).join('');
 const hidden=full?hiddenPhones():[];
 return `<div class="between sectionhead"><h2>${full?'Điện thoại':'Thiết bị kiểm thử'}</h2>
 ${btn('rescan','Quét lại','scan','plain small')}</div>
 ${state.connection?hint(esc(state.connection)):''}${cards?`<div class="grid ${full?'inventory':'overview'}">${cards}</div>`:state.connection?'':connectGuide()}
 ${hidden.length?`<div class="hidden-phones"><small>Máy đã ẩn</small>${hidden.map(p=>`<div class="row"><span class="ellipsis" title="${esc(p.name)}">${p.no} · ${esc(p.name)}</span>${btn('unhide','Hiện lại','','plain small',`data-slot="${p.id}"`)}</div>`).join('')}</div>`:''}`;
}
function runButton(slot){
 const left=activeApps().filter(a=>machineStatus(a.id,slot)!=='pass').length;
 return btn('runPhone',left?'Chạy · '+left:'Đã đạt hết',left?'play':'check',left?'primary small':'small',
  `data-slot="${slot}" ${left?`title="Thử ${left} app chưa đạt hôm nay trên máy này" ${locked()}`:'disabled'}`);
}
let profile=null, profileRows=0;
function profileResults(){
 return profile.results.slice(0,profileRows).map(r=>`<div class="row result"><div class="stamp">${pill(r.status)}<br><small>${when(r.started)}</small></div>
  <div class="summary"><b>${esc(r.app)}</b><p>${esc(r.message)}</p></div>
  ${r.screenshot?btn('file','Ảnh','photo','small','data-file="'+esc(r.screenshot)+'"'):''}
  ${r.log?btn('file','Nhật ký','file','small','data-file="'+esc(r.log)+'"'):''}</div>`).join('')
  +(profileRows<profile.results.length?btn('moreResults','Xem thêm','down','small'):'')||'<p class="hint">Chưa có kết quả nào trên máy này.</p>';
}
function showPhoneState(){
 const box=$('#phoneState'),card=state.devices.find(d=>d.slot===Number(box.dataset.slot));
 box.innerHTML=card?phonePill(card):'';
}
async function openProfile(slot,note=''){
 profile=await api('profile',{slot});profileRows=6;
 const p=profile.profile;
 const facts=[['Số hồ sơ',no(slot)],['Model',p.model],['Android',p.android],['Số serial',p.serial],['Lần đầu thấy',when(p.first_seen)],['Lần cuối thấy',when(p.last_seen)]];
 const today=activeApps().filter(a=>machineStatus(a.id,slot)!=='blank'), blank=activeApps().length-today.length;
 mode='profile';saving=false;dialog.className='profile';
 dialog.innerHTML=`<form><div class="dhead between"><h2 class="ellipsis" title="${esc(p.name)}">${esc(p.name)}</h2><div class="row"><span id="phoneState" data-slot="${slot}"></span>${mini('dismiss','close','Đóng')}</div></div>
 <div class="dbod">
 <section><div class="rename"><label>Tên máy<input id="phoneName" maxlength="60" required value="${esc(p.name)}"></label>
 <button class="small" id="submit" type="submit">Lưu tên</button><small role="status">${note}</small></div>
 <dl class="facts">${facts.map(([k,v])=>`<div><dt>${k}</dt><dd title="${esc(v)}">${esc(v||'—')}</dd></div>`).join('')}</dl></section>
 <section><div class="between line"><b>14 ngày gần đây</b><small>Số app đạt / số app đã thử</small></div>
 <div class="days">${profile.days.map(d=>`<div class="day ${!d.tested?'blank':d.failed?'partial':'pass'} ${d.day===state.day?'today':''}" title="${dateText(d.day)} · ${d.passed} app đạt, ${d.failed} app chưa đạt"><b>${d.tested?d.passed+'/'+d.tested:'–'}</b><span>${dateText(d.day).slice(0,5)}</span></div>`).join('')}</div></section>
 <section><b>Hôm nay</b>${today.length?`<div class="today-apps">${today.map(a=>`<div class="between"><span class="ellipsis" title="${esc(a.name)}">${esc(a.name)}</span>${pill(machineStatus(a.id,slot))}</div>`).join('')}</div>`:''}
 ${blank?`<p class="hint">${today.length?'Còn '+blank+' app chưa chạy trên máy này.':'Chưa chạy app nào trên máy này.'}</p>`:''}</section>
 <section><b>Kết quả gần đây</b><div id="phoneResults">${profileResults()}</div></section>
 </div><div id="formError" role="alert"></div>
 <div class="dfoot row">${btn('hidePhone','Ẩn máy','','plain',`data-slot="${slot}"`)}<div class="spacer"></div>${btn('dismiss','Đóng')}</div></form>`;
 showPhoneState();
 if(!dialog.open)openDialog();
 dialog.querySelector('form').onsubmit=async e=>{
  e.preventDefault();if(saving)return;
  saving=true;$('.rename small').textContent='';
  try{
   await api('rename',{slot,name:$('#phoneName').value});
   await loadData();
   await openProfile(slot,'Đã lưu.');
  }catch(err){toast(err.message)}
  finally{saving=false}
 };
}
function dashboard(p){
 const calendar=Array.from({length:14},(_,i)=>{
  const day=new Date(Date.parse(p.start)+i*86400000).toISOString().slice(0,10);
  const summary=state.calendar?.[day];
  return {day,status:summary?.status||'blank',passed:summary?.passed||0,goal:summary?.goal||state.goal,i};
 });
 const end=calendar.at(-1).day, count=calendar.filter(d=>d.status==='pass').length;
 const pending=p.archived?[]:needed(p.id);
 const {passed:todayCount,goal:todayGoal}=state.calendar?.[state.day]||{passed:0,goal:state.goal};
 const phones=p.slots.length||state.slots.length;
 const schedule=p.archived?'Đã lưu trữ':p.enabled?(end<state.day?'Đã hết lịch':'Hằng ngày lúc '+p.time):'Chạy thủ công';
 return `<div class="panel project"><div class="between">
 <div style="min-width:0"><h2 class="ellipsis" title="${esc(p.name)}">${esc(p.name)}</h2><div class="sub ellipsis">${esc(p.package)}</div></div>
 <div class="row">${p.archived?btn('restore','Khôi phục','scan','',locked()):btn('edit','Cấu hình','set','',locked())+btn('run','Chạy ngay','play','primary',locked())}</div></div>
 <div class="line meta"><div class="row">${icon('clock')}${schedule}</div><div class="row">${icon('phone')}${slotsText(p.slots)} · tối đa ${p.batch} máy cùng lúc</div><div class="row">${icon('file')}${stepsText(p.steps)}</div></div>
 <div class="between line"><div class="row"><b>Đạt ${count}/14 ngày</b><small>${dateText(p.start)} – ${dateText(end)}</small></div>
 <div class="row"><span class="pill ${todayCount>=todayGoal?'pass':'partial'}">Hôm nay · ${todayCount}/${todayGoal} máy</span>
 ${pending.length&&todayCount<todayGoal&&dayOf(p.id)?.status!=='blank'?btn('oneMany',needed(p.id,'retry').length?'Chạy bù':'Chạy tiếp','scan','small',`data-pid="${p.id}" ${locked()}`):''}</div></div>
 <div class="days">${calendar.map(d=>`<div class="day ${d.status} ${d.day===state.day?'today':''}" title="${dateText(d.day)} · ${states[d.status]} · ${d.passed}/${d.goal} máy"><b>${d.i+1}</b><span>${d.status==='blank'?dateText(d.day).slice(0,5):d.passed+'/'+d.goal}</span></div>`).join('')}</div>
 <div class="line legend"><span><i style="border:1px solid #18996d"></i>Hôm nay</span><span><i class="pass"></i>Đủ máy</span><span><i class="fail"></i>Còn lỗi</span><span><i class="skip"></i>Chưa đủ máy, bỏ qua hoặc dừng</span><div class="spacer"></div>${btn('history','Xem lịch sử','history','plain small')}</div>
 ${!p.archived&&phones&&phones<state.goal?`<div class="between goal-gap"><span>${p.slots.length?`App này chỉ chạy trên ${phones} máy`:`Bạn có ${phones} điện thoại`}, mục tiêu là ${state.goal} máy mỗi ngày nên các ngày chạy trên điện thoại sẽ chưa đủ để tính đạt.</span>${btn('common','Đổi mục tiêu','','small',locked())}</div>`:''}
 </div>`;
}
const slotsText=slots=>slots.length?slots.length+' máy':'Tất cả máy đang cắm';
const stepsText=steps=>!steps.length?'Chỉ kiểm tra mở app':steps.length===1&&steps[0].type==='random'?`Bấm ngẫu nhiên ${steps[0].count} lần`:steps.length+' bước';
function sharedDefaults(){
 const apps=activeApps();
 return state.shared||{slots:[],batch:12,steps:[freshStep('random')],close:true,auto_install:!!apps.length&&apps.every(p=>p.auto_install)};
}
function commonText(c){
 return `${slotsText(c.slots)} · tối đa ${c.batch} máy cùng lúc · ${stepsText(c.steps)}`;
}
function queued(p,n){
 const a=state.activity;
 if(!a)return false;
 if(!a.many)return a.pid===p.id && a.slots.includes(n)&&!a.done[n];
 return a.day===state.day && !!a.targets[p.id]?.includes(n)&&!a.finished[p.id]?.includes(n);
}
function dailyCell(p,n){
 const cell=dayOf(p.id).slots[n]||{status:'blank'},waiting=queued(p,n);
 const status=waiting&&cell.status!=='pass'?'running':cell.status;
 const text=waiting?'Trong lượt đang chạy':states[status];
 const label=[p.name,named(n),text,cell.message].filter(Boolean).join(' · ');
 const mark={pass:icon('check',16),fail:icon('close',15),blank:'–',running:icon('clock',14),skip:'!',cancel:'Ⅱ'};
 return `<td><button type="button" class="cell ${status}" data-act="cell" data-pid="${p.id}" data-slot="${n}"
 title="${esc(label)}" aria-label="${esc(label)}">${mark[status]||'?'}</button></td>`;
}
function columns(){
 // Every phone in use, then any other machine that has a result today, such as MuMu on the changeover day.
 const extra=new Set(activeApps().flatMap(p=>Object.keys(dayOf(p.id)?.slots||{}).map(Number)));
 for(const n of state.slots)extra.delete(n);
 return [...state.slots,...[...extra].sort((a,b)=>isMuMu(a)-isMuMu(b)||a-b)];
}
function matrixHint(){
 const box=$('.table-scroll');
 if(box)$('#matrixHint').textContent=box.scrollWidth>box.clientWidth?'Kéo ngang để xem đủ '+columns().length+' máy':'Bấm vào từng ô để xem chi tiết';
}
window.addEventListener('resize',matrixHint);
function allAppsPage(){
 const apps=activeApps(),goal=state.goal,c=sharedDefaults(),cols=columns(),on=usable();
 if(!apps.length)return `<div class="panel empty">${icon('allapps',32)}<h3>Chưa có ứng dụng để chạy</h3>Thêm ứng dụng hoặc khôi phục ứng dụng đã lưu trữ để bắt đầu.</div>`;
 const full=apps.filter(p=>dayOf(p.id).status==='pass').length;
 const good=apps.reduce((v,p)=>v+dayOf(p.id).passed,0);
 const retry=apps.flatMap(p=>needed(p.id,'retry')), now=retry.filter(n=>on.includes(n)&&(!c.slots.length||c.slots.includes(n))).length;
 const blank=apps.reduce((v,p)=>v+needed(p.id).length,0)-retry.length;
 const rows=apps.map(p=>{
  const {passed:hits,goal:wanted}=dayOf(p.id), label=needed(p.id,'retry').length?'Chạy bù':'Chạy tiếp';
  const next=hits>=wanted?pill('pass','Đạt ngày'):needed(p.id).length?btn('oneMany',label,'','small',`data-pid="${p.id}" ${locked()}`):
    state.slots.length?`<span title="Các máy hiện có đều đã đạt. Cần thêm máy hoặc giảm mục tiêu trong Cấu hình chung.">${pill('partial','Thiếu máy')}</span>`:'';
  return `<tr data-row="${p.id}"><th scope="row">
    ${btn('project',esc(p.name),'','go-app ellipsis',`data-pid="${p.id}" title="Mở ${esc(p.name)}"`)}
    <small class="ellipsis">${p.name===p.package?(p.enabled?'Lịch '+esc(p.time):'Thủ công'):esc(p.package)}</small>
    </th>${cols.map(n=>dailyCell(p,n)).join('')}
    <td><b class="score ${hits>=wanted?'complete':''}">${hits}/${wanted}</b></td>
    <td>${next}</td></tr>`;
 }).join('');
 const table=`<div class="panel matrix">
   <div class="between line"><h2>Kết quả theo máy</h2><small id="matrixHint"></small></div>
   <div class="table-scroll"><table aria-label="Kết quả từng ứng dụng theo máy" style="--cols:${cols.length}">
    <colgroup><col><col span="${cols.length}" class="slot-col"><col class="score-col"><col class="next-col"></colgroup>
    <thead><tr><th scope="col">Ứng dụng</th>${cols.map(n=>`<th scope="col" class="${on.includes(n)?'':'off'}" title="${who(n)}${on.includes(n)||isMuMu(n)?'':' · chưa sẵn sàng'}">${no(n)}</th>`).join('')}<th scope="col">Đạt</th><th scope="col">Hôm nay</th></tr></thead>
    <tbody>${rows}</tbody>
   </table></div>
   <div class="line matrix-legend">${[['pass','Đạt'],['fail','Lỗi'],['skip','Bỏ qua / dừng'],['blank','Chưa chạy'],['running','Đang xử lý']].map(([k,v])=>`<span><i class="dot ${k}"></i>${v}</span>`).join('')}</div>
  </div>`;
 return `<div class="panel daily-hero">
   <div class="between line">
    <div class="row total-apps"><div class="progress-ring" style="--done:${100*full/apps.length}%"><strong>${full}/${apps.length}</strong></div>
    <div><small>Hôm nay · ${dateText(state.day)}</small>
    <h2>${full===apps.length?'Tất cả app đã đạt':'Ứng dụng đạt ngày'}</h2></div></div>
    <div class="line board-start">
    ${btn('retryMany','Chạy bù'+(now?' · '+now:''),'scan','',retry.length?locked():'disabled')}
    ${btn('runMany','Chạy tất cả','play','primary',locked())}</div>
   </div>
   <div class="line summary-counts"><span><i class="dot pass"></i><b>${good}</b> lượt đạt</span>
    <span><i class="dot fail"></i><b>${retry.length}</b> cần chạy bù</span>
    <span><i class="dot"></i><b>${blank}</b> chưa chạy</span></div>
  </div>
  ${state.connection?hint(esc(state.connection)):!state.devices.length?'<div class="matrix-empty">'+connectGuide()+'</div>':
    !state.slots.length?hint('Điện thoại đã cắm nhưng chưa sẵn sàng. Mở Thiết bị để xem cách xử lý.'):''}${cols.length?table:''}
  <div class="panel shared-line between line"><div class="row">${icon('set',20)}<div><b>Cấu hình chung</b>
   <p class="sub">Mục tiêu ${goal} máy mỗi ngày${state.slots.length&&state.slots.length<goal?', hiện có '+state.slots.length:''} · ${commonText(c)} · ${c.auto_install?'Tự cài app còn thiếu':'Bỏ qua app còn thiếu'}</p></div></div>
   ${btn('editCommon','Chỉnh sửa','','small',locked())}</div>
  ${hint('Mỗi máy chỉ cần đạt một lần trong ngày cho từng app. Máy đã xanh giữ nguyên khi thử lại. Lịch sử lưu mọi kết quả, kể cả lỗi.')}`;
}
function inspectCell(p,n){
 const cell=dayOf(p.id).slots[n]||{status:'blank'},pending=cell.status!=='pass',can=pending&&state.slots.includes(n);
 const off=can&&!usable().includes(n);
 mode='cell';saving=false;dialog.className='tight';
 dialog.innerHTML=`<div class="dhead between"><h2 class="ellipsis" title="${who(n)}">${who(n)} · ${dateText(state.day)}</h2>${mini('dismiss','close','Đóng')}</div>
  <div class="dbod cell-detail"><h3>${esc(p.name)}</h3>
  <div class="row">${pill(cell.status)}${cell.run?`<small>Lượt #${cell.run}</small>`:''}</div>
  <p>${esc(cell.message||'Chưa có kết quả trên máy này trong ngày.')}</p>
  ${queued(p,n)?hint('Máy đang được xử lý trong lượt hiện tại.'):isMuMu(n)?hint('Máy ảo MuMu không còn dùng. Kết quả cũ vẫn được tính cho ngày này.'):off?hint('Máy này chưa sẵn sàng. Cắm máy rồi chạy.'):''}
  ${pending||isMuMu(n)?'':hint('Kết quả đạt được giữ đến hết ngày. Xem lịch sử để kiểm tra các lần chạy khác.')}</div>
  <div class="dfoot row"><div id="formError" role="alert"></div><div class="spacer"></div>
   ${btn('inspectHistory','Lịch sử app','history','',`data-pid="${p.id}" data-run="${cell.run||0}"`)}
   ${usable().includes(n)?btn('store','Trang CH Play','','',`data-pid="${p.id}" data-slot="${n}" title="Chỉ mở trang của app trên điện thoại để bạn tự cài hoặc cập nhật" ${locked()}`):''}
   ${can?btn('onePair',cell.status==='blank'?'Chạy máy này':'Chạy bù máy này','play','primary',`id="pairRun" data-pid="${p.id}" data-slot="${n}" ${locked()}`):''}</div>`;
 openDialog();
}

function history(){
 return `<div class="between sectionhead"><b>${state.history.length} lượt kiểm thử</b><div class="row">${btn('bugReport','Xuất log báo lỗi','file','plain')+btn('reports','Thư mục báo cáo','folder','plain')+btn('export','Xuất báo cáo','export')}</div></div>`+
 (state.history.length?state.history.slice(0,maxHistory).map((r,i)=>`<details id="run${r.id}" ${!i?'open':''}>
 <summary class="between"><div class="row">${pill(r.status)}<b>${when(r.started)}</b><span class="sub">${sourceNames[r.source]||'Khác'} · #${r.id}</span></div>
 <div class="row sub">${r.results.length} kết quả<span class="chev">${icon('down')}</span></div></summary>
 ${r.results.map(res=>`<div class="row result"><div class="stamp"><b class="ellipsis" title="${who(res.slot)}">${who(res.slot)}</b>${pill(res.status)}</div>
 <div class="summary"><p>${esc(res.message)}</p><small>${res.version?'Phiên bản '+esc(res.version)+' · ':''}${res.seconds} giây</small></div>
 ${res.screenshot?btn('file','Ảnh','photo','small','data-file="'+esc(res.screenshot)+'"'):''}
 ${res.log?btn('file','Nhật ký','file','small','data-file="'+esc(res.log)+'"'):''}</div>`).join('')||'<div class="result sub">Chưa có kết quả được lưu cho lượt này.</div>'}</details>`).join('')+
 (maxHistory<state.history.length?btn('more','Xem thêm','down'):''):'<div class="panel empty">Kết quả từng máy sẽ xuất hiện ở đây sau khi chạy.</div>');
}
function noteList(){
 return state.notes.map(n=>`<div class="panel note"><small>${when(n.created)}</small><p>${esc(n.text)}</p></div>`).join('');
}
function notes(){
 return `<div class="stack"><div class="panel stack"><h3>Ghi chú kiểm thử</h3>
 <textarea id="draft" aria-label="Nội dung ghi chú" maxlength="4000" rows="5" placeholder="Bạn đã thử gì? Mô tả vấn đề, cách tái hiện và kết quả mong đợi.">${esc(noteDraft)}</textarea>
 <div class="between">${btn('export','Xuất báo cáo','export','plain')}${btn('note','Lưu ghi chú','add','primary')}</div>
 </div><div id="noteList" class="stack">${noteList()}</div></div>`;
}
function help(){
 return `<div class="stack help"><div class="panel between"><div><h3>Gặp lỗi?</h3><p>Xuất log ra màn hình Desktop rồi gửi tệp đó cho người phụ trách Moss QA. Tệp gồm kết quả, nhật ký 3 ngày gần đây và danh sách máy, kèm ảnh cùng chữ trên màn hình của các lượt chưa đạt hoặc bấm được quá ít. Hãy gửi riêng, đừng đăng công khai.</p></div>${btn('bugReport','Xuất log báo lỗi','file','primary')}</div>`+[
 ['1. Kết nối điện thoại','Trong Cài đặt, mở Giới thiệu điện thoại rồi bấm 7 lần vào Số bản dựng để có Tùy chọn nhà phát triển. Xiaomi, Redmi và POCO thì bấm vào Phiên bản MIUI hoặc Phiên bản HyperOS. Bật Gỡ lỗi USB, cắm cáp, mở khóa rồi chọn Cho phép. Đánh dấu Luôn cho phép từ máy tính này để lần sau không bị hỏi lại. Xiaomi, Redmi và POCO cần bật thêm Gỡ lỗi USB (Cài đặt bảo mật), nếu không máy sẽ chặn mọi thao tác bấm.'],
 ['2. Chuẩn bị màn hình','Đặt khóa màn hình là Không hoặc Vuốt. Moss QA không nhập mã PIN, nên máy đang khóa bằng PIN, hình vẽ hoặc mật khẩu sẽ bị bỏ qua. Nếu bật Đóng app và tắt màn hình khi chạy xong, máy có mã PIN sẽ tự khóa sau mỗi app chạy theo lịch, nên các app sau trong ngày và lịch hôm sau đều bị bỏ qua. Chạy tất cả không bị ảnh hưởng vì mỗi máy chỉ tắt màn hình một lần ở cuối. Khi đang chạy, đừng dùng điện thoại hoặc rút cáp.'],
 ['3. Hồ sơ từng máy','Trong Thiết bị, bấm Chạy trên thẻ của một máy để thử các app chưa đạt hôm nay trên riêng máy đó. Mỗi điện thoại có một hồ sơ riêng. Rút ra cắm lại hoặc đổi cổng USB vẫn là hồ sơ đó. Trong Thiết bị, bấm Hồ sơ để đổi tên, xem 14 ngày gần đây và ảnh của từng lượt. Máy không dùng nữa thì bấm Ẩn máy, lịch sử vẫn được giữ. Máy đã ẩn bị bỏ khỏi danh sách Chọn từng máy, nên nếu hiện lại thì hãy chọn lại trong Cấu hình. Nếu đó là máy duy nhất được chọn cho một app, hãy đổi máy trong Cấu hình trước.'],
 ['4. Thêm ứng dụng','Dán link CH Play, link thử nghiệm hoặc tên gói Android. Có nhiều app thì dán cả danh sách, mỗi dòng một link. Bạn cũng có thể chọn từ ứng dụng đã cài trên một máy đang cắm. Nếu bật tự cài, Moss QA cài ứng dụng miễn phí còn thiếu từ CH Play. Hãy đăng nhập CH Play và tham gia thử nghiệm kín trước nếu cần.'],
 ['5. Bấm ngẫu nhiên','Moss QA mở app rồi bấm ngẫu nhiên các nút trên màn hình, mặc định 15 lần. Công cụ chỉ bấm trong app, tránh quảng cáo, nút mua, xóa, gửi, đăng xuất và ô nhập liệu. Khi hết nút mới, công cụ cuộn xuống để tìm tiếp. Nếu bấm làm mở app khác, công cụ sẽ quay lại app đang thử. Với app dạng web mở trong Chrome, hãy mở Chrome một lần và làm xong màn hình chào trước. Moss QA nhận ra nút theo chữ nên vẫn có thể nhầm, hãy dùng tài khoản thử.'],
 ['6. Lưu ý với game','Game làm bằng Godot, Unity và nhiều game khác tự vẽ nút nên Android không đọc được. Khi đó Moss QA chạm điểm ngẫu nhiên ở vùng giữa màn hình và không biết mình chạm vào nút nào. App thường có màn hình không đọc được thì công cụ không bấm bừa. Hãy khai báo điện thoại là thiết bị thử nghiệm trong AdMob để không ảnh hưởng tài khoản quảng cáo.'],
 ['7. Kết quả của một lượt','Lượt đạt khi app mở được, làm xong kịch bản và vẫn chạy ở cuối lượt. App bị văng hoặc bị treo thì báo Lỗi. App bắt buộc cập nhật thì Moss QA lấy bản mới từ CH Play một lần rồi chạy lại, nếu đã bật tự cài. Không cập nhật được thì báo Lỗi kèm lý do. App tự đóng mà Android không ghi lỗi thì được mở lại để bấm tiếp, và kết quả ghi số lần tự đóng. Máy bị rút, bị khóa, thiếu app hoặc không bấm được lần nào thì ghi Bỏ qua. Xem lý do, ảnh và nhật ký trong Lịch sử.'],
 ['8. Chạy tất cả và chạy bù','Chạy tất cả dùng một cấu hình cho mọi app trên các máy đang cắm. Mỗi máy thử lần lượt từng app. Máy đã xanh trong ngày được bỏ qua. Chạy bù chỉ chọn các ô lỗi, bỏ qua hoặc đã dừng. Bấm một ô trong bảng để xem lý do hoặc chạy lại riêng ô đó.'],
 ['9. Mục tiêu mỗi ngày','Một app đạt ngày khi đủ số máy trong Mục tiêu mỗi ngày. Đổi số này trong Cấu hình chung. Các ngày đã qua được tính lại theo mục tiêu mới.'],
 ['10. Lịch 14 ngày','Giữ Moss QA mở, máy tính thức và điện thoại cắm sẵn. Nếu đến giờ mà chưa có máy nào, lịch chờ bạn cắm máy trong ngày. Lịch bắt đầu khoảng 1 phút sau khi máy cuối cùng sẵn sàng, để bạn kịp cắm đủ máy. App chỉ chạy trên các máy đã chọn thì bắt đầu ngay khi đủ những máy đó. Một lượt chạy tay thay cho lịch của app hôm đó.'],
 ['11. Báo cáo và dữ liệu','Xuất báo cáo tạo tệp HTML, CSV và bản sao ảnh, nhật ký. Dữ liệu nằm trong %LOCALAPPDATA%\\MossQA. Kiểm tra ảnh và ghi chú trước khi chia sẻ.'],
 ].map(([t,d])=>`<div class="panel"><h3>${t}</h3><p>${d}</p></div>`).join('')+'</div>';
}

const picked=()=>all('input[name=slot]:checked').map(e=>Number(e.value));
const everyPhone=()=>$('input[name=pick]:checked').value==='all';
// An empty list means every phone that is plugged in when the run starts.
const selected=()=>everyPhone()?[]:picked();
const options=(list,v)=>list.map(([k,t])=>`<option value="${esc(k)}" ${k===v?'selected':''}>${esc(t)}</option>`).join('');
const slotLabel=(n,on)=>`<label title="${who(n)}"><input type="checkbox" value="${n}" name="slot" ${on?'checked':''}><span class="ellipsis">${no(n)} · ${who(n)}</span><small></small></label>`;
function slotBox(slots,some=slots.length>0){
 const checked=some?slots:usable();
 return `<div class="between slot-head"><div class="row"><b>Máy kiểm thử</b><span class="count" id="slotCount" aria-live="polite"></span></div>
 ${btn('toggle','','','plain small')}</div>
 <div class="mode-pick two" role="radiogroup" aria-label="Chọn máy">
 <label><input type="radio" name="pick" value="all" ${some?'':'checked'}><span>Tất cả máy đang cắm</span></label>
 <label><input type="radio" name="pick" value="some" ${some?'checked':''}><span>Chọn từng máy</span></label></div>
 <div class="slots" id="slots">${state.slots.map(n=>slotLabel(n,checked.includes(n))).join('')}</div>
 <p id="slotNote" class="hint"></p>`;
}
const batchLimit=()=>$('#batch').valueAsNumber;
function batchBox(limit){
 return `<div class="batch-box between"><label for="batch">Số máy chạy cùng lúc</label>
 <span id="batchPlan" aria-live="polite"></span>
 <input id="batch" type="number" required min="1" max="30" step="1" value="${limit}" aria-describedby="batchPlan"></div>`;
}
function batchPlan(count,limit){
 if(!(Number.isInteger(limit)&&limit>=1&&limit<=30))return 'Nhập từ 1 đến 30';
 if(!count)return '';
 if(count===1)return 'Chạy 1 máy';
 if(count<=limit)return `Cả ${count} máy cùng lúc`;
 if(limit===1)return 'Lần lượt từng máy';
 const groups=Math.ceil(count/limit),rest=count%limit;
 return rest?`${groups} nhóm · nhóm cuối ${rest} máy`:`${groups} nhóm × ${limit} máy`;
}
const starting=()=>mode==='run'||mode==='many';
function updateSlots(){
 // A phone seen for the first time while the dialog is open.
 for(const n of state.slots)if(!$(`[name=slot][value="${n}"]`))$('#slots').insertAdjacentHTML('beforeend',slotLabel(n,false));
 $('[name=pick][value=some]').disabled=!state.slots.length;
 const every=everyPhone(),checked=picked(),on=usable(),live=every?on:checked.filter(n=>on.includes(n));
 for(const input of all('[name=slot]')){
  const d=state.devices.find(d=>d.slot===Number(input.value));
  input.closest('label').querySelector('small').textContent=d?.ready?'':d?.online?'chưa sẵn sàng':'chưa cắm';
 }
 $('#slots').hidden=every;
 const toggle=$('[data-act=toggle]');
 toggle.hidden=every;
 toggle.textContent=checked.length===state.slots.length?'Bỏ chọn':'Chọn tất cả';
 $('#slotCount').textContent=every?on.length+' máy sẵn sàng':checked.length+'/'+state.slots.length;
 const away=checked.length-live.length;
 $('#slotNote').textContent=!every&&!checked.length?'Chọn ít nhất một máy.':!starting()?(every?'Mỗi lượt dùng các máy đang cắm lúc bắt đầu.':''):
  !live.length?(on.length?'Máy đã chọn chưa sẵn sàng. Cắm máy đó hoặc chọn máy khác.':'Chưa có máy nào sẵn sàng. Cắm máy và bật gỡ lỗi USB.'):
  mode==='run'&&!every&&away?`${away} máy chưa sẵn sàng sẽ được ghi Bỏ qua.`:'';
 $('#batchPlan').textContent=batchPlan(live.length,batchLimit());
 $('#submit').disabled=saving||(starting()?!live.length:!every&&!checked.length);
 if(mode==='many')planMany();
}
let mode='', saving=false, editId=null, packages=[];
function modal(kind,title,body,submit,archive=false){
 mode=kind;saving=false;dialog.className=kind==='edit'?'':'tight';
 dialog.innerHTML=`<form><div class="dhead between"><h2>${title}</h2>${mini('dismiss','close','Đóng')}</div>
 <div class="dbod">${body}</div><div role="alert" id="formError"></div><div class="dfoot row">
 ${archive?btn('archive','Lưu trữ','folder','plain'):''}<div class="spacer"></div>
 ${btn('dismiss','Hủy')}<button class="primary" id="submit" type="submit">${icon(kind==='run'?'play':'check')}${submit}</button></div></form>`;
 updateSlots();
 openDialog();
 dialog.querySelector('form').onsubmit=async e=>{
  e.preventDefault();if(saving)return;
  const slots=selected();
  if($('#submit').disabled)return;
  saving=true;$('#submit').disabled=true;
  try{
   let id=editId;
   let note='Đã lưu cấu hình ứng dụng.',next='home';
   if(kind==='run')await api('run',{pid:id,slots,batch:batchLimit()});
   else{
    const values={id:id||undefined,package:$('#package').value.trim(),name:$('#name').value.trim(),start:$('#start').value,
      time:$('#time').value.slice(0,5),enabled:$('#enabled').checked,batch:batchLimit(),
      close:$('#shutdown').checked,auto_install:$('#autoInstall').checked,slots,steps:readSteps()};
    if(!id&&severalApps()){
     const {added,known,archived}=await api('save_many',values);
     id=added[0];if(added.length>1)next='allapps';
     note=`Đã thêm ${added.length} ứng dụng.${known.length?` ${known.length} app có sẵn được giữ nguyên.`:''}${archived.length?` ${archived.length} app đang nằm trong mục lưu trữ.`:''}`;
    }else id=(await api('save',values)).id;
   }
   dialog.close();page=next;$('#scroll').scrollTop=0;await loadData(id);
   if(kind!=='run')toast(note);
  }catch(err){toast(err.message)}
  finally{saving=false;if(dialog.open)updateSlots()}
 };
}
function showRun(p){
 editId=p.id;
 modal('run','Chạy ngay',`<h3 style="overflow-wrap:anywhere">${esc(p.name)}</h3>
 ${p.package===p.name?'':`<p class="sub run-package">${esc(p.package)}</p>`}
 ${slotBox(p.slots.filter(n=>usable().includes(n)),p.slots.length>0)}
 ${batchBox(p.batch)}
 <p class="hint">Lựa chọn trên chỉ áp dụng cho lượt này. Kịch bản: ${stepsText(p.steps).toLowerCase()}.</p>
 <p class="install-summary">Moss QA mở trực tiếp ứng dụng đã cài. ${p.auto_install?
 'Máy chưa có ứng dụng sẽ thử cài miễn phí từ CH Play.':
 'Đã tắt tự cài. Máy chưa có ứng dụng sẽ được bỏ qua.'}</p>
 ${p.enabled?hint('Lượt này thay cho lịch tự động hôm nay, kể cả khi bạn chỉ chọn một máy.'):''}`,'Bắt đầu');
}
const kinds=[['random','Bấm ngẫu nhiên'],['wait','Đợi'],['tap','Chạm'],['assert','Kiểm tra văn bản']];
const freshStep=t=>t==='random'?{type:t,count:15}:t==='wait'?{type:t,seconds:3}:t==='tap'?{type:t,x:50,y:50}:{type:t,text:''};
function makeStep(s,i){
 const num=(key,val,low,high,label,step='any')=>`<input aria-label="${label}" data-key="${key}" type="number" required min="${low}" max="${high}" step="${step}" value="${esc(val)}">`;
 const inputs=s.type==='random'?num('count',s.count,1,100,'Số lần bấm',1)+' lần bấm':s.type==='wait'?num('seconds',s.seconds,1,60,'Số giây')+' giây':s.type==='tap'?
  'X '+num('x',s.x,0,100,'X, phần trăm')+'% &nbsp; Y '+num('y',s.y,0,100,'Y, phần trăm')+'%'+
  btn('point','','photo','icon','title="Chọn điểm trên ảnh" aria-label="Chọn điểm trên ảnh cho bước '+(i+1)+'" aria-expanded="false"'):
  `<input data-key="text" aria-label="Văn bản cần tìm" value="${esc(s.text)}" maxlength="120" required placeholder="Ví dụ, Trang chủ">`;
 return `<div class="step" data-i="${i}"><small>${pad(i+1)}</small><select aria-label="Thao tác bước ${i+1}">${options(kinds,s.type)}</select>
 <div class="row inputs">${inputs}</div>${mini('up','up','Chuyển lên')+mini('down','down','Chuyển xuống')+mini('remove','close','Xóa bước')}</div>`;
}
function setSteps(steps){
 $('#steps').innerHTML=steps.map(makeStep).join('');
 $('#stepCount').textContent=steps.length+'/30';
 if(mode==='many')planMany();
}
function readSteps(){
 return all('.step').map(row=>{
  const step={type:row.querySelector('select').value};
  for(const field of row.querySelectorAll('input')){
   step[field.dataset.key]=field.type==='number'&&field.value!==''?Number(field.value):field.value;
  }
  return step;
 });
}
function changeStep(action,node){
 const steps=readSteps(), i=Number(node.closest('.step')?.dataset.i);
 if(action==='append'){
  if(steps.length>=30)return toast('Mỗi kịch bản có tối đa 30 bước.');
  steps.push(freshStep(node.dataset.kind));
 }else if(action==='type')steps[i]=freshStep(node.value);
 else if(action==='remove')steps.splice(i,1);
 else{
   const j=i+(action==='up'?-1:1);
   if(j<0||j>=steps.length)return;
   [steps[i],steps[j]]=[steps[j],steps[i]];
 }
 setSteps(steps);
 if(action==='append')$('.step:last-child input').focus();
}
function closePointPicker(focus=true){
 const picker=$('#pointPicker');
 if(!picker)return;
 const toggle=picker.previousElementSibling.querySelector('[data-act="point"]');
 toggle.setAttribute('aria-expanded','false');
 picker.remove();
 if(focus)toggle.focus();
}
async function pointPicker(toggle){
 const open=toggle.getAttribute('aria-expanded')==='true';
 closePointPicker(false);
 if(open)return;
 const row=toggle.closest('.step'),step=Number(row.dataset.i)+1;
 const shared=mode==='common'||mode==='many';
 const refId=shared?Number($('#copySteps').value)||editId:editId;
 const refName=shared&&state.projects.find(p=>p.id===refId)?.name;
 const history=!refId?[]:refId===state.pid?state.history:(await api('data',{pid:refId})).history;
 if(!dialog.open||!row.isConnected||$('#pointPicker'))return;
 const choices=history.flatMap(r=>r.results.filter(item=>item.screenshot).map(item=>[
  r.id+'-'+item.slot,named(item.slot)+' · '+when(r.started)+' · Lượt '+r.id]));
 const picker=document.createElement('div');
 picker.id='pointPicker';
 picker.dataset.pid=refId;
 picker.setAttribute('role','group');
 picker.setAttribute('aria-label','Chọn điểm chạm cho bước '+step);
 picker.innerHTML=`<div class="between"><b>Bước ${pad(step)}</b>
  ${choices.length?`<select aria-label="Ảnh theo máy và lượt kiểm thử">${options(choices,choices[0][0])}</select>`:''}
  ${btn('closePoint','Đóng ảnh','close','small plain')}</div>
  ${choices.length?`<div class="between line"><p class="hint" id="pointHint">${refName?'Ảnh của '+esc(refName)+' · ':''}Nhấp vào ảnh để lấy tọa độ. Điện thoại chỉ nhận thao tác khi chạy thử.</p>
  <output id="pointValue"></output></div><div class="point-area"></div>`:
  '<p class="hint">Chưa có ảnh của ứng dụng này. Hãy lưu ứng dụng, chạy thử một lần không có bước nào rồi mở lại Cấu hình. Bạn cũng có thể nhập tọa độ trực tiếp.</p>'}`;
 row.after(picker);
 toggle.setAttribute('aria-expanded','true');
 const select=picker.querySelector('select');
 if(select){
  select.onchange=()=>loadPointImage(select,row);
  loadPointImage(select,row);
 }
 picker.scrollIntoView({block:'nearest'});
}
async function loadPointImage(select,row){
 const [run,slot]=select.value.split('-').map(Number);
 const area=select.closest('#pointPicker').querySelector('.point-area');
 const frame=document.createElement('div');
 frame.setAttribute('role','status');
 frame.textContent='Đang tải ảnh…';
 area.replaceChildren(frame);
 const img=new Image();
 img.alt='Ảnh chụp '+named(slot)+', lượt '+run;
 img.draggable=false;
 try{
  img.src=await api('preview',{pid:Number(select.closest('#pointPicker').dataset.pid),run,slot});
  await img.decode();
 }catch(error){
  frame.textContent=img.src?'Không đọc được ảnh. Hãy chọn ảnh khác hoặc nhập tọa độ trực tiếp.':error.message;
  return;
 }
 // Opening another image, moving the step or closing the form invalidates the request.
 if(!dialog.open||!frame.isConnected)return;
 frame.removeAttribute('role');
 frame.className='point-frame';
 const marker=document.createElement('i');
 frame.replaceChildren(img,marker);
 img.tabIndex=0;
 img.setAttribute('aria-describedby','pointHint pointValue');
 img.title='Dùng phím mũi tên để chỉnh từng 1%';
 const percent=f=>Math.min(100,Math.max(0,Math.round(f*10)/10));
 const setPoint=(x,y)=>{
  row.querySelector('[data-key=x]').value=percent(x);
  row.querySelector('[data-key=y]').value=percent(y);
  updatePoint(row);
 };
 img.onclick=e=>{
  const rect=img.getBoundingClientRect();
  setPoint((e.clientX-rect.left)*100/rect.width,(e.clientY-rect.top)*100/rect.height);
 };
 img.onkeydown=e=>{
  const delta={ArrowUp:[0,-1],ArrowDown:[0,1],ArrowLeft:[-1,0],ArrowRight:[1,0]}[e.key];
  if(!delta)return;
  e.preventDefault();
  setPoint(Number(row.querySelector('[data-key=x]').value)+delta[0],Number(row.querySelector('[data-key=y]').value)+delta[1]);
 };
 updatePoint(row);
 $('#pointPicker').scrollIntoView({block:'nearest'});
}
function updatePoint(row){
 const picker=$('#pointPicker');
 if(!picker||picker.previousElementSibling!==row)return;
 const marker=picker.querySelector('.point-frame i');
 if(!marker)return;
 const [x,y]=Array.from(row.querySelectorAll('input'),el=>el.valueAsNumber);
 marker.hidden=![x,y].every(n=>n>=0&&n<=100);
 marker.style.left=x+'%';
 marker.style.top=y+'%';
 $('#pointValue').textContent=marker.hidden?'':'X '+x+'% · Y '+y+'%';
}
function deviceControls(v){return `${slotBox(v.slots)}
 ${batchBox(v.batch)}
 <label class="check"><input type="checkbox" id="shutdown" ${v.close?'checked':''}>Đóng app và tắt màn hình khi chạy xong</label>
 <div class="install-choice">
 <label class="check"><input type="checkbox" id="autoInstall" aria-describedby="installHint" ${v.auto_install?'checked':''}>Tự cài ứng dụng miễn phí từ CH Play nếu máy chưa có</label>
 <p class="hint" id="installHint">Ứng dụng đã cài sẽ mở trực tiếp. Nếu bật tự cài, Moss QA chờ tối đa 5 phút để cài ứng dụng còn thiếu. Nếu app bắt buộc cập nhật, Moss QA lấy bản mới từ CH Play rồi chạy lại.</p>
 </div>`;}
function stepControls(){return `<div class="between"><b>Kịch bản sau khi mở app</b><small id="stepCount"></small></div>
 <p class="hint" style="margin-top:6px">Bấm ngẫu nhiên chỉ bấm trong app, tránh quảng cáo, nút mua, xóa, gửi, đăng xuất và ô nhập liệu. Để trống kịch bản nếu chỉ cần kiểm tra mở app.</p>
 <div id="steps"></div><div class="line" style="margin-top:12px">${kinds.map(([id,name])=>btn('append',name,'add','small','data-kind="'+id+'"')).join('')}</div>`;}
// A pasted list, or a link with other words around it. The program picks out the apps.
const severalApps=()=>/\S[\s,;]+\S/.test($('#package').value.trim());
function updatePackages(){
 const box=$('#package'),many=severalApps();
 box.rows=Math.min(8,Math.max(2,box.value.split('\n').length));
 $('#nameBox').hidden=many;
 $('#manyHint').textContent=many?'Mỗi app lấy tên gói làm tên hiển thị. Cấu hình bên dưới dùng cho tất cả app trong danh sách.':
  'Có nhiều app? Dán cả danh sách, mỗi dòng một link.';
 $('#submit').lastChild.data=many?'Thêm các ứng dụng':'Thêm ứng dụng';
}
function edit(p){
 editId=p?.id||null;
 const v=p||{package:'',name:'',slots:[],steps:[freshStep('random')],batch:12,enabled:false,close:true,auto_install:true,start:state.day,time:'09:00'};
 modal('edit',p?'Cấu hình ứng dụng':'Thêm ứng dụng',`
 <section>
 <div class="between"><label for="package">Liên kết CH Play hoặc tên gói Android</label>${p?'':btn('pick','Chọn app đã cài','phone','plain small')}</div>
 ${p?`<input id="package" required readonly value="${esc(v.package)}">`:
  `<textarea id="package" rows="2" maxlength="20000" required autofocus spellcheck="false" aria-describedby="manyHint" placeholder="https://play.google.com/store/apps/details?id=… hoặc com.example.app"></textarea>
 <p class="hint" id="manyHint" aria-live="polite"></p>`}
 <div id="picker"></div>
 <label id="nameBox" style="margin-top:12px">Tên hiển thị <small>· tùy chọn</small><input id="name" value="${esc(v.name)}" maxlength="90" placeholder="Dùng tên gói nếu để trống"></label>
 </section>
 <section>${deviceControls(v)}</section>
 <section>
 <div class="between" style="margin-bottom:12px"><b>Lịch kiểm thử 14 ngày</b><label class="check"><input type="checkbox" id="enabled" ${v.enabled?'checked':''}>Tự chạy hằng ngày</label></div>
 <div class="cols"><label>Ngày bắt đầu<input id="start" type="date" required value="${v.start}" min="2000-01-01" max="2099-12-31"></label>
 <label>Giờ chạy trên máy tính<input id="time" type="time" required value="${v.time}" ${v.enabled?'':'disabled'}></label></div>
 <p class="hint" style="margin-top:9px">Giữ Moss QA mở, máy tính thức và điện thoại cắm sẵn. Nếu đã qua giờ hẹn, lịch có thể chạy ngay khi lưu. Chạy tay sẽ thay cho lịch của ngày đó.</p>
 </section>
 <section>
 ${stepControls()}
 </section>`,p?'Lưu thay đổi':'Thêm ứng dụng',!!p);
 setSteps(v.steps);
 if(!p)updatePackages();
}
function pick(){
 const picker=$('#picker');
 const choices=state.devices.filter(d=>d.ready).map(d=>[d.slot,named(d.slot)]);
 if(!choices.length){picker.innerHTML='<p class="hint">Chưa có máy sẵn sàng. Hãy cắm một điện thoại rồi thử lại. Bạn cũng có thể nhập tên gói trực tiếp.</p>';return}
 picker.innerHTML=`<div class="row"><select id="guest" aria-label="Máy đã cài ứng dụng">${options(choices,choices[0][0])}</select>
 ${btn('packages','Tải danh sách','scan','small')}</div><div id="appList"></div>`;
}
function packageList(){
 const filter=$('#search').value.toLowerCase();
 $('#pklist').innerHTML=packages.filter(s=>s.toLowerCase().includes(filter)).map(pkg=>btn('pkg',esc(pkg),'','small plain','data-package="'+esc(pkg)+'"')).join('')||'<small>Không tìm thấy ứng dụng do người dùng cài.</small>';
}
function pickApps(){
 return all('#manyApps input:checked').map(e=>Number(e.value));
}
function commonFromInputs(){
 return {slots:selected(),batch:batchLimit(),close:$('#shutdown').checked,auto_install:$('#autoInstall').checked,steps:readSteps()};
}
function planMany(){
 const action=$('[name=scope]:checked').value, every=everyPhone(), on=usable(), pids=pickApps();
 const slots=every?on:picked(), chosen=new Set(), away=new Set();
 let total=0;
 for(const input of all('#manyApps input')){
  const id=Number(input.value), active=input.checked, wanted=needed(id,action,slots), targets=wanted.filter(n=>on.includes(n));
  const item=input.closest('label');
  const empty=!slots.length?(every?'Chưa có máy sẵn sàng':'Chưa chọn máy'):wanted.length||(every&&needed(id,action).length)?'Máy cần chạy chưa cắm':
    needed(id,action).length?'Ngoài các máy đã chọn':action==='retry'?'Không có lỗi':'Đã đạt';
  item.querySelector('.app-plan').textContent=!active?'Đã bỏ chọn':!targets.length?empty:targets.length>1&&targets.length===slots.length?'Cả '+targets.length+' máy':
    targets.length>6?targets.length+' máy':'Máy '+targets.map(no).join(', ');
  item.classList.toggle('excluded',!active||!targets.length);
  if(!active)continue;
  total+=targets.length;targets.forEach(n=>chosen.add(n));
  // An app that no ready phone can take is left out of the run, so nothing is recorded for it.
  if(targets.length)wanted.filter(n=>!on.includes(n)).forEach(n=>away.add(n));
 }
 $('#scopeMsg').textContent={
  pending:'Chạy máy chưa thử, lỗi, bỏ qua hoặc đã dừng. Tự bỏ qua máy đã đạt hôm nay.',
  retry:'Chỉ thử lại máy lỗi, bỏ qua hoặc đã dừng. Máy đã xanh và máy chưa chạy được bỏ qua.',
  all:'Thử lại cả những máy đã xanh. Kết quả đạt trước đó vẫn được giữ trong ngày.'
 }[action];
 $('#scopeMsg').classList.toggle('forced',action==='all');
 $('#appToggle').textContent=all('#manyApps input').length===pids.length?'Bỏ chọn':'Chọn tất cả';
 $('#targetCount').textContent=total?`${total} lượt · ${chosen.size} máy${away.size?` · ${away.size} máy chưa sẵn sàng sẽ ghi Bỏ qua`:''}`:!on.length?'Chưa có máy sẵn sàng':!slots.length?'Hãy chọn máy':!pids.length?'Hãy chọn ứng dụng':'Không có lượt phù hợp';
 $('#submit').disabled=saving||!total;
 $('#batchPlan').textContent=batchPlan(chosen.size,batchLimit());
 $('#commonPreview').textContent=`${slotsText(selected())} · ${stepsText(readSteps())} · ${$('#autoInstall').checked?'Tự cài app còn thiếu':'Bỏ qua app còn thiếu'}`;
 return {day:dialog.dataset.day,mode:action,pids,config:commonFromInputs()};
}
function manyDialog(scope='pending',appId=null,oneSlot=null){
 const configure=scope==='settings',apps=activeApps().filter(p=>!appId||p.id===appId);
 if(!apps.length&&!configure)return toast('Hãy thêm ứng dụng trước.');
 const v={...sharedDefaults()};
 if(oneSlot)v.slots=[oneSlot];
 const title=configure?'Cấu hình chung':oneSlot?'Chạy riêng một máy':appId?(scope==='retry'?'Chạy bù cho ứng dụng':'Chạy tiếp ứng dụng'):scope==='retry'?'Chạy bù hôm nay':'Chạy tất cả ứng dụng';
 const choices=[['pending','Chưa đạt'],['retry','Chạy bù lỗi'],['all','Kể cả đã đạt']];
 mode=configure?'common':'many';saving=false;editId=appId||apps.find(p=>p.id===pid)?.id||apps[0]?.id;
 dialog.dataset.day=state.day;
 dialog.className='group-dialog';
 const goal=configure?`<section><div class="goal-row between"><label for="goal">Mục tiêu mỗi ngày</label><span class="row"><input id="goal" type="number" required min="1" max="50" step="1" value="${state.goal}">máy</span></div>
  <p class="hint">App đạt ngày khi đủ số máy này cho kết quả Đạt. Đổi mục tiêu sẽ tính lại các ngày chạy trên điện thoại.${hadMuMu()?' Ngày chỉ chạy trên MuMu vẫn tính theo 12 máy.':''}</p></section>`:'';
 const settings=`${goal}<section>${deviceControls(v)}</section>
  <section><div class="between line"><label for="copySteps">Dùng kịch bản từ</label>
   <select id="copySteps">${options([['','Cấu hình chung'],...activeApps().map(p=>[String(p.id),p.name])],'')}</select></div>
  ${stepControls()}</section>`;
 dialog.innerHTML=`<form>
 <div class="dhead between"><h2>${title}</h2>${mini('dismiss','close','Đóng')}</div>
 <div class="dbod">
 ${configure?`<p class="hint config-desc">Cài đặt này dùng cho Chạy tất cả và Chạy bù. Mỗi máy thử lần lượt các app. Lịch và cấu hình riêng của từng app vẫn giữ nguyên.</p>${settings}`:
 `<div class="mode-pick" role="radiogroup" aria-label="Phạm vi kiểm thử">
 ${choices.map(([key,label])=>`<label><input type="radio" name="scope" value="${key}" ${scope===key?'checked':''}><span>${label}</span></label>`).join('')}</div>
 <p id="scopeMsg" class="hint"></p>
 <div class="between"><b>Ứng dụng · ${dateText(state.day)}</b>${btn('appToggle','','','plain small','id="appToggle"')}</div>
 <div id="manyApps">${apps.map(a=>`<label><input type="checkbox" name="app" checked value="${a.id}"><span class="ellipsis" title="${esc(a.name)}">${esc(a.name)}</span><small class="app-plan"></small></label>`).join('')}</div>
 <details id="manySettings" ${!oneSlot&&!state.shared?'open':''}><summary class="between">
 <div><b>Cấu hình chung</b><small id="commonPreview"></small></div><span class="chev">${icon('down')}</span>
 </summary><div class="inner">${settings}</div></details>
 <label class="check"><input type="checkbox" id="remember" ${!appId&&!oneSlot&&scope!=='retry'?'checked':''}>Lưu cấu hình chung cho lần sau</label>
 <p class="hint schedule-note">Chạy tay thay cho lịch hôm nay của các app có lượt chạy. Mỗi máy thử lần lượt từng app đã chọn.</p>`}
 </div><div id="formError" role="alert"></div>
 <div class="dfoot row">${configure?'':'<b id="targetCount" aria-live="polite"></b>'}<div class="spacer"></div>
 ${btn('dismiss','Hủy')}<button class="primary" id="submit" type="submit">${icon(configure?'check':'play')}${configure?'Lưu cấu hình':'Bắt đầu'}</button></div>
 </form>`;
 setSteps(v.steps);updateSlots();
 const form=dialog.querySelector('form');
 form.addEventListener('invalid',()=>{if($('#manySettings'))$('#manySettings').open=true},true);
 openDialog();
 form.onsubmit=async e=>{
  e.preventDefault();if(saving)return;
  const request=configure?null:planMany();
  if($('#submit').disabled)return;
  saving=true;$('#submit').disabled=true;
  try{
   if(request&&request.day!==state.day)throw Error('Đã qua ngày mới. Hãy mở lại danh sách máy.');
   if(configure||$('#remember').checked){
    const config=configure?commonFromInputs():request.config;
    state.shared=await api('save_shared',config);
   }
   if(configure&&$('#goal').valueAsNumber!==state.goal)await api('goal',{value:$('#goal').valueAsNumber});
   if(request)await api('run_many',request);
   dialog.close();
   if(request){page='allapps';$('#scroll').scrollTop=0}
   await loadData();
   if(configure)toast('Đã lưu cấu hình chung.');
  }catch(err){toast(err.message)}
  finally{saving=false;if(dialog.open&&form.isConnected)updateSlots()}
 };
}
async function openProject(id,historyRun){
 if(dialog.open)dialog.close();
 await loadData(id);
 navTo(historyRun===undefined?'home':'history');
 if(historyRun){
  const index=state.history.findIndex(r=>r.id===historyRun);
  if(index>=maxHistory){maxHistory=index+1;render(true)}
  const target=$('#run'+historyRun);
  if(target){target.open=true;target.scrollIntoView({block:'start'})}
 }
}

async function act(node){
 const d=node.dataset,key=d.act,p=current(),slot=Number(d.slot);
 if(key==='nav')navTo(d.page);
 if(key==='project')await openProject(Number(d.pid));
 if(key==='inspectHistory')await openProject(Number(d.pid),Number(d.run));
 if(key==='cell')inspectCell(state.projects.find(a=>a.id===Number(d.pid)),slot);
 if(key==='common'||key==='editCommon')manyDialog('settings');
 if(key==='runMany')manyDialog();
 if(key==='retryMany')manyDialog('retry');
 if(key==='oneMany')manyDialog(needed(Number(d.pid),'retry').length?'retry':'pending',Number(d.pid));
 if(key==='onePair'){
  dialog.close();
  manyDialog(machineStatus(Number(d.pid),slot)==='blank'?'pending':'retry',Number(d.pid),slot);
 }
 if(key==='appToggle'){
  const inputs=all('#manyApps input'),value=inputs.some(e=>!e.checked);
  for(const input of inputs)input.checked=value;
  planMany();
 }
 if(key==='history')navTo('history');
 if(key==='more'){maxHistory+=15;render(true)}
 if(key==='new')edit(null);
 if(key==='edit')edit(p);
 if(key==='run')showRun(p);
 if(key==='dismiss'&&!saving)dialog.close();
 if(key==='toggle'){
  const inputs=all('[name=slot]'),value=inputs.some(e=>!e.checked);
  for(const input of inputs)input.checked=value;
  updateSlots();
 }
 if(['up','down','append','remove'].includes(key))changeStep(key,node);
 if(key==='point')await pointPicker(node);
 if(key==='closePoint')closePointPicker();
 if(key==='pick')pick();
 if(key==='packages'){
  const box=$('#appList'), guest=$('#guest');
  guest.disabled=true;box.textContent='Đang tìm ứng dụng…';
  try{
   packages=await api('packages',{slot:Number(guest.value)});
   if(box.isConnected){
    box.innerHTML='<input id="search" style="margin-top:10px" placeholder="Lọc theo tên gói" aria-label="Lọc theo tên gói"><div id="pklist"></div>';
    packageList();
   }
  }catch(err){box.textContent=err.message}
  finally{guest.disabled=false}
 }
 if(key==='pkg'){
  const box=$('#package');
  box.value=severalApps()?box.value.trim()+'\n'+d.package:d.package;
  $('#picker').innerHTML='';updatePackages();(severalApps()?box:$('#name')).focus();
 }
 if(key==='archive'||key==='restore'){
  await api('archive',{pid,archived:key==='archive'});
  dialog.close();await loadData();toast(key==='archive'?'Đã lưu trữ và tắt lịch. Lịch sử vẫn còn trong danh sách ứng dụng.':'Đã khôi phục ứng dụng. Lịch tự động đang tắt.');
 }
 if(key==='stop'&&state.activity){await api('stop',{run:state.activity.run});await loadData()}
 if(key==='store'){
  const msg=await api(key,{pid:Number(d.pid),slot});
  if(dialog.open)dialog.close();  // inside a dialog a toast looks like an error
  toast(msg);
 }
 if(key==='runPhone')manyDialog('pending',null,slot);
 if(key==='profile')await openProfile(slot);
 if(key==='moreResults'){profileRows+=20;$('#phoneResults').innerHTML=profileResults()}
 if(key==='hidePhone'||key==='unhide'){
  await api('hide',{slot,hidden:key==='hidePhone'});
  if(dialog.open)dialog.close();
  await loadData();
  if(key==='hidePhone')toast('Đã ẩn máy và bỏ khỏi danh sách Chọn từng máy của các app. Nếu hiện lại, hãy chọn lại máy trong Cấu hình.');
 }
 if(key==='rescan'){
  node.innerHTML=icon('scan')+'Đang quét…';
  await api('rescan');
  while((await api('status')).scanning)await new Promise(done=>setTimeout(done,300));
  await loadData();
 }
 if(key==='reports')await api('reports');
 if(key==='bugReport')toast('Đã lưu '+await api('bug_report')+' trên Desktop. Hãy xem lại trước khi gửi.');
 if(key==='export'){await api('export',{pid});toast('Đã xuất báo cáo HTML, CSV và các tệp đính kèm.')}
 if(key==='file')await api('evidence',{file:d.file});
 if(key==='note'){
  const original=pid,text=noteDraft;
  await api('note',{pid,text});
  if(pid===original&&noteDraft===text){noteDraft='';if($('#draft'))$('#draft').value=''}
  await loadData();toast('Đã lưu ghi chú.');
 }
}
dialog.addEventListener('cancel',event=>{
 if(saving||$('#pointPicker'))event.preventDefault();
 if(!saving)closePointPicker();
});
dialog.addEventListener('close',()=>closePointPicker(false));
document.addEventListener('click',async e=>{
 const node=e.target.closest('[data-act]');if(!node||node.disabled)return;
 node.disabled=true;
 try{await act(node)}catch(err){toast(err.message)}
 finally{node.disabled=false}
});
document.addEventListener('change',e=>{
 const node=e.target;
 if(node.id==='chooser'){
  $('#scroll').scrollTop=0;
  loadData(Number(node.value)).catch(err=>toast(err.message));
 }
 if(node.id==='copySteps'){
  const v=node.value?state.projects.find(p=>p.id===Number(node.value)):sharedDefaults();
  if(v)setSteps(v.steps);
 }
 if(mode==='many'&&(['app','scope'].includes(node.name)||node.id==='autoInstall'))planMany();
 if(node.id==='enabled')$('#time').disabled=!node.checked;
 if(node.name==='slot'||node.name==='pick')updateSlots();
 if(node.id==='guest')$('#appList').innerHTML='';
 if(node.matches('.step select'))changeStep('type',node);
});
document.addEventListener('input',e=>{
 if(e.target.matches('.step input'))updatePoint(e.target.closest('.step'));
 if(e.target.id==='batch')updateSlots();
 if(e.target.id==='package')updatePackages();
 if(e.target.id==='draft')noteDraft=e.target.value;
 if(e.target.id==='search')packageList();
});
window.addEventListener('pywebviewready',async()=>{
 try{await loadData();setTimeout(poll,650)}
 catch(err){$('#body').textContent='Không tải được dữ liệu. '+err.message}
},{once:true});
