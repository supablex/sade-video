"""Real yt-dlp + FFmpeg integration against a generated local HLS server.

SADE_TEST_YTDLP may point at a separately installed yt-dlp executable.
No external video, login, or browser profile is used.
"""
import contextlib
import array
import functools
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest

HOST = Path(__file__).resolve().parents[1] / 'helper/host.py'
DLP = os.environ.get('SADE_TEST_YTDLP') or shutil.which('yt-dlp')
FFMPEG = shutil.which('ffmpeg')


@unittest.skipUnless(DLP and FFMPEG, 'Install yt-dlp and FFmpeg for real HLS tests')
class RealHLS(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixtures = tempfile.TemporaryDirectory()
        cls.media = Path(cls.fixtures.name)
        for name in ('hls', 'video', 'audio'):
            (cls.media/name).mkdir()
        for label, size in (('1080', '160x90'), ('360', '96x54')):
            subprocess.run([FFMPEG, '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size='+size+':rate=12',
                            '-t', '3', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-g', '6', '-sc_threshold', '0',
                            '-an', '-f', 'hls', '-hls_time', '0.5', '-hls_list_size', '0',
                            '-hls_segment_filename', str(cls.media/'video'/(label+'-%03d.ts')),
                            str(cls.media/'video'/(label+'.m3u8'))], check=True)
        subprocess.run([FFMPEG, '-v', 'error', '-f', 'lavfi', '-i', 'sine=frequency=440', '-t', '3',
                        '-c:a', 'aac', '-f', 'hls', '-hls_time', '0.5', '-hls_list_size', '0',
                        '-hls_segment_filename', str(cls.media/'audio/a-%03d.ts'),
                        str(cls.media/'audio/audio-tur-1.m3u8')], check=True)
        subprocess.run([FFMPEG, '-v', 'error', '-f', 'lavfi', '-i', 'sine=frequency=880', '-t', '3',
                        '-c:a', 'aac', '-f', 'hls', '-hls_time', '0.5', '-hls_list_size', '0',
                        '-hls_segment_filename', str(cls.media/'audio/en-%03d.ts'),
                        str(cls.media/'audio/audio-eng-1.m3u8')], check=True)
        (cls.media/'hls/master.m3u8').write_text('''#EXTM3U
#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="turkish",LANGUAGE="en",NAME="English-dubbed",DEFAULT=YES,AUTOSELECT=YES,URI="../audio/audio-eng-1.m3u8"
#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="turkish",LANGUAGE="tr",NAME="Turkish-original",DEFAULT=NO,AUTOSELECT=YES,URI="../audio/audio-tur-1.m3u8"
#EXT-X-STREAM-INF:BANDWIDTH=260000,RESOLUTION=160x90,CODECS="avc1.64000a,mp4a.40.2",AUDIO="turkish"
../video/1080.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=130000,RESOLUTION=96x54,CODECS="avc1.64000a,mp4a.40.2",AUDIO="turkish"
../video/360.m3u8
''')

    @classmethod
    def tearDownClass(cls):
        cls.fixtures.cleanup()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        shutil.copyfile(HOST, self.root/'host.py')
        (self.root/'config.json').write_text(json.dumps({'yt_dlp':DLP, 'ffmpeg_dir':str(Path(FFMPEG).parent), 'deno':shutil.which('deno') or '/usr/bin/false'}))
        self.env = dict(os.environ, HOME=str(self.root), SADE_VIDEO_DATA=str(self.root/'data'))
        self.headers = {'referer':'https://embed.test/player', 'origin':'https://embed.test', 'user-agent':'SadeBrowser'}
        self.active, self.peak, self.visible_during_segments, self.missing = 0, 0, [], False
        self.lock = threading.Lock()
        owner = self

        class Handler(SimpleHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                if any(self.headers.get(k) != v for k,v in owner.headers.items()):
                    self.send_error(403); return
                if self.path == '/redirect.m3u8':
                    self.send_response(302);self.send_header('Location','/hls/master.m3u8');self.end_headers();return
                if self.path == '/html.m3u8':
                    self.send_response(200);self.end_headers();self.wfile.write(b'<html>Sign in</html>');return
                if owner.missing and self.path == '/video/1080-002.ts':
                    self.send_error(404);return
                segment = self.path.endswith('.ts')
                if segment:
                    with owner.lock:
                        owner.active += 1;owner.peak = max(owner.peak, owner.active)
                        if (owner.root/'Desktop').exists():
                            owner.visible_during_segments.extend((owner.root/'Desktop').iterdir())
                    time.sleep(.08)
                try:
                    with contextlib.suppress(BrokenPipeError, ConnectionResetError):
                        super().do_GET()
                finally:
                    if segment:
                        with owner.lock:owner.active -= 1

        self.server = ThreadingHTTPServer(('127.0.0.1',0),functools.partial(Handler,directory=str(self.media)))
        self.thread = threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()
        self.base = 'http://127.0.0.1:'+str(self.server.server_port)

    def tearDown(self):
        self.server.shutdown();self.server.server_close();self.thread.join()
        self.temp.cleanup()

    def call(self, msg):
        payload = json.dumps(msg).encode()
        r = subprocess.run([sys.executable,str(self.root/'host.py')],input=struct.pack('=I',len(payload))+payload,
                           capture_output=True,env=self.env,timeout=30)
        self.assertEqual(r.returncode,0,r.stderr)
        self.assertEqual(struct.unpack('=I',r.stdout[:4])[0],len(r.stdout)-4)
        return json.loads(r.stdout[4:])

    def wait_done(self):
        until=time.monotonic()+30
        while time.monotonic()<until:
            jobs=self.call({'action':'jobs'})['jobs']
            if jobs and jobs[0]['state'] in ('done','error','cancelled'):
                return jobs[0]
            time.sleep(.15)
        self.fail('HLS worker did not finish: '+str(jobs))

    def probe(self):
        p=self.call({'action':'probe','url':self.base+'/hls/master.m3u8','headers':self.headers,'referrer':'https://different-page.test/watch'})
        self.assertTrue(p['ok'],p)
        self.assertEqual([o['height'] for o in p['options'] if o['kind']=='video'],[90,54])
        self.assertEqual([o['audio_format'] for o in p['options'] if o['kind']=='audio'],['m4a','mp3'])
        self.assertFalse(p['options'][0]['silent'])
        self.assertTrue(p['options'][0]['expects_audio'])
        self.assertEqual(p['options'][0]['audio_language'],'tr')
        self.assertTrue(p['options'][0]['original_audio'])
        return p

    def test_manifest_headers_redirect_and_non_manifest(self):
        p=self.call({'action':'inspect_hls','url':self.base+'/redirect.m3u8','headers':self.headers,'referrer':'https://different-page.test/watch'})
        self.assertTrue(p['ok'],p);self.assertTrue(p['master'])
        self.assertEqual(p['videos'],[self.base+'/video/1080.m3u8',self.base+'/video/360.m3u8'])
        self.assertEqual(p['audio'],[self.base+'/audio/audio-eng-1.m3u8',self.base+'/audio/audio-tur-1.m3u8'])
        rejected=self.call({'action':'inspect_hls','url':self.base+'/hls/master.m3u8'})
        self.assertEqual(rejected['code'],'forbidden')
        html=self.call({'action':'inspect_hls','url':self.base+'/html.m3u8','headers':self.headers})
        self.assertEqual(html['code'],'not_manifest')

    def test_real_separate_audio_merge_parallel_download_and_desktop(self):
        p=self.probe()
        self.assertTrue(self.call({'action':'download','token':p['token'],'index':0})['ok'])
        job=self.wait_done()
        self.assertEqual(job['state'],'done',job)
        output=Path(job['file'])
        self.assertEqual(output.suffix,'.mp4')
        data=json.loads(subprocess.check_output([str(Path(FFMPEG).parent/'ffprobe'),'-v','error','-show_streams','-show_format','-of','json',str(output)]))
        self.assertEqual({s['codec_type'] for s in data['streams']},{'audio','video'})
        self.assertEqual({s['codec_name'] for s in data['streams']},{'h264','aac'})
        self.assertGreaterEqual(float(data['format']['duration']),2.9)
        pcm=array.array('h',subprocess.check_output([FFMPEG,'-v','error','-ss','0.4','-i',str(output),'-t','1','-map','0:a:0','-ar','8000','-ac','1','-f','s16le','-']))
        frequency=sum(a<0<=b for a,b in zip(pcm,pcm[1:]))/(len(pcm)/8000)
        self.assertAlmostEqual(frequency,440,delta=5,msg='Downloaded audio was the English/dubbed 880 Hz track')
        self.assertGreaterEqual(self.peak,2,'HLS segments did not overlap')
        self.assertEqual(self.visible_during_segments,[])
        self.assertEqual(list((self.root/'Desktop').iterdir()),[output])
        print('\nReal HLS: 2 qualities, Turkish-original selected over English-dubbed default (440 Hz confirmed), H264/AAC MP4, peak '+str(self.peak)+' automatic parallel requests; Desktop stays empty until completion.')

    def test_missing_fragment_never_publishes_partial_video(self):
        p=self.probe();self.missing=True
        self.assertTrue(self.call({'action':'download','token':p['token'],'index':0})['ok'])
        job=self.wait_done()
        self.assertEqual(job['state'],'error',job)
        self.assertEqual(list((self.root/'Desktop').iterdir()),[])

    def test_real_muxed_dub_is_replaced_with_single_original_track(self):
        # Controlled extractor metadata + real media downloads and yt-dlp/FFmpeg merging.
        # This exercises the case with no video-only format at the requested resolution.
        subprocess.run([FFMPEG,'-v','error','-i',str(self.media/'video/1080.m3u8'),
                        '-i',str(self.media/'audio/audio-eng-1.m3u8'),'-map','0:v:0','-map','1:a:0',
                        '-c','copy','-y',str(self.media/'dubbed.mp4')],check=True)
        subprocess.run([FFMPEG,'-v','error','-i',str(self.media/'audio/audio-tur-1.m3u8'),
                        '-c','copy','-y',str(self.media/'original.m4a')],check=True)
        info={'id':'local-original','title':'Original audio test','extractor':'generic','extractor_key':'Generic',
              'webpage_url':self.base+'/local-original','formats':[
                  {'format_id':'18','url':self.base+'/dubbed.mp4','protocol':'http','height':90,'width':160,
                   'ext':'mp4','vcodec':'h264','acodec':'aac','language':'en','language_preference':5,'format_note':'English dubbed default'},
                  {'format_id':'140','url':self.base+'/original.m4a','protocol':'http','ext':'m4a',
                   'vcodec':'none','acodec':'aac','language':'tr','language_preference':10,'format_note':'Turkish original'}]}
        metadata=self.root/'metadata.json';metadata.write_text(json.dumps(info))
        wrapper=self.root/'test-extractor'
        wrapper.write_text('#!'+sys.executable+'\n'+
            'import pathlib,sys,subprocess\n'+
            'metadata=pathlib.Path(__file__).with_name("metadata.json")\n'+
            'if "--dump-single-json" in sys.argv:\n print(metadata.read_text());sys.exit(0)\n'+
            'args=sys.argv[1:]\nassert args[-2]=="--"\n'+
            'sys.exit(subprocess.call(['+repr(DLP)+']+args[:-2]+["--load-info-json",str(metadata)]))\n')
        wrapper.chmod(0o755)
        cfg=json.loads((self.root/'config.json').read_text());cfg['yt_dlp']=str(wrapper)
        (self.root/'config.json').write_text(json.dumps(cfg))
        p=self.call({'action':'probe','url':info['webpage_url'],'headers':self.headers})
        self.assertTrue(p['ok'],p);self.assertTrue(p['options'][0]['replace_audio'])
        self.assertTrue(self.call({'action':'download','token':p['token'],'index':0})['ok'])
        job=self.wait_done();self.assertEqual(job['state'],'done',job)
        output=job['file']
        streams=json.loads(subprocess.check_output([str(Path(FFMPEG).parent/'ffprobe'),'-v','error','-show_streams','-of','json',output]))['streams']
        self.assertEqual([s['codec_type'] for s in streams],['video','audio'])
        pcm=array.array('h',subprocess.check_output([FFMPEG,'-v','error','-ss','0.4','-i',output,'-t','1',
                                                   '-map','0:a:0','-ar','8000','-ac','1','-f','s16le','-']))
        frequency=sum(a<0<=b for a,b in zip(pcm,pcm[1:]))/(len(pcm)/8000)
        self.assertAlmostEqual(frequency,440,delta=5)
        print('\nReal muxed replacement: English/dubbed 880 Hz removed; single original 440 Hz audio confirmed.')


if __name__=='__main__':
    unittest.main()
