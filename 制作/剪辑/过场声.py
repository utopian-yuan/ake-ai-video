"""Dry voice stays on integer sample boundaries. Split the room and mechanically coupled transients around inserts."""
import numpy as np
from scipy.io.wavfile import read as wavread
from 对白 import rate,dump,write,pcm
from 镜表 import need,read,digest,local
from 剪辑.拟音 import gesture,noise,amp
from 取材边界 import exclude_company

def stroke(kind,hz,t,rng):
    u=t/(t[-1]+1/rate)
    tau=2*np.pi
    def fil(lo,hi):return noise(rng,len(t),lo,hi)
    def air(k=1):return fil(k*hz*.58,k*hz*1.8)
    def bell(f,decay):return np.sin(tau*f*t)*np.exp(-t/decay)
    def grains(scale):return np.clip(.89+fil(15,42)*scale,.19,2.4)
    if kind in ['按下','抬键']:
        return gesture(rng,'下压' if kind=='按下' else '回弹',t,hz)
    if kind in ['笔触','短划']:
        pressure=(.17+.83*np.sin(u*np.pi*2.25+.37)**2) if kind=='笔触' else np.abs(np.cos(u*np.pi*3.35))**4
        v=np.exp(-t*140)*.6*(air()+bell(680,.01))
        tone=np.sin(tau*(hz*.54*t+1.1*np.sin(t*80)+.22*fil(45,166)))
        v+=(air()+air(.48)*.82+air(1.43)*.29+tone*.32)*pressure*grains(.49)*np.sin(np.pi*u)**.44
    elif kind in ['掀纸','远去']:
        w=np.exp(-((u-.43)/.255)**2)
        v=(.52*air(.47)+.83*air()+.62*air(1.65))*grains(.22)*w
        hiss=fil(2960,8010)
        for x in rng.random(24)*.85+.05:
            v+=hiss*np.exp(-np.abs(t-t[-1]*x)*rng.uniform(240,690))*rng.uniform(.17,1.12)
        if kind=='远去':v=.51*v+fil(212,1072)*np.sin(np.pi*u)**2
    elif kind in ['纸边','落戳']:
        v=bell(hz*.41,.022)+.61*bell(hz,.014)+fil(110,800)*np.exp(-t*58)
        v+=fil(1450,5600)*np.exp(-t*74)*.96+fil(3800,7900)*np.exp(-np.abs(t-.016)*140)*.59
    elif kind=='木片':
        v=(bell(hz,.174)+bell(hz*2.015,.092)*.32+bell(hz*3.91,.043)*.18+.058*air(1.25)*np.exp(-58*t))*(1-np.exp(-540*t))
        v+=.05*bell(hz*1.006,.29)
    elif kind=='回执':
        v=bell(hz,.065)*.81+bell(hz*2.018,.026)*.18
        r=np.maximum(0,t-.075)
        v+=np.sin(tau*hz*1.497*r)*np.exp(-r/.091)*(1-np.exp(-830*r))
    else:raise ValueError('未知声音 '+kind)
    v*=np.minimum(1,t/.00045)*np.clip((1-u)*16,0,1)
    return v/max(1e-6,np.max(abs(v)))

def mix(ep,spec,origin):
    cfg=read(local(ep,spec['audio']));exclude_company(cfg)
    rng=np.random.default_rng(cfg['seed'])
    src=origin/'声音';out=ep/'声音';out.mkdir(exist_ok=True)
    n=spec['shots'][-1][1];sp=rate//spec['fps'];N=n*sp
    old=read(src/'落点.json')
    orig=local(origin.parent,read(origin/'剪辑.json')['source'])/'声音/对白.wav'
    need(old['voice_sha256']==digest(orig),'母带与干声不同步')
    dry=pcm(orig).astype(float)
    hz,m=wavread(src/'混音.wav')
    need(hz==rate and m.shape==(len(dry),2),'原音声道或长度有误')
    prev=m/32768.-dry[:,None]*old['gain']
    voice=np.zeros(N)
    # Keep real dialogue intact. Only the foley tails can ring into an edit.
    effects=np.zeros((N,2));weight=np.zeros(N)
    for a,b,at in spec['sound_spans']:
        x,y,z=(a-1)*sp,b*sp,(at-1)*sp
        voice[z:z+y-x]=dry[x:y]
        left=min(x,z,rate//86);right=min(len(dry)-y,N-(z+y-x),int(.125*rate))
        sub=prev[x-left:y+right]
        env=np.ones(len(sub))
        if left:env[:left]=np.sin(np.linspace(0,np.pi/2,left))**2
        if right:env[-right:]=np.cos(np.linspace(0,np.pi/2,right))**2
        effects[z-left:z-left+len(sub)]+=sub*env[:,None]
        weight[z-left:z-left+len(sub)]+=env
    room=noise(rng,N,125,560)[:,None]*amp(-57)*np.clip(1-weight[:,None],0,1)
    extra=np.zeros_like(effects);log=[]
    for kind,f,duration,level,pan,pitch,why in cfg['events']:
        t=np.arange(round(rate*duration/1000))/rate;start=(f-1)*sp
        need(0<=start and start+len(t)<=N and abs(pan)<=1 and level<0 and why.strip(),'拟音超界或缺动机')
        sig=stroke(kind,pitch,t,rng)*amp(level)
        if kind=='远去':pan=np.linspace(-.18,.67,len(t))
        stereo=np.array([np.sqrt(1-pan),np.sqrt(1+pan)]).T
        extra[start:start+len(t)]+=sig[:,None]*stereo
        log.append(dict(frame=f,sample=start,event=kind,reason=why))
    mix=voice[:,None]*old['gain']+effects+room+extra
    need(abs(mix).max()<=.91,'请避开人声峰值')
    write(out/'过场拟音.wav',extra)
    write(out/'对白.wav',voice);write(out/'混音.wav',mix)
    check=pcm(out/'对白.wav')
    need(all(np.max(abs(check[(k-1)*sp:(k+b-a)*sp]-dry[(a-1)*sp:b*sp]))<=1/32768 for a,b,k in spec['sound_spans']),'对白样点变动')
    dump(out/'落点.json',dict(voice_source=old['voice_sha256'],gain=old['gain'],mix=digest(out/'混音.wav'),spans=spec['sound_spans'],events=log))
