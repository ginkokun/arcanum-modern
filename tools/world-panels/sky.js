/* The time of day: twenty-four hours painted on one strip of plaster, from half past three in the night to
 * half past three, with a gilded sun at noon and a silver moon at midnight. The window of the top panel
 * shows 7.3 hours of it, and the middle of the window is now. After its end the strip begins again, so that
 * one stretch of the picture always fills the window.
 * Inside, one unit is a pixel of the accepted drawing at 1920x1080; the picture has 46.5 pixels for an hour. */
const DAY = 1116, SEEN = 340;
const skyDay = (() => {
const HR=203.6/7.3,WD=24*HR,HT=46.4,O=DAY/WD,MG=24/O,ST=3.5,X_=h=>((h-ST+24)%24)*HR+MG;
const hex=s=>[1,3,5].map(i=>parseInt(s.substr(i,2),16)),rgb=(c,a=1)=>`rgba(${c.map(v=>Math.round(clamp(v,0,255))).join()},${a})`,mx=(a,b,t)=>a.map((v,i)=>mix(v,b[i],t));
const KEYS=[[0,'#0e1833','#1f2d50'],[3,'#111c3a','#283655'],[4.2,'#232f54','#6b5470'],[5.2,'#4a5c80','#dd946a'],[6.3,'#5f8a9f','#ecc088'],[8,'#5e9bad','#c3d3b0'],[12,'#5b9fb0','#bfd6bc'],[15,'#6a9fa6','#d3cfa2'],[17,'#94988a','#e8b472'],[18.3,'#a8714f','#ee9448'],[19,'#734a5a','#cf6a41'],[20,'#343456','#7a4c5c'],[21.2,'#151f40','#313a5c'],[24,'#0e1833','#1f2d50']].map(([h,a,b])=>[h,hex(a),hex(b)]);
const keyed=(h,K)=>{h=(h+24)%24;let i=1;while(K[i][0]<h)i++;const a=K[i-1],b=K[i],t=(h-a[0])/(b[0]-a[0]);return[mx(a[1],b[1],t),mx(a[2],b[2],t)]};
const HILL=[[0,'#1b2a45','#0f1c2a'],[4,'#2b3657','#17242f'],[5.4,'#7d6c7c','#4e4a38'],[7,'#8ba09a','#7f8048'],[12,'#8fa9a0','#8d9050'],[16,'#a19f84','#94864a'],[18.4,'#8c5d4c','#6e5a30'],[19.6,'#443a52','#2c2c2e'],[21,'#1f2b48','#121f2b'],[24,'#1b2a45','#0f1c2a']].map(([h,a,b])=>[h,hex(a),hex(b)]);
const waves=(x,l)=>l.reduce((s,[n,a,f])=>s+a*Math.sin((x-MG)/WD*2*Math.PI*n+f),0);
const far=x=>32.6+waves(x,[[3,1.9,.4],[7,1.5,2.1],[13,1.1,.9],[23,.7,3],[41,.45,1.2]]),near=x=>38.4+waves(x,[[4,1.7,2.3],[9,1.2,.2],[17,.6,4],[31,.3,2]]);
const W0=WD+2*MG,each=f=>{for(const o of[-WD,0,WD])f(o)};
function ground(g,f,which){for(let x=0;x<W0;x+=.25){const c=keyed((x-MG)/HR+ST,HILL)[which],y=f(x),q=g.createLinearGradient(0,y,0,HT);q.addColorStop(0,rgb(mx(c,[255,236,190],which?.16:.10)));q.addColorStop(.25,rgb(c));q.addColorStop(1,rgb(mx(c,[20,16,10],.45)));g.fillStyle=q;g.fillRect(x,y-1.5,.35,HT-y+1.5)}}
const band=f=>g=>{g.beginPath();g.moveTo(0,HT);for(let x=0;x<=W0;x+=.4)g.lineTo(x,f(x));g.lineTo(W0,HT);g.closePath();g.fill()};
/* the sky is laid on with a broad brush: strokes along the horizon, clouds lit from the side of the sun */
function sky(g){for(let x=0;x<W0;x+=.25){const[a,b]=keyed((x-MG)/HR+ST,KEYS),q=g.createLinearGradient(0,0,0,38);q.addColorStop(0,rgb(a));q.addColorStop(.35,rgb(mx(a,b,.26)));q.addColorStop(1,rgb(b));g.fillStyle=q;g.fillRect(x,0,.4,HT)}
 const R=mulberry(77);g.lineCap='round';for(let i=0;i<2600;i++){const x=R()*W0,y=R()*40,[a,b]=keyed((x-MG)/HR+ST,KEYS),c=mx(mx(a,b,y/38),R()<.5?[255,246,220]:[30,30,46],.10+R()*.10);g.strokeStyle=rgb(c,.16+R()*.16);g.lineWidth=.5+R()*1.5;const l=4+R()*15;g.beginPath();g.moveTo(x,y);g.quadraticCurveTo(x+l/2,y-.8+R()*1.6,x+l,y+(R()-.5)*1.2);g.stroke()}
 // the glow around the low sun
 for(const h of[5.2,18.8])each(o=>{const x=X_(h)+o,q=g.createRadialGradient(x,33,2,x,33,46);q.addColorStop(0,'rgba(255,222,140,.75)');q.addColorStop(.3,'rgba(250,176,92,.38)');q.addColorStop(1,'rgba(240,140,80,0)');g.fillStyle=q;g.fillRect(x-60,0,120,HT)});
 each(o=>{const x=X_(0)+o,q=g.createRadialGradient(x,18,8,x,18,34);q.addColorStop(0,'rgba(150,176,214,.42)');q.addColorStop(1,'rgba(110,140,190,0)');g.fillStyle=q;g.fillRect(x-60,0,120,HT)});
 each(o=>{const x=X_(12)+o,q=g.createRadialGradient(x,18,6,x,18,36);q.addColorStop(0,'rgba(255,244,196,.62)');q.addColorStop(1,'rgba(255,244,206,0)');g.fillStyle=q;g.fillRect(x-60,0,120,HT)});
 const cloud=(h,y,w,k,seed)=>{const S=mulberry(seed),[a,b]=keyed(h,KEYS),day=ss(5,7,h)*ss(19.5,17,h),lit=mx([255,250,232],[255,196,138],1-day),shade=mx(mx(a,b,.5),[96,92,110],.45);each(o=>{const X=X_(h)+o;if(X<-60||X>W0+60)return;const L=[];const T=mulberry(seed);for(let i=0;i<22;i++){const u=T()*2-1,r=(1-u*u)*w*.17+1.1;L.push([X+u*w*.5,y-r*.55*T(),r*(.6+.5*T())])}
  g.save();g.filter=`blur(${.28*K}px)`;g.fillStyle=rgb(shade,.55*k);for(const[x,z,r]of L){g.beginPath();g.ellipse(x,z+r*.34,r*1.25,r*.72,0,0,7);g.fill()}g.fillStyle=rgb(lit,.62*k);const dir=h<12?1:-1;for(const[x,z,r]of L){g.beginPath();g.ellipse(x+dir*r*.18,z-r*.10,r*.98,r*.60,0,0,7);g.fill()}g.restore()})};
 [[6.9,15,26,.75,3],[8.2,9,34,.85,5],[9.7,19,24,.7,8],[14.0,11,34,.9,12],[15.6,19,24,.75,13],[16.9,9.5,30,.8,21],[20.0,13,22,.35,31]].forEach(a=>cloud(...a));
 const streak=(h,y,w,c,a)=>each(o=>{const x=X_(h)+o;g.save();g.filter=`blur(${.35*K}px)`;g.fillStyle=rgb(c,a);g.beginPath();g.moveTo(x-w/2,y);g.quadraticCurveTo(x-w*.1,y-1.6,x+w/2,y-.4);g.quadraticCurveTo(x+w*.1,y+1.2,x-w/2,y);g.fill();g.restore()});
 for(const[h,y,w,c,a]of[[4.4,24,34,[238,150,120],.55],[4.9,18,30,[250,190,130],.5],[5.7,12,40,[255,222,170],.5],[5.9,25,26,[255,214,150],.6],[18.0,14,38,[255,196,120],.6],[18.5,21,30,[255,170,96],.7],[19.1,11,34,[232,120,92],.65],[19.5,19,30,[214,96,84],.6],[19.9,26,26,[170,76,86],.5],[22.6,28,36,[60,76,116],.5],[1.6,26,34,[56,70,108],.5]])streak(h,y,w,c,a)}
/* small things on the hills, no taller than a thumb nail on the old painting */
const Q_=1.32;
function town(g,night,only){const at=(h,f)=>each(o=>{const x=X_(h)+o;g.save();g.translate(x,near(x)+.7);g.scale(Q_,Q_);f();g.restore()}),R_=(x,y,w,h)=>g.fillRect(x,-y-h,w,h+.5),tri=(a,b,c,y,h)=>{g.beginPath();g.moveTo(a,-y);g.lineTo(b,-y-h);g.lineTo(c,-y);g.fill()},house=(x,w,h,r)=>{R_(x,0,w,h);tri(x-.4,x+w/2,x+w+.4,h,r)},tree=(x,h,w)=>{g.beginPath();g.ellipse(x,-h*.56,w,h*.55,0,0,7);g.fill()},stack=(x,h,w=1.5)=>{g.beginPath();g.moveTo(x-w*.7,.5);g.lineTo(x-w*.45,-h);g.lineTo(x+w*.45,-h);g.lineTo(x+w*.7,.5);g.fill();R_(x-w*.65,h-.7,w*1.3,.7)};
 at(7.2,()=>{g.beginPath();g.moveTo(-2,.5);g.lineTo(-1.1,-7);g.lineTo(1.1,-7);g.lineTo(2,.5);g.fill();g.beginPath();g.arc(0,-7,1.2,0,7);g.fill();g.lineWidth=.55;for(let i=0;i<4;i++){const a=.5+i*Math.PI/2;g.beginPath();g.moveTo(0,-7);g.lineTo(6*Math.cos(a),-7+6*Math.sin(a));g.stroke();g.lineWidth=1.3;g.beginPath();g.moveTo(2*Math.cos(a+.16),-7+2*Math.sin(a+.16));g.lineTo(5.8*Math.cos(a+.13),-7+5.8*Math.sin(a+.13));g.stroke();g.lineWidth=.55}});
 at(8.0,()=>{house(0,4,2.4,1.8);tree(-2.4,4,1.7);tree(6,3.4,1.6)});
 at(9.6,()=>{for(let i=0;i<6;i++)tree(i*3.1,5.6-(i%3)*1.1,1.05)});
 at(10.6,()=>{house(-6,4.4,2.6,1.8);house(-1,3.8,2.2,1.6);R_(4,0,2.7,6.2);tri(3.7,5.35,7,6.2,6.6);R_(6.6,0,5,3);tri(6.2,9.1,12,3,2);tree(14,4,1.8)});
 at(13.4,()=>{tree(0,4.4,2.3);tree(3,3.4,1.9)});
 at(14.5,()=>{R_(-13,4.4,31,1.2);for(let i=0;i<7;i++)R_(-13+i*4.9,0,1.1,4.6);for(let i=0;i<6;i++){g.beginPath();g.moveTo(-12+i*4.9,-4.6);g.arc(-10+i*4.9,-3.5,2,Math.PI,0);g.lineTo(-7.9+i*4.9,-4.6);g.fill()}R_(8,5.6,5.4,1.9);R_(12,7.2,.9,1.6);R_(8,7,1.9,1.4);for(let i=0;i<3;i++)R_(2.2-i*5.2,5.6,4.6,1.9)});
 at(16.4,()=>{stack(0,10.5);stack(4.2,8.6);stack(-5,7.2);R_(-9,0,18,3);for(let i=0;i<5;i++)tri(-9+i*3.6,-9+i*3.6,-5.5+i*3.6,3,1.7)});
 at(17.6,()=>{house(0,4.4,2.6,1.9);tree(7,4.4,2)});
 at(20.6,()=>{tree(-4,5,2.2);tree(0,4,2);house(4,4.4,2.8,2)});
 at(22,()=>{R_(-19,0,40,2.2);house(-18,5,3.6,2);house(-12,4,4.6,1.8);stack(-6.2,8);R_(-3,0,4,10);tri(-3.6,-1,1.6,10,5.4);R_(-1.2,15,.4,1.4);house(3,5,4.4,2);house(9,4,3.4,2.2);stack(15,7);house(16,4,3,1.8)});
 at(2.1,()=>{house(0,5,2.8,2);R_(3.6,3.6,1,2);tree(-4,5.6,2.2);tree(8.6,5,2.4)});
 at(3.4,()=>{for(const[x,h]of[[-7,6],[-3.6,7.6],[0,5.6],[3.4,6.8]]){tri(x-2,x,x+2,.0,h*.62);tri(x-1.5,x,x+1.5,h*.32,h*.62)}})}
function lamps(f){const at=(h,l)=>each(o=>{const x=X_(h)+o;for(const[a,b]of l)f(x+a*Q_,near(x)+.7-b*Q_)});at(22,[[-16.4,2],[-14.6,2],[-10.4,3.2],[-10.4,1.6],[-1,6.4],[-1,3.4],[5,2.6],[7,2.6],[5,1.2],[10.6,2],[18,1.8]]);at(2.1,[[1.4,1.5],[3.4,1.5]]);at(20.6,[[5.6,1.6]]);at(17.6,[[2.2,1.4]])}
const smoke=g=>{const puff=(h,x0,y0,d)=>each(o=>{const X=X_(h)+o,Y=near(X)+.7;for(let i=0;i<9;i++){const t=i/8;g.fillStyle=`rgba(236,226,206,${.42*(1-t)})`;g.beginPath();g.arc(X+x0+d*t*13,Y-y0-t*5-Math.sin(t*5)*.8,.8+t*2.4,0,7);g.fill()}});g.save();g.filter=`blur(${.22*K}px)`;puff(14.5,12.4*Q_,9.6*Q_,-1);puff(16.4,0,11*Q_,1);puff(16.4,4.2*Q_,9*Q_,1);g.restore()};
/* stars of the old charts: a few large ones, threads between them, many small */
const STARS=[[20.7,6,1.5],[21.2,14,1.2],[21.7,8,2.2],[22.2,17,1.4],[22.6,6,1.6],[22.9,12,1.2],[23.0,24,1.5],[23.05,4.5,1.2],[1.05,6,1.5],[1.2,23,1.3],[1.45,13,2.3],[1.95,7,1.5],[2.3,16,1.6],[2.75,9,1.9],[3.15,18,1.3],[3.5,7,1.4],[3.9,14,1.1]],THREAD=[[0,1],[1,2],[2,3],[3,5],[5,4],[8,10],[10,11],[11,13],[13,14],[10,12],[12,14]];
const starPath=(x,y,r)=>g=>{g.beginPath();for(let i=0;i<8;i++){const a=i*Math.PI/4-Math.PI/2,q=i&1?r*.34:r*(i%4?.82:1);g.lineTo(x+q*Math.cos(a),y+q*Math.sin(a))}g.closePath();g.fill()};
const dust=f=>{const R=mulberry(19);for(let i=0;i<150;i++){const h=(20.2+R()*8)%24,y=1.5+R()*27,e=ss(20.0,21.4,h<12?h+24:h)*ss(28.4,27,h<12?h+24:h);if(R()<e)each(o=>f(X_(h)+o,y,.22+R()*.30))}};
/* a sun as on old clocks: a disc, a ring, straight rays and tongues of flame between them */
function rays(x,y,r,n,l,half){return g=>{g.beginPath();for(let i=0;i<n;i++){const a=i*2*Math.PI/n-Math.PI/2;if(half&&Math.sin(a)>.12)continue;const long=i%2===0,L=long?l:l*.72,b=.115,s=r*1.34;const c=Math.cos(a),q=Math.sin(a),P2=(u,v)=>[x+c*u-q*v,y+q*u+c*v];if(long){g.moveTo(...P2(s,-b*s));g.lineTo(...P2(L,0));g.lineTo(...P2(s,b*s))}else{const w=b*s*1.25;g.moveTo(...P2(s,-w));g.bezierCurveTo(...P2(mix(s,L,.35),-w*1.9),...P2(mix(s,L,.6),w*1.5),...P2(L,0));g.bezierCurveTo(...P2(mix(s,L,.62),w*2.3),...P2(mix(s,L,.35),-w*.2),...P2(s,w))}g.closePath()}g.fill()}}
const SUNS=[[5.2,33.6,7,20,20],[12,18.6,8.4,26,24],[18.8,33.6,7,20,20]];
/* paint on plaster: it keeps its colours; fine cracks of age, a little dirt in them, bare plaster where it came off */
const KEEP_=[[0,19,26],[12,18.6,24],[21.9,34,34],[18.8,34,20],[5.2,34,20],[14.5,36,24],[16.4,34,18]],keep=(x,y)=>{const h_=((x-MG)/HR+ST+48)%24;let k=ss(3.6,4.6,h_)*ss(19.6,18.8,h_);for(const o of[-WD,0,WD])for(const[h,c,r]of KEEP_)k=Math.min(k,ss(r*.8,r*1.15,Math.hypot(x-X_(h)-o,y-c)));return k};
function fresco(o={}){return(M,ux,uy,cav,q,x,y)=>{const m=q.px,i=((y-m.Y)*m.W+x-m.X)*4,l=v=>Math.pow(v/255,2.2),n=fbm(ux*.16+(o.x||0),uy*.16,4),t=vn(ux*1.6,uy*1.6)*.6+vn(ux*3.7,uy*3.7)*.4;
 const cr=v=>{const a=Math.abs(fbm(ux*.085+v,uy*.10+v*2,3)-.5);return ss(.011,.002,a)*ss(.42,.60,vn(ux*.045+v*3,uy*.07))},crack=Math.max(cr(3),cr(41)),off=ss(.765,.790,fbm(ux*.11+70,uy*.13+9,4))*keep(ux,uy),k=(o.gain||.86)*(.90+.20*t);
 M.d=[0,0,0]; for(let c=0;c<3;c++)M.d[c]=mix(l(m.p[i+c])*k*(1-.10*ss(.45,.7,n)),[.40,.34,.24][c]*.8,off*.55)*(1-.42*crack);M.f=[.035,.035,.035];M.r=.88;M.s=.2;M.bx+=(vn(ux*1.6+.3,uy*1.6)-vn(ux*1.6,uy*1.6))*.55+(vn(ux*.5+.3,uy*.5)-vn(ux*.5,uy*.5))*.7;M.by+=(vn(ux*1.6,uy*1.6+.3)-vn(ux*1.6,uy*1.6))*.55+(vn(ux*.5,uy*.5+.3)-vn(ux*.5,uy*.5))*.7}}
const gilt=o=>metal([.92,.62,.24],{dark:[.050,.028,.010],rough:.34,age:.26,...o}),silver=o=>metal([.66,.67,.66],{dark:[.020,.020,.022],rough:.36,age:.24,spots:.25,...o});
function plaster(){const T=new Kit(W0,HT,K),B=[0,0,W0,HT];wearMap(W0,HT,17,.35);
 T.part({box:B,draw:g=>sky(g),z:0,m:fresco()});
 const th=g=>{g.lineWidth=.34;each(o=>THREAD.forEach(([a,b])=>{const p=STARS[a],q=STARS[b];g.beginPath();g.moveTo(X_(p[0])+o,p[1]);g.lineTo(X_(q[0])+o,q[1]);g.stroke()}))};T.part({box:B,draw:th,z:.2,m:gilt({age:.5})});
 each(o=>{for(const[h,y,r]of STARS){const x=X_(h)+o;if(x>-4&&x<W0+4)T.part({box:pad(x-r,y-r,2*r,2*r,1),draw:starPath(x,y,r),z:.4,prof:P.bevel(.8,.8),m:gilt({x:x*3,age:.15})})}});
 T.part({box:B,draw:g=>dust((x,y,r)=>{g.beginPath();g.arc(x,y,r+.12,0,7);g.fill()}),z:.3,m:gilt({age:.1})});
 const sun=([h,y,r,l,n],half)=>each(o=>{const x=X_(h)+o;if(x<-30||x>W0+30)return;const b=pad(x-l,y-l,2*l,2*l,1);T.part({box:b,draw:rays(x,y,r,n,l,half),z:.5,prof:P.bevel(1.1,.8),m:gilt({x:h*9})});T.part({box:b,draw:ring(x,y,r*1.10,r*1.38),z:.5,prof:P.round(1.3,r*.13),m:gilt({x:h*3,age:.35})});T.part({box:b,draw:disc(x,y,r),at:[x,y,r],z:.6,prof:P.dome(2.3,r),m:gilt({x:h*7,age:.16})});T.part({box:b,draw:ring(x,y,r*.62,r*.72),z:'on',follow:true,prof:()=>-.45,keep:true,m:gilt()})});
 sun(SUNS[0],1);sun(SUNS[2],1);sun(SUNS[1]);
 // the moon: silver, its seas a little darker, in a thin gilded ring
 each(o=>{const x=X_(0)+o,y=19,r=10.2;if(x<-30||x>W0+30)return;const b=pad(x-15,y-15,30,30,1);T.part({box:b,draw:ring(x,y,r+1.5,r+2.4),z:.5,prof:P.round(.9,.45),m:gilt({x:40,age:.3})});const s=silver({x:3}),sea=(M,ux,uy,cav,q,a,c)=>{s(M,ux,uy,cav,q,a,c);const d=ss(.50,.62,fbm((ux-x)*.17+8,(uy-y)*.17+3,4))*.5;for(let i=0;i<3;i++){M.f[i]=M.f[i]*(1-d)*.62;M.d[i]=mix(.30,.12,d)*[1,1,1.02][i]}M.bx+=(fbm((ux-x)*.5+.2,(uy-y)*.5,3)-fbm((ux-x)*.5,(uy-y)*.5,3))*3};T.part({box:b,draw:disc(x,y,r),at:[x,y,r],z:.6,prof:P.dome(2.4,r),m:sea})});
 T.part({box:B,draw:g=>smoke(g),z:.05,m:fresco({x:12})});
 T.part({box:B,draw:g=>{g.save();g.beginPath();g.rect(0,0,W0,HT);band(far)(g);g.restore();g.globalCompositeOperation='source-atop';ground(g,far,0);g.globalCompositeOperation='source-over'},z:1.0,prof:P.round(.7,.7),m:fresco({x:30})});
 T.part({box:B,draw:g=>{band(near)(g);g.globalCompositeOperation='source-atop';ground(g,near,1);const R=mulberry(5);for(let i=0;i<1500;i++){const x=R()*W0,y=near(x)+R()*9,c=keyed((x-MG)/HR+ST,HILL)[1];g.strokeStyle=rgb(mx(c,R()<.5?[236,214,130]:[30,34,20],.3),.4);g.lineWidth=.3+R()*.5;g.beginPath();g.moveTo(x,y);g.lineTo(x+1+R()*4,y+(R()-.5)*.6);g.stroke()}g.globalCompositeOperation='source-over'},z:1.5,prof:P.round(.8,.8),m:fresco({x:60})});
 T.part({box:B,draw:g=>{g.fillStyle=g.strokeStyle='#fff';town(g);g.globalCompositeOperation='source-atop';for(let x=0;x<W0;x+=.5){const c=keyed((x-MG)/HR+ST,HILL)[1];g.fillStyle=rgb(mx(c,[30,21,15],.78));g.fillRect(x,0,.6,HT)}g.globalCompositeOperation='source-over'},z:1.7,prof:P.round(.5,.45),m:fresco({x:90,gain:1})});
 T.part({box:B,draw:g=>lamps((x,y)=>g.fillRect(x-.55,y-.72,1.1,1.44)),z:2.1,m:(M)=>{M.d=[.5,.30,.08];M.f=[.04,.04,.04];M.r=.8;M.s=.2;M.emit=.55;M.e=[1,.62,.20]}});
 return T.render(O)}
return () => {
  K = 4 * O; const strip = plaster(), c = canvas(DAY + SEEN, strip.height), g = c.getContext('2d');
  g.drawImage(strip, 24, 0, DAY, c.height, 0, 0, DAY, c.height); g.drawImage(strip, 24, 0, SEEN, c.height, DAY, 0, SEEN, c.height); return c;
};
})();
/* what lies over the strip and does not move: the shade of the frame and the brass hand above and below */
function skyPane() {
  const c = canvas(SEEN, 77), g = c.getContext('2d'), m = SEEN / 2;
  g.fillStyle = shades(g, [0, 0, SEEN, 0], [[0, .62], [.025, .30], [.09, .10], [.2, 0], [.85, 0], [.97, .16], [1, .34]].map(([o, a]) => [o, `rgba(10,6,2,${a})`])); g.fillRect(0, 0, SEEN, 77);
  g.fillStyle = shades(g, [0, 0, 0, 77], [[0, .74], [.12, .28], [.26, .04], [.4, 0], [.92, 0], [1, .30]].map(([o, a]) => [o, `rgba(8,5,2,${a})`])); g.fillRect(0, 0, SEEN, 77);
  g.fillStyle = shades(g, [m - 10, 0, m + 10, 0], [[0, '#d0a259'], [1, '#6d4c1f']]); for (const [y, s] of [[0, 1], [77, -1]]) { g.beginPath(); g.moveTo(m - 10, y); g.lineTo(m + 10, y); g.lineTo(m, y + s * 14.2); g.fill(); } return c;
}
/* The strip has a full moon. These lie over it, one for each of the eight pictures that the game has for the days
 * of the month: new, a crescent, the first quarter, almost full, full, and back again. */
const MOONS = [0, 4, 7, 10, 14, 18, 21, 24].map(day => day / 28);
function moonShade(n) {
  const c = canvas(44, 44), g = c.getContext('2d'), age = MOONS[n], r = 17.3, t = r * Math.cos(2 * Math.PI * age), grows = age < .5; if (age === .5) return c;
  g.shadowColor = 'rgba(12,20,44,.9)'; g.shadowBlur = 3.3; g.fillStyle = 'rgba(13,21,46,.84)'; g.beginPath(); g.arc(22, 22, r, -Math.PI / 2, Math.PI / 2, grows);
  g.ellipse(22, 22, Math.abs(t), r, 0, Math.PI / 2, -Math.PI / 2, (t > 0) === grows); g.fill(); return c;
}
