importScripts('target.js');
const HOST = 'com.sadevideo.downloader';
function native(message) {
  return new Promise(resolve => chrome.runtime.sendNativeMessage(HOST, message, response => {
    const error = chrome.runtime.lastError;
    resolve(error ? {ok:false,code:'native',error:'Mac yardımcısına bağlanılamadı. Yeni Kur.command dosyasını çalıştır, ardından Brave’i yeniden başlat.'} : response);
  }));
}
const pending = new Map();
const queues = new Map();
const filter = {urls:['http://*/*','https://*/*'],types:['media','xmlhttprequest','other','object']};
function isSegment(value) {
  const u=new URL(value);
  return /\.(m4s|ts|aac)(?:[?#]|$)|\/(?:segment|segments|chunk|chunks)\//i.test(value) ||
    /(?:^|\/)(?:segment[-_]\d+|init(?:[-_.]|$))/i.test(u.pathname) || /\/range\//i.test(u.pathname) || u.searchParams.has('range') ||
    u.searchParams.has('bytestart') || u.searchParams.has('byteend') ||
    /(?:^|\/)[^/]*(?:seg|frag|fileSequence|chunk)[-_]?\d+[^/]*\.(?:vtt|webvtt|mp4|m4a|m4v)$/i.test(u.pathname);
}
// YouTube streams are resolved from the page; their raw player requests are only fragments.
const FRAGMENT_HOSTS=/(?:^|\.)googlevideo\.com$/i;
const EXT={hls:/\.m3u8$/i,dash:/\.mpd$/i,video:/\.(?:mp4|m4v|webm|mov|mkv|flv|3gp|ogv|avi|wmv)$/i,audio:/\.(?:mp3|m4a|ogg|oga|opus|wav|flac|weba)$/i,subtitle:/\.(?:vtt|webvtt|srt|ttml|dfxp|ass|ssa)$/i};
function mediaKind(value,type='') {
  let path;try{path=new URL(value).pathname;}catch{return null;}
  if(/mpegurl/i.test(type)||EXT.hls.test(path))return 'hls';
  if(/dash\+xml/i.test(type)||EXT.dash.test(path))return 'dash';
  if(/^text\/vtt|x-subrip|ttml\+xml/i.test(type)||EXT.subtitle.test(path))return 'subtitle';
  if(/^audio\//i.test(type)&&!/mpegurl/i.test(type)||EXT.audio.test(path))return 'audio';
  if(/^video\//i.test(type)&&!/mp2t/i.test(type)||EXT.video.test(path))return 'video';
  return null;
}
function responseSize(d) {
  const header=name=>(d.responseHeaders||[]).find(h=>h.name.toLowerCase()===name)?.value||'';
  const total=header('content-range').match(/\/(\d+)\s*$/);
  if(total)return Number(total[1]);
  const length=Number(header('content-length'));
  return d.statusCode===200&&length>0?length:0;
}
function audioSource(value) {
  const path=new URL(value).pathname, name=path.split('/').pop();
  // X/Twitter audio playlists live under /pl/mp4a/<bitrate>/ with random file names.
  return /^(?:audio|sound)(?:[-_.]|$)/i.test(name)||/\.(?:m4a|aac|mp3|opus)$/i.test(name)||/\/(?:mp4a|audio)\//i.test(path);
}
function hasVideo(result) {return !result?.options?.length||result.options.some(o=>o.kind!=='audio');}
function masterSource(value) {
  return /^(?:master|multivariant)(?:[-_.].*)?\.m3u8$/i.test(new URL(value).pathname.split('/').pop());
}
function hlsSource(c){return c.kind==='hls'||/\.m3u8(?:[?#]|$)/i.test(c.url);}
const probeCache=new Map(), inFlight=new Map(), manifestCache=new Map(), manifestFlights=new Map();
function errorRank(r){return ({native:100,drm:95,rate_limit:90,forbidden:80,login:80,verification:80,expired:70,audio_only:60,timeout:50,extractor:30,unsupported:10})[r?.code]||20;}
async function cookiesFor(urls) {
  if(!chrome.cookies?.getAll)return [];
  const found=new Map();
  for(const u of new Set(urls.filter(x=>typeof x==='string'&&/^https?:\/\//i.test(x)))){
    try{for(const c of await chrome.cookies.getAll({url:u}))found.set(c.domain+'\t'+c.path+'\t'+c.name,{name:c.name,value:c.value,domain:c.domain,path:c.path,secure:c.secure,httpOnly:c.httpOnly,hostOnly:c.hostOnly,expirationDate:c.expirationDate});}catch{}
  }
  return [...found.values()].slice(0,400);
}
// The helper uses these only when a request without cookies is refused (login, 403, verification).
async function withCookies(request) {
  const cookies=await cookiesFor([request.url,request.referrer,request.headers?.referer]);
  return cookies.length?{...request,cookies}:request;
}
async function cachedProbe(message,refresh=message.refresh===true){
  const {refresh:ignored,cookies:alsoIgnored,...request}=message;
  const k=JSON.stringify(request), entry=probeCache.get(k);
  if(!refresh&&entry&&Date.now()-entry.time<60000)return entry.result;
  if(inFlight.has(k))return inFlight.get(k);
  const task=withCookies(request).then(native).then(result=>{
    if(result?.ok){
      probeCache.set(k,{time:Date.now(),result});
      if(probeCache.size>24)probeCache.delete(probeCache.keys().next().value);
    }
    return result;
  }).finally(()=>inFlight.delete(k));
  inFlight.set(k,task);return task;
}
async function linkedMasters(all,m){
  if(m.mediaKey)return [];
  const lists=all.filter(c=>hlsSource(c)&&!audioSource(c.url));
  const named=lists.filter(c=>masterSource(c.url));
  // A known master needs one small request; inspect unnamed lists only if necessary.
  const possible=(named.length?named:lists).slice(0,3);
  const outcomes=await Promise.allSettled(possible.map(async c=>{
    const key=JSON.stringify([c.url,c.headers,m.page||m.url]), previous=manifestCache.get(key);
    let result;
    if(!m.refresh&&previous&&Date.now()-previous.time<60000)result=previous.result;
    else{
      if(!manifestFlights.has(key))manifestFlights.set(key,native({action:'inspect_hls',url:c.url,headers:c.headers,referrer:m.page||m.url}).finally(()=>manifestFlights.delete(key)));
      result=await manifestFlights.get(key);
      if(result?.ok){manifestCache.set(key,{time:Date.now(),result});if(manifestCache.size>32)manifestCache.delete(manifestCache.keys().next().value);}
    }
    return {c,result};
  }));
  const accepted=[];
  for(const item of outcomes){
    if(item.status!=='fulfilled'||!item.value.result?.ok||!item.value.result.master)continue;
    const {c,result}=item.value;
    const related=new Set([...result.videos,...result.audio,...result.subtitles,c.url]);
    const other=all.filter(x=>x.url!==c.url);
    // Real manifest references establish the relationship across different directories.
    const exact=related.has(m.media);
    const complete=other.length>0&&other.every(x=>related.has(x.url))&&other.some(x=>result.videos.includes(x.url));
    const only=all.length===1&&m.videoCount===1;
    if(exact||complete||only)accepted.push(c);
  }
  return accepted.length===1?accepted:[];
}
async function dispatch(message,sender){
  if(message.action==='analyze')return analyze(message,sender);
  if(message.action==='probe')return cachedProbe(message);
  if(message.action==='media_list')return mediaList(message.tabId);
  if(message.action==='subtitle_file')return native(await withCookies(message));
  return native(message);
}
function fileName(value) {
  let name='';try{name=decodeURIComponent(new URL(value).pathname.split('/').pop());}catch{}
  return name.slice(0,80)||new URL(value).hostname;
}
const kindOrder={video:0,hls:1,dash:2,audio:3,subtitle:4};
async function mediaList(tab) {
  if(!Number.isInteger(tab))return {ok:true,items:[]};
  if(queues.has(key(tab)))await queues.get(key(tab)).catch(()=>{});
  const stored=await chrome.storage.session.get(key(tab));
  const items=(stored[key(tab)]||[]).filter(x=>Date.now()-x.time<15*60*1000&&!isSegment(x.url))
    .map(x=>({...x,kind:x.kind||mediaKind(x.url)||'video'}))
    .sort((a,b)=>kindOrder[a.kind]-kindOrder[b.kind]||(b.size||0)-(a.size||0));
  return {ok:true,items:items.map(x=>({url:x.url,kind:x.kind,size:x.size||0,headers:x.headers,host:new URL(x.url).hostname,
    name:fileName(x.url),master:masterSource(x.url),audio:x.kind==='hls'&&audioSource(x.url)}))};
}
function updateBadge(tab,list) {
  const count=list.filter(x=>!isSegment(x.url)).length;
  chrome.action?.setBadgeBackgroundColor?.({tabId:tab,color:'#194e48'}).catch?.(()=>{});
  chrome.action?.setBadgeText?.({tabId:tab,text:count?String(Math.min(count,99)):''}).catch?.(()=>{});
}
function candidateLabel(c,index) {
  const u=new URL(c.url);
  const type=masterSource(c.url)?'Ana kalite listesi':hlsSource(c)?'HLS kalite listesi':c.kind==='dash'||/mpd/i.test(c.url)?'DASH kalite listesi':'Video dosyası';
  let name=u.pathname.split('/').pop()||'kaynak';try{name=decodeURIComponent(name);}catch{}
  name=name.slice(0,65);
  return (index+1)+'. '+type+' · '+u.hostname+' · '+name;
}
function key(tab) {return 'media_'+tab;}
function saveCandidate(d, headers, kind, size=0) {
  const k=key(d.tabId);
  const task=(queues.get(k)||Promise.resolve()).catch(()=>{}).then(async()=>{
    const stored=await chrome.storage.session.get(k);
    const previous=(stored[k]||[]).filter(x=>Date.now()-x.time<15*60*1000&&x.url!==d.url);
    previous.unshift({url:d.url,frameId:d.frameId,documentId:d.documentId,kind,headers,size,time:Date.now()});
    const list=previous.slice(0,64);
    await chrome.storage.session.set({[k]:list});
    updateBadge(d.tabId,list);
  });
  queues.set(k,task);task.finally(()=>{if(queues.get(k)===task)queues.delete(k);}).catch(()=>{});
}
chrome.webRequest.onBeforeSendHeaders.addListener(d=>{
  if(d.tabId<0)return;
  const headers={};
  for(const h of d.requestHeaders||[])if(['user-agent','referer','origin'].includes(h.name.toLowerCase())&&h.value)headers[h.name.toLowerCase()]=h.value;
  // Cookie / Authorization values are never retained or sent to the helper.
  pending.set(d.requestId,{headers,time:Date.now()});
  if(pending.size>500)for(const [id,p] of pending)if(Date.now()-p.time>30000)pending.delete(id);
},filter,['requestHeaders','extraHeaders']);
chrome.webRequest.onHeadersReceived.addListener(d=>{
  if(d.tabId<0||d.statusCode<200||(d.statusCode>=300&&d.statusCode!==304))return;
  const type=(d.responseHeaders||[]).find(h=>h.name.toLowerCase()==='content-type')?.value||'';
  // Segments are excluded: downloading a segment as though it were a video is misleading.
  if(isSegment(d.url)||FRAGMENT_HOSTS.test(new URL(d.url).hostname))return;
  const kind=mediaKind(d.url,type);
  if(!kind)return;
  const size=responseSize(d);
  if(['video','audio'].includes(kind)){
    // Partial XHR responses are MSE chunks; tiny files are UI sounds or previews.
    if(d.type==='xmlhttprequest'&&d.statusCode===206)return;
    if(size&&size<(kind==='audio'?100000:50000))return;
  }
  const p=pending.get(d.requestId);saveCandidate(d,p?.headers||{},kind,size);
},filter,['responseHeaders']);
for(const event of [chrome.webRequest.onCompleted,chrome.webRequest.onErrorOccurred])event.addListener(d=>pending.delete(d.requestId),filter);
chrome.tabs.onRemoved.addListener(id=>chrome.storage.session.remove(key(id)));
chrome.tabs.onUpdated.addListener((id,change)=>{if(change.status==='loading'){chrome.storage.session.remove(key(id));updateBadge(id,[]);}});
async function analyze(m,sender){
  const tab=sender.tab?.id??m.tabId;
  if(Number.isInteger(tab)&&queues.has(key(tab)))await queues.get(key(tab)).catch(()=>{});
  const stored=Number.isInteger(tab)?await chrome.storage.session.get(key(tab)):{};
  const captured=(stored[key(tab)]||[]).filter(x=>Date.now()-x.time<15*60*1000&&(sender.tab?x.frameId===sender.frameId:true)&&(!sender.documentId||!x.documentId||sender.documentId===x.documentId)&&!isSegment(x.url));
  const all=captured.filter(x=>!['audio','subtitle'].includes(x.kind));
  // Subtitle files seen on the network are offered next to the extractor's own subtitles.
  const tracks=[...(m.tracks||[]),...captured.filter(x=>x.kind==='subtitle').slice(0,20).map(x=>({url:x.url,lang:'',label:'Ağdan · '+fileName(x.url)}))];
  const page=m.page||m.url;
  const isX=SadeTarget.isX(page);
  const identity=typeof m.mediaKey==='string'?m.mediaKey:SadeTarget.mediaKey(m.media);
  const matched=identity?all.filter(c=>SadeTarget.mediaKey(c.url)===identity):[];
  const candidates=(isX?matched:all).filter(c=>!audioSource(c.url));
  const genericMasters=isX?[]:await linkedMasters(all,m);
  const rank=c=>{
    const path=new URL(c.url).pathname;
    if(audioSource(c.url))return 3;
    return /\.(m3u8|mpd)$/i.test(path)?(/\d+x\d+/.test(path)?1:0):2;
  };
  matched.sort((a,b)=>rank(a)-rank(b));
  const post=isX?SadeTarget.postURL(m.url)||SadeTarget.postURL(page):m.url;
  // Strong poster/CDN identity allows automatic fallback without selecting another feed video.
  const preferred=matched.filter(c=>rank(c)<2).slice(0,2).map(c=>c.url);
  // Social sites: the post permalink gives yt-dlp every quality with sound; raw CDN files are often split tracks.
  const social=!isX&&SadeTarget.isSocial(page);
  const sourceList=isX?[...preferred,post,m.media,...matched.filter(c=>rank(c)===2).slice(0,2).map(c=>c.url)]:
    social?[m.url,...genericMasters.map(c=>c.url),page,m.media]:[...genericMasters.map(c=>c.url),m.url,page,m.media];
  const sources=[...new Set(sourceList.filter(u=>typeof u==='string'&&/^https?:\/\//i.test(u)&&!audioSource(u)))];
  let last={ok:false,code:'selection',error:'Seçilen videonun bağlantısı henüz bulunamadı. Videoyu oynatıp tekrar dene; gerekirse gönderiyi ayrı sekmede aç.'};
  let soundOnly=null;
  for(const source of sources){
    const observed=all.find(c=>c.url===source);
    const headers=observed?.headers||{'user-agent':m.userAgent||navigator.userAgent};
    const result=await cachedProbe({action:'probe',url:source,referrer:page||source,headers,tracks,title:m.title},m.refresh===true);
    // A <video> was selected: a sound-only answer is kept only if no source yields the picture.
    if(result?.ok&&!hasVideo(result)){soundOnly??=result;continue;}
    if(result?.ok||['native','drm','rate_limit'].includes(result?.code))return result;
    if(last.code==='selection'||errorRank(result)>errorRank(last))last=result;
  }
  if(soundOnly)return soundOnly;
  const remaining=candidates.filter(c=>!sources.includes(c.url)).sort((a,b)=>Number(masterSource(b.url))-Number(masterSource(a.url)));
  return {...last,candidates:remaining.map((c,index)=>({url:c.url,headers:c.headers,label:candidateLabel(c,index)}))};
}
chrome.runtime.onMessage.addListener((message,sender,reply)=>{
  if(sender.id!==chrome.runtime.id||!message)return;
  const allowed=['ping','probe','download','subtitle','jobs','cancel','reveal','analyze','clear_history','pause','resume','inspect_hls','media_list','subtitle_file'];
  if(!allowed.includes(message.action))return;
  dispatch(message,sender).then(reply).catch(()=>reply({ok:false,error:'İşlem başarısız. Sayfayı yenileyip yeniden dene.'}));
  return true;
});
