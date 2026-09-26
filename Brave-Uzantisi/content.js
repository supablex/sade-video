(() => {
  const mount = document.createElement('div');
  mount.style.cssText = 'all:initial!important;position:fixed!important;z-index:2147483647!important;display:none!important;';
  const shadow = mount.attachShadow({mode:'closed'});
  const style = document.createElement('style');
  style.textContent = `
    :host {color-scheme:light} *{box-sizing:border-box} .wrap{font:13px/1.45 -apple-system,BlinkMacSystemFont,Arial,sans-serif;color:#172b36;width:280px;text-align:left}
    button{font:inherit;cursor:pointer;border:0} .wrap{pointer-events:none} .trigger,.panel{pointer-events:auto}
    .trigger{float:right;display:grid;place-items:center;width:30px;height:30px;padding:0;background:#153e43e6;color:white;border-radius:50%;box-shadow:0 2px 10px #0005;opacity:.85;transition:opacity .15s,transform .15s}
    .trigger:hover{opacity:1;transform:scale(1.08)} .trigger svg{width:16px;height:16px}
    .panel{clear:both;position:relative;top:7px;background:#fff;border:1px solid #dce6e5;border-radius:14px;padding:13px;box-shadow:0 8px 30px #0003;max-height:65vh;overflow:auto}
    .panel[hidden]{display:none} h3{font-size:13px;margin:0 22px 10px 0;overflow-wrap:anywhere} .muted{color:#667e84;font-size:12px} .close{position:absolute;right:8px;top:7px;background:none;font-size:20px;color:#667e84}
    .option{display:flex;align-items:center;justify-content:space-between;width:100%;padding:11px 9px;margin:5px 0;background:#eff7f5;border-radius:8px;color:#173e43;text-align:left}.option{overflow-wrap:anywhere;white-space:normal}.option:hover{background:#daede8}
    .subtitle-block{border-top:1px solid #dce6e5;margin-top:13px;padding-top:10px}.subtitle-heading{font-weight:650;margin-bottom:6px}select{font:inherit;width:100%;padding:7px;border:1px solid #dce6e5;border-radius:6px;background:white;color:#173e43}.subtitle-download{background:#194e48;color:white;border-radius:7px;padding:8px;margin:8px 0}.error{color:#a23832;overflow-wrap:anywhere} .foot{font-size:11px;color:#718585;margin-top:10px} .message{white-space:normal} .group{font-weight:650;font-size:12px;margin:11px 0 3px;color:#3b5f57}
  `;
  shadow.append(style);
  const wrap = document.createElement('div'); wrap.className='wrap';
  const trigger = document.createElement('button'); trigger.className='trigger'; trigger.title='Sade Video · İndir'; trigger.ariaLabel='Videoyu indir';
  trigger.innerHTML='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M12 4v11M7 10l5 5 5-5M5 20h14"/></svg>';
  const panel = document.createElement('div'); panel.className='panel'; panel.hidden=true;
  wrap.append(trigger,panel); shadow.append(wrap); document.documentElement.append(mount);
  let current=null, locked=false, hovering=false, hideTimer, requestID=0, lastMove=0;
  let videoList=[], videoListTime=-Infinity, positionFrame=0;
  const send = m => chrome.runtime.sendMessage(m).catch(()=>({ok:false,error:'Uzantı bağlantısı yenilendi. Video sayfasını yenileyip tekrar dene.'}));
  function videos(){
    if(performance.now()-videoListTime>500){videoList=[...document.querySelectorAll('video')];videoListTime=performance.now();}
    return videoList.filter(v=>v.isConnected);
  }
  function append(tag,text,cls) {const e=document.createElement(tag);e.textContent=text;if(cls)e.className=cls;panel.append(e);return e;}
  function header(text) {
    panel.replaceChildren();append('h3',text);
    const close=append('button','×','close');close.ariaLabel='Kapat';close.onclick=()=>{locked=false;panel.hidden=true;requestID++;};
  }
  function position() {
    if(!current || !current.isConnected) {hide();return;}
    const r=current.getBoundingClientRect();
    if(r.bottom<0||r.top>innerHeight||r.right<0||r.left>innerWidth) {hide();return;}
    const x=Math.max(4,Math.min(innerWidth-284,r.right-290));
    const y=Math.max(4,Math.min(innerHeight-55,r.top+10));
    mount.style.setProperty('left',x+'px','important');mount.style.setProperty('top',y+'px','important');
  }
  function show(video) {current=video;position();mount.style.setProperty('display','block','important');clearTimeout(hideTimer);}
  function hide() {if(locked||hovering)return;mount.style.setProperty('display','none','important');current=null;panel.hidden=true;}
  function locate(x,y) {
    let found=null;
    for(const v of videos()) {
      const r=v.getBoundingClientRect();
      if(r.width>=120&&r.height>=65&&x>=r.left&&x<=r.right&&y>=r.top&&y<=r.bottom&&getComputedStyle(v).visibility!=='hidden')found=v;
    }
    return found;
  }
  document.addEventListener('pointermove',e=>{
    if(locked||hovering||performance.now()-lastMove<65)return;
    lastMove=performance.now();const v=locate(e.clientX,e.clientY);
    if(v)show(v);else {clearTimeout(hideTimer);hideTimer=setTimeout(hide,240);}
  },true);
  document.addEventListener('pointerout',e=>{if(!e.relatedTarget&&!locked)hideTimer=setTimeout(hide,240);});
  mount.addEventListener('pointerenter',()=>{hovering=true;clearTimeout(hideTimer);});
  mount.addEventListener('pointerleave',()=>{hovering=false;if(!locked)hideTimer=setTimeout(hide,240);});
  function schedulePosition(){if(current&&!positionFrame)positionFrame=requestAnimationFrame(()=>{positionFrame=0;position();});}
  addEventListener('scroll',schedulePosition,{capture:true,passive:true});addEventListener('resize',schedulePosition);
  document.addEventListener('keydown',e=>{if(e.key==='Escape'){locked=false;panel.hidden=true;requestID++;hide();}});
  document.addEventListener('fullscreenchange',()=>{
    const full=document.fullscreenElement;
    // A replaced <video> cannot paint children; use the toolbar popup in native video fullscreen.
    const parent=full&&full.tagName!=='VIDEO'?full:document.documentElement;
    parent.append(mount);position();
  });
  async function inspect(refresh=false) {
    if(!current)return;
    locked=true;panel.hidden=false;header('Kaliteler aranıyor…');append('p','Bu işlem biraz sürebilir.','muted');
    const seq=++requestID;
    const src=current.currentSrc||current.src;
    const page=location.href;
    const target=SadeTarget.selected(current,page);
    const tracks=[...current.querySelectorAll('track[kind="subtitles"],track[kind="captions"],track:not([kind])')].map(t=>({url:t.src,lang:t.srclang,label:t.label}));
    try {
      let result=await send({action:'analyze',url:target.url,page,media:src,mediaKey:target.mediaKey,videoCount:videos().length,userAgent:navigator.userAgent,tracks,refresh,title:document.title});
      if(seq!==requestID)return;
      if(!result?.ok){
        failed(result);
        return;
      }
      render(result);
      function failed(error){
        header('Video alınamadı');append('p',error?.error||'Tekrar dene.','error');
        const retry=append('button','Videoyu yeniden tara','option');retry.onclick=()=>inspect(true);
        if(result?.candidates?.length){
          append('p','Oynatıcıda bulunan alternatif kaynaklar:','muted');
          result.candidates.forEach(c=>{const b=append('button',c.label,'option');b.onclick=async()=>{
            header('Kaynak çözümleniyor…');
            const r=await send({action:'probe',url:c.url,referrer:page,headers:c.headers,tracks,title:document.title});
            if(seq!==requestID)return;
            if(r?.ok)render(r);else failed(r);
          };});
        }
      }
      function render(result){
      header(result.title);
      let audioHeading=false;
      result.options.forEach((o,index)=>{
        if(o.kind==='audio'&&!audioHeading){audioHeading=true;append('div','Yalnızca ses','group');}
        const b=append('button','','option');
        const left=document.createElement('strong');left.textContent=o.label;
        const size=!o.size?'':o.size>=1073741824?(o.size/1073741824).toFixed(1)+' GB':Math.max(1,Math.round(o.size/1048576))+' MB';
        const right=document.createElement('span');right.className='muted';right.textContent=(o.silent?'Sessiz · ':'')+o.ext.toUpperCase()+(size?' · ~'+size:'');b.append(left,right);
        b.onclick=async()=>{
          panel.querySelectorAll('.option').forEach(e=>e.disabled=true);
          const r=await send({action:'download',token:result.token,index});
          if(seq!==requestID)return;
          if(!r?.ok){failed(r);return;}
          header('İndirme başladı ✓');append('p','Dosya masaüstüne kaydediliyor. İlerlemeyi araç çubuğundaki Sade Video simgesinden takip edebilirsin.','message');
          SadeSubtitles(panel,result,send);
        };
      });
      SadeSubtitles(panel,result,send);
      append('div','↓ Masaüstüne kaydedilir · Diğer bulunan dosyalar araç çubuğundaki Sade Video simgesinde','foot');
      }
    }catch(e){if(seq!==requestID)return;header('Video alınamadı');append('p',e.message,'error');}
  }
  chrome.runtime.onMessage.addListener((m,sender,reply)=>{
    if(m?.action!=='selected_video')return;
    const list=videos();
    const v=current?.isConnected?current:list.find(v=>{const r=v.getBoundingClientRect();return !v.paused&&r.bottom>0&&r.top<innerHeight;});
    if(!v){reply(null);return;}
    const t=SadeTarget.selected(v,location.href);
    reply({...t,media:v.currentSrc||v.src,page:location.href,videoCount:list.length});
  });
  trigger.addEventListener('click',e=>{if(e.isTrusted)inspect();});
})();
