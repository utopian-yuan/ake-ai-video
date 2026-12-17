"""Small deterministic foley kit. Cues [kind, onset, length, peak, pan, frequency, ...]."""
import json, sys, math
from pathlib import Path
import numpy as np
from scipy.signal import butter,sosfilt
from 对白 import pcm,write,rate
def render(episode):
    source=episode/'声音'
    voice=pcm(source/'对白.wav')
    fx=np.zeros((len(voice),2))
    rng=np.random.default_rng(107)
    def add(mono,at,peak,pan):
        start=round(at*rate)
        mono=mono[:max(0,len(voice)-start)].copy()
        if start<0 or not len(mono):raise ValueError(at)
        a=min(len(mono)//3,76)
        mono[:a]*=np.linspace(0.,1.,a)
        mono[-a:]*=np.linspace(1.,0.,a)
        mono*=peak/max(.00001,abs(mono).max())
        fx[start:start+len(mono),:]+=mono[:,None]*np.sqrt(np.array([1.-pan,1.+pan])*.5)
    def cue(kind,at,dur,amp,pan=0,freq=440):
        t=np.arange(round(dur*rate))/rate
        x=t/dur
        window=np.sin(x*np.pi)
        def noise(low,high):
            band=butter(2,[low,high],fs=rate,btype='bandpass',output='sos')
            return sosfilt(band,rng.normal(size=len(t)))
        def osc(base,life=5,twang=.0):
            return np.sin(2*np.pi*base*(t+twang*(1-np.exp(-t*35))))*np.exp(-life*x)
        if kind=='paper':
            a=noise(500,7600);b=noise(160,2100)
            friction=(.55+.38*np.sin(2*np.pi*(t*13+7*t*t))+.09*np.sin(t*711))
            signal=(a*.4+b)*friction*window**1.6
            signal+=noise(600,6300)*np.exp(-((x-.8)/.042)**2)*.9
        elif kind=='storm':
            for i in range(int(13*dur)):
                st=rng.uniform(.0,dur-.3)
                cue('paper',at+st,rng.uniform(.18,.49),amp*rng.uniform(.18,.59),rng.uniform(-.78,.78))
            signal=(noise(120,1250)+.24*noise(1000,7400))*window
        elif kind=='wood':
            signal=osc(freq,13,.004)+.43*osc(freq*2.17,17)+.77*noise(260,4800)*np.exp(-52*x)
        elif kind=='china':
            signal=osc(freq,5)+.28*osc(freq*2.74,11)+.36*osc(freq*1.48,9)+.34*osc(freq*.515,5)
        elif kind=='drawer':
            signal=(noise(65,370)+noise(590,1900)*.24+np.sin(2*np.pi*(52*t+84*t*t))*.052)*window
            cue('wood',at+.014,.16,amp*.68,pan,137)
            cue('wood',at+dur-.055,.25,amp*1.31,pan,87)
            cue('china',at+dur+.006,.39,amp*.31,pan,671)
        elif kind=='air':
            signal=noise(75,480)*window**2+.13*noise(620,4700)*window**3
        elif kind=='pluck':
            signal=(osc(freq,5,.00052)+.39*osc(freq*2,8)+.204*osc(freq*3.98,13)+.147*osc(freq*5.07,14))*(1-np.exp(-t*277))
            signal+=noise(680,4000)*np.exp(-x*81)*.16
        elif kind=='room':
            signal=noise(91,573)+.11*noise(756,3920)
        else:raise ValueError(kind)
        add(signal,at,amp,pan)
    score=source/'声效.json'
    if score.is_file():
        for row in json.loads(score.read_text()):cue(*row)
    mix=voice[:,None]+fx
    # Keep narration centered, leave headroom for AAC. No stretching or inserted pauses.
    gain=min(1.12,.864/max(.001,np.max(abs(mix))))
    write(source/'拟音.wav',fx)
    write(source/'混音.wav',mix*gain)
    print('samples',len(voice),'gain',round(gain,3),'peak dBFS',round(20*np.log10(np.max(abs(mix))*gain),2))
if __name__=='__main__':render(Path(sys.argv[1]).resolve())
