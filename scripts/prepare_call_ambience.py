import hashlib,json,math,subprocess,wave
from pathlib import Path
import numpy as np
root=Path(__file__).resolve().parents[1]; original=root/'assets/bestiary/audio/original'; out=root/'assets/bestiary/audio/processed'; out.mkdir(parents=True,exist_ok=True)
sources={'city':('city.ogg','cori','https://commons.wikimedia.org/wiki/File:Sunday_in_the_city_street_noise1.ogg','Public domain dedication'), 'cafe':('cafe.ogg','Marble Toast','https://commons.wikimedia.org/wiki/File:Cafe_ambiance.ogg','CC0-1.0'), 'docks':('docks_harbour_preview.mp3','ivolipa','https://freesound.org/people/ivolipa/sounds/328808/','CC0-1.0'), 'wind':('wind.ogg','Tvabutzku1234','https://commons.wikimedia.org/wiki/File:Howling_wind.ogg','CC0-1.0'), 'rain':('rain.wav','kvgarlic','https://commons.wikimedia.org/wiki/File:Light_Rain_Distant_Thunder_July_5th_2016.wav','CC0-1.0'), 'elevator':('elevator.mp3','Kevin MacLeod','https://incompetech.com/music/royalty-free/index.html?isrc=USUAN1300012','CC-BY-4.0')}
items=[]
for id,(name,author,url,license) in sources.items():
 src=original/name
 data=subprocess.check_output(['ffmpeg','-v','error','-i',str(src),'-t','21','-ac','1','-ar','24000','-f','f32le','-'],timeout=30)
 x=np.frombuffer(data,dtype='<f4').copy(); n=24000
 if len(x)<n*11: raise ValueError('source too short '+id)
 # Overlap one second at the seam, retaining a 20 second loop.
 a=np.linspace(0,1,n,dtype=np.float32); x[:n]=x[:n]*a+x[-n:]*(1-a);x=x[:-n]
 rms=np.sqrt(np.mean(x.astype(np.float64)**2)); peak=np.max(np.abs(x)); scale=min(10**(-28/20)/rms,10**(-10.2/20)/peak); x=np.clip(x*scale,-1,1)
 dest=out/(id+'.wav')
 with wave.open(str(dest),'wb') as f:f.setnchannels(1);f.setsampwidth(2);f.setframerate(24000);f.writeframes((x*32767).astype('<i2').tobytes())
 sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
 items.append({'id':id,'path':dest.relative_to(root).as_posix(),'volume':.1,'duck_volume':.025,'loop':True,'creator':author,'source_url':url,'license':license,'original':src.relative_to(root).as_posix(),'original_sha256':sha(src),'sha256':sha(dest),'download_url': ('https://cdn.freesound.org/previews/328/328808_3474310-hq.mp3' if id == 'docks' else url),'processing':'First 21 seconds, mono 24 kHz PCM16, 1 second seam overlap, normalized to -28 dBFS RMS subject to -10.2 dBFS peak ceiling.'})
package={'schema_version':1,'default':'city','rules':[{'id':id,'keywords':words} for id,words in [('cafe',['cafe','café','coffee','restaurant']),('docks',['dock','harbor','harbour','port','waterfront']),('rain',['rain','storm']),('wind',['wind','rooftop']),('elevator',['elevator','lift','lobby']),('city',['city','street','urban'])]],'items':items,'cues':[]}
(root/'packages/call-ambience.json').write_text(json.dumps(package,indent=2)+'\n',encoding='utf8')
# Kenney CC0 files are mirrored as WAV; retain originals and convert to runtime PCM.
import shutil
for cue,name in [('connect','confirmation_001.wav'),('reject','error_004.wav'),('end','close_001.wav')]:
 src=original/('kenney_'+name)
 mirror=root/'production/phase2-ambience/kenney-mirror/addons/kenney_interface_sounds'/name
 if not src.exists(): shutil.copyfile(mirror,src)
 dest=out/(cue+'.wav')
 subprocess.run(['ffmpeg','-y','-v','error','-i',str(src),'-ac','1','-ar','24000','-c:a','pcm_s16le',str(dest)],check=True,timeout=30)
 package['items'].append({'id':cue,'path':dest.relative_to(root).as_posix(),'volume':.1,'loop':False,'creator':'Kenney','source_url':'https://kenney.nl/assets/interface-sounds','download_url':'https://github.com/Calinou/kenney-interface-sounds','license':'CC0-1.0','original':src.relative_to(root).as_posix(),'original_sha256':sha(src),'sha256':sha(dest),'processing':'Converted mirror WAV to mono PCM16 24 kHz.'})
 package['cues'].append(cue)
(root/'packages/call-ambience.json').write_text(json.dumps(package,indent=2)+'\n',encoding='utf8')
