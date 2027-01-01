/* One bench for every window of the game: parts are modelled as relief (height), and one light
 * falls on all of them. K = internal pixels per unit; two of them make one pixel of a picture.
 *
 * A part whose material is `bare` is the board something will be laid on. It leaves no colour in
 * the picture, only the shade that falls on it, so the same piece can lie on any wood. */
const clamp=(x,a,b)=>x<a?a:x>b?b:x, mix=(a,b,t)=>a+(b-a)*t, ss=(a,b,x)=>{x=clamp((x-a)/(b-a),0,1);return x*x*(3-2*x)};
let _s=20261231; const rnd=()=>{_s=(_s*1664525+1013904223)>>>0;return _s/4294967296};
const PN=new Float32Array(65536); for(let i=0;i<65536;i++)PN[i]=rnd();
function vn(x,y){const xi=Math.floor(x),yi=Math.floor(y);let fx=x-xi,fy=y-yi;fx=fx*fx*(3-2*fx);fy=fy*fy*(3-2*fy);
 const a=(xi*7919+yi*104729)&65535,b=((xi+1)*7919+yi*104729)&65535,c=(xi*7919+(yi+1)*104729)&65535,d=((xi+1)*7919+(yi+1)*104729)&65535;
 return (PN[a]*(1-fx)+PN[b]*fx)*(1-fy)+(PN[c]*(1-fx)+PN[d]*fx)*fy}
function fbm(x,y,o){let s=0,a=.5,n=0;for(let i=0;i<o;i++){s+=a*vn(x,y);n+=a;a*=.5;x=x*2.03+17.1;y=y*2.03+9.7}return s/n}

/* distance to the nearest zero, in pixels, with half-pixel precision from the coverage */
function inner(a,W,H){const INF=1e9,f=new Float64Array(W*H);for(let i=0;i<W*H;i++)f[i]=a[i]>127?INF:0;
 const n=Math.max(W,H),v=new Int32Array(n),z=new Float64Array(n+1),g=new Float64Array(n);
 const run=(get,set,m)=>{for(let q=0;q<m;q++)g[q]=get(q);let k=0;v[0]=0;z[0]=-INF;z[1]=INF;
  for(let q=1;q<m;q++){let s;do{const r=v[k];s=((g[q]+q*q)-(g[r]+r*r))/(2*q-2*r)}while(s<=z[k]&&--k>-1);k++;v[k]=q;z[k]=s;z[k+1]=INF}
  k=0;for(let q=0;q<m;q++){while(z[k+1]<q)k++;const r=v[k];set(q,(q-r)*(q-r)+g[r])}};
 for(let x=0;x<W;x++)run(q=>f[q*W+x],(q,d)=>{f[q*W+x]=d},H);
 for(let y=0;y<H;y++)run(q=>f[y*W+q],(q,d)=>{f[y*W+q]=d},W);
 const o=new Float32Array(W*H);for(let i=0;i<W*H;i++)o[i]=f[i]?Math.min(1e4,Math.sqrt(f[i])-.5):0;return o}

/* the distance steps from pixel to pixel; a small blur makes round edges smooth */
function soft(a,W,H){const b=new Float32Array(W*H);for(let k=0;k<2;k++){for(let y=0;y<H;y++)for(let x=0;x<W;x++){const i=y*W+x;b[i]=a[i]?(a[x?i-1:i]+2*a[i]+a[x<W-1?i+1:i])/4:0}
 for(let y=0;y<H;y++)for(let x=0;x<W;x++){const i=y*W+x;a[i]=b[i]?(b[y?i-W:i]+2*b[i]+b[y<H-1?i+W:i])/4:0}}return a}
/* profiles: height over the distance from the edge */
const P={
 flat:h=>()=>h,
 bevel:(h,w)=>d=>h*Math.min(1,d/w),
 round:(h,w)=>d=>{const t=Math.min(1,d/w);return h*Math.sqrt(1-(1-t)*(1-t))},           // quarter round edge, flat top
 rail:(h,w)=>d=>{const t=Math.min(1,d/w);return h*(.55*Math.sqrt(1-(1-t)*(1-t))+.45*ss(.42,.62,t))}, // stepped moulding
 dome:(h,r)=>d=>{const t=clamp(1-d/r,0,1);return h*Math.sqrt(1-t*t*.92)},
};
const mulberry=a=>()=>{a|=0;a=a+0x6D2B79F5|0;let t=Math.imul(a^a>>>15,1|a);t=t+Math.imul(t^t>>>7,61|t)^t;return((t^t>>>14)>>>0)/4294967296};
class Kit{
 constructor(w,h,K){this.w=w;this.h=h;this.K=K;this.W=Math.round(w*K);this.H=Math.round(h*K);const n=this.W*this.H;
  this.z=new Float32Array(n);this.id=new Uint16Array(n);this.parts=[null]}
 mask(box,draw){const K=this.K,X=Math.max(0,Math.floor(box[0]*K)),Y=Math.max(0,Math.floor(box[1]*K)),
   W=Math.min(this.W,Math.ceil((box[0]+box[2])*K))-X,H=Math.min(this.H,Math.ceil((box[1]+box[3])*K))-Y;
  const c=document.createElement('canvas');c.width=W;c.height=H;const g=c.getContext('2d',{willReadFrequently:true});
  g.setTransform(K,0,0,K,-X,-Y);g.fillStyle=g.strokeStyle='#fff';g.lineJoin='round';g.lineCap='round';draw(g);
  const p=g.getImageData(0,0,W,H).data,a=new Uint8Array(W*H);for(let i=0;i<W*H;i++)a[i]=p[i*4+3];return{X,Y,W,H,a,p}}
 /* z: number = absolute base, 'on' = on what is there, {cut:n} = sunk into what is there */
 part(o){const K=this.K,m=this.mask(o.box,o.draw),d=!o.prof?null:o.at?null:soft(inner(m.a,m.W,m.H),m.W,m.H),id=this.parts.push(o)-1;
  o.px=m;const cut=o.z&&o.z.cut,on=o.z==='on';
  let ref=null;if(on||cut!==undefined){ // one level for the whole part, so it lies flat
   let s=0,n=0;for(let y=0;y<m.H;y+=2)for(let x=0;x<m.W;x+=2)if(m.a[y*m.W+x]>127){s+=this.z[(y+m.Y)*this.W+x+m.X];n++}ref=n?s/n:0;if(o.follow)ref=null}
  for(let y=0;y<m.H;y++)for(let x=0;x<m.W;x++){const i=y*m.W+x;if(m.a[i]<128)continue;const j=(y+m.Y)*this.W+x+m.X;
   const b=typeof o.z==='number'?o.z:(ref===null?this.z[j]:ref)-(cut||0);
   const e=d?o.prof(d[i]/K,(x+m.X)/K,(y+m.Y)/K):o.at?o.prof(Math.max(0,o.at[2]-Math.hypot((x+m.X+.5)/K-o.at[0],(y+m.Y+.5)/K-o.at[1])),(x+m.X)/K,(y+m.Y)/K):0;this.z[j]=b+e;if(!o.keep)this.id[j]=id}
  return this}
 blur(src,W,H,r){let a=Float32Array.from(src),b=new Float32Array(W*H);for(let k=0;k<3;k++){
   for(let y=0;y<H;y++){let s=0;const o=y*W;for(let x=-r;x<=r;x++)s+=a[o+clamp(x,0,W-1)];for(let x=0;x<W;x++){b[o+x]=s/(2*r+1);s+=a[o+Math.min(W-1,x+r+1)]-a[o+Math.max(0,x-r)]}}
   for(let x=0;x<W;x++){let s=0;for(let y=-r;y<=r;y++)s+=b[clamp(y,0,H-1)*W+x];for(let y=0;y<H;y++){a[y*W+x]=s/(2*r+1);s+=b[Math.min(H-1,y+r+1)*W+x]-b[Math.max(0,y-r)*W+x]}}}
  return a}
 /* picture + shadow that the whole thing throws on what lies under it */
 render(O,opt={}){const {K,W,H,z,id,parts}=this,q=Math.max(1,Math.round(K/2)),w=Math.ceil(W/q),h=Math.ceil(H/q),k=K/q;
  const lo=new Float32Array(w*h);for(let y=0;y<h;y++)for(let x=0;x<w;x++)lo[y*w+x]=z[Math.min(H-1,y*q+(q>>1))*W+Math.min(W-1,x*q+(q>>1))];
  const b1=this.blur(lo,w,h,Math.max(1,Math.round(.8*k))),b2=this.blur(lo,w,h,Math.round(2.4*k)),b3=this.blur(lo,w,h,Math.round(7*k));
  /* cast shadow: march to the light over the relief; the farther the edge, the softer */
  const L=LIGHT,lx=L[0]/Math.hypot(L[0],L[1]),ly=L[1]/Math.hypot(L[0],L[1]),tan=L[2]/Math.hypot(L[0],L[1]);
  let sh=new Float32Array(w*h);const steps=34;for(let y=0;y<h;y++)for(let x=0;x<w;x++){const z0=lo[y*w+x];let o=0;
   for(let s=1;s<=steps;s++){const t=(.5+s*s*.028+s*.35);const X=Math.round(x+lx*t*k),Y=Math.round(y+ly*t*k);if(X<0||Y<0||X>=w||Y>=h)break;
    const e=(lo[Y*w+X]-z0-t*tan)/(.35+t*.17);if(e>o)o=e}sh[y*w+x]=1-ss(0,1,o)}
  sh=this.blur(sh,w,h,1);
  const at=(a,x,y)=>{const fx=clamp((x-(q>>1))/q,0,w-1.001),fy=clamp((y-(q>>1))/q,0,h-1.001),i=fx|0,j=fy|0,u=fx-i,v=fy-j,o=j*w+i;return (a[o]*(1-u)+a[o+1]*u)*(1-v)+(a[o+w]*(1-u)+a[o+w+1]*u)*v};
  const s=K/O,ow=Math.floor(W/s),oh=Math.floor(H/s),out=new Float32Array(ow*oh*4),veil=new Float32Array(ow*oh),c=[0,0,0],M={};
  for(let y=0;y<H;y++)for(let x=0;x<W;x++){const i=y*W+x,p=parts[id[i]];if(!p)continue;const ux=x/K,uy=y/K;
   let gx=(z[i+(x<W-1?1:0)]-z[i-(x>0?1:0)])*K*.5,gy=(z[i+(y<H-1?W:0)]-z[i-(y>0?W:0)])*K*.5;
   const cav=at(b1,x,y)-z[i],ao=1/(1+Math.max(0,at(b2,x,y)-z[i])*.55+Math.max(0,at(b3,x,y)-z[i])*.16+Math.max(0,cav)*.5),S=at(sh,x,y);
   const X=(x/s)|0,Y=(y/s)|0;if(X>=ow||Y>=oh)continue;const o=Y*ow+X,t=o*4;
   if(p.m===bare){const flat=KEY[0]*LIGHT[2]+AMB[0],r=(KEY[0]*LIGHT[2]*S+AMB[0]*ao)/flat;veil[o]+=1-Math.pow(clamp(r,0,1),1/2.2);continue}
   M.bx=M.by=0;M.emit=0;p.m(M,ux,uy,cav,p,x,y);
   gx=clamp(gx,-3,3)+M.bx;gy=clamp(gy,-3,3)+M.by;const n=1/Math.hypot(gx,gy,1),nx=-gx*n,ny=-gy*n,nz=n;
   shade(c,M,nx,ny,nz,S,ao,ux,uy);
   out[t]+=c[0];out[t+1]+=c[1];out[t+2]+=c[2];out[t+3]++}
  const cv=document.createElement('canvas');cv.width=ow;cv.height=oh;const g=cv.getContext('2d'),im=g.createImageData(ow,oh),full=Math.round(s)**2;
  for(let i=0;i<ow*oh;i++){const n=out[i*4+3],a=(n+veil[i])/full;if(!a)continue;for(let k=0;k<3;k++)im.data[i*4+k]=n?tone(out[i*4+k]/n)*n/full/a:0;im.data[i*4+3]=Math.min(255,255*a+.5)}
  g.putImageData(im,0,0);return cv}
}
const bare=()=>{};
/* light: a lamp up and to the left, warm; the rest of the room is dark */
const LIGHT=(()=>{const v=[-.56,-.62,.74],n=Math.hypot(...v);return v.map(a=>a/n)})();
const KEY=[1.75,1.40,.98],AMB=[.20,.185,.18];
function env(o,rx,ry,rz,r,ux,uy){ // what the metal mirrors
 const up=.5-.5*ry,w=.10+r*.75;
 const room=.030+.15*up*up+.035*(.5-.5*rx);
 const ax=rx+.55,ay=ry+.60,box=ss(.34+w,.34-w*.55,Math.abs(ax*.78-ay*.62))*ss(.42+w,.42-w*.55,Math.abs(ax*.62+ay*.78));     // the lamp
 const strip=ss(.10+w*.6,.10-w*.3,Math.abs(ry+.90+rx*.12))*ss(-.95,-.4,-Math.abs(rx));                      // light wall above
 const rim=ss(.55,.98,rx*.72+ry*.62)*.35;                                                                   // cold reflection from below right
 const front=.135*ss(.55,1,rz)*(.35+1.3*vn(ux*.021+5,uy*.027+2));
 const a=room+front;const g=1/(1+r*2.6);o[0]=a*1.02+box*2.7*g+strip*.62*g+rim*.40;o[1]=a*.90+box*2.24*g+strip*.51*g+rim*.45;o[2]=a*.74+box*1.52*g+strip*.38*g+rim*.52}
const E_=[0,0,0];
function shade(c,M,nx,ny,nz,S,ao,ux,uy){
 const nl=Math.max(0,nx*LIGHT[0]+ny*LIGHT[1]+nz*LIGHT[2]),lit=nl*S;
 const rx=2*nx*nz,ry=2*ny*nz,rz=2*nz*nz-1;env(E_,rx,ry,rz,M.r,ux,uy);
 const occ=ao*(.35+.65*S),f=Math.pow(1-nz,5);
 for(let k=0;k<3;k++){const F=M.f[k]+(1-M.f[k])*f*(1-M.r)*.6;
  c[k]=M.d[k]*(KEY[k]*lit+AMB[k]*ao)+F*E_[k]*occ*M.s+(M.emit?M.e[k]*M.emit:0)}}
const tone=v=>{v*=1.18;v=v*(2.51*v+.03)/(v*(2.43*v+.59)+.14);v=v<0?0:v>1?1:v;return 255*(v<=.0031308?12.92*v:1.055*Math.pow(v,1/2.4)-.055)+.5};
const lin=h=>[1,3,5].map(i=>{const v=parseInt(h.substr(i,2),16)/255;return v<=.04045?v/12.92:Math.pow((v+.055)/1.055,2.4)});

/* ---- wear: what a hundred years of hands, keys and coats have done. One map for the whole window, so that
 * a scratch runs over wood, brass and enamel alike. r = scratches, g = dents and cracks (depth), b = grime ---- */
let WEAR=null,HM=null;
function hands(w,h,list){const s=4,W=Math.ceil(w/s)+2,H=Math.ceil(h/s)+2,d=new Float32Array(W*H);for(const[x,y,rx,ry,a]of list)for(let j=0;j<H;j++)for(let i=0;i<W;i++){const u=(i*s-x)/rx,v=(j*s-y)/ry,q=u*u+v*v;if(q<4)d[j*W+i]=Math.max(d[j*W+i],a*Math.exp(-q*1.4))}HM={d,W,H,s}}
function touched(ux,uy){if(!HM)return 0;const{d,W,H,s}=HM,x=clamp(ux/s,0,W-2),y=clamp(uy/s,0,H-2),X=x|0,Y=y|0,fx=x-X,fy=y-Y,i=Y*W+X;return(d[i]*(1-fx)+d[i+1]*fx)*(1-fy)+(d[i+W]*(1-fx)+d[i+W+1]*fx)*fy}
function wearMap(w,h,seed=3,amount=1){const Q=Math.max(1.5,Math.min(K*.6,3)),c=document.createElement('canvas');c.width=Math.ceil(w*Q);c.height=Math.ceil(h*Q);const g=c.getContext('2d',{willReadFrequently:true});g.scale(Q,Q);g.fillStyle='#000';g.fillRect(0,0,w,h);g.globalCompositeOperation='lighter';g.lineCap='round';
 const R=mulberry(seed),A=w*h*amount,line=(x,y,a,l,bend)=>{g.beginPath();g.moveTo(x,y);g.quadraticCurveTo(x+Math.cos(a+bend)*l*.5,y+Math.sin(a+bend)*l*.5,x+Math.cos(a)*l,y+Math.sin(a)*l);g.stroke()};
 for(let i=0;i<A/1500;i++){const x=R()*w,y=R()*h,a=R()*6.3,n=1+(R()*R()*7|0);for(let k=0;k<n;k++){g.strokeStyle=`rgba(255,0,0,${.16+R()*.5})`;g.lineWidth=.22+R()*.38;line(x+(R()-.5)*9,y+(R()-.5)*9,a+(R()-.5)*.12,4+R()*R()*52,(R()-.5)*.25)}}
 for(let i=0;i<A/7000;i++){g.strokeStyle=`rgba(90,${120+R()*120|0},0,1)`;g.lineWidth=.45+R()*.8;line(R()*w,R()*h,R()*6.3,3+R()*R()*26,(R()-.5)*.3)}
 for(let i=0;i<A/2600;i++){const x=R()*w,y=R()*h,r=.5+R()*R()*2.8,G=g.createRadialGradient(x,y,0,x,y,r);G.addColorStop(0,`rgba(0,${150+R()*100|0},0,1)`);G.addColorStop(1,'rgba(0,0,0,1)');g.fillStyle=G;g.beginPath();g.ellipse(x,y,r,r*(.5+R()*.5),R()*3,0,7);g.fill()}
 for(let i=0;i<A/90000;i++){const x=R()*w,y=R()*h,r=22+R()*60,G=g.createRadialGradient(x,y,0,x,y,r),a=.12+R()*.26;G.addColorStop(0,`rgba(0,0,255,${a})`);G.addColorStop(.7,`rgba(0,0,255,${a*.7})`);G.addColorStop(1,'rgba(0,0,255,0)');g.fillStyle=G;g.fillRect(x-r,y-r,2*r,2*r)}
 WEAR={d:g.getImageData(0,0,c.width,c.height).data,W:c.width,H:c.height,Q};return WEAR}
const W_={s:0,g:0,b:0,x:0,y:0};
function worn(ux,uy){if(!WEAR){W_.s=W_.g=W_.b=W_.x=W_.y=0;return W_}const{d,W,H,Q}=WEAR,x=clamp(ux*Q-.5,0,W-3),y=clamp(uy*Q-.5,0,H-3),X=x|0,Y=y|0,fx=x-X,fy=y-Y,i=(Y*W+X)*4,r=W*4,l=k=>(d[i+k]*(1-fx)+d[i+4+k]*fx)*(1-fy)+(d[i+r+k]*(1-fx)+d[i+r+4+k]*fx)*fy;
 W_.s=l(0)/255;W_.g=l(1)/255;W_.b=l(2)/255;W_.x=(d[i+5]-d[i+1])/255;W_.y=(d[i+r+1]-d[i+1])/255;return W_}

/* ---- materials: every one is old, used and cared for ---- */
const D=[0,0,0],Fm=[0,0,0];
function walnut(o={}){const g=o.gain||1,ox=o.x||0,oy=o.y||0,vert=o.vert;
 return(M,ux,uy,cav)=>{const w=worn(ux,uy);let x=(vert?uy:ux)+ox,y=(vert?ux:uy)+oy;
  const v=y+(fbm(x*.0034,y*.011,3)-.5)*40+(vn(x*.03,y*.05)-.5)*2.2;
  const band=fbm(x*.0021+3,v*.085,4),fine=vn(x*.018,v*.95),fib=vn(x*.05+7,v*3.1),pf=(q)=>vn(x*.055+31,q*2.3+5)*.6+vn(x*.11,q*4.7)*.4,pore=ss(.60,.80,pf(v)),b=.18+.52*ss(.2,.8,band);
  /* the varnish is gone where hands and sleeves went; it lets go along the grain */
  const hand=touched(ux,uy),rub=.30+.42*(fbm(x*.0065+90,y*.021+4,5)-.5)+.10*(fib-.5)+.12*(fine-.5)+.16*ss(.05,.8,-cav)+.42*hand,bare=ss(.40,.76,rub),rim=0;
  /* long cracks that opened as the board dried */
  const cr=Math.abs(fbm(x*.0055+200,v*.052+9,3)-.5),gate=.8*ss(.68,.78,vn(x*.0095+70,y*.03)),crack=ss(.0062,.0012,cr)*gate;
  const l=(.66+.46*fine)*(.82+.36*fib)*(1-.55*pore)*g;
  const r0=mix(.0185,.047,b)*l,g0=mix(.0108,.0272,b)*l,b0=mix(.0068,.0160,b)*l;
  const dry=(.80+.5*fib)*(.75+.5*fine)*(1-.5*pore)*g,q=bare*.62;
  M.d=[mix(r0,.064*dry,q),mix(g0,.0420*dry,q),mix(b0,.0275*dry,q)];
  /* old dirt lies along the grain; words stand on the wood of a case, so there it is faint */
  const dirt=ss(.03,1.5,cav)*.62+w.b*.55+rim*.42+(o.calm?.10*ss(.52,.75,fbm(ux*.006+7,uy*.03,4)):.30*ss(.52,.75,fbm(ux*.02+7,uy*.02,4))),sc=w.s*(1-.5*bare);
  for(let k=0;k<3;k++){M.d[k]*=1-clamp(dirt,0,.86);M.d[k]=mix(M.d[k],[.100,.070,.047][k]*g,sc*.50);M.d[k]*=1-.80*crack;M.d[k]*=1-.62*ss(.25,.8,w.g)}
  const edge=ss(.08,.6,-cav)*(.35+.75*fib);for(let k=0;k<3;k++)M.d[k]=mix(M.d[k],[.092,.062,.040][k]*g,clamp(edge,0,1)*.72);
  M.f=[.04,.04,.04];M.r=mix(.72,.95,bare);M.s=.22*(1-.7*pore)*(1-.9*bare)*(1-.6*dirt);
  const dy=(vn(x*.05+7,(v+.16)*3.1)-fib)*(.55+.35*bare)+(ss(.60,.80,pf(v+.16))-pore)*-.6;
  M.bx+=w.x*1.5;M.by+=w.y*1.5+crack*.5*Math.sign(fbm(x*.0055+200,(v+.3)*.052+9,3)-.5);if(vert)M.bx+=dy;else M.by+=dy}}
function metal(f0,o={}){const dark=o.dark||[.026,.0175,.0098],age=o.age===undefined?.62:o.age,rough=o.rough||.24,spots=o.spots||0,rust=o.rust||0,green=o.green||0;
 return(M,ux,uy,cav)=>{const w=worn(ux,uy),n=fbm(ux*.055+(o.x||0),uy*.055+(o.y||0),5),n2=fbm(ux*.9+40,uy*.9+(o.y||0),3),gr=vn(ux*5.2,uy*5.2),deep=ss(.04,.75,cav),out=ss(.05,.5,-cav);
  let t=age*(.30+.70*ss(.36,.66,n*.72+n2*.32))+deep*.95+w.b*.4+ss(.2,.7,w.g)*.7;t=clamp(t-out*.50-w.s*.55,.03,.95);const pit=spots?ss(.66,.78,fbm(ux*1.4+9,uy*1.4,2))*spots:0;t=Math.max(t,pit);
  for(let k=0;k<3;k++)Fm[k]=mix(f0[k],dark[k]*2.4,t)*(.86+.28*gr);
  const vg=green*ss(.10,.8,cav)*ss(.46,.66,fbm(ux*.13+60,uy*.13,3)),ru=rust*clamp(ss(.52,.70,fbm(ux*.045+13,uy*.045+(o.y||0),5)+.10*(gr-.5))+deep*.35,0,1)*(1-.7*out);
  M.d=[dark[0]*(.25+t),dark[1]*(.25+t),dark[2]*(.25+t)];const gg=[.030,.066,.046],rr_=[.058+.030*gr,.027+.013*gr,.0125];
  for(let k=0;k<3;k++){M.d[k]=mix(mix(M.d[k],gg[k],vg),rr_[k],ru);Fm[k]*=(1-.85*vg)*(1-.9*ru)}
  M.f=[Fm[0],Fm[1],Fm[2]];M.r=clamp(rough+.50*t+(n2-.5)*.34-.12*w.s,.08,1);M.s=1;
  M.bx+=(vn(ux*2.1+3,uy*2.1)-.5)*.17+(gr-.5)*.08+w.x*1.7+(vn(ux*.33,uy*.33+4)-.5)*.10;M.by+=(vn(ux*2.1,uy*2.1+8)-.5)*.17+(vn(uy*5.2,ux*5.2)-.5)*.08+w.y*1.7+(vn(ux*.33+9,uy*.33)-.5)*.10}}
const brass=o=>metal([.52,.335,.138],{rough:.46,age:.76,green:.45,...o}),oldBrass=o=>metal([.42,.270,.108],{age:.9,rough:.52,green:.6,...o}),
 steel=o=>metal([.185,.18,.178],{dark:[.010,.0095,.0095],rough:.52,age:.74,spots:.5,rust:.13,...o}),dull=o=>metal([.095,.092,.09],{dark:[.012,.011,.011],rough:.6,age:.66,spots:.5,rust:.12,...o});
/* paint, enamel and lacquer: fine scratches, and chips along the edge down to what lies under it */
function lacquer(col,o={}){const top=Math.max(...col);if(top>.05&&!o.raw){const m=(col[0]+col[1]+col[2])/3;col=col.map((c,k)=>mix(c,m*[1.25,.95,.7][k],.13)*.56)}return(M,ux,uy,cav)=>{const w=worn(ux,uy),n=fbm(ux*.3,uy*.3,3),chip=o.chip===0?0:ss(.10,.32,-cav+.34*(fbm(ux*.42+5,uy*.42,3)-.56))*(o.chip||.8);
  M.d=col.map(c=>mix(c*(.74+.42*n)*(1-.6*ss(.05,.9,cav)),.020,w.s*.32));if(chip)M.d=M.d.map((c,k)=>mix(c,[.040,.028,.018][k],chip));M.f=[.045,.045,.045];M.r=.34+(o.r||.12)*.6+.26*ss(.45,.75,n)+.25*w.s+.5*chip;M.s=(o.s||1)*.50*(1-.7*chip)*(1-.5*w.b);
  M.bx+=(vn(ux*1.3,uy*1.3)-.5)*.03+w.x*.8;M.by+=(vn(ux*1.3+5,uy*1.3)-.5)*.03+w.y*.8}}
const blackGlass=o=>lacquer([.0035,.0036,.0034],{r:.10,s:.55,chip:0,...o});
/* what is chosen glows like the chosen field of the controller wheel: hot red over the same wood. It is one
 * even red from side to side, because a piece gets longer in its middle; only the last EDGE units are a little darker */
function hot(x,y,w,h){const base=walnut({gain:2.0,x:x*3,y:y*2});return(M,ux,uy,cav)=>{base(M,ux,uy,cav);const g=(M.d[0]+M.d[1]+M.d[2])*5.4,e=Math.min(ux-x,x+w-ux),v=(uy-y)/h,k=(.50+.42*g)*mix(1.16,.72,v)*(.80+.20*ss(0,5,e));
  M.d=[.082*k,.0110*k*mix(1.4,.7,v),.0050*k];M.r=.75;M.s*=.6;M.emit=.014*k;M.e=[1,.13,.02]}}
/* a painted picture laid on a part: it keeps its colours, the light of the scene only falls on it */
function picture(o={}){return(M,ux,uy,cav,p,x,y)=>{const m=p.px,i=((y-m.Y)*m.W+x-m.X)*4,l=v=>{v/=255;return Math.pow(v,2.2)};
  const g=o.gain||.62;const w=worn(ux,uy),c=[l(m.p[i])*g,l(m.p[i+1])*g,l(m.p[i+2])*g],Y=(c[0]+c[1]+c[2])/3,o_=1-.45*ss(.45,.72,fbm(ux*.35+3,uy*.35,4)),wr=ss(.04,.45,-cav)*.35+w.s*.4;
  for(let k=0;k<3;k++)M.d[k]=mix(mix(c[k],Y*[1.15,.95,.72][k],.24)*.62*o_*(1-.5*ss(.05,.8,cav)),[.10,.072,.045][k],wr);M.f=[.04,.04,.04];M.r=.75;M.s=.25}}

/* ---- shapes ---- */
const rr=(x,y,w,h,r)=>g=>{g.beginPath();g.roundRect(x,y,w,h,r);g.fill()};
const disc=(x,y,r)=>g=>{g.beginPath();g.arc(x,y,r,0,7);g.fill()};
const ring=(x,y,r0,r1)=>g=>{g.beginPath();g.arc(x,y,r1,0,2*Math.PI);g.closePath();g.moveTo(x+r0,y);g.arc(x,y,r0,0,2*Math.PI);g.closePath();g.fill('evenodd')};
const frameOf=(x,y,w,h,t,r)=>g=>{g.beginPath();g.roundRect(x,y,w,h,r);g.roundRect(x+t,y+t,w-2*t,h-2*t,Math.max(0,r-t));g.fill('evenodd')};
const pad=(x,y,w,h,p=2)=>[x-p,y-p,w+2*p,h+2*p];
Object.assign(Kit.prototype,{
 screw(x,y,r,m,a=rnd()*3){this.part({box:pad(x-r,y-r,2*r,2*r),draw:disc(x,y,r),at:[x,y,r],z:'on',prof:P.dome(r*.62,r),m:m||brass()});
  return this.part({box:pad(x-r,y-r,2*r,2*r),draw:g=>{g.save();g.translate(x,y);g.rotate(a);g.fillRect(-r*.82,-r*.15,r*1.64,r*.3);g.restore()},z:'on',follow:true,prof:()=>-r*.34,m:lacquer([.008,.006,.004],{r:.8,s:.2})})},
 rivet(x,y,r,m){return this.part({box:pad(x-r,y-r,2*r,2*r),draw:disc(x,y,r),at:[x,y,r],z:'on',prof:P.dome(r*.7,r),m:m||brass()})},
 /* a sunk window in a raised brass frame */
 window(x,y,w,h,o={}){const t=o.t||5,r=o.r===undefined?3:o.r;this.part({box:pad(x-t,y-t,w+2*t,h+2*t),draw:frameOf(x-t,y-t,w+2*t,h+2*t,t+.4,r+t*.6),z:'on',prof:(o.prof||P.rail)(o.h||3.2,t*.52),m:o.m||brass({x:x*3,y:y*2})});
  return this.part({box:pad(x,y,w,h),draw:rr(x,y,w,h,r),z:{cut:o.deep||3.5},prof:o.inner||P.flat(0),m:o.fill||blackGlass()})},
 /* round button: brass collar, a groove, a domed face */
 button(x,y,r,o={}){const c=o.collar||r*.17;this.part({box:pad(x-r,y-r,2*r,2*r),draw:disc(x,y,r),at:[x,y,r],z:'on',prof:P.round(r*.13,r*.12),m:o.rim||brass({x:x*2})});
  this.part({box:pad(x-r,y-r,2*r,2*r),draw:disc(x,y,r-c),z:{cut:r*.15},prof:P.flat(0),m:lacquer([.004,.003,.002],{r:.7,s:.2})});
  this.part({box:pad(x-r,y-r,2*r,2*r),draw:disc(x,y,r-c-r*.045),at:[x,y,r-c-r*.045],z:'on',prof:P.dome(r*(o.h||.26),(r-c)*(o.soft||.75)),m:o.face||lacquer([.014,.013,.006])});return this},
});
/* the case of every window: dark walnut, a brass rail let into it, steel corners with screws */
Kit.prototype.casing=function(x,y,w,h,o={}){const e=o.edge||13,z=o.z||0,cut=o.cut||15,c=o.corner||44;
 const oct=(i,k)=>g=>{const a=x+i,b=y+i,r=x+w-i,d=y+h-i;g.beginPath();g.moveTo(a+k,b);g.lineTo(r-k,b);g.lineTo(r,b+k);g.lineTo(r,d-k);g.lineTo(r-k,d);g.lineTo(a+k,d);g.lineTo(a,d-k);g.lineTo(a,b+k);g.closePath();g.fill()};
 this.part({box:pad(x,y,w,h),draw:oct(0,7),z,prof:P.round(10,5),m:walnut({gain:.85,x:o.seed||0,y:(o.seed||0)*.7})});
 this.part({box:pad(x,y,w,h),draw:g=>{oct(e*.42,7)(g);g.globalCompositeOperation='destination-out';oct(e*.42+6.2,6)(g)},z:z+9,prof:P.rail(3.6,3.1),m:brass({x:(o.seed||0)+7})});
 this.part({box:pad(x,y,w,h),draw:oct(e*.42+6.2,5),z:z+9,prof:d=>-3.2*ss(.2,2.6,d),m:walnut({gain:o.gain||1,calm:1,x:(o.seed||0)+300,y:(o.seed||0)*1.7})});
 for(const[fx,fy]of[[0,0],[1,0],[0,1],[1,1]]){const t=g=>{g.translate(fx?x+w:x,fy?y+h:y);g.scale(fx?-1:1,fy?-1:1)},B=[fx?x+w-c-2:x-2,fy?y+h-c-2:y-2,c+4,c+4];
  this.part({box:B,draw:g=>{t(g);g.beginPath();g.moveTo(1,8);g.lineTo(8,1);g.lineTo(c,1);g.lineTo(c-3,e+3);g.quadraticCurveTo(e+9,e+5,e+5,e+9);g.lineTo(e+3,c-3);g.lineTo(1,c);g.closePath();g.fill()},z:z+12,prof:P.round(2.6,1.6),m:steel({x:fx*70,y:fy*50})});
  const q=(a,b,r)=>this.screw(fx?x+w-a:x+a,fy?y+h-b:y+b,r,brass({age:.3}));if(c>30){q(13.5,13.5,4.6);q(c-8.5,9,2.5);q(9,c-8.5,2.5)}else q(9.5,9.5,3.3)}
 return this};
/* a rail that swells and thins, as in the old frames */
function vine(pts,wd,n=26){return g=>{const p=pts,m=p.length;for(let i=0;i<m-1;i++){const a=p[Math.max(0,i-1)],b=p[i],c=p[i+1],d=p[Math.min(m-1,i+2)];for(let k=0;k<=n;k++){const t=k/n,q=(u,v,w,z)=>.5*(2*v+(w-u)*t+(2*u-5*v+4*w-z)*t*t+(3*v-u-3*w+z)*t*t*t);
  const X=q(a[0],b[0],c[0],d[0]),Y=q(a[1],b[1],c[1],d[1]),r=wd((i+t)/(m-1));g.beginPath();g.arc(X,Y,r,0,7);g.fill()}}}}
