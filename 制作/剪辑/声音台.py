"""Offline, deterministic sound palette for frame-scored listening tests at 48 kHz."""
import numpy as np
from scipy.signal import butter, sosfilt, fftconvolve
from 对白 import rate
from 镜表 import need
from 剪辑.拟音 import noise, amp, gesture

TAU=2*np.pi


def filter_at(x,hz,kind='lowpass'):
    return sosfilt(butter(2,hz,fs=rate,btype=kind,output='sos'),x,axis=0)


def ease(x):
    v=np.clip(x,0,1)
    return v*v*(3-2*v)


def bell(x,width):
    return np.exp(-.5*(x/width)**2)


def peak(x):
    return x/max(np.max(np.abs(x)),1.e-10)


def hz(note):
    return 440*2**((note-69)/12)


def pan(x,pos):
    p=np.array(pos)
    return np.stack([x*np.sqrt(1-p),x*np.sqrt(1+p)],axis=1)


def space(x,decay,wet,rng):
    """Two decorrelated reflection tails. The direct sound is untouched."""
    if not wet or not np.any(x):return x
    t=np.arange(round(decay*rate))/rate
    tail=np.zeros_like(x)
    for ch in (0,1):
        ir=noise(rng,len(t),150,5000)*ease((t-.009)/.027)*np.exp(-7*t/decay)
        ir/=np.linalg.norm(ir)
        for k,g in ((.008,.58),(.012,.39),(.017,.49),(.027,.35),(.04,.28)):
            ir[int((k+rng.uniform(-.002,.002))*rate)]+=g
        source=x[:,ch]*.7+x[:,1-ch]*.3
        tail[:,ch]=fftconvolve(source,ir)[:len(x)]
    return x+tail*wet


def contact(kind,t,f,rng):
    """Transient, material resonance and friction evolve separately."""
    length=t[-1]+1/rate
    u=t/length
    air=lambda a,b:noise(rng,len(t),a,b)
    def body(modes):
        return sum(a*np.sin(TAU*f*r*t)*np.exp(-t/s) for r,a,s in modes)
    if kind in ('按下','抬键'):
        return gesture(rng,'下压' if kind=='按下' else '回弹',t,f)
    if kind in ('铅笔','圈线','快写'):
        # A low rub, intermittent graphite chatter and the wooden shaft on the page.
        dust=air(2500,9200)
        rub=air(460,2800)
        push=air(12,72)
        gate=.64+.31*np.cos(u*TAU*(1.66 if kind=='圈线' else .97)+.32)
        if kind=='快写':gate=.08+.87*np.sin(u*np.pi*3.1)**4
        grit=.18+np.clip(.75+push*.46,.04,1.8)
        travel=(.39*rub+.41*dust+.70*air(f*.82,1.13*f))*grit*gate
        skritch=np.sin(TAU*(f*.49*t+.49*np.sin(TAU*11*t)+.094*push))
        x=(travel+.47*skritch*gate)*ease(u/.053)*ease((1-u)/.22)
        x+=1.14*body([(1,.65,.009),(.27,1,.016)])+.59*dust*np.exp(-t/.003)
    elif kind in ('翻页','揭起','入袋','折纸','擦镜'):
        # A few creases break at specific times. A sheet sliding has fewer impulses.
        lo=air(130,f*.93)
        mid=air(f*.69,f*2.15)
        top=air(3210,9180)
        envelope=bell(u-.39,.205)
        cracks=11
        if kind=='揭起':envelope=bell(u-.18,.102)+.42*bell(u-.52,.19);cracks=18
        if kind=='折纸':envelope=bell(u-.64,.192)+.34*bell(u-.24,.077);cracks=7
        if kind=='入袋':envelope=bell(u-.64,.22);cracks=4
        if kind=='擦镜':
            center=.69
            envelope=bell(u-center,.148)
            lo=air(71,477)
            mid=air(510,1510)*.66
            top*=.45
            cracks=5
        friction=(.92*lo+.69*mid+.16*top)*(.94+.20*air(6,31))*envelope
        x=friction.copy()
        for z in rng.uniform(.06,.93,cracks):
            start=int(len(t)*z)
            l=min(len(t)-start,round(rate*.037))
            a=np.arange(l)/rate
            weight=(.04+envelope[start])*rng.uniform(.6,2.15)
            crimp=np.sin(TAU*rng.uniform(680,4800)*a)*.76+top[start:start+l]*.66+mid[start:start+l]*.48
            x[start:start+l]+=crimp*weight*np.exp(-a/rng.uniform(.0019,.009))*ease(a/.0005)
        if kind=='擦镜':
            x+=.73*np.sin(TAU*(315*t-123*t*t/length))*envelope
            x+=1.3*air(112,690)*bell(u-.72,.061)
    elif kind in ('纸角','封口','邮戳','脚步','木鱼','擒纵','瓷杯'):
        modes={
            '封口':[(1,1,.023),(2.32,.59,.012),(4.3,.34,.015)],
            '纸角':[(1,.72,.014),(1.88,.31,.01),(3.1,.41,.008)],
            '邮戳':[(1,1.3,.047),(2.21,.65,.024),(3.39,.59,.014),(7.13,.48,.011)],
            '脚步':[(1,.71,.026),(2.5,.72,.013),(4.28,.42,.007)],
            '木鱼':[(1,1,.047),(1.35,.55,.028),(2.41,.28,.019),(4.5,.22,.008)],
            '擒纵':[(1,1,.019),(1.56,.62,.008),(3.09,.51,.012)],
            '瓷杯':[(1,1,.093),(1.019,.45,.057),(2.51,.39,.034),(3.74,.3,.026)]}
        x=body(modes[kind])
        dry=kind in ('纸角','封口')
        x+=air(114,1320)*np.exp(-t/(.022 if dry else .009))*.74
        x+=air(1900,8600)*np.exp(-t/.005)*(.77 if dry else .31)
        if kind in ('邮戳','封口','擒纵'):
            y=np.maximum(t-(.019 if kind=='邮戳' else .009),0)
            x+=(.38*air(1300,4200)+.76*np.sin(TAU*y*f*1.27))*np.exp(-y/.009)*ease(y/.0004)
    elif kind=='轻风':
        x=(air(.32*f,1.17*f)+air(f,3*f)*.21)*np.sin(np.pi*u)**2
    elif kind=='鸟鸣':
        cycle=t*7.1
        phrase=bell(cycle-.5,.22)+.51*bell(cycle-1.2,.18)+.27*bell(cycle-1.94,.17)
        phase=np.cumsum(f*(1+.17*np.sin(TAU*cycle-.62)-.32*u)+air(15,200)*21)/rate
        x=(np.sin(TAU*phase)+.18*np.sin(2*TAU*phase)+.071*air(f*.6,2*f))*phrase
    elif kind=='心跳':
        x=body([(1,.94,.077),(1.99,.33,.047),(2.8,.14,.027)])
        x+=.78*np.sin(TAU*f*(t+.028*(1-np.exp(-t*74))))*np.exp(-t/.094)
        x+=.72*air(110,390)*np.exp(-t/.022)
    elif kind=='发条':
        # Short metal release, followed by a quieter woody pawl.
        x=body([(1,.91,.028),(2.76,.44,.009),(3.52,.5,.011),(.49,.61,.037)])
        x+=.81*air(2100,6710)*np.exp(-t/.0034)
        z=np.maximum(0,t-.026)
        x+=ease(z/.001)*np.exp(-z/.012)*(.68*np.sin(TAU*.46*f*z)+.36*air(384,1973))
    elif kind=='张力':
        curve=ease(u)
        x=(air(150,630)+.17*air(1200,4700)+.22*air(395,1495))*curve**2
        x+=np.sin(np.cumsum(TAU*f*2**(1.26*curve)/rate))*.23*curve
    elif kind=='滑音':
        pitch=np.cumsum(TAU*f*2**(-1.43*ease(u)+.06*np.sin(15*t))/rate)
        x=(np.sin(pitch)+.38*np.sin(2*pitch)+.2*np.sin(3*pitch))*np.sin(np.pi*u)**1.3
    else:raise ValueError('未知拟音 '+kind)
    return peak(x*ease(t/.00055)*ease((1-u)/.061))


def instrument(kind,t,f,rng):
    """Pitch in Hz. No borrowed recordings or melodic loops."""
    d=t[-1]+1/rate
    phase=TAU*f*t
    air=lambda a,b:noise(rng,len(t),a,b)
    if kind in ('拨弦','低音提琴'):
        low=kind=='低音提琴'
        # A plucked string's pick position, attack chirp, inharmonicity and damper.
        p=rng.uniform(.163,.224)
        b=.000115 if low else .000048
        phase+=TAU*f*.00046*(1-np.exp(-t/.033))
        x=np.zeros_like(t)
        for k in range(1,min(28,int(11800/f))):
            q=k*f
            box=.79+.44*bell(q-390,74)+.58*bell(q-161,39)+.5*bell(q-756,172)
            a=box*np.sin(k*np.pi*p)*np.sin(k*np.pi*.365)/k**1.24
            tail=(.34 if low else .158)/(1+.049*k**1.41)
            vibration=np.sin(phase*k*np.sqrt(1+b*k*k))
            x+=a*vibration*np.exp(-t/tail)
        x+=.12*air(657,3520)*np.exp(-t/.009)+.11*air(80,350)*np.exp(-t/.026)
        x*=ease(t/.0022)
    elif kind=='低音管':
        breath=air(540,2570)
        phase+=TAU*f*(-.00076*(1-np.exp(-t/.013))+.0001*np.sin(32*t))
        x=sum(np.sin(k*phase)*a for k,a in enumerate([0,.86,.35,.71,.24,.26,.12,.08,.058,.038,.03,.02]))
        x+=.14*breath
        x*=ease(t/.025)*(.57+.49*np.exp(-t/.068))*ease((d-t)/.077)
    elif kind in ('木琴','玻璃','回音','电钢琴'):
        modes={
            '木琴':[(1,1,.18),(3.96,.32,.046),(9.8,.14,.019)],
            '玻璃':[(1,1,.48),(2.013,.18,.19),(2.754,.29,.16),(5.46,.11,.084),(7.1,.052,.031)],
            '回音':[(1,1,.47),(1.005,.31,.28),(2,.16,.28),(3,.053,.17)],
            '电钢琴':[(1,1,1.02),(1.003,.29,.78),(2.004,.22,.41),(3.02,.12,.24),(4.024,.036,.26),(7.19,.027,.09)]}
        x=sum(vol*np.sin(k*phase+.1*np.sin(phase*2)*np.exp(-t/.096))*np.exp(-t/decay)
              for k,vol,decay in modes[kind] if k*f<17300)
        x+=.103*air(321,2420)*np.exp(-t/.014)
        x*=ease(t/(.003 if kind in ('木琴','玻璃') else .016))
    elif kind in ('星云','暗弦','脉冲'):
        dark=kind!='星云'
        x=np.zeros_like(t)
        for k in range(1,8 if dark else 5):
            for detune in (-.0042,.0001,.0052):
                ph=rng.uniform(0,TAU)
                x+=np.sin(k*phase*(1+detune)+ph+.19*np.sin(4.8*t+ph))/k**(1.43 if dark else 1.94)
        if kind=='脉冲':
            x*=ease(t/.009)*np.exp(-t/.132)
        else:
            x*=ease(t/min(d*.38,.62))*ease((d-t)/min(d*.52,.73))
    else:raise ValueError('未知乐器 '+kind)
    return peak(x*ease((d-t)/min(d*.27,.094)))


def layer(events,n,rng,notes=False):
    out=np.zeros((n,2))
    for kind,frame,ms,level,panpos,tone in events:
        a=round((frame-1)*rate/30)
        size=round(ms*rate/1000)
        need(0<=a<n and size>0 and a+size<=n and level<0, f'{kind} 声音范围错误 {frame} {ms}')
        t=np.arange(size)/rate
        sig=instrument(kind,t,hz(tone),rng) if notes else contact(kind,t,tone,rng)
        p=np.linspace(*panpos,size) if isinstance(panpos,list) else panpos
        need(np.max(np.abs(p))<=1,'声像超界')
        out[a:a+size]+=pan(sig*amp(level),p)
    return out


def air_track(n,cfg,rng):
    t=np.arange(n)/rate
    wind=noise(rng,n,107,489)
    motor=np.sin(TAU*151*t+.23*np.sin(6*t))+.27*np.sin(TAU*294.8*t)
    bed=.71*wind+.23*motor
    out=np.zeros((n,2))
    for c in range(2):
        waves=noise(rng,n,335,2240)+.28*noise(rng,n,1200,6120)
        surf=(.3+bell(t-4.4-.09*c,.94)+.58*bell(t-8.13-.05*c,1.38)+.82*bell(t-14.4,.73))
        out[:,c]=bed+.42*noise(rng,n,135,740)+waves*surf*cfg['waves']
    return out*amp(cfg['db'])


def envelope(n,points):
    """Gain breakpoints use the project's one-based frame clock, in decibels."""
    a,b=zip(*points)
    need(list(a)==sorted(set(a)),'音量控制点应按时间排列')
    env=np.interp(np.arange(n), (np.array(a)-1)*rate/30,[amp(db) for db in b])
    return env[:,None]
