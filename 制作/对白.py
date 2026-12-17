"""Rebuild dialogue and subtitle/animation timing without changing delivery speed."""
from pathlib import Path
import sys, json, wave, subprocess, hashlib, re
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
rate=48000
def dump(p,o):
    p.write_text(json.dumps(o,ensure_ascii=False,indent=2)+'\n')
def pcm(file):
    args=['ffmpeg','-loglevel','error','-i',str(file),'-ar',str(rate),'-ac','1','-f','f32le','-']
    return np.frombuffer(subprocess.check_output(args),dtype='<f4')
def write(file,track):
    with wave.open(str(file),'wb') as w:
        w.setnchannels(1 if track.ndim==1 else track.shape[1]);w.setsampwidth(2);w.setframerate(rate)
        if np.abs(track).max()>=1:raise ValueError('音量削波')
        w.writeframes(np.rint(track*32767).astype('<i2').tobytes())
def srt_time(ms):
    return f'{ms//3600000:02d}:{ms//60000%60:02d}:{ms//1000%60:02d},{ms%1000:03d}'
def produce(episode):
    out=episode/'声音';out.mkdir(exist_ok=True)
    job=json.loads((episode/'制作单.json').read_text())
    sources={k:ROOT/job['voice_root']/v for k,v in job['sources'].items()}
    track=[]; chars=[]; cuts=[]; t=0
    for k,a,b in job['cuts_ms']:
        d=sources[k];fn=d/'旁白.mp3';js=d/'纯台词时间戳.json'
        if not js.exists():js=d/'逐字符时间戳.json'
        align=json.loads(js.read_text())
        if js.name=='逐字符时间戳.json' and re.search(r'\[[^\]]+\]',align['text']):
            raise ValueError('先去掉表演提示的时间戳条目，保留原音频的绝对时间')
        segment=pcm(fn)[a*48:b*48].copy()
        assert len(segment)==(b-a)*48,(k,a,b,len(segment))
        # De-click only at preselected, silent edit points. No extra pauses.
        if t:segment[:96]*=np.linspace(0,1,96)
        if b!=align['duration_ms']:segment[-96:]*=np.linspace(1,0,96)
        track.append(segment)
        cuts.append(dict(take=k,start_ms=t,in_ms=a,out_ms=b,voice_id=align.get('voice_id'),model_id=align.get('model_id'),sha256=hashlib.sha256(fn.read_bytes()).hexdigest()))
        for c in align['characters']:
            if c['char'].strip() and a<=c['start_ms']<b:
                chars.append(dict(char=c['char'],start_ms=t+c['start_ms']-a,end_ms=t+min(b,c['end_ms'])-a,take=k))
        t+=b-a
    voice=np.concatenate(track)
    write(out/'对白.wav',voice)
    lines=job['captions_ms']
    normalize=lambda s:re.sub(r'[^一-鿿A-Za-z0-9]','',s)
    transcript=''.join(c['char'] for c in chars)
    if normalize(transcript)!=normalize(''.join(s for a,b,s in lines)):
        raise ValueError('对齐表与字幕不一致 '+transcript)
    (out/'口播稿.txt').write_text(transcript+'\n')
    (out/'字幕.srt').write_text('\n'.join(f'{i+1}\n{srt_time(a)} --> {srt_time(b)}\n{s}\n' for i,(a,b,s) in enumerate(lines))+'\n')
    assert all(0<=a<b<=t and (not i or lines[i-1][1]<=a) for i,(a,b,s) in enumerate(lines))
    fps=job['fps'];frames=int(np.ceil(t*fps/1000))
    assert job['shots'][0][0]==1 and job['shots'][-1][1]==frames
    assert all(not i or j[0]==job['shots'][i-1][1]+1 for i,j in enumerate(job['shots']))
    # Mouth intensity uses speech, not punctuation or music. 55ms anticipation, soft release.
    power=[]
    for f in range(frames):
        mid=int((f/fps+.044)*rate)
        w=voice[max(0,mid-1584):mid+1584]
        db=20*np.log10(1e-6+np.mean(w*w)**.5) if len(w) else -120
        power.append(float(np.clip((db+43)/28,0,1))**1.5)
    mouth=np.convolve(power,[.27,.57,.16],'same')
    dump(out/'时间线.json',dict(duration_ms=t,frames=frames,takes=cuts,characters=chars,mouth=np.round(mouth,4).tolist()))
    print(t,frames,transcript)
if __name__=='__main__':produce(Path(sys.argv[1]).resolve())
