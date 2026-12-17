"""Character cues for a short acted take. All times are absolute, on the untouched recording."""
import json,re,sys
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from 对白 import pcm,dump
from 镜表 import read,need,local,digest
from 取材边界 import exclude_company

def notes(ep):
    src=local(ep,'原稿/发音落点.txt')
    rows=[]
    for segment in src.read_text().splitlines():
        ls=segment.split('#')[0].strip()
        if not ls:continue
        char,syllable,*ms=ls.split()
        a,m,b=map(int,ms)
        need((not rows or rows[-1][-1]<=a) and 0<=a<m<b and re.fullmatch('[a-z]+',syllable),
             '请检查起音、主元音与收尾 '+char)
        rows.append((char,syllable,a,m,b))
    return rows

def align(ep):
    """Make a separate, hand-checked character track; never touch the service response."""
    directory=local(ep,'声音/原声')
    raw=read(directory/'逐字符时间戳.json')
    exclude_company(raw['text'])
    script=local(ep,'原稿/采用稿.txt').read_text().strip()
    skipped={i for m in re.finditer(r'\[[^]]*\]',raw['text']) for i in range(m.start(),m.end())}
    pure=[c for c in raw['characters'] if c['index'] not in skipped]
    need(''.join(c['char'] for c in pure)==script,'表演提示与采用稿不对应')
    rows=notes(ep)
    need(''.join(r[0] for r in rows)==re.sub(r'[^一-鿿]','',script),'发音稿和纯台词不一致')
    need(rows[-1][-1]<=raw['duration_ms'],'超出原声')
    track=[]
    j=0
    for i,c in enumerate(pure):
        if re.fullmatch('[一-鿿]',c['char']):
            ch,py,s,m,e=rows[j]
            j+=1
        else:
            s=e=track[-1]['end_ms'] if track else 0
        track.append(dict(index=i,char=c['char'],start_ms=s,end_ms=e,raw_index=c['index'],
                          original_ms=[c['start_ms'],c['end_ms']]))
    info={k:raw[k] for k in ('duration_ms','time_unit','audio_file','voice_id','model_id','speed')}
    info.update(text=script,characters=track,method='手工听辨，依据实际声波调整表演落点，原始位置见 original_ms',
                notes=digest(ep/'原稿/发音落点.txt'),audio=digest(directory/'旁白.mp3'))
    dump(directory/'纯台词时间戳.json',info)

# Five vowel shapes plus compressed lips and a narrow airflow shape.
SHAPES=('A','E','I','O','U','M','F')
def viseme(s):
    tail=re.sub('^(zh|ch|sh|[bpmfdtnlgkhjqxrzcsyw])','',s)
    if tail in ('i','ing','in'):return 'I'
    if tail in ('u','iu','ou','ui'):return 'U'
    if tail in ('ong','o','uo'):return 'O'
    if 'a' in tail:return 'A'
    return 'E'

def score(ep):
    """Turn vowel targets and consonant closures into overlapping, editable shape tracks."""
    rows=notes(ep)
    clock=read(ep/'声音/时间线.json')
    source=read(ep/'声音/原声/纯台词时间戳.json')
    need(source['notes']==digest(ep/'原稿/发音落点.txt') and source['audio']==digest(ep/'声音/原声/旁白.mp3'),
         '原声或发音表变动，请重做纯台词时标')
    need([(c['char'],c['start_ms'],c['end_ms']) for c in clock['characters'] if re.fullmatch('[一-鿿]',c['char'])]
         ==[(r[0],r[2],r[4]) for r in rows],'本轮口型需要未剪切的单段原声')
    wav=pcm(ep/'声音/对白.wav')
    keys={}
    def set_key(ms,form=None,strength=1):
        vec=np.zeros(len(SHAPES))
        if form:vec[SHAPES.index(form)]=strength
        keys[round(ms)]=vec
    set_key(0)
    marks=[]
    for i,(ch,py,a,m,b) in enumerate(rows):
        v=viseme(py)
        nxt=rows[i+1][2] if i+1<len(rows) else clock['duration_ms']+200
        prev=rows[i-1][4] if i else -100
        voiced=wav[a*48:b*48]
        level=20*np.log10(1.e-6+np.sqrt(np.mean(voiced**2)))
        amp=float(np.clip(.95+(level+18)*.017,.57,1.0))
        if a-prev>=95:set_key(max(0,a-70))
        before=py[0] in 'bpm'
        if before:
            set_key(a-18,'M',1)
            set_key(a+min(33,(m-a)*.43),'M',1)
        elif py[0]=='f':set_key(a,'F',.96)
        elif py.startswith(('sh','x','q','j','s','y')):set_key(a-6,'I',.66)
        elif py[0]=='w':set_key(a-12,'U',.88)
        elif a-prev>70:set_key(a-5,v,.33*amp)
        else:set_key(a-3,v,.37*amp)
        set_key(m-12,v,amp)
        if b-m>=70:
            set_key(b-37,('I' if py.endswith('i') and v=='A' else v),amp*.78)
        if nxt-b>=95:set_key(b+15)
        marks.append(dict(char=ch,pinyin=py,ms=[a,m,b],form=v,closure=before,level_db=round(float(level),2)))
    set_key(clock['duration_ms'])
    times=sorted(keys)
    track=[]
    for f in range(1,clock['frames']+1):
        x=(f-.5)*1000/30
        j=int(np.searchsorted(times,x,side='right'))
        a,b=times[j-1:j+1]
        t=(x-a)/(b-a);t=t*t*(3-2*t)
        track.append(dict(zip(SHAPES,(keys[a]*(1-t)+keys[b]*t).round(5).tolist())))
    dump(ep/'声音/口型.json',dict(fps=30,source=digest(ep/'声音/对白.wav'),notes=marks,weights=track))
    print('对白',len(marks),'个字，',len(track),'帧，双唇闭合',[(m['char'],round(m['ms'][0]*.03+.5)) for m in marks if m['closure']])

if __name__=='__main__':
    folder=Path(sys.argv[1]).resolve()
    exclude_company(str(folder))
    {'align':align,'score':score}[sys.argv[2]](folder)
