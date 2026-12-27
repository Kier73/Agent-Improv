# Source snapshot: vision and motion engines

Source: Agent-Improv, Vision and Motion from code exploration.md, main blob 84508b285476b6c1ee9e9acaf7b82b8debd94010.

## Upgraded 171-byte structural vision engine

\`\`\`python
from numpy import *
d=gradient
p=argmin([*b"9UW?M@[:2d{gDMiJjA\`Hqd@1P{qoGGC(R3xeFz6-+[C^R_H.oe0b1H5xe"]**c_[11:17]@
 ((f:=abs(fft.rfftn(X*d(d(X)))).T[:,:3].flat[:57])-mean(f)))
\`\`\`

The six outputs are argmin indices; the note does not provide a portable semantic label mapping.

## Continuous SE(2) controller excerpt

\`\`\`python
from numpy import *
d=gradient
W=([*b"&9xyYt<dmU6%JKdELb<@Ri;#;$7=ILDZQtd;=\`(iO15api,i)93dK;"]**c_[11:15])/3.794e+19
def steer(X,h=.07):
 f=array(fft.irfftn(X*d(d(X))).T[:3,:3].flat)
 z=-W@(f/(linalg.norm(f)+1e-12))/h
 p=exp(z-z.max());p/=p.sum()
 return .24*(p[1]-p[2]+1.8*p[3]),1.45*(p[0]+.72*(p[1]+p[2])+.1*p[3])
\`\`\`

## Unified adaptive organism excerpt

\`\`\`python
from numpy import *
d=gradient
W=[*b"1fjKa>'bv5}E,a}kFXz/XE;azEh'mAR=|/,pX]zLl#]!/a>$}Nd7iF"]**c_[11:15]
class Org:
 e=w=0;T=.25
 def __call__(o,X,b=0,r=1):
  if r<0:o.e^=1
  o.T=.6*o.T+.4*(.05 if b else .25)
  if b:om=.35*(1-2*o.e);o.w+=om;return om,0
  Y=X[:,::-1]if o.e else X
  s=W@fft.irfftn(Y*d(d(Y))).T[:3,:3].flat
  z=-(s-s.mean())/((s.std()+1e-12)*o.T);p=exp(z-z.max());p/=p.sum()
  om=.24*(p[1]-p[2]+1.8*p[3])*(1-2*o.e);v=1.45*(p[0]+.72*(p[1]+p[2])+.1*p[3])
  o.w+=om
  if abs(o.w)>6.283:o.e^=1;o.w=0
  return om,v
\`\`\`

The source also gives a 289-byte maze navigator, but its fetched line contains an ambiguous byte-string boundary; it is intentionally not copied into the executable module until its literal is verified.

## Provenance and validation

Source: Vision and Motion from code exploration.md, blob 84508b285476b6c1ee9e9acaf7b82b8debd94010. Companion mathematical framework: Affordance.md, blob 6278221ab745aab688398abefab3d79fc2e1417b.

All benchmark results in the source are source-reported. The new module's tests validate code transcription and invariants only; they do not reproduce those benchmark scores.
