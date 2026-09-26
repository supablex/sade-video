const $=id=>document.getElementById(id);
const send=m=>chrome.runtime.sendMessage(m).catch(()=>({ok:false,error:'Uzantı bağlantısı yenilendi. Pencereyi kapatıp tekrar aç.'}));
const states={queued:'Sırada',starting:'Başlıyor',downloading:'İndiriliyor',merging:'Birleştiriliyor',paused:'Duraklatıldı',converting:'Hazırlanıyor',verifying:'Doğrulanıyor',done:'Tamamlandı',error:'Hata',cancelled:'İptal edildi'};
const ACTIVE=['queued','starting','downloading','merging','paused','converting','verifying'];
const kinds={video:'Video',hls:'HLS',dash:'DASH',audio:'Ses',subtitle:'Altyazı'};
let jobsSignature='', mediaSignature='', pollDelay=5000, refreshing=null, activeTab=null;
function message(text,error=false){$('message').textContent=text;$('message').className=error?'error':'';}
function sizeText(n){return !n?'':n>=1073741824?(n/1073741824).toFixed(1)+' GB':Math.max(1,Math.round(n/1048576))+' MB';}
function renderOptions(r){
  $('options').replaceChildren();message(r.title);
  let audioHeading=false;
  r.options.forEach((o,index)=>{
    if(o.kind==='audio'&&!audioHeading){audioHeading=true;const h=document.createElement('div');h.className='group';h.textContent='Yalnızca ses';$('options').append(h);}
    const b=document.createElement('button');b.className='option';
    const name=document.createElement('strong');name.textContent=o.label;
    const meta=document.createElement('small');meta.textContent=(o.silent?'Sessiz · ':'')+o.ext.toUpperCase()+(o.size?' · ~'+sizeText(o.size):'');b.append(name,meta);
    b.onclick=async()=>{
      $('options').querySelectorAll('button').forEach(e=>e.disabled=true);
      try{const d=await send({action:'download',token:r.token,index});if(!d?.ok)throw new Error(d?.error||'Başlatılamadı.');message('İndirme başladı. Başka bir kalite, ses veya altyazı da seçebilirsin.');await refresh();}
      catch(e){message(e.message,true);}
      finally{$('options').querySelectorAll('button').forEach(e=>e.disabled=false);}
    };
    $('options').append(b);
  });
  SadeSubtitles($('options'),r,send,refresh);
}
async function openItem(item,button){
  button.disabled=true;$('options').replaceChildren();
  try{
    if(item.kind==='subtitle'){
      const r=await send({action:'subtitle_file',url:item.url,referrer:activeTab?.url,headers:item.headers,title:activeTab?.title||item.name,lang:''});
      if(!r?.ok)throw new Error(r?.error||'Altyazı indirilemedi.');
      message('Altyazı indiriliyor.');await refresh();return;
    }
    message('Seçenekler hazırlanıyor… '+item.name);
    const r=await send({action:'probe',url:item.url,referrer:activeTab?.url||item.url,headers:item.headers,title:activeTab?.title});
    if(!r?.ok)throw new Error(r?.error||'Kaynak alınamadı.');
    renderOptions(r);
  }catch(e){message(e.message,true);}finally{button.disabled=false;}
}
async function refreshMedia(){
  if(!Number.isInteger(activeTab?.id))return;
  const r=await send({action:'media_list',tabId:activeTab.id});
  const items=r?.ok?r.items:[];
  const signature=JSON.stringify(items.map(x=>[x.url,x.size]));
  if(signature===mediaSignature)return;
  mediaSignature=signature;$('media').replaceChildren();
  if(!items.length){const e=document.createElement('div');e.className='empty';e.textContent='Henüz medya yakalanmadı. Videoyu veya sesi oynat; bulunan dosyalar burada listelenir.';$('media').append(e);return;}
  for(const item of items){
    const row=document.createElement('div');row.className='media-item';
    const chip=document.createElement('span');chip.className='chip '+item.kind;chip.textContent=item.audio?'Ses (HLS)':item.master?'Ana liste':kinds[item.kind]||'Medya';
    const text=document.createElement('div');text.className='media-text';
    const name=document.createElement('div');name.className='title';name.textContent=item.name;name.title=item.url;
    const meta=document.createElement('div');meta.className='meta';meta.textContent=[item.host,sizeText(item.size)].filter(Boolean).join(' · ');
    text.append(name,meta);
    const b=document.createElement('button');b.textContent=item.kind==='subtitle'?'İndir':'Seçenekler';b.onclick=()=>openItem(item,b);
    row.append(chip,text,b);$('media').append(row);
  }
}
function refresh(){
  if(refreshing)return refreshing;
  refreshing=Promise.all([refreshJobs(),refreshMedia().catch(()=>{})]).finally(()=>{refreshing=null;});return refreshing;
}
async function refreshJobs(){
  try{
    const r=await send({action:'jobs'});if(!r?.ok)return;
    pollDelay=r.jobs.some(j=>ACTIVE.includes(j.state)&&j.state!=='paused')?1500:5000;
    const signature=JSON.stringify(r.jobs.map(j=>[j.id,j.title,j.quality,j.state,j.progress,j.error,j.detail,j.supports_pause]));
    if(signature===jobsSignature)return;
    jobsSignature=signature;
    $('jobs').replaceChildren();
    if(!r.jobs.length){const e=document.createElement('div');e.className='empty';e.textContent='Henüz indirme yok. Bir video seçerek başla.';$('jobs').append(e);}
    for(const j of r.jobs){
      const box=document.createElement('div');box.className='job';
      const title=document.createElement('div');title.className='title';title.textContent=j.title;title.title=j.title;
      const meta=document.createElement('div');meta.className='meta';meta.textContent=j.quality+' · '+states[j.state]+' · '+(j.error||j.detail||'');
      box.append(title,meta);
      if(ACTIVE.includes(j.state)){
        const p=document.createElement('progress');p.max=100;p.value=j.progress||0;box.append(p);
        if(j.supports_pause){
          const pause=document.createElement('button');pause.textContent=j.state==='paused'?'Devam et':'Duraklat';
          pause.onclick=async()=>{pause.disabled=true;const r=await send({action:j.state==='paused'?'resume':'pause',id:j.id});if(!r?.ok)message(r?.error||'İşlem uygulanamadı.',true);await refresh();pause.disabled=false;};box.append(pause);
        }
        const b=document.createElement('button');b.style.marginLeft='6px';b.textContent='İptal';b.onclick=async()=>{b.disabled=true;const r=await send({action:'cancel',id:j.id});if(!r?.ok)message(r?.error||'İptal edilemedi.',true);await refresh();b.disabled=false;};box.append(b);
      }else if(j.state==='done'){
        const b=document.createElement('button');b.textContent='Finder’da göster';b.onclick=async()=>{const r=await send({action:'reveal',id:j.id});if(!r?.ok)message(r?.error||'Dosya bulunamadı.',true);};box.append(b);
      }
      if(!ACTIVE.includes(j.state)){
        const del=document.createElement('button');del.textContent='Geçmişten kaldır';del.style.marginLeft='6px';
        del.onclick=async()=>{del.disabled=true;const r=await send({action:'clear_history',id:j.id});if(!r?.ok)message(r?.error||'Kayıt kaldırılamadı.',true);await refresh();del.disabled=false;};box.append(del);
      }
      $('jobs').append(box);
    }
  }catch{}
}
$('clear-history').onclick=async()=>{
  $('clear-history').disabled=true;
  try{
    const r=await send({action:'clear_history'});
    if(!r?.ok)throw new Error(r?.error||'Geçmiş temizlenemedi.');
    message(r.removed+' kayıt geçmişten kaldırıldı. Dosyalar ve devam eden indirmeler korunuyor.');
    await refresh();
  }catch(e){message(e.message,true);}finally{$('clear-history').disabled=false;}
};
$('inspect').onclick=async()=>{
  const url=$('url').value.trim();
  if(!/^https?:\/\//i.test(url)){message('Geçerli bir HTTP/HTTPS bağlantısı gir.',true);return;}
  $('inspect').disabled=true;$('options').replaceChildren();message('Kaliteler aranıyor… Pencereyi açık tut.');
  try{
    const [tab]=await chrome.tabs.query({active:true,currentWindow:true});
    let selected=null;
    if(tab?.url===url){try{selected=await chrome.tabs.sendMessage(tab.id,{action:'selected_video'},{frameId:0});}catch{}}
    const r=await send({action:'analyze',url:selected?.url||url,page:url,media:selected?.media,mediaKey:selected?.mediaKey,videoCount:selected?.videoCount,tabId:tab?.url===url?tab.id:undefined,userAgent:navigator.userAgent,refresh:true,title:tab?.url===url?tab.title:undefined});
    if(!r?.ok){
      if(r?.candidates?.length){
        message(r.error,true);
        r.candidates.forEach(c=>{const b=document.createElement('button');b.className='option';b.textContent='Kaynağı dene: '+c.label;b.onclick=async()=>{
          b.disabled=true;const result=await send({action:'probe',url:c.url,referrer:url,headers:c.headers});
          if(result?.ok)renderOptions(result);else{message(result?.error||'Kaynak alınamadı.',true);b.disabled=false;}
        };$('options').append(b);});
        return;
      }
      throw new Error(r?.error||'Video alınamadı.');
    }
    renderOptions(r);
  }catch(e){message(e.message,true);}finally{$('inspect').disabled=false;}
};
(async()=>{
  try{
    const [tab]=await chrome.tabs.query({active:true,currentWindow:true});activeTab=tab;if(tab?.url?.startsWith('http'))$('url').value=tab.url;
    const r=await send({action:'ping'});$('status').textContent=r?.ok?('● '+(r.version||'Hazır')):'● Kurulum gerekli';if(!r?.ok)message(r?.error||'Yardımcı bulunamadı.',true);else if(r.version!==chrome.runtime.getManifest().version)message('Mac yardımcısı eski sürümde. Yeni Kur.command dosyasını çalıştır.',true);
    async function poll(){await refresh();setTimeout(poll,pollDelay);}
    poll();
  }catch(e){$('status').textContent='Bağlantı yok';message(e.message,true);}
})();
