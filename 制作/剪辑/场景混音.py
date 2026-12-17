"""Offline scene mixer. The voice and all picture caches are inputs only."""
import tempfile
import wave
from contextlib import ExitStack
from pathlib import Path

import numpy as np
from scipy.io.wavfile import read as wavread
from scipy.ndimage import maximum_filter1d, gaussian_filter1d

from 对白 import rate, dump
from 镜表 import HERE, need, read, digest, signature, check_sync
from 多路 import sound, sound_stamp
from 剪辑.声音设计 import FOLEY, PHRASES, project
from 剪辑.声音台 import ease, layer, space, filter_at, air_track

SP=rate//30
SCALE=2**23
BUSES=('环境','拟音','配乐','无对白','混音')
PRINTS=[b+'.wav' for b in BUSES]+['分轨校验.json']
SOURCES=['声音设计.py','场景混音.py','声音台.py','拟音.py']


def rng(*seed):
    return np.random.default_rng(int(signature(seed)[:16],16))


def speech(voice):
    """Estimate activity on a 10 ms grid with short lookahead and a slower release."""
    width=rate//100
    blocks=np.pad(voice,(0,(-len(voice))%width)).reshape(-1,width)
    rms=np.sqrt(np.mean((blocks.astype(float)/32768)**2,axis=1))
    activity=ease((20*np.log10(rms+1e-9)+47)/21)
    return gaussian_filter1d(maximum_filter1d(activity,19,origin=4),3.5)


def event_audio(e,style,n):
    notes=e['bus']=='配乐'
    if notes:
        phrase=PHRASES[style][e['play']]
        hall=(1.84,.345) if style=='回响' else (.75,.19)
    else:
        ms,db,freq=FOLEY[e['play']]
        phrase=[(e['play'],0,ms,db,0,freq)]
        hall=(.34,.115)
    items=[(name,1+f,d,db+e['db'],np.clip(p+e['pan'],-1,1),tone)
           for name,f,d,db,p,tone in phrase]
    length=max(round(f*SP)+round(d*rate/1000) for _,f,d,*_ in phrase)
    start=(e['frame']-1)*SP
    stop=min(n,(e['until']-1)*SP,start+length+round(hall[0]*rate))
    need(start+round(phrase[-1][1]*SP)<stop,'原声尾帧不足以容纳 '+e['play'])
    seed=(e['shot'],e['action'],e['play'],e['point'],e['offset'])
    x=layer(items,max(length,stop-start),rng('乐器',seed),notes)
    y=filter_at(space(x,*hall,rng('房间',seed))[:stop-start],39,'highpass')
    # Fade inside the requested exit, including all reflections.
    size=min(len(y)//2,round(rate*(.16 if notes else .035)))
    if size:y[-size:]*=ease(np.linspace(1.,0.,size))[:,None]
    return start,y


def blocks(rows,voice):
    """Bound working memory independently of the length of the film or a scene."""
    activity=speech(voice)
    t=(np.arange(len(activity))+.5)*(rate//100)
    n=len(voice)
    chunk=rate*8
    overlap=round(rate*.045)
    tails={};ended=set()
    for lo in range(0,n,chunk):
        hi=min(lo+chunk,n)
        x=np.arange(lo,hi)
        duck=np.interp(x,t,activity)[:,None]
        tracks={k:np.zeros((hi-lo,2)) for k in BUSES[:3]}
        for r in rows:
            a=max(lo,(r['first']-1)*SP);b=min(hi,r['last']*SP)
            if a>=b or r['style']=='留白':continue
            # Adjacent processing blocks share a short room crossfade. Only fade to
            # silence where the director actually ended the sound scene.
            k=r['shots'][0]
            extra=min(n,r['last']*SP,b+overlap)-b
            air=air_track(b-a+extra,dict(db=-54,waves=.4),rng('空气',k,lo))
            prev=tails.pop(k,None)
            if prev is not None:
                u=ease(np.linspace(0,1,len(prev)))[:,None]
                air[:len(prev)]=np.sqrt(u)*air[:len(prev)]+np.sqrt(1-u)*prev
            if extra:tails[k]=air[-extra:].copy()
            edge=np.minimum(np.arange(a,b)-(r['first']-1)*SP,min(n,r['last']*SP)-1-np.arange(a,b))
            tracks['环境'][a-lo:b-lo]=air[:b-a]*ease(edge/overlap)[:,None]
            for index,e in enumerate(r['events']):
                # Actives crossing a buffer boundary regenerate exactly the same samples.
                if (k,index) in ended or (e['frame']-1)*SP>=hi or (e['until']-1)*SP<=lo:continue
                at,y=event_audio(e,r['style'],n)
                if at+len(y)<=hi:ended.add((k,index))
                i=max(at,lo);j=min(at+len(y),hi)
                if i<j:tracks[e['bus']][i-lo:j-lo]+=y[i-at:j-at]
        tracks['配乐']*=10**(-7*duck/20)
        tracks['拟音']*=10**(-3*duck/20)
        tracks={k:np.rint(y*SCALE).astype(np.int64) for k,y in tracks.items()}
        tracks['无对白']=sum(tracks.values())
        tracks['混音']=tracks['无对白']+voice[lo:hi,None].astype(np.int64)*256
        yield tracks


def print_mix(src,dst,rows,frames):
    sr,voice=wavread(src)
    n=len(voice)
    need(sr==rate and voice.ndim==1 and voice.dtype==np.int16 and abs(frames*SP-n)<SP,
         '对白应为 48 kHz 单声道 PCM16，长度须与镜表相符')
    peaks={k:0 for k in BUSES}
    with ExitStack() as stack:
        streams={k:stack.enter_context(wave.open(str(dst/(k+'.wav')),'wb')) for k in BUSES}
        for f in streams.values():f.setparams((2,4,rate,n,'NONE','NONE'))
        for tracks in blocks(rows,voice):
            for k,y in tracks.items():
                peaks[k]=max(peaks[k],int(np.abs(y).max()))
                need(peaks[k]<SCALE,k+' 削波，请降低对应非对白事件的 db，或错开重叠声部')
                streams[k].writeframesraw((y*256).astype('<i4').tobytes())
    # Verify the files as written, not a subtraction in the synthesis graph.
    stems={k:wavread(dst/(k+'.wav'),mmap=True)[1] for k in BUSES}
    need(all(x.shape==(n,2) for x in stems.values()),'分轨长度错误')
    for lo in range(0,n,rate):
        seg=slice(lo,lo+rate)
        bed=sum(stems[k][seg].astype(np.int64) for k in BUSES[:3])
        need(np.array_equal(bed,stems['无对白'][seg]),'无对白分轨不一致')
        need(np.all(stems['混音'][seg]-bed==voice[seg,None].astype(np.int64)*65536),'混音改变了原对白')
    report=dict(rate=rate,samples=n,frames=frames,voice=digest(src),voice_error_samples=0,
                peak_dbfs={k:round(float(20*np.log10(v/SCALE)),2) if v else None for k,v in peaks.items()},
                scenes=rows)
    dump(dst/'分轨校验.json',report)
    return report


def stamp(base,rows):
    paths=[HERE/'剪辑'/name for name in SOURCES]+[base/name for name in PRINTS]
    need(all(p.is_file() for p in paths),'分轨缺失，请重新 mix')
    return signature(rows,[digest(p) for p in paths])


def verify(ep,rows):
    base=ep/'声音'
    state=read(base/'来源校验.json')
    need('score' in state and state['score']==stamp(base,rows),'场景声、动作落点或分轨有变，请重新 mix')


def mix(ep,job,plan):
    base=ep/'声音'
    # Existing voice provenance check, without requiring any previous mix or a bake.
    state=sound(ep,job,'bake')
    check_sync(job,plan,read(base/'时间线.json'))
    need(not (base/'声效.json').exists() or read(base/'声效.json')==[],
         'director.sound 和旧声效.json 不得同时配声，请迁移事件或沿用旧工程')
    rows=project(plan,job)
    with tempfile.TemporaryDirectory(dir=base) as tmp:
        out=Path(tmp)
        proof=print_mix(base/'对白.wav',out,rows,job['shots'][-1][1])
        state['score']=stamp(out,rows)
        for name in PRINTS:(out/name).replace(base/name)
        state['mix']=sound_stamp(ep,job,'mix')
        dump(out/'来源校验.json',state)
        (out/'来源校验.json').replace(base/'来源校验.json')
    print('场景声',len(rows),'段，逐样点还原对白',proof['samples'],'采样，峰值 dBFS',proof['peak_dbfs'])
