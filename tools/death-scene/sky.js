// Splits the top of the painting into a sky without a single leaf and everything in front of it.
// Returns the sky (r, g, b) and the matte: how much of a pixel is covered, and how much of that moves.
const {ROUGH,ROUGH_HARD,RIDGE,BOARD,TRUNKS,OPEN,onSpade}=require("./shapes.js");
exports.CUT=340;
exports.split=im=>{
const W=im.w,H=exports.CUT,N=W*H;
const ch=[0,1,2].map(j=>{const o=new Float32Array(N);for(let i=0;i<N;i++)o[i]=im.d[i*4+j];return o});
const blur=(a,rx,ry,k=3)=>{let s=Float32Array.from(a);for(let n=0;n<k;n++){for(const [r,st,len,cnt,cs] of [[rx,1,W,H,W],[ry,W,H,W,1]]){if(!r)continue;const o=new Float32Array(N);for(let l=0;l<cnt;l++){const b=l*cs;let sum=0;for(let i=-r;i<=r;i++)sum+=s[b+Math.max(0,Math.min(len-1,i))*st];for(let i=0;i<len;i++){o[b+i*st]=sum/(2*r+1);sum+=s[b+Math.min(len-1,i+r+1)*st]-s[b+Math.max(0,i-r)*st]}}s=o}}return s};
const poly=p=>{const o=new Uint8Array(N);for(let y=0;y<H;y++){const xs=[];for(let i=0,n=p.length/2;i<n;i++){const x0=p[i*2],y0=p[i*2+1],j=(i+1)%n,x1=p[j*2],y1=p[j*2+1];if((y0<=y+.5)!==(y1<=y+.5))xs.push(x0+(y+.5-y0)/(y1-y0)*(x1-x0))}xs.sort((a,b)=>a-b);for(let k=0;k+1<xs.length;k+=2)for(let x=Math.max(0,Math.ceil(xs[k]-.5));x<=Math.min(W-1,xs[k+1]-.5);x++)o[y*W+x]=1}return o};
const SKY=poly([W,0,0,0,...RIDGE]);
const solid=new Uint8Array(N);for(const p of ROUGH){const m=poly(p);for(let i=0;i<N;i++)solid[i]|=m[i]}
const Y=new Float32Array(N),G=new Float32Array(N);for(let i=0;i<N;i++){Y[i]=.3*ch[0][i]+.59*ch[1][i]+.11*ch[2][i];G[i]=ch[1][i]-(ch[0][i]+ch[2][i])/2}
const Gs=blur(G,2,2,2);
// Fill unknown places from known ones, coarse to fine, wider sideways because the clouds are bands.
const fill=(v,w)=>{const R=[[4,1],[9,2],[20,4],[45,8],[110,14],[260,30]];const o=v.map(()=>new Float32Array(N)),done=new Float32Array(N);
 for(const [rx,ry] of R){const wb=blur(w,rx,ry,2);const vb=v.map(a=>{const t=new Float32Array(N);for(let i=0;i<N;i++)t[i]=a[i]*w[i];return blur(t,rx,ry,2)});
  for(let i=0;i<N;i++){const c=Math.min(1,wb[i]/.34),k=(1-done[i])*c*c;if(k<=0||wb[i]<1e-5)continue;for(let j=0;j<v.length;j++)o[j][i]+=k*vb[j][i]/wb[i];done[i]+=k}}
 for(let i=0;i<N;i++)for(const a of o)a[i]/=Math.max(done[i],1e-6);return o};
// First guess: the bright end of what is seen around, along the bands.
const pct=(a,rx,ry,q,ok)=>{const o=new Float32Array(N),h=new Int32Array(256);for(let y=0;y<H;y+=1){h.fill(0);let n=0;const add=(x,s)=>{if(x<0||x>=W)return;for(let k=Math.max(0,y-ry);k<=Math.min(H-1,y+ry);k++){const i=k*W+x;if(ok[i]){h[a[i]|0]+=s;n+=s}}};for(let x=-rx;x<=rx;x++)add(x,1);for(let x=0;x<W;x++){let c=0,t=n*q,b=0;while(b<255&&(c+=h[b])<t)b++;o[y*W+x]=n?b:0;add(x+rx+1,1);add(x-rx,-1)}}return o};
const ok=new Uint8Array(N);for(let i=0;i<N;i++)ok[i]=SKY[i]&&!solid[i]?1:0;
const wide=blur(pct(Y,150,4,.72,ok),20,2,2);
let ref=blur(pct(Y,34,3,.82,ok),8,1,2),S;for(let i=0;i<N;i++)if((i%W)<960)ref[i]=Math.max(ref[i],wide[i]*.86);
for(let it=0;it<5;it++){const w=new Float32Array(N);for(let i=0;i<N;i++){if(!ok[i])continue;const d=(ref[i]-Y[i])/(4+ref[i]*.10),u=(Y[i]-ref[i])/(14+ref[i]*.35),g=Math.max(0,Gs[i]-(ref[i]>120?6:1.6))/1.2;if(Y[i]<wide[i]*((i%W)<960?.78:.5))continue;w[i]=Math.exp(-(Math.max(0,d)**2)-(Math.max(0,u)**2)-g*g)}
 S=fill(ch,w);ref=S[0].map((_,i)=>.3*S[0][i]+.59*S[1][i]+.11*S[2][i])}
// How much of the pixel is covered.
const dark=(()=>{const t=pct(Y,14,14,.06,SKY);return blur(t,8,8,2)})();
const A=new Float32Array(N);const land=blur(SKY.map(v=>1-v),1,1,2);for(let i=0;i<N;i++){if(!SKY[i]){A[i]=1;continue}const f=Math.min(dark[i],ref[i]*.6),a=(ref[i]-Y[i]-ref[i]*.035-1)/(ref[i]-f),sg=S[1][i]-(S[0][i]+S[2][i])/2,g=(Gs[i]-sg-2.2)/7;A[i]=Math.max(0,Math.min(1,Math.max(a*1.05,ref[i]<115?g:0,land[i])))}
// The ridge is out of focus: how much of a pixel there is mountain is read from its brightness between the sky above and the slope below.
const rid=x=>{let i=0;while(i<RIDGE.length-4&&RIDGE[i+2]<x)i+=2;return RIDGE[i+1]+(RIDGE[i+3]-RIDGE[i+1])*(x-RIDGE[i])/(RIDGE[i+2]-RIDGE[i])};
{const sl=new Float32Array(W),sk=new Float32Array(W);for(let x=0;x<W;x++){const y=Math.round(rid(x));let a=0,b=0;for(let k=8;k<13;k++)a+=Y[(y+k)*W+x]/5;for(let k=8;k<13;k++)b+=ref[(y-k)*W+x]/5;sl[x]=a;sk[x]=b}
 const med=(v,r)=>v.map((_,x)=>{const t=[...v.subarray(Math.max(0,x-r),x+r+1)].sort((p,q)=>p-q);return t[t.length>>1]}),L=med(sl,9),U=med(sk,9);
 for(let x=0;x<W;x++){const y=Math.round(rid(x));for(let k=-6;k<=7;k++){const i=(y+k)*W+x,a=Math.max(0,Math.min(1,(U[x]-Y[i])/Math.max(6,U[x]-L[x]))),t=Math.max(0,Math.min(1,(k+6)/3))*Math.max(0,Math.min(1,(7-k)/2));A[i]=(k>0?1:Math.max(A[i]*(k<-3?1:0),0))*(1-t)+a*t;for(let j=0;j<3;j++)S[j][i]=S[j][i]*(1-t)+S[j][(y-9)*W+x]*t}}}

// The true outlines of the board, the spade and the trunks: sky that can be reached from outside is sky, the rest is the thing.
const grad=new Float32Array(N);for(let y=1;y<H-1;y++)for(let x=1;x<W-1;x++){const i=y*W+x;grad[i]=Math.hypot(Y[i+1]-Y[i-1],Y[i+W]-Y[i-W])/(8+Y[i]*.12)}
const flood=(list,gmax,amax)=>{const P=new Uint8Array(N);for(const p of list){const m=poly(p);for(let i=0;i<N;i++)P[i]|=m[i]}
 const sk=i=>A[i]<amax&&grad[i]<gmax,seen=new Uint8Array(N),st=[];for(let y=1;y<H-1;y++)for(let x=1;x<W-1;x++){const i=y*W+x;if(P[i]&&(!P[i-1]||!P[i+1]||!P[i-W]||!P[i+W])&&sk(i)){seen[i]=1;st.push(i)}}
 while(st.length){const i=st.pop();for(const j of [i-1,i+1,i-W,i+W])if(j>=0&&j<N&&P[j]&&!seen[j]&&sk(j)){seen[j]=1;st.push(j)}}
 const o=new Float32Array(N);for(let i=0;i<N;i++)o[i]=P[i]&&!seen[i]?1:0;return o};
const thr=(a,t)=>a.map(v=>v>t?1:0);
let hard0=flood(ROUGH.filter((_,i)=>ROUGH_HARD.includes(i)),.55,.45);hard0=thr(blur(hard0,2,2,1),.5);                 // drops lone specks
const uni=l=>{const o=new Float32Array(N);for(const p of l){const m=poly(p);for(let i=0;i<N;i++)if(m[i])o[i]=1}return o};
const board=uni([BOARD]),spade=new Float32Array(N).map((_,i)=>onSpade(i%W+.5,(i/W|0)+.5)?1:0),hard=new Float32Array(N);for(let i=0;i<N;i++)hard[i]=(board[i]&&hard0[i])||spade[i]?1:0;
const hs=blur(hard,1,1,1),ts=blur(uni(TRUNKS),1,1,3),op=blur(uni(OPEN),3,3,2);
const inSky=blur(poly([W,-9,0,-9,...RIDGE.map((v,i)=>i%2?v-8:v)]),2,2,2);
const F=new Float32Array(N),K=new Float32Array(N);
// Near the outline of a solid thing the bright sky decides for itself; inside, the thing is solid. The rim of a solid thing never moves with the leaves.
const soft=(()=>{const a=uni([BOARD,TRUNKS[7]]);for(let i=0;i<N;i++)a[i]=a[i]&&!spade[i]?1:0;return blur(a,2,2,1).map((v,i)=>v>0&&!spade[i]?1:0)})(),T0=uni(TRUNKS),grown=(m,r,t)=>blur(m,r,r,1).map(v=>v>t?1:0),rimH=blur(grown(hard,6,.002),1,1,2),rimT=blur(grown(T0,5,.002),1,1,2),coreH=grown(hard,4,.999),coreT=grown(T0,3,.999);
for(let i=0;i<N;i++){const lit=soft[i]*Math.max(0,Math.min(1,(ref[i]-95)/25)),e=(m,core)=>core[i]?1:Math.min(1,m)*(1-lit)+Math.min(1,m)*lit*Math.min(1,A[i]*1.15);
 F[i]=Math.max(A[i]*(1-op[i]),e(hs[i],coreH),e(Math.max(0,Math.min(1,(ts[i]-.3)/.5)),coreT));K[i]=inSky[i]*(1-rimT[i])*(1-rimH[i])}
// The sky keeps the painted grain wherever no leaf is near.
const near=blur(F.map(v=>v>.14?1:0),3,3,1);
const out=new Uint8Array(N*4),m=new Uint8Array(N*4);
for(let i=0;i<N;i++){const k=Math.min(1,near[i]*4);for(let j=0;j<3;j++)out[i*4+j]=ch[j][i]*(1-k)+S[j][i]*k;out[i*4+3]=255;m[i*4]=F[i]*255;m[i*4+1]=K[i]*255;m[i*4+2]=0;m[i*4+3]=255}
return {sky:{w:W,h:H,d:out},matte:{w:W,h:H,d:m}}};
