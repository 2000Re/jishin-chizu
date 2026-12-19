"""オリジナルの BGM を作る: python3 bgm.py out/data.json out/bgm.wav

静かで少し緊張感のあるアンビエント(既存の曲は使っていない)。"""
# オリジナルの BGM(静かで少し緊張感のあるアンビエント)。Dマイナー、Dm-B♭-F-C を 3秒ずつ。止める場面に低い「ドン」
import numpy as np, wave, json, sys
SR=48000; d=json.load(open(sys.argv[1])); L=d['length']; N=int(L*SR); t=np.arange(N)/SR
k=d['knots']; hits=[a for (a,ya),(b,yb) in zip(k,k[1:]) if ya==yb]
def note(n): return 440*2**((n-69)/12)
def lp(x,a):  # 1次のローパス
    y=np.empty_like(x); s=0.0
    for i in range(0,len(x),4096):
        seg=x[i:i+4096]; out=np.empty_like(seg)
        for j,v in enumerate(seg): s+=a*(v-s); out[j]=s
        y[i:i+4096]=out
    return y
chords=[[50,53,57,62],[46,50,53,58],[41,45,48,53],[48,52,55,60]]  # Dm Bb F C(MIDI)
bass=[38,34,41,36]
CH=3.0
mix=np.zeros(N)
idx=(t//CH).astype(int)%4
ph=(t%CH)/CH
env=np.clip(np.minimum(ph/0.25,(1-ph)/0.25),0,1)**0.7
for v in range(4):
    f=np.array([note(chords[c][v]) for c in range(4)])[idx]
    for det in (-0.12,0.12):
        p=np.cumsum(2*np.pi*f*(1+det/100)/SR)
        mix+=0.05*np.sin(p)*env+0.02*np.sin(2*p)*env
fb=np.array([note(bass[c]) for c in range(4)])[idx]
mix+=0.16*np.sin(np.cumsum(2*np.pi*fb/SR))*env
# 8分音符のやわらかいアルペジオ(80BPM)
beat=60/80/2; bi=(t//beat).astype(int); bp=(t%beat)/beat
arp=np.array([chords[c][[0,2,3,2][j%4]]+12 for c in range(4) for j in range(4)])
fa=note(arp[(idx*4+bi%4)%16])
tri=2*np.abs(2*((np.cumsum(fa/SR))%1)-1)-1
mix+=0.035*tri*np.exp(-bp*5)
# ゆっくりした鼓動のようなキック(2拍ごと)
kb=60/80*2; kp=t%kb
mix+=0.22*np.sin(2*np.pi*(45*kp+40*(1-np.exp(-kp*30))/30))*np.exp(-kp*9)*(t>4.5)
# 止める場面の「ドン」
rng=np.random.default_rng(1)
for h in hits:
    m=t>=h; a=t[m]-h
    mix[m]+=0.5*np.sin(2*np.pi*(38*a+60*(1-np.exp(-a*20))/20))*np.exp(-a*2.2)
    nz=rng.standard_normal(m.sum())*np.exp(-a*6)*0.05; mix[m]+=nz
# 全体の音量の形: 最初と最後はフェード
g=np.clip(t/3,0,1)*np.clip((L-t)/4,0,1)
mix*=g
mix=lp(mix,0.35)
mix/=np.max(np.abs(mix))*1.12
st=np.stack([mix,np.roll(mix,240)],1)
with wave.open(sys.argv[2],'wb') as w:
    w.setnchannels(2);w.setsampwidth(2);w.setframerate(SR);w.writeframes((st*32767).astype('<i2').tobytes())
print('ok',L,len(hits))
