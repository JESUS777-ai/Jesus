
import numpy as np, subprocess, wave, os, sys
# Writes synthetic test sounds (never committed). Default: $EVA_HOME/hearing-samples, or pass a directory.
_home = os.environ.get('EVA_HOME') or os.path.join(os.path.expanduser('~'), 'eva')
OUT = sys.argv[1] if len(sys.argv) > 1 else os.environ.get('EVA_HEARING_SAMPLES') or os.path.join(_home, 'hearing-samples')
os.makedirs(OUT, exist_ok=True)
os.chdir(OUT)
SR=44100
def wav(name, x, sr=SR):
    x=np.clip(x,-1,1)
    with wave.open(name,'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes((x*32767).astype('<i2').tobytes())
t=lambda s: np.arange(int(s*SR))/SR
rng=np.random.default_rng(7)
wav('tone220.wav', 0.5*np.sin(2*np.pi*220*t(4)))
wav('tone1000_quiet.wav', 0.5*10**(-30/20)*np.sin(2*np.pi*1000*t(4)))
wav('tone4000.wav', 0.3*np.sin(2*np.pi*4000*t(4)))
wav('tone40_sub.wav', 0.6*np.sin(2*np.pi*40*t(4)))
wav('noise_white.wav', 0.2*rng.standard_normal(int(4*SR)))
wav('silence.wav', np.zeros(int(3*SR)))
# 120 BPM kick pattern: decaying 60 Hz thumps every 0.5 s
def kicks(bpm, secs):
    x=np.zeros(int(secs*SR)); per=int(60/bpm*SR); k=np.arange(int(0.15*SR))/SR
    th=0.8*np.sin(2*np.pi*70*k)*np.exp(-k*30)
    for s in range(0,len(x)-len(th),per): x[s:s+len(th)]+=th
    return x
wav('beat120.wav', kicks(120,12))
# long multi-section: 220Hz 60s, noise 60s, silence 30s, beat 60s
long = np.concatenate([0.4*np.sin(2*np.pi*220*t(60)), 0.1*rng.standard_normal(int(60*SR)), np.zeros(int(30*SR)), kicks(100,60)])
wav('long_mixed.wav', long)
wav('tone440_short.wav', 0.25*np.sin(2*np.pi*440*t(2)))
open('empty.wav','wb').close()
open('garbage.wav','wb').write(os.urandom(5000))
def ff(*a): subprocess.run(['ffmpeg','-y','-v','error','-nostdin',*a],check=True)
for ext,codec in [('mp3','libmp3lame'),('m4a','aac'),('ogg','libvorbis'),('opus','libopus'),('flac','flac')]:
    try: ff('-i','tone220.wav','-c:a',codec,'tone220.'+ext)
    except Exception as e: print('no',ext,codec)
# video with audio
for ext,vc,ac in [('mp4','mpeg4','aac'),('mov','mpeg4','aac'),('mkv','mpeg4','aac'),('webm','libvpx','libopus')]:
    try: ff('-f','lavfi','-i','testsrc=size=160x120:rate=10','-i','beat120.wav','-t','8','-c:v',vc,'-c:a',ac,'-shortest','video_audio.'+ext)
    except Exception as e: print('no video',ext)
try: ff('-f','lavfi','-i','testsrc=size=160x120:rate=10','-t','3','-c:v','mpeg4','video_noaudio.mp4')
except Exception as e: print('noaudio fail')
print(sorted(os.listdir('.')))

