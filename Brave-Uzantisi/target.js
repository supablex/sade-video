// Match a selected HTML video to its post and CDN media identity.
(() => {
  function isX(value) {
    try{return /^(?:www\.|mobile\.)?(?:x|twitter)\.com$/.test(new URL(value).hostname);}catch{return false;}
  }
  function postURL(value) {
    try{
      const u=new URL(value);
      if(!isX(value))return null;
      const m=u.pathname.match(/^\/(?:[^/]+|i\/web)\/status\/(\d+)(?:\/video\/(\d+))?\/?$/);
      return m?'https://x.com/i/status/'+m[1]+(m[2]?'/video/'+m[2]:''):null;
    }catch{return null;}
  }
  function mediaKey(value) {
    try{
      const u=new URL(value);
      if(!['video.twimg.com','pbs.twimg.com'].includes(u.hostname))return null;
      const m=u.pathname.match(/\/(ext_tw_video|amplify_video|tweet_video)(?:_thumb)?\/([^/]+)/);
      return m?m[1]+':'+m[2].replace(/\.(?:jpe?g|png|webp|mp4|m3u8)$/i,''):null;
    }catch{return null;}
  }
  // Permalinks yt-dlp resolves to a complete video (picture + sound) on feed-style sites.
  const SOCIAL=[
    [/(?:^|\.)instagram\.com$/,/^\/(?:[\w.]+\/)?(?:p|reels?|tv)\/[\w-]+\/?$/],
    [/(?:^|\.)tiktok\.com$/,/^\/@[^/]*\/(?:video|photo)\/\d+\/?$/],
    [/(?:^|\.)facebook\.com$|^fb\.watch$/,/^\/(?:[^/]+\/videos\/(?:[^/]+\/)?\d+|reel\/\d+|watch\/?|share\/[vr]\/\w+)\/?$/],
    [/(?:^|\.)reddit\.com$/,/^\/r\/[^/]+\/comments\/\w+/],
    [/(?:^|\.)threads\.(?:net|com)$/,/^\/@[^/]+\/post\/[\w-]+\/?$/],
    [/^bsky\.app$/,/^\/profile\/[^/]+\/post\/\w+\/?$/],
    [/(?:^|\.)linkedin\.com$/,/^\/(?:feed\/update|posts)\/[^/]+/],
    [/(?:^|\.)vk\.com$/,/^\/(?:video|clip)-?\d+_\d+/],
    [/(?:^|\.)pinterest\.[a-z.]+$/,/^\/pin\/\d+\/?$/],
    [/(?:^|\.)dailymotion\.com$/,/^\/video\/\w+/],
    [/(?:^|\.)twitch\.tv$/,/^\/(?:videos\/\d+|[^/]+\/clip\/[\w-]+)/]
  ];
  function socialRule(value) {
    try{const h=new URL(value).hostname.replace(/^(?:www|m|mobile)\./,'');return SOCIAL.find(([host])=>host.test(h))||null;}catch{return null;}
  }
  function isSocial(value) {return !!socialRule(value);}
  function socialPost(value) {
    const rule=socialRule(value);
    try{
      const u=new URL(value);
      if(!rule||!rule[1].test(u.pathname))return null;
      if(/facebook\.com$/.test(u.hostname)&&/^\/watch\/?$/.test(u.pathname)&&!u.searchParams.get('v'))return null;
      return u.origin+u.pathname+(u.searchParams.get('v')?'?v='+encodeURIComponent(u.searchParams.get('v')):'');
    }catch{return null;}
  }
  function socialSelected(video,page) {
    const own=socialPost(page);
    // A feed reel on /reels/ or an opened TikTok video already names the playing post.
    let parent=video.parentElement;
    for(let depth=0;parent&&depth<18;depth++,parent=parent.parentElement){
      const tiktok=/tiktok\.com$/.test(location.hostname)&&(parent.id||'').match(/(?:^|-)(\d{15,21})$/);
      if(tiktok)return 'https://www.tiktok.com/@/video/'+tiktok[1];
      const links=[...new Set([...parent.querySelectorAll('a[href]')].map(a=>socialPost(a.href)).filter(Boolean))];
      if(links.length===1)return links[0];
      if(links.length>1)break;
      if(parent.tagName==='ARTICLE')break;
    }
    return own||page;
  }
  function selected(video,page) {
    const result={url:page,mediaKey:mediaKey(video.currentSrc||video.src)||mediaKey(video.poster),isFeed:false};
    if(!isX(page)){
      if(isSocial(page))result.url=socialSelected(video,page);
      return result;
    }
    // Walk from the player outwards, avoiding unrelated tweets in the feed.
    let parent=video.parentElement;
    for(let depth=0;parent&&depth<18;depth++,parent=parent.parentElement){
      const links=[...parent.querySelectorAll('a[href]')];
      const explicit=[...new Set(links.map(a=>postURL(a.href)).filter(u=>u&&/\/video\//.test(u)))];
      if(explicit.length===1){result.url=explicit[0];return result;}
      const timed=[...new Set(links.filter(a=>a.querySelector('time')).map(a=>postURL(a.href)).filter(Boolean))];
      if(timed.length===1){result.url=timed[0];return result;}
      const all=[...new Set(links.map(a=>postURL(a.href)).filter(Boolean))];
      if(all.length===1){result.url=all[0];return result;}
      if(parent.tagName==='ARTICLE')break;
    }
    result.url=postURL(page)||null;
    result.isFeed=!result.url;
    return result;
  }
  globalThis.SadeTarget={isX,postURL,mediaKey,selected,isSocial,socialPost};
})();
