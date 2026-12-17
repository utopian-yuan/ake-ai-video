"""镜表有 source_audio 才接原作。以镜头入点为样本零点，独立核对音轨与尾韵。"""
from pathlib import Path
import tempfile
import numpy as np
from scipy.io.wavfile import read as wavread, write as wavwrite
from 镜表 import digest, local, read, need, signature
from 对白 import dump, rate
from 多路 import sound_stamp
from 剪辑.场景混音 import SP, BUSES, PRINTS, stamp
from 剪辑.声音设计 import project

def inputs(ep,job,plan):
    timing={k:(a,b) for a,b,k,_ in job['shots']}
    rows=[]
    for item in plan['director'].get('source_audio',[]):
        k=item['shot']
        s=plan['shots'][k]
        need(s['type']=='screen' and s['source']==item['source'],k+' 原声与原画来源不符')
        a,b=timing[k]
        parts=[]
        for obj in item['files']:
            file=local(ep,obj['src'])
            need(file.suffix=='.wav' and digest(file)==obj['sha256'],k+' 原声版本有变')
            parts.append(file)
        length=(b-a+1)*SP
        tail=item.get('tail_ms',0)
        need(type(tail)==int and 0<=tail<=3000 and parts,k+' 原作尾韵无效')
        duration=length+tail*(rate//1000)
        start=(a-1)*SP
        need(not rows or start>=rows[-1][0]+rows[-1][1],k+' 原声重叠，请重排')
        rows.append((start,duration,item,parts))
    key=signature(digest(Path(__file__)),[(a,b,x) for a,b,x,_ in rows])
    return rows,key

def verify(ep,job,plan,state):
    rows,key=inputs(ep,job,plan)
    need(rows and state.get('source_audio')==key,'原片、声画入点或尾韵有变，重新 mix')

def overlay(ep,job,plan):
    base=ep/'声音'
    state=read(base/'来源校验.json')
    rows,key=inputs(ep,job,plan)
    need(rows,'原作声音未指定')
    report=read(base/'分轨校验.json')
    peaks={bus:0 for bus in BUSES}
    voice=wavread(base/'对白.wav',mmap=True)[1]
    with tempfile.TemporaryDirectory(dir=base) as tmp:
        tmp=Path(tmp)
        for bus in BUSES[:3]:
            data=wavread(base/(bus+'.wav'),mmap=True)[1]
            if bus=='环境':
                data=data.copy()
                for start,n,item,paths in rows:
                    blocks=[]
                    for f in paths:
                        sr,x=wavread(f)
                        need(sr==rate and x.dtype==np.int16 and x.ndim==2 and x.shape[1]==2,
                             '请提供同画面对应的 48 kHz PCM16 双声道 '+f.name)
                        blocks.append(x)
                    y=np.concatenate(blocks).astype(float)
                    need(len(y)==n and start+n<=len(voice),'原片声音样本数与镜长不符 '+item['shot'])
                    need(not np.any(voice[start:start+n]),'原片与解说重叠 '+item['shot'])
                    a,b=[round(ms*rate/1000) for ms in item['fade_ms']]
                    need(min(a,b)>=0 and a+b<=n,'淡入淡出范围有误')
                    if a:y[:a]*=np.sin(np.linspace(0,np.pi/2,a))[:,None]**2
                    if b:y[-b:]*=np.cos(np.linspace(0,np.pi/2,b))[:,None]**2
                    w=data[start:start+n].astype(np.int64)+np.rint(y*256*10**(item['db']/20)).astype(np.int64)*256
                    need(np.abs(w).max()<2**31,'原片声音削波')
                    data[start:start+n]=w
            wavwrite(tmp/(bus+'.wav'),rate,data)
        buses=[wavread(tmp/(bus+'.wav'),mmap=True)[1] for bus in BUSES[:3]]
        for bus,withvoice in [('无对白',False),('混音',True)]:
            data=np.empty((len(voice),2),dtype='<i4')
            for a in range(0,len(voice),rate):
                sel=slice(a,a+rate)
                w=sum(x[sel].astype(np.int64) for x in buses)
                if withvoice:w+=voice[sel,None].astype(np.int64)*65536
                need(np.abs(w).max()<2**31,bus+' 削波')
                data[sel]=w
            wavwrite(tmp/(bus+'.wav'),rate,data)
        all_stems={k:wavread(tmp/(k+'.wav'),mmap=True)[1] for k in BUSES}
        for a in range(0,len(voice),rate):
            t=slice(a,a+rate)
            for k,y in all_stems.items():peaks[k]=max(peaks[k],int(abs(y[t].astype(np.int64)).max()))
            bed=sum(x[t].astype(np.int64) for x in buses)
            need(np.array_equal(bed,all_stems['无对白'][t]),'原片分轨回读错误')
            need(np.all(all_stems['混音'][t]-bed==voice[t,None].astype(np.int64)*65536),'原声改变了对白')
        report['peak_dbfs']={k:round(float(20*np.log10(v/2**31)),2) if v else None for k,v in peaks.items()}
        report['source_audio']=[dict(start_sample=a,length=b,**item) for a,b,item,_ in rows]
        dump(tmp/'分轨校验.json',report)
        state.update(score=stamp(tmp,project(plan,job)),source_audio=key)
        for name in PRINTS:(tmp/name).replace(base/name)
        state['mix']=sound_stamp(ep,job,'mix')
        dump(tmp/'来源校验.json',state)
        (tmp/'来源校验.json').replace(base/'来源校验.json')
    print('原片声',len(rows),'段，含尾韵，不改对白，峰值 dBFS',report['peak_dbfs'])
