"""Local, frame-cued post sound for auditioning edits against the existing dry voice."""
from pathlib import Path
import numpy as np
from scipy.io.wavfile import read as wavread
from scipy.signal import butter, sosfilt
from 对白 import pcm,write,rate,dump
from 镜表 import need,read,digest
from 取材边界 import exclude_company
def amp(db):return 10**(db/20)

def noise(rng,n,low,high):
    t=sosfilt(butter(2,[low,high],fs=rate,btype='bandpass',output='sos'),rng.standard_normal(n))
    return t/max(1e-10,t.std())

def gesture(rng,kind,t,hz):
    # The strike has a short friction burst and several inharmonic, damped body modes.
    def air(freq):return noise(rng,len(t),freq*.54,freq*1.88)
    def modes(partials):
        return sum(v*np.sin(2*np.pi*hz*f*t)*np.exp(-t*1000/decay) for f,v,decay in partials)
    u=t/(t[-1]+1/rate)
    if kind=='掠过':
        sig=(air(hz)+.19*air(hz*2.2))*np.sin(np.pi*u)**2
    elif kind in ('摩擦','键程'):
        grain=np.clip(1+noise(rng,len(t),14,57)*.61,0,2)
        sig=air(hz)*grain*np.sin(u*np.pi)**1.4
    elif kind=='陶瓷':
        sig=modes([(1,1,43),(1.034,.44,56),(2.17,.32,19),(3.62,.15,11)])+.42*air(3000)*np.exp(-t*290)
    elif kind=='桌面':
        sig=modes([(1,1,28),(1.65,.54,19),(3.73,.3,9)])+air(240)*np.exp(-t*64)
    elif kind=='触键':
        sig=modes([(1,.7,5.6),(1.79,.51,4),(3,.17,1.7)])+air(3370)*np.exp(-t*344)
    elif kind in ('下压','回弹'):
        down=kind=='下压'
        sig=modes([(.52,.61,12),(1,.78,7),(1.81,.8,7.6),(3.14,.63,3.1),(4.32,.26,4.4)])
        sig+=air(hz*.8)*np.exp(-t*125)*.75+air(3680)*np.exp(-t*310)*1.22
        # Small double impulse of the switch, not a second press.
        r=t-(.0065 if down else .0039)
        sig+=air(2320)*np.where(r>0,np.exp(-r*269),0)*.74
        if not down:sig+=modes([(1.92,.12,28),(1.96,.11,24)])
    else:raise ValueError('未知拟音 '+kind)
    sig*=np.minimum(1,t/.00032)*np.clip((1-u)*9,0,1)
    return sig/max(.000001,abs(sig).max())

def design(src,specfile,out,fps=30):
    spec=read(specfile);exclude_company(spec)
    rng=np.random.default_rng(spec['seed'])
    dry=src/'声音/对白.wav'
    voice=pcm(dry).astype(float)
    old_rate,old_fx=wavread(src/'声音/拟音.wav')
    need(old_rate==rate and old_fx.shape==(len(voice),2),'原片分轨规格不符')
    gain=min(1.12,.864/max(.001,np.max(abs(voice[:,None]+old_fx/32767.))))
    f=np.arange(len(voice))*(fps/rate)+1
    h=spec['hush'];need(len(h)==4 and h==sorted(h),'环境抽静区间需为四个顺序帧')
    dip=np.interp(f,h,[1,.19,.19,1])
    bed=noise(rng,len(f),98,410)
    room=np.stack([bed*.85+.35*noise(rng,len(f),155,1830) for _ in range(2)],axis=1)
    room*=amp(spec['room_db'])*dip[:,None]
    room*=np.minimum(1,np.minimum(f-1,len(f)*fps/rate+1-f)/1.5)[:,None]
    fx=np.zeros_like(room);events=[]
    for kind,frame,ms,length,db,pan,hz,why in spec['events']:
        start=round(rate*((frame-1)/fps+ms/1000))
        n=round(rate*length/1000)
        need(0<=start<start+n<=len(f) and n>4 and -1<=pan<=1 and db<0 and why.strip(),'声效超界或无动机 '+kind)
        v=gesture(rng,kind,np.arange(n)/rate,hz)*amp(db)
        fx[start:start+n]+=v[:,None]*np.sqrt([1-pan,1+pan])
        events.append(dict(event=kind,action=why,frame=frame,sample=start,ms=round(1000*start/rate,2)))
    # All three versions keep the original timing, center position and voice gain.
    mix=(voice[:,None]+fx+room)*gain
    need(abs(mix).max()<.94,'拟音与人声叠加后峰值过大，请调低拟音')
    oldrate,orig=wavread(src/'声音/混音.wav')
    need(oldrate==rate and np.max(np.abs(orig/32767.-(voice[:,None]+old_fx/32767.)*gain))<.0001,'与原片对白增益不符')
    out.mkdir(exist_ok=True,parents=True)
    for name,data in [('环境',room),('拟音',fx),('混音',mix)]:write(out/(name+'.wav'),data)
    dump(out/'落点.json',dict(voice_sha256=digest(dry),gain=gain,events=events,
        mix_sha256=digest(out/'混音.wav'),samples=len(f),sample_rate=rate))
