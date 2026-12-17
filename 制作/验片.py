"""Inspect the exported movie itself. No quality claim follows from metadata alone."""
import json,math,hashlib,re,subprocess,sys,struct
from pathlib import Path
import numpy as np
from scipy.signal import correlate,correlation_lags
from 对白 import pcm, dump
from 合成 import stamps
def cli(*args):
    return subprocess.check_output(list(map(str,args)))
def ensure(cond,msg):
    if not cond:raise ValueError(msg)
def series(path,fps):
    decoded=cli('ffmpeg','-hide_banner','-v','error','-xerror','-i',path,'-an','-vf','scale=320:180:flags=area,format=gray','-vsync','0','-f','rawvideo','-')
    return np.frombuffer(decoded,dtype=np.uint8).reshape((-1,180,320))
def audio_match(src,movie):
    a=pcm(src);b=pcm(movie);n=min(len(a),len(b))
    parts=[]
    for start in range(0,n,144000):
        aa=a[start:min(n,start+144000)];bb=b[start:min(n,start+144000)]
        if len(aa)<4800 or np.abs(aa).max()<.01:continue
        cc=correlate(bb,aa,mode='full',method='fft')
        p=int(np.argmax(cc));lag=p-len(aa)+1
        parts.append([round(start/48000,2),round(lag/48,2),round(float(cc[p]/np.linalg.norm(bb)/np.linalg.norm(aa)),4)])
    ensure(parts and all(abs(t[1])<16.67 and t[2]>.94 for t in parts),'音轨偏移或与混音不符 '+str(parts))
    return parts
def checks(ep,mode,*,take=None):
    job=json.loads((ep/'制作单.json').read_text())
    cfg=json.loads((ep/'后期.json').read_text());plan=take or cfg['takes'][mode]
    video=ep/plan['output'];fps=job['fps']; n=job['shots'][-1][1]
    out=ep/'检查';out.mkdir(exist_ok=True)
    data=json.loads(cli('ffprobe','-v','error','-show_streams','-show_format','-of','json',video))
    vs,aus=([s for s in data['streams'] if s['codec_type']==k] for k in ('video','audio'))
    ensure(len(vs)==len(aus)==1,'音视频轨道不正确')
    v=vs[0];a=aus[0]
    expected=job['size'] if mode=='final' else [960,540]
    if mode in ('有声试镜','有声试镜-字幕') and take and job.get('experiment',{}).get('dialogue') is True:
        expected=[take['size'],take['size']*9//16]
    ensure([v['width'],v['height']]==expected,'画幅不正确')
    ensure(v['pix_fmt']=='yuv420p' and v['codec_name']=='h264' and v['avg_frame_rate']==f'{fps}/1','编码参数不符')
    ensure(a['codec_name']=='aac' and int(a['sample_rate'])==48000 and a['channels']==2,'声音规格不符')
    ensure(abs(float(v['duration'])-n/fps)<.001 and abs(float(a['duration'])-n/fps)<1/fps,'音视频时长不符')
    frames=series(video,fps)
    ensure(len(frames)==n,'解码帧数不符')
    brightness=frames.mean(axis=(1,2))
    black=np.where(brightness<6)[0]+1;white=np.where(brightness>249)[0]+1
    ensure(not(len(black)+len(white)),'发现整帧黑白')
    # Exclude subtitle zone so a changing caption cannot mask held shots.
    delta=np.abs(np.diff(frames[:,:155].astype(np.int16),axis=0)).mean(axis=(1,2))
    boundaries={start for start,*_ in job['shots']}
    windows=[];spikes=[]
    for lo,hi,k,_ in job['shots']:
        d=delta[lo-1:hi-1]
        moving=np.where(d>.55)[0]+lo+1
        changes=sorted(set([lo,*[int(x) for x in moving],hi+1]))
        steady=max(zip(changes,changes[1:]),key=lambda p:p[1]-p[0])
        windows.append(dict(shot=k,begin=lo,end=hi,max_hold_s=round((steady[1]-steady[0])/fps,3),hold=[steady[0],steady[1]-1],n_changes=int(len(moving)),peak=float(round(max(d,default=0),2))))
        for idx in np.where(d>32)[0]:spikes.append([int(lo+1+idx),float(round(d[idx],2))])
    al=audio_match(ep/'声音'/'混音.wav',video)
    meter=subprocess.run(['ffmpeg','-hide_banner','-nostats','-i',str(video),'-vn','-af','ebur128=peak=true','-f','null','-'],capture_output=True,text=True,check=True).stderr.split('Summary:')[-1]
    loud=float(re.search(r'I:\s+([-.0-9]+) LUFS',meter).group(1))
    peak=float(re.search(r'Peak:\s+([-.0-9]+) dBFS',meter).group(1))
    ensure(peak<0,'声音达到或超过 0 dBFS')
    if mode=='final':
        for suffix,expected in [('个人主页-3x4',(1080,1440)),('分享卡片-4x3',(1440,1080))]:
            cover=video.parent/f'封面-{suffix}.png'
            with cover.open('rb') as f:
                f.seek(16);ensure(struct.unpack('>II',f.read(8))==expected,'封面比例有误')
            cli('ffmpeg','-v','error','-xerror','-i',cover,'-f','null','-')
        for name in ['字幕.srt','口播稿.txt']:
            ensure((ep/'声音'/name).read_bytes()==(video.parent/name).read_bytes(),'交付稿或字幕落后')
    selected={0,n-1,*[min(n-1,int(t*fps)) for t in (2,5,10,15)]}
    for lo,hi,k,_ in job['shots']:
        selected.update([lo-1,(lo+hi)//2-1,hi-1])
    selected.update(min(n-1,round(t*fps)) for t in cfg.get('qa_seconds',[]))
    selected=sorted(selected)
    # Keep panels small enough for actual phone-scale checks.
    for j in range(0,len(selected),12):
        batch=selected[j:j+12]; expr='+'.join('eq(n\\,'+str(f)+')' for f in batch)
        tile=f'select={expr},scale=384:216,tile=3x{math.ceil(len(batch)/3)}:nb_frames={len(batch)}:padding=4:margin=4:color=0x12252A'
        cli('ffmpeg','-loglevel','error','-y','-i',video,'-vf',tile,'-frames:v','1',out/f'{mode}-抽帧-{1+j//12}.jpg')
    report=dict(path=str(video.relative_to(ep)),sha256=hashlib.sha256(video.read_bytes()).hexdigest(),size=[v['width'],v['height']],seconds=n/fps,frames=n,fps=fps,unique_inputs=len(stamps(plan['frames'])),audio=[a['codec_name'],a['sample_rate'],a['channels']],audio_segments_sec_lag_ms_similarity=al,integrated_lufs=loud,true_peak_db=peak,frame_luma_minmax=[round(float(min(brightness)),1),round(float(max(brightness)),1)],shots=windows,jumps_to_review=spikes,contact_sheet_seconds=[round(x/fps,3) for x in selected],subtitles=len(job['captions_ms']))
    if mode=='有声试镜' and plan.get('clean'):report['subtitles']=0
    dump(out/(mode+'-实测.json'),report)
    if take is None:print(json.dumps(report,ensure_ascii=False))
    return report,frames
if __name__=='__main__':checks(Path(sys.argv[1]).resolve(),sys.argv[2])
