// Makes the pictures of the living death screen from game/modern-ui/death-background.png:
//   node tools/death-scene/export.js            (takes half a minute, nothing to install)
// The painting is mended (repair.js), continued to both sides (wide.js) and taken apart (sky.js, stalks.js):
//   death-sky.png     the sky without a leaf, in the full light between the clouds
//   death-leaves.png  the leaves and twigs, on the mesh the branches bend
//   death-scene.png   everything that stands
//   death-front.png   what the mist passes behind, the seed stalks, dry leaves, and small maps for the engine
// source/src/ui/modern_death_scene.c puts them together again; the sizes and places are the same there.
const P=require("./png.js"),path=require("path"),UI=path.join(__dirname,"../../game/modern-ui");
const {BIG,TREES,BOARD,TRUNKS}=require("./shapes.js"),{split,CUT}=require("./sky.js"),{wide,E}=require("./wide.js");
const painting=require("./repair.js")(P.read(path.join(UI,"death-background.png"))),parts=split(painting);
const {image,sky,matte,mask,stalks}=wide(painting,parts.sky,parts.matte,require("./stalks.js")(painting)),W=image.w,H=image.h;
// The engine only darkens, so the layers are stored this much brighter.
const STAND=1.08,LEAF=1.25;
const clamp=(v,a=0,b=1)=>Math.max(a,Math.min(b,v)),mix=(a,b,t)=>a+(b-a)*t,smooth=(a,b,v)=>{v=clamp((v-a)/(b-a));return v*v*(3-2*v)};
const picture=(w,h)=>({w,h,d:new Uint8Array(w*h*4)});
const put=(p,x,y,c,a=1)=>{if(a<=0)return;const i=(y*p.w+x)*4;for(let j=0;j<3;j++)p.d[i+j]=Math.round(clamp(c[j])*255);p.d[i+3]=Math.round(clamp(a)*255)};
const at=(p,x,y,c)=>p.d[(y*p.w+x)*4+c]/255,rgb=(p,x,y)=>[at(p,x,y,0),at(p,x,y,1),at(p,x,y,2)];
// The colour of what covers the sky at this place, without the sky that shines through.
const cover=(x,y,a)=>{const b=rgb(sky,x,y);return rgb(image,x,y).map((v,c)=>clamp((v-(1-a)*b[c])/Math.max(a,.05)))};

// 1. The sky. A cloud takes light away: `shade` is what it leaves, less of a dark sky than of a bright one.
const LIT=[1.62,1.55,1.42],SOFT=[1.06,1.03,.98],DARK=[.50,.52,.57],bright=c=>smooth(.22,.62,(c[0]+c[1]+c[2])/3);
const skyOut=picture(W,CUT);
for(let y=0;y<CUT;y++)for(let x=0;x<W;x++){const c=rgb(sky,x,y),s=bright(c);put(skyOut,x,y,c.map((v,j)=>v*mix(LIT[j],SOFT[j],s)))}
const shade=(x0,y0,x1,y1)=>{let s=0,n=0;for(let y=y0;y<Math.min(CUT,y1);y++)for(let x=x0;x<Math.min(W,x1);x++){s+=bright(rgb(sky,x,y));n++}return DARK.map((v,j)=>v/mix(LIT[j],SOFT[j],n?s/n:0))};

// 2. The leaves. The mesh is a little larger than the painting; past the edge stands its mirror.
const MESH={x:-268,y:-12,step:10,cols:221,rows:30},leaves=picture(MESH.cols*MESH.step,MESH.rows*MESH.step);
for(let y=0;y<leaves.h;y++)for(let x=0;x<leaves.w;x++){let X=x+MESH.x+E,Y=y+MESH.y;X=X<0?-1-X:X>=W?2*W-1-X:X;Y=Y<0?-1-Y:Y;
 const m=at(matte,X,Y,0),k=at(matte,X,Y,1),a=m*k/Math.max(1-m*(1-k),.004);if(a>=.004)put(leaves,x,y,cover(X,Y,m).map(v=>v*LEAF),a)}

// 3. What stands. Behind the seed stalks lies clean grass, and the painted grass lies in the shade of the blades drawn over it.
const scene=picture(W,H);
for(let y=0;y<H;y++)for(let x=0;x<W;x++){let a=1,c=rgb(image,x,y);if(y<CUT){const m=at(matte,x,y,0);a=m*(1-at(matte,x,y,1));c=cover(x,y,m)}
 const s=at(stalks,x,y,3);if(s>=.004)c=c.map((v,j)=>mix(v,at(stalks,x,y,j),Math.min(1,s*4)));
 const dark=1-.42*smooth(.25,.9,at(mask,x,y,1))*smooth(500,640,y+.5);put(scene,x,y,c.map(v=>v*dark*STAND),a)}

// 4. The front: strips of the scene that are drawn again over the mist, and small things. Places as in modern_death_scene.c.
const front=picture(W,793);
const strip=(to,y0,y1,f)=>{for(let y=y0;y<y1;y++)for(let x=0;x<W;x++)put(front,x,to+y-y0,rgb(scene,x,y),f(x,y)*at(scene,x,y,3))};
strip(0,200,392,(x,y)=>Math.max(at(mask,x,y,0),at(mask,x,y,2)));strip(194,290,495,(x,y)=>at(mask,x,y,0));
const stalk=(to,x0,y0,w,h)=>{for(let y=0;y<h;y++)for(let x=0;x<w;x++)put(front,to+x,401+y,rgb(image,x0+E+x,y0+y),at(stalks,x0+E+x,y0+y,3))};
stalk(0,-262,380,554,392);stalk(556,1535,380,155,225);

// Where the grass grows, and the usual and the bright green there: one point for 12 x 12 pixels.
const half=(x,y,c)=>(at(image,x*2,y*2,c)+at(image,x*2+1,y*2,c)+at(image,x*2,y*2+1,c)+at(image,x*2+1,y*2+1,c))/4;
for(let j=0;j<40;j++)for(let i=0;i<183;i++){const X=clamp(i*6+3,8,W/2-9),Y=Math.min(227+j*6,(H>>1)-9),v=[];
 for(let b=-8;b<=8;b+=2)for(let a=-8;a<=8;a+=2){const c=[0,1,2].map(k=>half(X+a,Y+b,k));if(c[1]>=c[0]*1.02)v.push(c)}
 if(v.length<12)continue;v.sort((a,b)=>a[1]-b[1]);put(front,715+i,401+j,v[v.length*.45|0]);put(front,715+i,443+j,v[v.length*.9|0])}
for(let j=0;j<57;j++)for(let i=0;i<183;i++)put(front,715+i,485+j,shade(i*12,j*6,i*12+12,j*6+6));
// How freely a corner of the mesh moves: next to a trunk, the spade or the board not at all, or a gap would open along the edge.
const gap=(x,y,l)=>{let m=1e9;for(const p of l){let r=false;for(let i=0,j=p.length-2;i<p.length;j=i,i+=2){const ax=p[j],ay=p[j+1],ex=p[i]-ax,ey=p[i+1]-ay,u=clamp(((x-ax)*ex+(y-ay)*ey)/(ex*ex+ey*ey||1));m=Math.min(m,Math.hypot(x-ax-u*ex,y-ay-u*ey));
 if((p[i+1]>y)!==(ay>y)&&x<(ax-p[i])*(y-p[i+1])/(ay-p[i+1])+p[i])r=!r}if(r)return 0}return m};
const moved=(l,dx,dy)=>l.map(p=>p.map((v,i)=>v+(i%2?dy:dx))),SPADE=[952,62,957,54,966,55,1024,58,1034,63,1034,71,994,95,960,175,900,320,892,340,868,340,955,130,972,93];
const WOOD=[BIG[0],...TREES],LEFT=moved([BIG[0],TREES[1],TREES[2]],-469,-24),RIGHT=moved(TREES.slice(2,6),1084,0);
for(let j=0;j<=MESH.rows;j++)for(let i=0;i<=MESH.cols;i++){const x=MESH.x+i*MESH.step,y=MESH.y+j*MESH.step,wood=x<56?LEFT.concat(WOOD):x>1616?RIGHT.concat(WOOD):WOOD;
 const v=smooth(0,1,(gap(x,y,wood)-3)/26)*smooth(0,1,(gap(x,y,[SPADE,BOARD])-3)/14);put(front,715+i,544+j,[v,v,v])}

// Four dry leaves, 64 x 48 each: a lit and a shaded half, veins and a stem.
const TONE=[[0x7a5a2e,0x4e3719],[0x6a5128,0x3f2d14],[0x8a6b3a,0x5b4220],[0x58552c,0x363317]].map(l=>l.map(v=>[v>>16&255,v>>8&255,v&255].map(c=>c/255)));
const rim=s=>Array.from({length:15},(_,i)=>{const u=i/14;return [-22+46*u,s*15*Math.pow(Math.sin(Math.PI*Math.pow(u,.72)),.85)*(1-.12*(i%2))*(s>0?1:.9)]}),LINE=[...rim(1),...rim(-1).reverse()].flat();
const near=(x,y,l)=>{let m=1e9;for(let i=0;i+3<l.length;i+=2){const ex=l[i+2]-l[i],ey=l[i+3]-l[i+1],u=clamp(((x-l[i])*ex+(y-l[i+1])*ey)/(ex*ex+ey*ey));m=Math.min(m,Math.hypot(x-l[i]-u*ex,y-l[i+1]-u*ey))}return m};
const VEINS=[1,2,3,4,5].flatMap(i=>[-1,1].map(s=>{const x=-20+i*7;return [x,0,x+7,s*10*Math.sin(Math.PI*Math.pow((x+24)/46,.72))]})),STEM=Array.from({length:13},(_,i)=>{const u=i/12;return [(1-u)*(1-u)*-31+2*u*(1-u)*-20+u*u*23,(1-u)*(1-u)*2]}).flat();
const Q=4;for(let n=0;n<4;n++)for(let y=0;y<48;y++)for(let x=0;x<64;x++){let s=[0,0,0],a=0;for(let j=0;j<Q;j++)for(let i=0;i<Q;i++){const px=x+(i+.5)/Q-32,py=y+(j+.5)/Q-24;let c=null,o=0;
  if(gap(px,py,[LINE])===0){const g=clamp(((py+15)/30-.48)/.04);c=TONE[n][0].map((v,k)=>mix(v,TONE[n][1][k],g));o=1}
  const over=(col,al)=>{const t=al+o*(1-al);c=col.map((v,k)=>(v/255*al+(c?c[k]:0)*o*(1-al))/t);o=t};
  for(const v of VEINS)if(near(px,py,v)<.5)over([30,20,8],.55);if(near(px,py,STEM)<.85)over([34,24,10],.95);
  if(o){a+=o;for(let k=0;k<3;k++)s[k]+=c[k]*o}}
 put(front,940+n*64+x,401+y,s.map(v=>a?v/a:0),a/(Q*Q))}

for(const [n,p,ch] of [["sky",skyOut,3],["leaves",leaves,4],["scene",scene,4],["front",front,4]])P.write(path.join(UI,"death-"+n+".png"),p.w,p.h,p.d,ch);
