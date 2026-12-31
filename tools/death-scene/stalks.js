// Lifts the pale seed stalks off the painted grass: clean grass colour behind them and how much they cover.
// Returns that colour with the cover as alpha.
const ST=[
 {p:[18,672,22,640,30,605,40,580,58,550,75,525,92,500,105,480,125,455,145,437,165,425,190,417,220,413,248,413,272,421],w0:4,w1:15,s0:.5},
 {p:[0,742,30,712,60,682,85,665,115,650,145,640,178,636,202,641],w0:4,w1:12,s0:.3},
 {p:[42,706,65,697,90,688,115,688,145,690,172,700],w0:4,w1:12,s0:.1},
 {p:[0,752,30,737,55,726,80,722,118,728],w0:4,w1:9,s0:.1},
 {p:[1581,565,1580,500,1574,445,1565,420,1550,398],w0:4,w1:8,s0:.4},
 {p:[1608,585,1625,545,1640,510,1655,485,1670,455],w0:4,w1:9,s0:.4}];
module.exports=im=>{
const W=im.w,H=im.h;
const o=new Uint8Array(W*H*4),Y=i=>.3*im.d[i*4]+.59*im.d[i*4+1]+.11*im.d[i*4+2];
for(const s of ST){const n=s.p.length/2;let len=[0];for(let i=1;i<n;i++)len.push(len[i-1]+Math.hypot(s.p[i*2]-s.p[i*2-2],s.p[i*2+1]-s.p[i*2-1]));const L=len[n-1];
 const xs=s.p.filter((_,i)=>!(i%2)),ys=s.p.filter((_,i)=>i%2);
 for(let y=Math.max(0,Math.min(...ys)-20|0);y<Math.min(H,Math.max(...ys)+20);y++)for(let x=Math.max(0,Math.min(...xs)-20|0);x<Math.min(W,Math.max(...xs)+20);x++){
  let bd=1e9,bs=0;for(let i=0;i+1<n;i++){const ax=s.p[i*2],ay=s.p[i*2+1],ex=s.p[i*2+2]-ax,ey=s.p[i*2+3]-ay,u=Math.max(0,Math.min(1,((x-ax)*ex+(y-ay)*ey)/(ex*ex+ey*ey))),d=Math.hypot(x-ax-u*ex,y-ay-u*ey);if(d<bd){bd=d;bs=(len[i]+u*(len[i+1]-len[i]))/L}}
  const hw=s.w0+(s.w1-s.w0)*Math.max(0,Math.min(1,(bs-s.s0)/.12));if(bd>hw)continue;
  const v=[];for(let j=-8;j<=8;j+=1)for(let i=-8;i<=8;i+=1){const X=x+i,Q=y+j;if(X<0||Q<0||X>=W||Q>=H)continue;v.push((Q*W+X))}v.sort((a,b)=>Y(a)-Y(b));
  const a0=v.length*.25|0,a1=v.length*.6|0,c=[0,0,0];for(let k=a0;k<a1;k++)for(let j=0;j<3;j++)c[j]+=im.d[v[k]*4+j]/(a1-a0);const hi=Y(v[v.length*.97|0]);
  const i=y*W+x,m=.3*c[0]+.59*c[1]+.11*c[2],warm=(im.d[i*4]-im.d[i*4+2])/(Y(i)+8);   // the stalks are straw coloured, the blades around them are green
  let a=Math.max(0,Math.min(1,(Y(i)-m*1.25-4)/Math.max(18,(hi-m)*.62)))*Math.max(0,Math.min(1,(warm-.02)/.12))*Math.min(1,(hw-bd)/2);
  if(a*255>o[i*4+3]){o[i*4]=c[0];o[i*4+1]=c[1];o[i*4+2]=c[2];o[i*4+3]=a*255}}}
// Behind a stalk: the painted grass a little to the side, not a smear.
const al=new Uint8Array(W*H);for(let i=0;i<W*H;i++)al[i]=o[i*4+3];
for(let y=0;y<H;y++)for(let x=0;x<W;x++){const i=y*W+x;if(!al[i]||y<446)continue;let b=null,bs=1e9;for(const [dx,dy] of [[24,14],[30,18],[-24,-14],[36,20],[-32,-16],[20,26]]){let k=0;for(let j=-2;j<=2;j+=2)for(let u=-2;u<=2;u+=2){const X=x+dx+u,Y2=y+dy+j;k+=X<0||Y2<0||X>=W||Y2>=H?500:al[Y2*W+X]}if(k<bs-60){bs=k;b=[dx,dy]}if(!bs)break}
 const X=Math.max(0,Math.min(W-1,x+b[0])),Y2=Math.max(0,Math.min(H-1,y+b[1]));for(let j=0;j<3;j++)o[i*4+j]=im.d[(Y2*W+X)*4+j]}
return {w:W,h:H,d:o}};
