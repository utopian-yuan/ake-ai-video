"""Audition alternate sound designs on an existing cross-scene study without editing picture or voice."""
import base64
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from scipy.io.wavfile import read as wavread, write as wavwrite
from 对白 import rate,dump
from 镜表 import ROOT,local,need,digest,read
from 剪辑.对照 import KIT,stream
from 剪辑.衔接 import assets
from 剪辑.声音台 import amp,air_track,ease,envelope,filter_at,layer,space
from 取材边界 import exclude_company
from 验片 import checks,cli

SP=rate//30
SCALE=2**23


def samples(p):
    sr,data=wavread(p)
    need(sr==rate and data.dtype==np.int16,'需原 48 kHz PCM16 分轨')
    return data.astype(float)/32768


def quantize(data):
    # Use integer stems so subtraction verifies the common voice even across loud transients.
    return np.rint(data*SCALE).astype(np.int64)


def save(p,data):
    need(np.max(abs(data))<SCALE,'分轨削波，请只调整非对白分轨 '+str(p))
    wavwrite(p,rate,(data*256).astype(np.int32))


def source(ep,spec):
    root=ROOT/'作品'
    origin=local(root,spec['origin'])
    need(origin.parent==root and origin!=ep,'独立试听目录与原试镜须分开')
    cross,_,job,previous,*_=assets(origin)
    report=read(origin/'检查/剪辑实测.json')
    base=local(origin,'试剪/'+spec['video']+'.mp4')
    record=report['versions'][spec['video'][0]]
    need(digest(base)==record['movie']==spec['base_hash'] and stream(base,'v')==record['video'],'底片校验失败')
    need(cross['fps']==spec['fps']==30 and report['frames']==spec['frames'],'底片时钟变化')
    start=local(root,read(previous/'剪辑.json')['source'])/'声音/对白.wav'
    proof=read(origin/'声音/落点.json')
    need(proof['voice_source']==digest(start) and proof['gain']==spec['voice_gain']
         and proof['mix']==digest(origin/'声音/混音.wav') and proof['spans']==cross['sound_spans'],'声音母带变化')
    raw=samples(start)
    n=spec['frames']*SP
    dry=np.zeros(n)
    for lo,hi,at in proof['spans']:
        dry[(at-1)*SP:(at+hi-lo)*SP]=raw[(lo-1)*SP:hi*SP]
    original=origin/'声音/对白.wav'
    need(np.array_equal(np.rint(dry*32767),samples(original)*32768),'与原片对白任一样点不一致')
    voice=quantize(dry*proof['gain'])
    # Original Foley stem, no dialogue. Restrict to the agreed key motion, without the old shot's exit.
    lo,hi=spec['key']['source']
    at=spec['key']['dest']
    need(any(a<=lo<=hi<=b and at==k+lo-a for a,b,k in proof['spans']),'原按键与画面错位')
    key=samples(previous/'声音/拟音.wav')[(lo-1)*SP:hi*SP]*proof['gain']
    edge=np.minimum(np.arange(len(key)),np.arange(len(key))[::-1])
    key*=ease(edge/(.012*rate))[:,None]
    touch=np.zeros((n,2))
    touch[(at-1)*SP:(at+hi-lo)*SP]=key
    ref=quantize(samples(origin/'声音/混音.wav'))-voice[:,None]
    lock=dict(movie=spec['base_hash'],video=record['video'],fps=30,frames=spec['frames'],
              samples=n,rate=rate,source_voice=digest(start),original_dry=digest(original),
              gain=proof['gain'],spans=proof['spans'],key_track=digest(previous/'声音/拟音.wav'))
    return base,job,voice,ref,touch,lock,cross['size']


def stems(sound,tag,sc,base,touch,voice,seed):
    n=len(voice)
    out=sound/tag
    out.mkdir(exist_ok=True)
    # Independent seeds keep an individual instrument's tone stable across mix changes.
    def rng(k):return np.random.default_rng(seed+k)
    air=air_track(n,sc['room'],rng(1))*envelope(n,sc['airDB'])
    details=layer(sc['accents'],n,rng(2))
    fx=base*envelope(n,sc['foleyDB'])+details+touch*amp(sc['touch'])
    fx=space(fx,*sc['space'],rng(3))
    score=layer(sc['notes'],n,rng(4),notes=True)
    score=space(score,*sc['hall'],rng(5))*envelope(n,sc['scoreDB'])
    fade=ease(np.minimum(np.arange(n)/(.022*rate),np.arange(n)[::-1]/(.088*rate)))[:,None]
    buses={'环境':air,'拟音':fx}
    if sc['notes']:buses['配乐']=score
    accompaniment=np.zeros((n,2),np.int64)
    for name,track in buses.items():
        printed=quantize(filter_at(track,39,'highpass')*fade)
        save(out/(name+'.wav'),printed)
        accompaniment+=printed
    save(out/'无对白.wav',accompaniment)
    save(out/'混音.wav',voice[:,None]+accompaniment)
    back=wavread(out/'无对白.wav')[1].astype(np.int64)
    mix=wavread(out/'混音.wav')[1].astype(np.int64)
    delta=(mix-back)-voice[:,None]*256
    need(not np.any(delta),'混音对白发生变化')
    return accompaniment


def mux(video,track,path,n):
    subprocess.run(['ffmpeg','-v','error','-nostdin','-y','-i',video,'-i',track,
                    '-map','0:v:0','-map','1:a:0','-c:v','copy','-c:a','aac','-b:a','288k',
                    '-ar',str(rate),'-t',str(n/30),'-movflags','+faststart',path],check=True)


def audition(ep,spec,video):
    """Embed one picture and six lossless stems. Switch gain, never seek, to compare."""
    sound=ep/'声音'
    def encode(path):
        flac=cli('ffmpeg','-nostdin','-v','error','-i',path,'-c:a','flac','-compression_level','5','-f','flac','-')
        raw=subprocess.check_output(['ffmpeg','-v','error','-i','-','-f','s32le','-'],input=flac)
        need(raw==wavread(path)[1].tobytes(),'试听分轨的无损校验失败')
        return base64.b64encode(flac).decode()
    tracks={'voice':sound/'对白母带.wav','0':sound/'原混音去对白.wav'}
    for name in spec['variants']:
        tracks[name[0]]=sound/name[0]/'无对白.wav'
    audio={k:encode(p) for k,p in tracks.items()}
    original=dict(key='0',name='原混音',hint='上一次的木片声和纸笔声。画面采用信封掠镜版。')
    versions=[dict(key=n[0],name=n[2:],hint=h) for n,h in zip(spec['variants'],spec['hints'])]
    info=dict(title=spec['title'],versions=versions+[original],frames=spec['frames'],fps=spec['fps'],
              parts=spec['regions'],start=spec.get('start',versions[0]['key']))
    template=(KIT/'试听.html').read_text()
    page=template.replace('/*INFO*/',json.dumps(info,ensure_ascii=False).replace('<',r'\u003c'))
    page=page.replace('/*AUDIO*/', json.dumps(audio,separators=(',',':')))
    # The player should never decode a second voice or let an embedded audio clock drive the picture.
    with tempfile.TemporaryDirectory(dir=ep) as folder:
        picture=Path(folder)/'picture.mp4'
        cli('ffmpeg','-nostdin','-v','error','-i',video,'-map','0:v:0','-an','-c:v','copy','-movflags','+faststart',picture)
        need(stream(picture,'v')==stream(video,'v'),'试听页画面变动')
        page=page.replace('/*MOVIE*/', base64.b64encode(picture.read_bytes()).decode())
    target=ep/'试剪/试听室.html'
    target.write_text(page)
    return dict(sha256=digest(target),lossless=list(tracks))


def compare(ep):
    spec=read(ep/'剪辑.json')
    exclude_company(spec)
    cfg=read(local(ep,spec['audio']))
    exclude_company(cfg)
    names=spec['variants']
    need(names and len(names)==len(spec['hints'])==len(cfg['variants']) and
         all(re.fullmatch(r'[A-Z]-[\w-]+',s) for s in names) and
         [s[0] for s in names]==list(cfg['variants']),'对照版本与分轨配置不符')
    movie,job,voice,ref,touch,lock,width=source(ep,spec)
    seed=cfg['seed']
    base=layer(cfg['foley'],len(voice),np.random.default_rng(seed))
    results={}
    with tempfile.TemporaryDirectory(dir=ep) as folder:
        tmp=Path(folder)
        sound,play,test=[tmp/k for k in ['声音','试剪','检查']]
        for p in [sound,play,test]:p.mkdir()
        dump(tmp/'制作单.json',job)
        dump(tmp/'后期.json',{'qa_seconds':[]})
        save(sound/'对白母带.wav',voice)
        save(sound/'原混音去对白.wav',ref)
        lock['stem_hash']=digest(sound/'对白母带.wav')
        lock['score_hash']=digest(local(ep,spec['audio']))
        for name in names:
            tag=name[0]
            bed=stems(sound,tag,cfg['variants'][tag],base,touch,voice,seed)
            wav=sound/tag/'混音.wav'
            shutil.copyfile(wav,sound/'混音.wav')
            out=play/(name+'.mp4')
            mux(movie,wav,out,spec['frames'])
            take=dict(output=str(out.relative_to(tmp)),size=width,frames='1:'+str(spec['frames']),clean=True)
            r,_=checks(tmp,'有声试镜',take=take)
            video=stream(out,'v')
            need(video==lock['video'] and r['frames']==lock['frames'],'导出改变了画面')
            lags=r['audio_segments_sec_lag_ms_similarity']
            need(all(t[1]==0 for t in lags),'导出声音有偏移')
            need(r['true_peak_db']<=-1,'峰值过高，只调整非人声分轨')
            solo=bed/float(SCALE)
            rms=lambda x:round(20*np.log10(np.sqrt(np.mean(x**2))+1.e-9),2)
            results[tag]=dict(video=video,audio=stream(out,'a'),mp4=digest(out),wav=digest(wav),
                              lufs=r['integrated_lufs'],true_peak=r['true_peak_db'],
                              voice_max_delta=0,sync=lags,bed_rms=rms(solo),mono_bed_rms=rms(solo.mean(axis=1)))
            print(name,r['integrated_lufs'],'LUFS',r['true_peak_db'],'dBTP',flush=True)
            (test/'有声试镜-实测.json').rename(test/(tag+'-实测.json'))
        need(len({r['audio'] for r in results.values()})==len(names),'音频版本重复')
        need(digest(movie)==lock['movie'] and lock['score_hash']==digest(local(ep,spec['audio'])),'合成过程中源文件变化')
        page=audition(tmp,spec,movie)
        dump(test/'声音实测.json',dict(lock=lock,versions=results,page=page))
        # Avoid presenting just the last version as a master, or copying identical proof sheets.
        for group in ['声音','试剪','检查']:
            dst=local(ep,group)
            dst.mkdir(exist_ok=True)
            for item in (tmp/group).iterdir():
                if item.name=='混音.wav' or item.name.startswith('有声试镜-抽帧'):continue
                dest=dst/item.name
                if item.is_dir():shutil.copytree(item,dest,dirs_exist_ok=True)
                else:item.replace(dest)
    print('底片逐流校验一致。共同人声的全部采样点、原增益与时序一致。')
