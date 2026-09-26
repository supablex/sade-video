const vm=require('node:vm');
const fs=require('node:fs');
const assert=require('node:assert/strict');
function event(){return {listeners:[],addListener(fn){this.listeners.push(fn)}};}
const data={},requests=[],responses=[],graphs=new Map();
const chrome={
 runtime:{id:'test',lastError:null,onMessage:event(),sendNativeMessage(host,m,cb){requests.push(m);cb((m.action==='inspect_hls'?graphs.get(m.url):responses.shift())||{ok:false,code:'unsupported',error:'unsupported'});}},
 storage:{local:{async get(){throw new Error('Old speed preference must never be read');}},session:{async get(k){return {[k]:data[k]};},async set(x){Object.assign(data,x);},async remove(k){delete data[k];}}},
 tabs:{onRemoved:event(),onUpdated:event()},
 cookies:{async getAll({url}){return url.includes('site.test')?[{name:'sid',value:'v',domain:'.site.test',path:'/',secure:true,httpOnly:true,hostOnly:false,session:true}]:[];}},
 webRequest:{onBeforeSendHeaders:event(),onHeadersReceived:event(),onCompleted:event(),onErrorOccurred:event()}
};
const context={chrome,navigator:{userAgent:'Test Brave'},URL,Map,Set,Promise,Date,console};
vm.createContext(context);context.importScripts=file=>vm.runInContext(fs.readFileSync(__dirname+'/../Brave-Uzantisi/'+file,'utf8'),context);vm.runInContext(fs.readFileSync(__dirname+'/../Brave-Uzantisi/background.js','utf8'),context);
const flush=()=>new Promise(r=>setImmediate(r));
const send=(m,sender={id:'test',tab:{id:1},frameId:0})=>new Promise(r=>chrome.runtime.onMessage.listeners[0](m,sender,r));
const clearCache=()=>vm.runInContext('probeCache.clear();manifestCache.clear()',context);
(async()=>{
 const d={tabId:1,frameId:0,requestId:'a',url:'https://cdn.test/video.mp4',statusCode:200};
 chrome.webRequest.onBeforeSendHeaders.listeners[0]({...d,requestHeaders:[{name:'Cookie',value:'secret'},{name:'Authorization',value:'secret'},{name:'Referer',value:'https://site.test/video'},{name:'User-Agent',value:'Brave'}]});
 chrome.webRequest.onHeadersReceived.listeners[0]({...d,responseHeaders:[{name:'Content-Type',value:'video/mp4'}]});
 await flush();
 assert.equal(data.media_1.length,1);
 assert.equal(data.media_1[0].headers.cookie,undefined);
 assert.equal(data.media_1[0].headers.authorization,undefined);
 responses.push({ok:false,code:'forbidden',error:'403'},{ok:true,token:'ok',options:[]});
 const r=await send({action:'analyze',url:'https://site.test/video',page:'https://site.test/video',media:d.url});
 assert.equal(r.ok,true);
 assert.equal(requests.at(-1).headers.referer,'https://site.test/video');
 assert.equal(requests.at(-1).url,d.url);
 responses.push({ok:false,code:'forbidden',error:'403'});
 const fallback=await send({action:'analyze',url:'https://site.test/video'});
 assert.equal(fallback.candidates.length,1);
 responses.push({ok:false,code:'forbidden',error:'403'});
 const otherFrame=await send({action:'analyze',url:'https://site.test/video'},{id:'test',tab:{id:1},frameId:4});
 assert.equal(otherFrame.candidates.length,0);
 const previous=data.media_1.length;
 chrome.webRequest.onHeadersReceived.listeners[0]({...d,url:'https://cdn.test/frag.m4s',responseHeaders:[{name:'Content-Type',value:'video/mp4'}]});
 await flush();assert.equal(data.media_1.length,previous);
 data.media_1=[
   {url:'https://video.twimg.com/ext_tw_video/222/pu/pl/other.m3u8',frameId:0,time:Date.now(),headers:{}},
   {url:'https://video.twimg.com/ext_tw_video/111/pu/pl/master.m3u8',frameId:0,time:Date.now(),headers:{}},
   {url:'https://video.twimg.com/ext_tw_video/333/pu/vid/video.mp4',frameId:0,time:Date.now(),headers:{}}
 ];
 responses.push({ok:true,token:'selected',options:[]});
 const before=requests.length;
 const selected=await send({action:'analyze',url:'https://x.com/i/status/555',page:'https://x.com/home',media:'blob:https://x.com/abc',mediaKey:'ext_tw_video:111'});
 assert.equal(selected.token,'selected');
 assert.equal(requests[before].url,'https://video.twimg.com/ext_tw_video/111/pu/pl/master.m3u8');
 assert.equal(requests.length,before+1);
 const start=requests.length;
 const feed=await send({action:'analyze',url:'https://x.com/home',page:'https://x.com/home',media:'blob:https://x.com/abc'});
 assert.equal(requests.length,start);
 assert.equal(feed.candidates.length,0);
 responses.push({ok:true,token:'tweet',options:[]});
 await send({action:'analyze',url:'https://twitter.com/person/status/987?ignored=1',page:'https://x.com/home'});
 assert.equal(requests.at(-1).url,'https://x.com/i/status/987');
 const sourceRows=['1080.m3u8','audio-tur-1.m3u8','360.m3u8','master.m3u8'].map(name=>({url:'https://vs21.photostack.net/clip/abc/'+name,frameId:0,time:Date.now(),headers:{referer:'https://site.test/player'}}));
 data.media_1=sourceRows;
 const masterURL=sourceRows[3].url;
 graphs.set(masterURL,{ok:true,master:true,videos:[sourceRows[0].url,sourceRows[2].url],audio:[sourceRows[1].url],subtitles:[]});
 responses.push({ok:true,token:'master',options:[]});
 const masterStart=requests.length;
 const automatic=await send({action:'analyze',url:'https://site.test/player',page:'https://site.test/player',media:'blob:https://site.test/abc',videoCount:1});
 assert.equal(automatic.token,'master');
 assert.equal(requests.length,masterStart+2);
 assert.equal(requests.at(-1).url,'https://vs21.photostack.net/clip/abc/master.m3u8');
 // Hidden extra players do not prevent selection when the manifest proves the relationship.
 const twoPlayers=await send({action:'analyze',url:'https://site.test/player',page:'https://site.test/player',videoCount:2});
 assert.equal(twoPlayers.token,'master');
 // Without a manifest proof, multiple players require a choice.
 clearCache();graphs.clear();
 responses.push({ok:false,code:'unsupported',error:'unsupported'});
 const multiple=await send({action:'analyze',url:'https://site.test/player',page:'https://site.test/player',videoCount:2});
 assert.equal(multiple.candidates.length,3);
 assert(multiple.candidates[0].url.endsWith('/master.m3u8'));
 assert(!multiple.candidates.some(x=>x.url.includes('audio-tur')));
 // Same hostname is insufficient to associate two separate video directories.
 data.media_1=[...sourceRows,{url:'https://vs21.photostack.net/clip/other/720.m3u8',frameId:0,time:Date.now(),headers:{}}];
 responses.push({ok:false,code:'unsupported',error:'unsupported'});
 const count=requests.length;
 await send({action:'analyze',url:'https://site.test/player',page:'https://site.test/player',videoCount:1});
 assert.equal(requests.slice(count).find(x=>x.action==='probe').url,'https://site.test/player');
 // Relative paths can lead to distinct directories. Actual references, not hostname, link them.
 clearCache();
 const nested=['https://media.test/hls/master.m3u8','https://media.test/video/1080.m3u8','https://media.test/video/360.m3u8','https://media.test/audio/audio-tur-1.m3u8'];
 data.media_1=nested.map(url=>({url,frameId:0,documentId:'active',time:Date.now(),headers:{referer:'https://embed.test/watch',origin:'https://embed.test'}}));
 graphs.set(nested[0],{ok:true,master:true,videos:nested.slice(1,3),audio:[nested[3]],subtitles:[]});
 responses.push({ok:true,token:'nested',options:[]});
 const related=await send({action:'analyze',url:'https://site.test/nested',page:'https://site.test/nested',videoCount:2},{id:'test',tab:{id:1},frameId:0,documentId:'active'});
 assert.equal(related.token,'nested');
 assert.equal(requests.at(-1).headers.referer,'https://embed.test/watch');
 assert.equal(requests.at(-1).headers.origin,'https://embed.test');
 // An unrelated clip from the same origin makes blob selection ambiguous.
 data.media_1.push({url:'https://media.test/ad/720.m3u8',frameId:0,time:Date.now(),headers:{}});
 responses.push({ok:false,code:'unsupported',error:'unsupported'});
 const ambiguous=await send({action:'analyze',url:'https://site.test/ambiguous',videoCount:2});
 assert.equal(ambiguous.candidates.length,4);
 assert(!ambiguous.candidates.some(x=>x.url===nested[3]));
 // A currentSrc referencing a child is sufficient even when an unrelated clip was captured.
 responses.push({ok:true,token:'exact',options:[]});
 const exact=await send({action:'analyze',url:'https://site.test/exact',media:nested[1],videoCount:2});
 assert.equal(exact.token,'exact');
 // A failed master request must not be masked by a subsequent unsupported HTML page.
 clearCache();data.media_1=data.media_1.slice(0,4);
 responses.push({ok:false,code:'forbidden',error:'403'},{ok:false,code:'unsupported',error:'unsupported'});
 const meaningful=await send({action:'analyze',url:'https://site.test/refused',videoCount:2});
 assert.equal(meaningful.code,'forbidden');
 // Concurrent clicks share one probe; successes cache briefly, failures remain retryable.
 clearCache();const cacheStart=requests.length;
 responses.push({ok:true,token:'cached',options:[]});
 const message={action:'probe',url:'https://media.test/cached.mp4'};
 const cached=await Promise.all([send(message),send(message)]);
 assert.equal(cached[0].token,'cached');assert.equal(cached[1].token,'cached');
 await send(message);assert.equal(requests.length,cacheStart+1);
 responses.push({ok:true,token:'refreshed',options:[]});
 assert.equal((await send({...message,refresh:true})).token,'refreshed');
 assert.equal((await send(message)).token,'refreshed');
 responses.push({ok:false,code:'expired'},{ok:true,token:'retry',options:[]});
 await send({...message,url:'https://media.test/retry.mp4'});
 assert.equal((await send({...message,url:'https://media.test/retry.mp4'})).token,'retry');
 // Stale iframe documents are excluded, even if their frame number was reused.
 data.media_1=[{url:'https://media.test/stale.mp4',frameId:0,documentId:'old',time:Date.now(),headers:{}}];
 const fresh=await send({action:'analyze',url:'https://site.test/new'},{id:'test',tab:{id:1},frameId:0,documentId:'new'});
 assert.equal(fresh.candidates.length,0);
 // Cache revalidation captures extensionless HLS by content type, including queued writes.
 chrome.webRequest.onHeadersReceived.listeners[0]({...d,requestId:'304',url:'https://media.test/playlist?id=1',statusCode:304,responseHeaders:[{name:'Content-Type',value:'application/vnd.apple.mpegurl'}]});
 const revalidated=await send({action:'analyze',url:'https://site.test/revalidated'});
 assert(revalidated.candidates.some(c=>c.url.includes('/playlist?')&&c.label.includes('HLS')));
 responses.push({ok:true,id:'job'});
 await send({action:'download',token:'test',index:0});
 assert.equal(requests.at(-1).fragments,undefined);
 // IDM-style sniffing: audio, subtitles and file sizes are listed; player fragments and UI sounds are not.
 data.media_2=[];
 const hit=(url,type,extra={})=>chrome.webRequest.onHeadersReceived.listeners[0]({tabId:2,frameId:0,requestId:url,url,statusCode:200,type:'media',responseHeaders:[{name:'Content-Type',value:type},...(extra.headers||[])],...extra});
 hit('https://cdn.test/song.mp3','audio/mpeg',{headers:[{name:'Content-Length',value:'5000000'}]});
 hit('https://cdn.test/click.mp3','audio/mpeg',{headers:[{name:'Content-Length',value:'3000'}]});
 hit('https://cdn.test/subs/en.vtt','text/vtt');
 hit('https://cdn.test/subs/fileSequence12.vtt','text/vtt');
 hit('https://cdn.test/movie','video/mp4',{statusCode:206,headers:[{name:'Content-Range',value:'bytes 0-1/90000000'}]});
 hit('https://cdn.test/mse','video/mp4',{statusCode:206,type:'xmlhttprequest'});
 hit('https://rr1---sn.googlevideo.com/videoplayback?id=1','video/mp4');
 await flush();
 const listed=await send({action:'media_list',tabId:2},{id:'test'});
 assert.equal(JSON.stringify(listed.items.map(x=>[x.kind,x.name,x.size])),JSON.stringify([['video','movie',90000000],['audio','song.mp3',5000000],['subtitle','en.vtt',0]]));
 responses.push({ok:true,token:'subs',options:[]});
 await send({action:'analyze',url:'https://site.test/watch'},{id:'test',tab:{id:2},frameId:0});
 const analyzed=requests.at(-1);
 assert.equal(analyzed.url,'https://site.test/watch');
 assert.equal(JSON.stringify(analyzed.tracks.map(t=>t.url)),JSON.stringify(['https://cdn.test/subs/en.vtt']));
 assert.equal(analyzed.cookies[0].name,'sid');
 responses.push({ok:true,id:'sub'});
 await send({action:'subtitle_file',url:'https://cdn.test/subs/en.vtt',referrer:'https://site.test/watch'},{id:'test'});
 assert.equal(requests.at(-1).cookies.length,1);
 console.log('Sniffing regressions passed: audio, subtitles, sizes, UI-sound/MSE/YouTube fragment filtering, cookies for retries.');
 // X: the audio playlist (/pl/mp4a/) is loaded after the master and must never be chosen as the video.
 clearCache();
 data.media_1=[
   {url:'https://video.twimg.com/amplify_video/555/pl/mp4a/128000/aud.m3u8',frameId:0,time:Date.now(),headers:{},kind:'hls'},
   {url:'https://video.twimg.com/amplify_video/555/pl/avc1/1280x720/vid.m3u8',frameId:0,time:Date.now(),headers:{},kind:'hls'},
   {url:'https://video.twimg.com/amplify_video/555/pl/master.m3u8?tag=16',frameId:0,time:Date.now(),headers:{},kind:'hls'}];
 responses.push({ok:true,token:'xvideo',options:[{kind:'video'},{kind:'audio'}]});
 const xStart=requests.length;
 const xr=await send({action:'analyze',url:'https://x.com/i/status/9',page:'https://x.com/home',media:'blob:https://x.com/q',mediaKey:'amplify_video:555'});
 assert.equal(xr.token,'xvideo');
 assert.equal(requests[xStart].url,'https://video.twimg.com/amplify_video/555/pl/master.m3u8?tag=16');
 // A sound-only answer does not stop the search for the picture.
 clearCache();data.media_1=[];
 responses.push({ok:true,token:'soundonly',options:[{kind:'audio'}]},{ok:true,token:'post',options:[{kind:'video'}]});
 assert.equal((await send({action:'analyze',url:'https://x.com/i/status/10',page:'https://x.com/home',media:'https://video.twimg.com/x.mp4'})).token,'post');
 // Social feeds: the post permalink is tried before the page and raw CDN tracks.
 clearCache();
 responses.push({ok:true,token:'ig',options:[{kind:'video'}]});
 const igStart=requests.length;
 await send({action:'analyze',url:'https://www.instagram.com/p/AbC/',page:'https://www.instagram.com/',media:'blob:https://www.instagram.com/z'});
 assert.equal(requests[igStart].url,'https://www.instagram.com/p/AbC/');
 console.log('Site regressions passed: X audio playlist skipped, sound-only fallback, social permalinks first.');
 console.log('HLS regressions passed: manifest references, nested paths, hidden players, exact children, ambiguous clips, audio filtering, preserved errors, automatic speed without old settings.');
 console.log('Performance regressions passed: shared probes, short cache, retryable failures, 304 capture, document isolation, queued writes.');
 console.log('X regressions passed: selected media only, no unsupported feed request, permalink normalization.');
 console.log('Background regressions passed: capture, header filtering, 403 fallback, frame isolation, segment exclusion.');
})().catch(e=>{console.error(e);process.exitCode=1;});
