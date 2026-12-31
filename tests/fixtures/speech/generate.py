#!/usr/bin/env python3
"""Synthetic original dictation test audio only. Run locally, with optional pinned wheel download."""
from pathlib import Path
import ctypes as C, hashlib, io, json, os, subprocess, tempfile, urllib.request, zipfile
import numpy as np
HERE=Path(__file__).resolve().parent
URL='https://files.pythonhosted.org/packages/de/1e/25ec5ab07528c0fbb215a61800a38eca05c8a99445515a02d7fa5debcb32/espeakng_loader-0.2.4-py3-none-manylinux_2_17_x86_64.manylinux2014_x86_64.whl'
SHA='08721baf27d13d461f6be6eed9a65277e70d68234ff484fd8b9897b222cdcb6d'
clips={
 'en':[('en-us','Please write the meeting notes and leave them in my draft.')],
 'ta':[('ta','நாளை காலை பத்து மணிக்கு கூட்டம் இருக்கிறது.')],
 'mix':[('ta','நாளை காலை'),('en-us','meeting'),('ta','முடிந்ததும்'),('en-us','notes'),('ta','அனுப்புங்கள்.')],
 'es':[('es','Mañana tenemos una reunión a las diez de la mañana.')]
}
wh=HERE/'espeak.whl'
if not wh.exists():
 with urllib.request.urlopen(URL,timeout=45) as r: wh.write_bytes(r.read(11_000_000))
b=wh.read_bytes();assert hashlib.sha256(b).hexdigest()==SHA
meta={'source':'Original scripted speech synthesized locally, no human recordings.', 'engine':'eSpeak NG via espeakng-loader 0.2.4', 'wheel_url':URL,'wheel_sha256':SHA,'language_limitation':'Robotic, selected voices; mix switches synthetic voices between Tamil and English words and is not natural Tanglish. Existence/characterization tests only, not accuracy estimates.', 'format':'16,000Hz mono f32le amplitude normalized peak 0.85, 0.12s leading / 0.32s trailing silence, mixed segments separated by 0.065 s','clips':{}}
with tempfile.TemporaryDirectory(dir=HERE) as td:
 with zipfile.ZipFile(io.BytesIO(b)) as z:
  for i in z.namelist():
   if i.startswith('espeakng_loader/espeak-ng-data/') or i=='espeakng_loader/libespeak-ng.so':
    assert '..' not in Path(i).parts
    z.extract(i,td)
 root=Path(td)/'espeakng_loader';lib=C.CDLL(str(root/'libespeak-ng.so'));lib.espeak_Info.argtypes=[C.c_void_p];lib.espeak_Info.restype=C.c_char_p
 meta['engine_version']=lib.espeak_Info(None).decode()
 lib.espeak_Initialize.argtypes=[C.c_int,C.c_int,C.c_char_p,C.c_int];lib.espeak_Initialize.restype=C.c_int
 rate=lib.espeak_Initialize(2,0,os.fsencode(root),0x8000)
 assert 0<rate<100000,rate
 pcm=[]
 CB=C.CFUNCTYPE(C.c_int,C.POINTER(C.c_short),C.c_int,C.c_void_p)
 @CB
 def cb(p,n,events):
  if p and n>0:pcm.append(C.string_at(p,n*2))
  return 0
 lib.espeak_SetSynthCallback.argtypes=[CB];lib.espeak_SetSynthCallback(cb)
 lib.espeak_SetParameter.argtypes=[C.c_int,C.c_int,C.c_int];assert lib.espeak_SetParameter(1,145,0)==0
 lib.espeak_SetVoiceByName.argtypes=[C.c_char_p];lib.espeak_Synth.argtypes=[C.c_void_p,C.c_size_t,C.c_uint,C.c_int,C.c_uint,C.c_uint,C.c_void_p,C.c_void_p]
 init_sil=np.zeros(int(16000*.12),dtype='<f4');end_sil=np.zeros(int(16000*.32),dtype='<f4');sep=np.zeros(int(16000*.065),dtype='<f4')
 for key,segments in clips.items():
  out=[init_sil]
  for idx,(voice,text) in enumerate(segments):
   pcm.clear(); assert lib.espeak_SetVoiceByName(voice.encode())==0,voice
   s=text.encode()+b'\0'; assert lib.espeak_Synth(s,len(s),0,1,0,1,None,None)==0
   assert lib.espeak_Synchronize()==0
   data=subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-f','s16le','-ar',str(rate),'-ac','1','-i','pipe:0','-ar','16000','-ac','1','-f','f32le','pipe:1'],input=b''.join(pcm),check=True,stdout=subprocess.PIPE).stdout
   a=np.frombuffer(data,dtype='<f4'); inds=np.flatnonzero(abs(a)>0.0015); assert len(inds)>5,(key,text)
   if idx:out.append(sep)
   out.append(a[max(0,inds[0]-80):min(len(a),inds[-1]+81)])
  out.append(end_sil)
  a=np.concatenate(out);a=(a*(0.85/np.max(abs(a)))).astype('<f4');raw=a.tobytes();(HERE/(key+'.f32')).write_bytes(raw)
  meta['clips'][key]={'target':' '.join(text for _,text in segments),'segments':segments,'sample_count':len(a),'seconds':len(a)/16000,'sha256':hashlib.sha256(raw).hexdigest(),'format':'f32le','voice_rate_wpm':145}
 lib.espeak_Terminate()
(HERE/'manifest.json').write_text(json.dumps(meta,ensure_ascii=False,indent=2)+'\n')
print(json.dumps(meta['clips'],ensure_ascii=False,indent=1))
