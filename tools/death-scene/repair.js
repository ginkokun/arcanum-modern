// Mends the painting: the spade stands in the earth, its grip is even, the letters are cut clean.
// Only pixels of the painting are used, moved or relit.
module.exports=im=>{
const W=im.w,H=im.h,src=Float32Array.from(im.d),out=Float32Array.from(im.d);
const rnd=(x,y,k=0)=>{const v=Math.sin(x*127.1+y*311.7+k*74.7)*43758.5453;return v-Math.floor(v)};
const smooth=t=>{t=Math.max(0,Math.min(1,t));return t*t*(3-2*t)};
const noise=(x,y,k)=>{const i=Math.floor(x),j=Math.floor(y),a=smooth(x-i),b=smooth(y-j);return (rnd(i,j,k)*(1-a)+rnd(i+1,j,k)*a)*(1-b)+(rnd(i,j+1,k)*(1-a)+rnd(i+1,j+1,k)*a)*b};
const cr=t=>[-.5*t+t*t-.5*t*t*t,1-2.5*t*t+1.5*t*t*t,.5*t+2*t*t-1.5*t*t*t,-.5*t*t+.5*t*t*t];
const at=(b,x,y,c)=>b[(Math.max(0,Math.min(H-1,y))*W+Math.max(0,Math.min(W-1,x)))*4+c];
const pick=(b,x,y)=>{x-=.5;y-=.5;const i=Math.floor(x),j=Math.floor(y),a=cr(x-i),e=cr(y-j),o=[0,0,0];for(let c=0;c<3;c++)for(let q=0;q<4;q++)for(let p=0;p<4;p++)o[c]+=a[p]*e[q]*at(b,i+p-1,j+q-1,c);return o};
const inside=(p,x,y)=>{let r=false;for(let i=0,j=p.length-2;i<p.length;j=i,i+=2)if((p[i+1]>y)!==(p[j+1]>y)&&x<(p[j]-p[i])*(y-p[i+1])/(p[j+1]-p[i+1])+p[i])r=!r;return r};
// Fills mask with values whose Laplacian is that of `guide` (null: a plain smooth membrane) and that meet the picture at the rim.
function heal(b,x0,y0,x1,y1,mask,guide){const w=x1-x0,h=y1-y0,m=new Uint8Array(w*h);for(let y=0;y<h;y++)for(let x=0;x<w;x++)m[y*w+x]=x&&y&&x<w-1&&y<h-1&&mask(x+x0,y+y0)?1:0;
 for(let c=0;c<3;c++){const g=new Float32Array(w*h),d=new Float32Array(w*h);for(let y=0;y<h;y++)for(let x=0;x<w;x++){const i=y*w+x;g[i]=guide?guide(x+x0,y+y0)[c]:0;d[i]=m[i]?0:at(b,x+x0,y+y0,c)-g[i]}
  let s=0,n=0;for(let i=0;i<w*h;i++)if(!m[i]){s+=d[i];n++}for(let i=0;i<w*h;i++)if(m[i])d[i]=s/n;
  for(let k=0;k<700;k++)for(let y=1;y<h-1;y++)for(let x=1;x<w-1;x++){const i=y*w+x;if(m[i])d[i]+=1.85*((d[i-1]+d[i+1]+d[i-w]+d[i+w])/4-d[i])}
  for(let y=0;y<h;y++)for(let x=0;x<w;x++)if(m[y*w+x])b[((y+y0)*W+x+x0)*4+c]=g[y*w+x]+d[y*w+x]}}

// 1. Behind the grip: the blurred wood and sky closed over the old one.
const OLD=[965,88,962,60,970,54,985,53,1023,52,1044,60,1045,77,1034,85,1010,93,994,99,983,122,971,151,959,180,947,211,931,250,912,299,892,350,861,350,883,298,904,248,921,208,935,175,945,148,957,120,965,103];
const plate=Float32Array.from(src);
heal(plate,930,30,1080,240,(x,y)=>inside(OLD,x,y)&&y<230);heal(plate,840,200,970,356,(x,y)=>inside(OLD,x,y));
for(let y=30;y<350;y++)for(let x=850;x<1060;x++)if(inside(OLD,x,y)){for(let c=0;c<3;c++)out[(y*W+x)*4+c]=plate[(y*W+x)*4+c]+(rnd(x,y)-.5)*3+(noise(x/9,y/9,3)-.5)*5}

// 2. A round bar: the paint of the old one (axis a-b) laid along the new axis A-B, its frayed rim left out.
function bar(A,B,ra,rb,a,b,sa,sb,o={}){const L=Math.hypot(B[0]-A[0],B[1]-A[1]),d=[(B[0]-A[0])/L,(B[1]-A[1])/L],l=Math.hypot(b[0]-a[0],b[1]-a[1]),e=[(b[0]-a[0])/l,(b[1]-a[1])/l],r=Math.max(ra,rb)+2,k=o.keep||.82,Q=4;
 for(let y=Math.floor(Math.min(A[1],B[1])-r);y<=Math.max(A[1],B[1])+r;y++)for(let x=Math.floor(Math.min(A[0],B[0])-r);x<=Math.max(A[0],B[0])+r;x++){let n=0;const v=[0,0,0];
  for(let j=0;j<Q;j++)for(let i=0;i<Q;i++){const px=x+(i+.5)/Q-A[0],py=y+(j+.5)/Q-A[1],s=px*d[0]+py*d[1],t=px*-d[1]+py*d[0],q=Math.max(0,Math.min(1,s/L)),R=ra+(rb-ra)*q;
   const over=s<0?-s:s>L?s-L:0;if(over&&((s<0&&!o.capA)||(s>L&&!o.capB)))continue;if(Math.hypot(t,over)>R)continue;
   const u=t/R*k,ss=s<0?s*.6:s>L?l+(s-L)*.6:q*l,rr=sa+(sb-sa)*q,p=pick(src,a[0]+e[0]*ss-e[1]*u*rr,a[1]+e[1]*ss+e[0]*u*rr),f=(1-.35*Math.pow(Math.hypot(t,over)/R,6))*(o.light||1);n++;for(let c=0;c<3;c++)v[c]+=p[c]*f}
  if(n){const a1=n/(Q*Q),i=(y*W+x)*4;for(let c=0;c<3;c++)out[i+c]=out[i+c]*(1-a1)+v[c]/(Q*Q)}}}
const F=[982.3,91],El=[960.5,62.5],Er=[1026.5,66.5],mix=(p,q,t)=>[p[0]+(q[0]-p[0])*t,p[1]+(q[1]-p[1])*t];
bar(El,Er,2.6,2.6,[1021,62.6],[1030,63],1.8,1.8);                                      // the rod
bar(mix(El,Er,.17),mix(El,Er,.83),6,6,[986,65],[1019,64],6.4,6.4);                    // the wooden roll on it
bar(F,El,8,7,[983,86],[972.5,64],7.4,7.6,{capA:1,capB:1,light:.86});
bar(F,Er,8.2,7,[988,84],[1036,68.5],7.4,7.8,{capA:1,capB:1});
bar([877.0,350.5],[981.9,92.5],10.2,8.6,[877.2,350],[978.8,100],9.6,8.7);    // the shaft

// 3. The earth goes across the blade: clods of the heap on the left, laid over its lower corner.
const HEAP=[[838,424],[846,425],[852,429],[858,427],[864,430],[870,428],[877,431],[883,430],[890,433],[897,436],[903,441],[909,449],[915,458],[917,468]];
const crest=x=>{for(let i=1;i<HEAP.length;i++)if(x<=HEAP[i][0]){const t=(x-HEAP[i-1][0])/(HEAP[i][0]-HEAP[i-1][0]);return HEAP[i-1][1]+(HEAP[i][1]-HEAP[i-1][1])*t}return 999};
const soil=(x,y)=>pick(src,x-66+.5,y-9+.5),lum=p=>(p[0]+p[1]+p[2])/3;
for(let y=416;y<486;y++)for(let x=838;x<918;x++){const top=crest(x)+(noise(x/2.6,y/2.6,5)-.5)*7,a=smooth((y-top)/1.6)*smooth((x-838)/9)*smooth((482-y)/12)*smooth((917-x)/8),i=(y*W+x)*4,over=top-y;
 const s=soil(x,y);if(over>0&&over<7&&x>846&&x<892){const k=1-.45*(1-over/7);for(let c=0;c<3;c++)out[i+c]*=k}
 for(let c=0;c<3;c++)out[i+c]=out[i+c]*(1-a)+s[c]*a}

// 4. The board: plain grain where the letters were, taken from the wood right below them.
const wood=(x,y)=>pick(src,x+.5,303+(y-225)*.9+.5),box=(x,y)=>(x>1056+3*noise(y/5,1,8)&&x<1112+3*noise(y/5,2,8)&&y>225&&y<302)||(x>1115+3*noise(y/5,3,8)&&x<1194+3*noise(y/5,4,8)&&y>223&&y<306);
heal(out,1050,216,1202,312,box,wood);
const clean=Float32Array.from(out);
// The letters: strokes in pixels of the painting before the board's own perspective, (x, y 0..1 from cap line to base line).
const seg=(x0,y0,x1,y1,r,f0=1.5,f1=1.5)=>(x,y)=>{const L=Math.hypot(x1-x0,y1-y0),dx=(x1-x0)/L,dy=(y1-y0)/L,s=(x-x0)*dx+(y-y0)*dy,t=Math.abs(-(x-x0)*dy+(y-y0)*dx);return Math.max(t-r-f0*Math.exp(-Math.max(0,s)/3.2)-f1*Math.exp(-Math.max(0,L-s)/3.2),-s,s-L)};
const bowl=(cx,cy,rx,ry,r)=>(x,y)=>{const u=(x-cx)/rx,v=(y-cy)/ry,l=Math.hypot(u,v)||1e-3,g=Math.hypot(u/rx,v/ry)/l||1e-3;return x<cx?Math.max(Math.abs(Math.abs(y-cy)-ry)-r*.72,cx-5-x):Math.abs(l-1)/g-r*(.72+.28*Math.max(0,u/l))};
const line=(x0,x1,y0,r)=>(x,y)=>Math.max(Math.abs(y-y0)-r,x0-x,x-x1);
const C=60,STROKES=[seg(1070,0,1070,C,4.9,2,2),line(1069,1086,3.6,3.5),line(1069,1086,31,3.5),bowl(1082,17.3,14.5,13.7,4.9),seg(1080,29,1102,C,4.9,0,2.4),
 seg(1127,0,1127,C,5,2,2),seg(1152,0,1152,C,4.9,2,2),line(1151,1169,3.6,3.5),line(1151,1169,33,3.5),bowl(1165,18.3,15.5,14.7,4.9)];
const sdf=(x,y)=>{const top=231-.004*(x-1063),base=289.5+.075*(x-1063),v=(y-top)/(base-top)*C;const wx=x+(noise(x/5,y/7,11)-.5)*2.6,wy=v+(noise(x/6,y/5,12)-.5)*2.4;let d=1e3;for(const s of STROKES)d=Math.min(d,s(wx,wy));return d};
const deep=(x,y)=>{const d=-sdf(x,y);return d<=0?0:-Math.min(d,5.2)*1.05*(.85+.3*noise(x/4,y/11,13))};
const LT=(v=>{const l=Math.hypot(...v);return v.map(a=>a/l)})([-.60,-.50,.62]),Q=3;
for(let y=222;y<306;y++)for(let x=1054;x<1200;x++){let m=0,in_=0;for(let j=0;j<Q;j++)for(let i=0;i<Q;i++){const px=x+(i+.5)/Q,py=y+(j+.5)/Q,h=deep(px,py),e=.35,gx=(deep(px+e,py)-deep(px-e,py))/(2*e),gy=(deep(px,py+e)-deep(px,py-e))/(2*e),l=Math.hypot(gx,gy,1);
  let lit=Math.max(0,(-gx*LT[0]-gy*LT[1]+LT[2])/l)/LT[2],sh=1;if(h<0){in_++;for(let s=.6;s<9;s+=.6){const z=h+s*LT[2]/Math.hypot(LT[0],LT[1]);if(z>0)break;const o=deep(px+LT[0]*s/.78,py+LT[1]*s/.78)-z;if(o>0)sh=Math.min(sh,1-Math.min(1,o*1.6))}lit=(.26+.98*Math.min(1.4,lit)*sh)*(1+h*.05)}else lit=1;m+=lit}
 m/=Q*Q;in_/=Q*Q;const i=(y*W+x)*4,warm=[1.02,.98,.93];for(let c=0;c<3;c++)out[i+c]=clean[i+c]*m*(1-in_+in_*warm[c])}

const o=new Uint8Array(W*H*4);for(let i=0;i<o.length;i++)o[i]=i%4===3?255:Math.max(0,Math.min(255,Math.round(out[i])));
return {w:W,h:H,d:o}};
