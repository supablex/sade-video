import importlib.util
import io
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import shutil
import time
import unittest
from unittest.mock import patch

HOST = Path(__file__).resolve().parents[1] / 'helper/host.py'
FF = str(Path(shutil.which('ffmpeg') or '/usr/bin/ffmpeg').parent)
spec = importlib.util.spec_from_file_location('host', HOST)
host = importlib.util.module_from_spec(spec)
spec.loader.exec_module(host)

class Formats(unittest.TestCase):
    def test_original_turkish_beats_english_dub_and_codec(self):
        result=host.formats({'formats':[
            {'format_id':'137','height':1080,'ext':'mp4','vcodec':'avc1','acodec':'none'},
            {'format_id':'140-0','ext':'m4a','vcodec':'none','acodec':'aac','abr':192,'language':'en','language_preference':5,'format_note':'English (dubbed) (default)'},
            {'format_id':'251-1','ext':'webm','vcodec':'none','acodec':'opus','abr':96,'language':'tr','language_preference':10,'format_note':'Turkish (original)'}]})
        self.assertEqual(result[0]['selector'],'137+251-1[language=tr]')
        self.assertTrue(result[0]['original_audio']);self.assertEqual(result[0]['audio_language'],'tr')
    def test_original_english_is_kept(self):
        result=host.formats({'formats':[
            {'format_id':'v','height':720,'vcodec':'h264','acodec':'none'},
            {'format_id':'dub','vcodec':'none','acodec':'aac','ext':'m4a','language':'tr','abr':192,'language_preference':5},
            {'format_id':'original','vcodec':'none','acodec':'opus','ext':'webm','language':'en','abr':64,'language_preference':10}]})
        self.assertEqual(result[0]['selector'],'v+original[language=en]')
    def test_descriptive_audio_not_preferred(self):
        result=host.formats({'formats':[
            {'format_id':'v','height':720,'vcodec':'h264','acodec':'none'},
            {'format_id':'descriptive','vcodec':'none','acodec':'aac','ext':'m4a','language':'tr-desc','format_note':'Turkish original descriptive','abr':256},
            {'format_id':'regular','vcodec':'none','acodec':'aac','ext':'m4a','language':'tr','format_note':'Turkish original','abr':96}]})
        self.assertEqual(result[0]['selector'],'v+regular[language=tr]')
    def test_video_only_plus_original_preferred_to_dubbed_muxed(self):
        result=host.formats({'formats':[
            {'format_id':'18','height':720,'ext':'mp4','vcodec':'h264','acodec':'aac','language':'en','language_preference':5,'tbr':2000},
            {'format_id':'136','height':720,'ext':'mp4','vcodec':'h264','acodec':'none','tbr':1000},
            {'format_id':'140','ext':'m4a','vcodec':'none','acodec':'aac','language':'tr','language_preference':10}]})
        self.assertEqual(result[0]['selector'],'136+140[language=tr]');self.assertFalse(result[0]['replace_audio'])
    def test_muxed_dub_replaced_when_only_original_audio_is_separate(self):
        result=host.formats({'formats':[
            {'format_id':'18','height':720,'ext':'mp4','vcodec':'h264','acodec':'aac','language':'en','language_preference':5},
            {'format_id':'140','ext':'m4a','vcodec':'none','acodec':'aac','language':'tr','language_preference':10}]})
        self.assertEqual(result[0]['selector'],'18[language=en]+140[language=tr]');self.assertTrue(result[0]['replace_audio'])
    def test_original_muxed_beats_dubbed_audio_pair(self):
        result=host.formats({'formats':[
            {'format_id':'v','height':720,'ext':'mp4','vcodec':'h264','acodec':'none'},
            {'format_id':'dub','ext':'m4a','vcodec':'none','acodec':'aac','language':'en','language_preference':5},
            {'format_id':'orig','height':720,'ext':'webm','vcodec':'vp9','acodec':'opus','language':'tr','language_preference':10}]})
        self.assertEqual(result[0]['selector'],'orig[language=tr]')
    def test_default_audio_does_not_replace_unknown_muxed_track(self):
        result=host.formats({'formats':[
            {'format_id':'18','height':720,'ext':'mp4','vcodec':'h264','acodec':'aac'},
            {'format_id':'default','ext':'m4a','vcodec':'none','acodec':'aac','language':'en','language_preference':5}]})
        self.assertEqual(result[0]['selector'],'18');self.assertFalse(result[0]['replace_audio'])
    def test_audio_merge_and_quality(self):
        result=host.formats({'formats':[
            {'format_id':'137','height':1080,'ext':'mp4','vcodec':'avc1','acodec':'none'},
            {'format_id':'136','height':720,'ext':'mp4','vcodec':'avc1','acodec':'none'},
            {'format_id':'140','ext':'m4a','vcodec':'none','acodec':'aac','abr':128},
            {'format_id':'251','ext':'webm','vcodec':'none','acodec':'opus','abr':160}]})
        self.assertEqual([r['selector'] for r in result],['137+140','136+140','140','140'])
        self.assertEqual([r['kind'] for r in result],['video','video','audio','audio'])
        self.assertFalse(result[0]['silent'])
    def test_audio_only_options_from_muxed_and_separate_sources(self):
        muxed=host.formats({'duration':100,'formats':[{'format_id':'18','height':360,'ext':'mp4','vcodec':'h264','acodec':'aac','tbr':500}]})
        self.assertEqual([(o['kind'],o.get('audio_format'),o['selector']) for o in muxed],[('video',None,'18'),('audio','m4a','18'),('audio','mp3','18')])
        self.assertEqual(muxed[0]['size'],6250000)
        self.assertEqual(muxed[2]['size'],2400000)
        audio=host.formats({'formats':[{'format_id':'a','vcodec':'none','acodec':'mp3','ext':'mp3'}]})
        self.assertEqual([o['audio_format'] for o in audio],['m4a','mp3'])
        self.assertFalse(host.formats({'formats':[{'format_id':'v','height':1080,'vcodec':'h264','acodec':'none'}]})[-1].get('kind')=='audio')
    def test_direct_http_preferred_and_drc_audio_avoided(self):
        result=host.formats({'formats':[
            {'format_id':'312','height':1080,'ext':'mp4','vcodec':'avc1','acodec':'none','protocol':'m3u8_native','tbr':5000},
            {'format_id':'299','height':1080,'ext':'mp4','vcodec':'avc1','acodec':'none','protocol':'https','tbr':4000,'filesize':100},
            {'format_id':'140-drc','ext':'m4a','vcodec':'none','acodec':'aac','abr':128},
            {'format_id':'140','ext':'m4a','vcodec':'none','acodec':'aac','abr':128}]})
        self.assertEqual(result[0]['selector'],'299+140')
    def test_cookie_jar_is_private_and_sanitized(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=host.cookie_file([
                {'name':'sid','value':'abc','domain':'.site.test','path':'/','secure':True,'httpOnly':True,'hostOnly':False,'expirationDate':2000000000.5},
                {'name':'host','value':'1','domain':'www.site.test','path':'/','hostOnly':True},
                {'name':'bad','value':'a\nb','domain':'site.test'},'junk'],Path(tmp)/'c.txt')
            lines=path.read_text().splitlines()
            self.assertEqual(oct(path.stat().st_mode&0o777),'0o600')
            self.assertEqual(lines[1],'#HttpOnly_.site.test\tTRUE\t/\tTRUE\t2000000000\tsid\tabc')
            self.assertEqual(lines[2],'www.site.test\tFALSE\t/\tFALSE\t0\thost\t1')
            self.assertEqual(len(lines),3)
            self.assertIsNone(host.cookie_file([],Path(tmp)/'none.txt'))
    def test_muxed_preferred_to_silent(self):
        result=host.formats({'formats':[
            {'format_id':'a','height':720,'ext':'mp4','vcodec':'avc1','acodec':'none'},
            {'format_id':'b','height':720,'ext':'webm','vcodec':'vp9','acodec':'opus'}]})
        self.assertEqual(result[0]['selector'],'b')
    def test_silent_label(self):
        self.assertTrue(host.formats({'formats':[{'format_id':'v','height':1080,'vcodec':'h264','acodec':'none'}]})[0]['silent'])
    def test_drm_and_live_rejected(self):
        for info in ({'is_live':True},{'formats':[{'has_drm':True}]}):
            with self.assertRaises(ValueError):host.formats(info)
    def test_no_format_injection(self):
        with self.assertRaises(ValueError):host.formats({'formats':[{'format_id':'best;touch /tmp/no','vcodec':'h264'}]})
    def test_url_and_id_validation(self):
        for u in ('file:///etc/passwd','--exec=sh','https://user:pass@example.com/','https://example.com/\n'):
            with self.assertRaises(ValueError):host.url(u)
        with self.assertRaises(ValueError):host.ident('../bad')
    def test_partial_native_reads(self):
        class Partial(io.BytesIO):
            def read(self,n):return super().read(min(n,2))
        self.assertEqual(host.read_exact(Partial(b'abcdef'),6),b'abcdef')
        with self.assertRaises(EOFError):host.read_exact(Partial(b'ab'),3)

class Regression(unittest.TestCase):
    def test_transient_congestion_can_retry_slower(self):
        for error in ('HTTP Error 429','HTTP Error 503','Connection reset by peer','Read timed out'):
            self.assertTrue(host.retry_with_less_parallelism(error))
        for error in ('HTTP Error 403','HTTP Error 404','DRM protected','Requested format is not available','Unable to download fragment: 404'):
            self.assertFalse(host.retry_with_less_parallelism(error))
    def test_hls_relative_paths_and_quoted_attributes(self):
        result=host.parse_hls('''#EXTM3U
#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="a",NAME="Türkçe, Stereo",URI="../audio/tr.m3u8?token=1"
#EXT-X-MEDIA:TYPE=SUBTITLES,GROUP-ID="s",URI="//cdn.test/sub/en.m3u8"
#EXT-X-STREAM-INF:BANDWIDTH=800000,AUDIO="a"
../video/1080.m3u8?token=2
#EXT-X-STREAM-INF:BANDWIDTH=200000,AUDIO="a"
../video/360.m3u8
''','https://cdn.test/lists/master.m3u8?token=parent')
        self.assertTrue(result['master'])
        self.assertEqual(result['videos'],['https://cdn.test/video/1080.m3u8?token=2','https://cdn.test/video/360.m3u8'])
        self.assertEqual(result['audio'],['https://cdn.test/audio/tr.m3u8?token=1'])
        self.assertEqual(result['subtitles'],['https://cdn.test/sub/en.m3u8'])
    def test_hls_segment_list_is_not_master(self):
        result=host.parse_hls('#EXTM3U\n#EXTINF:6,\nsegment1.ts\n#EXT-X-ENDLIST','https://cdn.test/video.m3u8')
        self.assertFalse(result['master']);self.assertEqual(result['videos'],[])
    def test_hls_non_http_uri_rejected(self):
        with self.assertRaises(ValueError):
            host.parse_hls('#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\nfile:///etc/passwd','https://cdn.test/master.m3u8')
    def test_403_is_not_login(self):
        e=host.failure('ERROR: HTTP Error 403: Forbidden. Try cookies.')
        self.assertEqual(e.code,'forbidden')
        self.assertNotEqual(e.code,'login')
    def test_cookie_word_is_not_login(self):
        self.assertEqual(host.failure('Check cookies documentation for details').code,'extractor')
    def test_error_classification(self):
        for raw,code in [('HTTP 429 Too many requests','rate_limit'),('HTTP 404','expired'),('Sign in to confirm your age','login'),('DRM protected','drm'),('Requested format is not available','format_changed')]:
            self.assertEqual(host.failure(raw).code,code)
    def test_request_headers_allowlist(self):
        clean=host.safe_headers({'Cookie':'secret','Authorization':'secret','Origin':'https://site.test','User-Agent':'Brave','Referer':'https://site.test/video','X-Evil':'bad','User-agent':'bad\r\nInjected: value'})
        self.assertEqual(clean,{'origin':'https://site.test','user-agent':'Brave','referer':'https://site.test/video'})
    def test_subtitle_languages_and_tracks(self):
        r=host.subtitles({'subtitles':{'tr':[{'name':'Türkçe'}],'live_chat':[{}],'en,all':[{}]},'automatic_captions':{'en':[{}]}},[{'url':'https://site.test/sub.vtt','lang':'no','label':'Norsk'},{'url':'file:///tmp/test'}])
        self.assertEqual([x['lang'] for x in r],['tr','en','no'])
        self.assertEqual(r[-1]['kind'],'track')

class Integration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture_dir=tempfile.TemporaryDirectory()
        cls.fixture=Path(cls.fixture_dir.name)/'fixture.mp4'
        subprocess.run([FF+'/ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=160x90:rate=10','-f','lavfi','-i','sine=frequency=440','-t','0.6','-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac',str(cls.fixture)],check=True)
    @classmethod
    def tearDownClass(cls):cls.fixture_dir.cleanup()
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        (self.root/'host.py').write_bytes(HOST.read_bytes())
        shutil.copyfile(self.fixture,self.root/'sample.mp4')
        self.fake=self.root/'fake-dlp'
        self.fake.write_text('''#!'''+sys.executable+'''
import json,sys,time,pathlib,shutil
args=sys.argv[1:]
if '--dump-single-json' in args:
 if 'private' in args[-1]:
  if '--cookies' not in args:
   print('ERROR: HTTP Error 403: Forbidden',file=sys.stderr);sys.exit(1)
  assert 'sid' in pathlib.Path(args[args.index('--cookies')+1]).read_text()
 print(json.dumps({'title':'Test Video','formats':[{'format_id':'18','height':720,'ext':'mp4','vcodec':'h264','acodec':'aac'}], 'subtitles':{'tr':[{'ext':'vtt','name':'Türkçe'}]}, 'automatic_captions':{'en':[{'ext':'vtt','name':'English'}]}}))
 sys.exit(0)
if 'private' in args[-1]:
 assert pathlib.Path(args[args.index('--cookies')+1]).is_file()
if '--skip-download' not in args:
 assert args[args.index('--concurrent-fragments')+1] in ('1','4','8')
 pathlib.Path(__file__).with_name('last-fragments.txt').write_text(args[args.index('--concurrent-fragments')+1])
 with pathlib.Path(__file__).with_name('attempts.txt').open('a') as f:f.write(args[args.index('--concurrent-fragments')+1]+'\\n')
out=args[args.index('-o')+1].replace('%(title).140B','Test Video').replace('%(ext)s','mp4')
if '--write-subs' in args or '--write-auto-subs' in args:
 assert '--skip-download' in args and '--convert-subs' in args
 assert args[args.index('--sub-langs')+1] in ('^tr$', '^en$')
 sub=out.rsplit('.',1)[0]+'.tr.srt'
 pathlib.Path(sub).write_text('1\\n00:00:00,000 --> 00:00:01,000\\nMerhaba\\n')
 sys.exit(0)
if 'congested' in args[-1] and args[args.index('--concurrent-fragments')+1]=='8':
 print('ERROR: HTTP Error 503: Service Unavailable',flush=True)
 sys.exit(1)
print('SV_PROGRESS: 25.0%| 1.2MiB/s| 00:03',flush=True)
if 'slow' in args[-1]:
 for i in range(60):
  pathlib.Path(out+'.part').write_text(str(i))
  time.sleep(.05)
 pathlib.Path(out+'.part').unlink()
else:time.sleep(.25)
print('[Merger] Merging formats',flush=True)
if '-x' in args:
 fmt=args[args.index('--audio-format')+1]
 out=out.rsplit('.',1)[0]+'.'+fmt
 import subprocess
 subprocess.run([FFDIR+'/ffmpeg','-v','error','-i',str(pathlib.Path(__file__).parent/'sample.mp4'),'-vn','-c:a','libmp3lame' if fmt=='mp3' else 'copy',out],check=True)
else:shutil.copyfile(pathlib.Path(__file__).parent/'sample.mp4',out)
print('SV_FILE:'+json.dumps(out),flush=True)
'''.replace('FFDIR',repr(FF)))
        self.fake.chmod(0o755)
        (self.root/'config.json').write_text(json.dumps({'yt_dlp':str(self.fake),'ffmpeg_dir':FF,'deno':str(self.fake)}))
        (self.root/'ffmpeg').write_text('#!/bin/sh\nexit 0\n')
        (self.root/'ffmpeg').chmod(0o755)
        self.env={**os.environ,'HOME':str(self.root),'SADE_VIDEO_DATA':str(self.root/'data')}
    def tearDown(self):self.temp.cleanup()
    def call(self,msg):
        payload=json.dumps(msg).encode()
        r=subprocess.run([sys.executable,str(self.root/'host.py')],input=struct.pack('=I',len(payload))+payload,capture_output=True,env=self.env,timeout=10)
        self.assertEqual(r.returncode,0,r.stderr)
        size=struct.unpack('=I',r.stdout[:4])[0]
        self.assertEqual(len(r.stdout)-4,size)
        return json.loads(r.stdout[4:])
    def await_state(self,state):
        until=time.monotonic()+8
        while time.monotonic()<until:
            r=self.call({'action':'jobs'})['jobs']
            if r and r[0]['state']==state:return r[0]
            time.sleep(.1)
        self.fail('State not reached: '+state+' '+str(r))
    def test_native_probe_detached_download_and_file(self):
        self.assertTrue(self.call({'action':'ping'})['ok'])
        p=self.call({'action':'probe','url':'https://example.com/video'})
        self.assertTrue(p['ok']);self.assertNotIn('selector',p['options'][0])
        d=self.call({'action':'download','token':p['token'],'index':0})
        self.assertTrue(d['ok'])
        j=self.await_state('done')
        self.assertEqual(Path(j['file']).parent,self.root/'Desktop')
        streams=json.loads(subprocess.check_output([FF+'/ffprobe','-v','error','-show_entries','stream=codec_type','-of','json',j['file']]))['streams']
        self.assertEqual({s['codec_type'] for s in streams},{'video','audio'})
        self.assertEqual(j['progress'],100)
        self.assertFalse((self.root/'data/requests'/(j['id']+'.json')).exists())
    def test_cancel_running_process(self):
        p=self.call({'action':'probe','url':'https://example.com/slow'})
        d=self.call({'action':'download','token':p['token'],'index':0})
        self.await_state('downloading')
        self.assertTrue(self.call({'action':'cancel','id':d['id']})['ok'])
        self.await_state('cancelled')
    def test_subtitle_metadata_and_separate_download(self):
        p=self.call({'action':'probe','url':'https://example.com/video'})
        self.assertEqual([s['lang'] for s in p['subtitles']],['tr','en'])
        self.assertFalse(p['subtitles'][0]['automatic'])
        self.assertTrue(p['subtitles'][1]['automatic'])
        d=self.call({'action':'subtitle','token':p['token'],'index':0})
        self.assertTrue(d['ok'])
        j=self.await_state('done')
        self.assertEqual(Path(j['file']).suffix,'.srt')
        self.assertIn('Merhaba',Path(j['file']).read_text())
        self.assertEqual(len(list((self.root/'Desktop').iterdir())),1)
    def test_auto_subtitle_download(self):
        p=self.call({'action':'probe','url':'https://example.com/video'})
        self.assertTrue(self.call({'action':'subtitle','token':p['token'],'index':1})['ok'])
        self.await_state('done')
    def test_subtitle_index_rejected(self):
        p=self.call({'action':'probe','url':'https://example.com/video'})
        self.assertFalse(self.call({'action':'subtitle','token':p['token'],'index':900})['ok'])
    def test_pause_resume_and_desktop_is_quiet(self):
        p=self.call({'action':'probe','url':'https://example.com/slow'})
        d=self.call({'action':'download','token':p['token'],'index':0})
        self.await_state('downloading')
        until=time.monotonic()+3
        parts=[]
        while not parts and time.monotonic()<until:
            parts=list((self.root/'data/work'/d['id']).glob('*.part'))
            time.sleep(.05)
        self.assertTrue(parts)
        self.assertEqual(list((self.root/'Desktop').iterdir()),[])
        self.assertTrue(self.call({'action':'pause','id':d['id']})['ok'])
        self.await_state('paused')
        count=parts[0].read_text()
        time.sleep(.35)
        self.assertEqual(parts[0].read_text(),count)
        self.assertEqual(self.call({'action':'clear_history'})['removed'],0)
        self.assertTrue(self.call({'action':'resume','id':d['id']})['ok'])
        j=self.await_state('done')
        self.assertEqual(Path(j['file']).suffix,'.mp4')
        self.assertEqual(len(list((self.root/'Desktop').iterdir())),1)
    def test_cancel_while_paused(self):
        p=self.call({'action':'probe','url':'https://example.com/slow'})
        d=self.call({'action':'download','token':p['token'],'index':0})
        self.await_state('downloading')
        self.call({'action':'pause','id':d['id']})
        self.await_state('paused')
        self.call({'action':'cancel','id':d['id']})
        self.await_state('cancelled')
        self.assertEqual(list((self.root/'Desktop').iterdir()),[])
        until=time.monotonic()+2
        while (self.root/'data/work'/d['id']).exists() and time.monotonic()<until:time.sleep(.05)
        self.assertFalse((self.root/'data/work'/d['id']).exists())
    def test_audio_only_output_never_published(self):
        audio=self.root/'only-audio.m4a'
        subprocess.run([FF+'/ffmpeg','-v','error','-f','lavfi','-i','sine=frequency=330','-t','0.4','-c:a','aac',str(audio)],check=True)
        shutil.copyfile(audio,self.root/'sample.mp4')
        p=self.call({'action':'probe','url':'https://example.com/video'})
        self.call({'action':'download','token':p['token'],'index':0})
        j=self.await_state('error')
        self.assertIn('görüntü akışı yok',j['error'])
        self.assertEqual(list((self.root/'Desktop').iterdir()),[])
    def test_vp9_output_converted_to_h264(self):
        other=self.root/'other.webm'
        subprocess.run([FF+'/ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=160x90:rate=10','-f','lavfi','-i','sine=frequency=440','-t','0.4','-c:v','libvpx-vp9','-c:a','libopus',str(other)],check=True)
        shutil.copyfile(other,self.root/'sample.mp4')
        p=self.call({'action':'probe','url':'https://example.com/video'})
        self.call({'action':'download','token':p['token'],'index':0})
        j=self.await_state('done')
        data=json.loads(subprocess.check_output([FF+'/ffprobe','-v','error','-show_entries','stream=codec_name,pix_fmt','-of','json',j['file']]))
        self.assertEqual({s['codec_name'] for s in data['streams']},{'h264','aac'})
        self.assertIn('yuv420p',[s.get('pix_fmt') for s in data['streams']])
    def test_compatible_mp4_validated_without_rewriting(self):
        source=self.root/'sample.mp4'
        original=source.stat().st_mtime_ns
        job={'state':'verifying'}
        def update(**kwargs):job.update(kwargs)
        with patch.object(host,'DATA',self.root/'data'),patch.object(host,'config',return_value={'ffmpeg_dir':FF}):
            control=host.Control('0'*32,job,update)
            result=host.compatible_video(source,self.root,{'choice':{'expects_audio':True}},control,update)
        self.assertEqual(result,source)
        self.assertEqual(source.stat().st_mtime_ns,original)
        self.assertFalse((self.root/'ready').exists())
    def test_automatic_parallel_download_without_speed_option(self):
        p=self.call({'action':'probe','url':'https://example.com/video'})
        d=self.call({'action':'download','token':p['token'],'index':0})
        self.assertTrue(d['ok'])
        self.await_state('done')
        self.assertEqual((self.root/'last-fragments.txt').read_text(),'8')
    def test_old_speed_preference_cannot_slow_new_download(self):
        p=self.call({'action':'probe','url':'https://example.com/video'})
        self.assertTrue(self.call({'action':'download','token':p['token'],'index':0,'fragments':1})['ok'])
        self.await_state('done')
        self.assertEqual((self.root/'last-fragments.txt').read_text(),'8')
    def test_download_recovers_with_fewer_connections(self):
        p=self.call({'action':'probe','url':'https://example.com/congested'})
        self.assertTrue(self.call({'action':'download','token':p['token'],'index':0})['ok'])
        self.await_state('done')
        self.assertEqual((self.root/'attempts.txt').read_text().splitlines(),['8','4'])
    def test_bad_requests_framed_errors(self):
        for m in ({'action':'download','token':'../../etc','index':0},{'action':'probe','url':'file:///etc/passwd'},{'action':'unknown'}):
            self.assertFalse(self.call(m)['ok'])
    def test_expired_token(self):
        p=self.call({'action':'probe','url':'https://example.com/video'})
        path=self.root/'data/probes'/(p['token']+'.json')
        spec=json.loads(path.read_text());spec['created']=0;path.write_text(json.dumps(spec))
        self.assertFalse(self.call({'action':'download','token':p['token'],'index':0})['ok'])
    def test_audio_only_mp3_and_m4a(self):
        p=self.call({'action':'probe','url':'https://example.com/video'})
        kinds=[(o['kind'],o.get('audio_format')) for o in p['options']]
        for fmt,codec in (('mp3','mp3'),('m4a','aac')):
            self.assertTrue(self.call({'action':'download','token':p['token'],'index':kinds.index(('audio',fmt))})['ok'])
            j=self.await_state('done')
            self.assertEqual(Path(j['file']).suffix,'.'+fmt)
            streams=json.loads(subprocess.check_output([FF+'/ffprobe','-v','error','-show_entries','stream=codec_type,codec_name','-of','json',j['file']]))['streams']
            self.assertEqual([(s['codec_type'],s['codec_name']) for s in streams],[('audio',codec)])
    def test_cookies_used_only_after_refusal_and_removed(self):
        cookies=[{'name':'sid','value':'secret','domain':'.example.com','path':'/','hostOnly':False}]
        p=self.call({'action':'probe','url':'https://example.com/private','cookies':cookies})
        self.assertTrue(p['ok'],p)
        self.assertEqual(len(list((self.root/'data/cookies').iterdir())),1)
        self.assertTrue(self.call({'action':'download','token':p['token'],'index':0})['ok'])
        j=self.await_state('done')
        self.assertFalse((self.root/'data/work'/j['id']).exists())
        self.assertFalse(self.call({'action':'probe','url':'https://example.com/private'})['ok'])
        self.call({'action':'probe','url':'https://example.com/video','cookies':cookies})
        self.assertEqual(len(list((self.root/'data/cookies').iterdir())),1)
    def test_fourth_download_waits_in_queue(self):
        p=self.call({'action':'probe','url':'https://example.com/slow'})
        ids=[self.call({'action':'download','token':p['token'],'index':0})['id'] for _ in range(4)]
        states=lambda:{j['id']:j['state'] for j in self.call({'action':'jobs'})['jobs']}
        self.assertEqual(states()[ids[3]],'queued')
        for i in ids[:3]:self.call({'action':'cancel','id':i})
        until=time.monotonic()+10
        while states()[ids[3]]!='done' and time.monotonic()<until:time.sleep(.1)
        self.assertEqual(states()[ids[3]],'done')
    def test_network_subtitle_file(self):
        import http.server,threading
        folder=self.root/'www';folder.mkdir();(folder/'en.vtt').write_text('WEBVTT\n\n00:00.000 --> 00:01.000\nHello\n')
        handler=lambda *a,**k:http.server.SimpleHTTPRequestHandler(*a,directory=str(folder),**k)
        server=http.server.ThreadingHTTPServer(('127.0.0.1',0),handler)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            r=self.call({'action':'subtitle_file','url':f'http://127.0.0.1:{server.server_port}/en.vtt','title':'Page','lang':'en'})
            self.assertTrue(r['ok'],r)
            j=self.await_state('done')
            self.assertIn('Hello',Path(j['file']).read_text())
        finally:server.shutdown()

class VimeoAndHistory(unittest.TestCase):
    def test_unlisted_hash_preserved(self):
        source='https://vimeo.com/1217657924/35327782dc?fl=pl&fe=cm'
        self.assertEqual(host.vimeo_sources(source),['https://player.vimeo.com/video/1217657924?h=35327782dc',source])
    def test_query_hash_and_non_vimeo(self):
        source='https://player.vimeo.com/video/1217657924?h=35327782dc&autoplay=1'
        self.assertEqual(host.vimeo_sources(source)[0],'https://player.vimeo.com/video/1217657924?h=35327782dc')
        for source in ['https://example.com/123/abcdef1234','https://vimeo.com/123?h=invalid','https://vimeo.com.evil.test/123/abcdef1234']:
            self.assertEqual(host.vimeo_sources(source),[source])
    def test_history_preserves_active_and_downloaded_files(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(host,'DATA',Path(tmp)/'data'):
            target=Path(tmp)/'video.mp4';target.write_bytes(b'keep this')
            for n,state in enumerate(['done','error','cancelled','downloading','merging','starting']):
                jid=f'{n:032x}'
                host.atomic(host.DATA/'jobs'/(jid+'.json'),{'id':jid,'state':state,'created':time.time(),'updated':time.time(),'pid':os.getpid(),'file':str(target)})
            self.assertEqual(host.clear_history()['removed'],3)
            self.assertEqual(len(host.jobs()),3)
            self.assertTrue(all(j['state'] in host.ACTIVE for j in host.jobs()))
            self.assertEqual(target.read_bytes(),b'keep this')
    def test_single_history_delete_and_invalid_id(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(host,'DATA',Path(tmp)):
            for n in (1,2):
                jid=f'{n:032x}'
                host.atomic(host.DATA/'jobs'/(jid+'.json'),{'id':jid,'state':'done','created':time.time(),'updated':time.time()})
            self.assertEqual(host.clear_history(f'{1:032x}')['removed'],1)
            self.assertEqual(len(host.jobs()),1)
            with self.assertRaises(ValueError):host.clear_history('../../video.mp4')
    def test_transport_classification(self):
        self.assertEqual(host.failure('blocked due to TLS fingerprint').code,'transport')
        self.assertEqual(host.failure('Failed to fetch OAuth token: HTTP Error 400').code,'vimeo_api')

class VimeoMedia(unittest.TestCase):
    def test_unknown_codec_audio_is_merged(self):
        result=host.formats({'formats':[
            {'format_id':'hls-audio-high-Original','vcodec':'none','acodec':None,'ext':'mp4','resolution':'audio only'},
            {'format_id':'hls-668','vcodec':'avc1.64002A','acodec':'none','ext':'mp4','height':1032}]})
        self.assertEqual(result[0]['selector'],'hls-668+hls-audio-high-Original')
        self.assertFalse(result[0]['silent'])
    def test_vimeo_autogen_keeps_extractor_group(self):
        result=host.subtitles({'subtitles':{'en-x-autogen':[{'ext':'vtt'}]}})
        self.assertTrue(result[0]['automatic'])
        self.assertFalse(result[0]['source_automatic'])
        self.assertIn('Otomatik',result[0]['label'])
    def test_chrome_transport_drops_conflicting_user_agent(self):
        with patch.object(host,'config',return_value={'yt_dlp':'/fake/dlp','ffmpeg_dir':'/fake','deno':'/fake/deno','impersonate':True}):
            args=host.base('https://vimeo.com/123/abcdef1234',{'User-Agent':'old-UA','Referer':'https://vimeo.com/123/abcdef1234'})
            self.assertIn('--impersonate',args)
            self.assertNotIn('user-agent:old-UA',args)
            self.assertIn('referer:https://vimeo.com/123/abcdef1234',args)

if __name__=='__main__':unittest.main()
