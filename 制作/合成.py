"""Verify the render cadence, mux the edit on a 30 fps clock and burn clean subtitle layers."""
import argparse, sys, os, json, subprocess, re, tempfile, struct, hashlib, shutil, wave
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def stamps(spec):
    frames=set()
    for token in spec.split(','):
        a=list(map(int,token.split(':')))
        if len(a)==1:frames.add(a[0])
        else:frames.update(range(a[0],a[1]+1,a[2] if len(a)>2 else 1))
    return sorted(frames)
def layers(ep,job,n):
    folder=ep/'镜头'/'字层';folder.mkdir(exist_ok=True)
    sheet=folder/'字幕样式.json'
    cues=job['captions_ms'];styles=job.get('text',{})
    notes=styles.get('notes_ms',[]);accents=styles.get('keywords',[])
    def at(ts,rows):return next((s for a,b,s in rows if a<=ts<b),'')
    # A silent reading shares the exact SRT cue. Only its position and ink change.
    readings=styles.get('reading_ms',[])
    positions=styles.get('caption_position_ms',[])
    end=0
    for start,stop,rect in positions:
        x,y,width,size=rect
        if not (end<=start<stop and 48<=size<=86 and size<=width<=2*min(x,1920-x)-60
                and size+34<=2*min(y,1080-y)):
            raise ValueError('字幕局部位置或时间越界')
        lines=[(a,b) for a,b,s in cues if a<stop and b>start]
        if (not lines or any(a<start or b>stop for a,b in lines)
                or any(a<stop and b>start for a,b,_ in readings)):
            raise ValueError('字幕换位应在完整语句间进行，不可覆盖静读')
        end=stop
    stack=[];records={}
    for i in range(n):
        now=(i+.5)*1000/job['fps']
        line=at(now,cues)
        reading=tuple(at(now,readings)) if line else ()
        position=tuple(at(now,positions)) if line else ()
        pair=(line,at(now,notes),reading,position)
        if pair not in records:
            records[pair]=dict(id=str(len(records)),text=pair[0],accent=accents,note=pair[1])
            if reading:records[pair]['reading']=reading
            if position:records[pair]['position']=position
        stack.append(folder/(records[pair]['id']+'.png'))
    sheet.write_text(json.dumps(list(records.values()),ensure_ascii=False,indent=2))
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        executable=Path(tmp)/'sub'
        subprocess.run(['swiftc',str(ROOT/'制作'/'字幕.swift'),'-o',str(executable)],check=True)
        subprocess.run([str(executable),str(sheet)],check=True)
    return stack
def gen(ep,mode,limit,*,take=None,first=1):
    job=json.loads((ep/'制作单.json').read_text());job.update(json.loads((ep/'后期.json').read_text()));fps=job['fps']
    timing=json.loads((ep/'声音'/'时间线.json').read_text())
    total=timing['frames']; n=limit if limit else total
    assert 1<=first<=n<=total and (first==1 or (limit and mode=='draft'))
    plan=take or job['takes'][mode]
    base=ep/plan['path'];target=ep/plan['output']
    if limit:target=ep/'试剪'/('验证-'+str(n)+'.mp4')
    if first!=1:target=ep/'试剪'/f'联看-{first}-{n}.mp4'
    target.parent.mkdir(exist_ok=True)
    meta=json.loads((base/'inputs.json').read_text())
    frames=[f for f in stamps(plan['frames']) if first<=f<=n]
    assert frames[0]==first and all(start in frames for start,*_ in job['shots'] if first<=start<=n)
    w=meta['size'];h=round(w*9/16)
    assert w==plan['size']
    assert max(b-a for a,b in zip(frames,frames[1:]+[n+1]))<=plan['max_hold']
    for f in frames:
        fn=base/f'{f:04d}.png'
        if not fn.exists():raise FileNotFoundError('尚未拍摄 '+str(fn))
        with fn.open('rb') as stream:
            stream.seek(16)
            if struct.unpack('>II',stream.read(8))!=(w,h):raise ValueError('尺寸错配 '+str(fn))
            stream.seek(-8,2); assert stream.read(4)==b'IEND'
    source=ep/'声音'/'混音.wav'
    with wave.open(str(source)) as wav:
        assert abs(wav.getnframes()/wav.getframerate()-total/fps)<1/fps+.0001
    dialogue=mode=='draft' and take is not None and job.get('experiment',{}).get('dialogue') is True
    clean=dialogue and plan.get('clean') is True
    overlay=None if clean else layers(ep,job,n)
    width,height=job['size'] if mode=='final' else (960,540)
    if dialogue:width,height=w,h
    assert (width,height)==(1920,1080) if mode=='final' else True
    if mode=='final':assert (w,h)==(width,height)
    with tempfile.TemporaryDirectory(dir=ep/'试剪') as folder:
        folder=Path(folder)
        for i in range(first,n+1):
            if i in frames:path=base/f'{i:04d}.png'
            seq=i-first+1
            os.link(path,folder/f'v{seq:04d}.png')
            if overlay is not None:os.link(overlay[i-1],folder/f't{seq:04d}.png')
        def image_input(letter):
            return ['-framerate',str(fps),'-start_number','1','-i',str(folder/(letter+'%04d.png'))]
        # PNGs are sRGB, use the 709 matrix for YUV encoding. Localized alpha backplates only.
        chain=(f'[0:v]scale={width}:{height}:flags=lanczos,format=rgb24[art];'
               f'[1:v]scale={width}:{height}:flags=lanczos,format=rgba[type];'
               '[art][type]overlay=format=rgb:shortest=1,scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[v]')
        types=[] if clean else image_input('t')
        if clean:chain='[0:v]scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[v]'
        stage=folder/'master.mp4'
        offset=['-ss',str((first-1)/fps)] if first!=1 else []
        subprocess.run(['ffmpeg','-loglevel','error','-y',*image_input('v'),*types,*offset,'-i',str(source),
            '-filter_complex',chain,'-map','[v]','-map','1:a:0' if clean else '2:a:0','-t',str((n-first+1)/fps),
            '-c:v','libx264','-crf','16','-preset','fast','-color_primaries','bt709','-color_trc','bt709','-colorspace','bt709',
            '-c:a','aac','-b:a','192k','-ar','48000','-movflags','+faststart',
            '-metadata','title='+job['title'],str(stage)],check=True)
        if target.is_file() and target.read_bytes()!=stage.read_bytes():
            old=ep/'检查'/('前版-'+hashlib.sha256(target.read_bytes()).hexdigest()[:12]+'.mp4')
            if not old.exists():os.link(target,old)
        os.replace(stage,target)
    if mode=='final' and not limit:
        shutil.copy2(ep/'声音'/'字幕.srt',target.parent/'字幕.srt')
        shutil.copy2(ep/'声音'/'口播稿.txt',target.parent/'口播稿.txt')
    print(target,len(frames),'rendered frames',n-first+1,'ticks')
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('episode');a.add_argument('mode',choices=['draft','final'])
    a.add_argument('--limit',type=int,default=0)
    o=a.parse_args();gen(Path(o.episode).resolve(),o.mode,o.limit)
