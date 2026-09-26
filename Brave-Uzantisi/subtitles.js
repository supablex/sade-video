// Shared UI used in the video overlay and the toolbar popup.
globalThis.SadeSubtitles = function(container,result,send,notify) {
  const items=result.subtitles||[];
  const block=document.createElement('div');block.className='subtitle-block';
  const heading=document.createElement('div');heading.textContent='Altyazılar';heading.className='subtitle-heading';block.append(heading);
  if(!items.length){const p=document.createElement('p');p.className='muted';p.textContent='Bu kaynakta altyazı bulunamadı.';block.append(p);container.append(block);return;}
  const select=document.createElement('select');select.ariaLabel='Altyazı dili';
  items.forEach((item,index)=>{const o=document.createElement('option');o.value=index;o.textContent=item.label;select.append(o);});
  const preferred=items.findIndex(s=>s.lang==='tr'&&!s.automatic);if(preferred>=0)select.value=preferred;
  const button=document.createElement('button');button.textContent='↓ Altyazıyı indir';button.className='subtitle-download';
  const status=document.createElement('div');status.className='muted';status.setAttribute('role','status');
  button.onclick=async()=>{
    button.disabled=true;status.textContent='Altyazı hazırlanıyor…';
    try{const r=await send({action:'subtitle',token:result.token,index:Number(select.value)});if(!r?.ok)throw new Error(r?.error||'Başlatılamadı.');status.textContent='Altyazı indirmesi başladı. İlerleme uzantı simgesinde.';if(notify)notify();}
    catch(e){status.textContent=e.message;}finally{button.disabled=false;}
  };
  block.append(select,button,status);container.append(block);
};
