// Continues the painting to both sides, for a 21:9 screen, from windows of the same painting, and lays its layers with the same seams.
const {BIG,FENCE,TREES,GRASS,onSpade}=require("./shapes.js"),{CUT}=require("./sky.js");
const E=262,O=56;                 // new pixels on every side, and the strip where old and new may meet
exports.E=E;
exports.wide=(im,skyP,matP,stP)=>{
const W=im.w,H=im.h,X=W+2*E;
// Every layer: height, channels, its value at a place of the painting, how it takes the light of its neighbours, and its own picture.
const raster=(f,w,h)=>{const o=new Float32Array(w*h);for(let y=0;y<h;y++)for(let x=0;x<w;x++)o[y*w+x]=f(x+.5,y+.5)?1:0;return o};
const box=(a,w,h,r,k)=>{let s=a;for(let n=0;n<k;n++)for(const [st,len,cnt,cs] of [[1,w,h,w],[w,h,w,1]]){const o=new Float32Array(w*h);for(let l=0;l<cnt;l++){const b=l*cs;let sum=0;for(let i=-r;i<=r;i++)sum+=s[b+Math.max(0,Math.min(len-1,i))*st];for(let i=0;i<len;i++){o[b+i*st]=sum/(2*r+1);sum+=s[b+Math.min(len-1,i+r+1)*st]-s[b+Math.max(0,i-r)*st]}}s=o}return s};
const hit=(p,x,y)=>{let r=false;for(let i=0,j=p.length-2;i<p.length;j=i,i+=2)if((p[i+1]>y)!==(p[j+1]>y)&&x<(p[j]-p[i])*(y-p[i+1])/(p[j+1]-p[i+1])+p[i])r=!r;return r};
const bigM=box(raster((x,y)=>BIG.some(p=>hit(p,x,y))||onSpade(x,y),W,H),W,H,1,3),MIDDLE=[...FENCE,...TREES],foot=MIDDLE.map((p,i)=>i<FENCE.length?1e9:Math.max(...p.filter((_,k)=>k%2))),
 // The mist rises in front of the foot of a trunk, it is not cut off there.
 treeM=box(raster((x,y)=>MIDDLE.some(p=>hit(p,x,y)),W,H).map((v,i)=>{if(!v)return 0;let b=0;MIDDLE.forEach((p,k)=>{if(b<1&&hit(p,i%W+.5,(i/W|0)+.5))b=Math.max(b,Math.min(1,(foot[k]-(i/W|0))/26))});return b}),W,H,1,3);
const px=(p,h,k,x,y,c)=>p.d[(Math.max(0,Math.min(h-1,y))*W+Math.max(0,Math.min(W-1,x)))*k+c];
const wideOf=(h,n)=>new Float32Array(X*h*n),sky=wideOf(CUT,3),matte=wideOf(CUT,2),mask=wideOf(H,2),stalk=wideOf(H,4);
// What the layers hold at the place (x, y) of the painting; `dusk` as below; d = the light added there.
function put(X0,Y0,x,y,dusk,d){const i=Y0*X+X0,q=Math.max(0,Math.min(H-1,y))*W+Math.max(0,Math.min(W-1,x));mask[i*2]=bigM[q];mask[i*2+1]=treeM[q];for(let c=0;c<4;c++)stalk[i*4+c]=stP.d[q*4+c]+(c<3?d[c]:0);
 if(Y0>=CUT)return;let F=y<CUT?px(matP,CUT,4,x,y,0):255,K=y<CUT?px(matP,CUT,4,x,y,1):0;const s=[0,1,2].map(c=>px(skyP,CUT,4,x,y,c));
 if(dusk){const h=hillAt(x,y);if(h.w>0){const l=(src(x,y,0)+src(x,y,1)+src(x,y,2))/3,a=Math.max(0,Math.min(1,(h.bl-2-l)/(h.bl-20)));for(let c=0;c<3;c++)s[c]+=(h.sky[c]-s[c])*h.w;F+=(255*(h.t+(1-h.t)*a)-F)*h.w;K=Math.min(K+(255-K)*h.w*(K>8?1:0),255*(1-h.w*(1-ease((h.ridge-9-y)/6+.5))))}}
 matte[i*2]=F;matte[i*2+1]=K;for(let c=0;c<3;c++)sky[i*3+c]=s[c]+d[c]}
const o=new Float32Array(X*H*3),done=new Uint8Array(X*H),src=(x,y,c)=>im.d[(Math.max(0,Math.min(H-1,y))*W+Math.max(0,Math.min(W-1,x)))*4+c];
for(let y=0;y<H;y++)for(let x=0;x<W;x++){done[y*X+x+E]=1;put(x+E,y,x,y,0,[0,0,0]);for(let c=0;c<3;c++)o[(y*X+x+E)*3+c]=im.d[(y*W+x)*4+c]}
const ease=t=>{t=Math.max(0,Math.min(1,t));return t*t*(3-2*t)};
// The cloud and the hill that go on behind the trunks of the left side: `hill` below in parts.
function hillAt(x,y){if(x<345||y>245)return {w:0};let own=0;for(let j=0;j<4;j++)for(let i=0;i<4;i++)own+=hit(BIRCH,x-.75+i*.83,y-.75+j*.83)/16;const ridge=145+(469-x)*.05+2.5*Math.sin(x/17)+1.2*Math.sin(x/6.3),t=ease((y-ridge)/7+.5),g=30*Math.exp(-(((ridge-9-y)/8)**2));
 return {w:(1-own)*ease((x-345)/12)*down(x,y),ridge,t,sky:[49+g,54+g,57+g],bl:(160/3+g)*(1-t)+(40+9*ease((y-ridge)/48))*t}}
// Cheapest way through a strip: `cost(i along, k across)`, returns k for every i.
const seam=(n,m,cost)=>{const a=[],b=[];for(let i=0;i<n;i++){a.push(new Float32Array(m));b.push(new Int16Array(m));for(let k=0;k<m;k++){let v=0,w=0;if(i){v=1e9;for(let q=-1;q<=1;q++)if(k+q>=0&&k+q<m&&a[i-1][k+q]<v){v=a[i-1][k+q];w=q}}a[i][k]=v+cost(i,k);b[i][k]=w}}
 let k=0;for(let q=0;q<m;q++)if(a[n-1][q]<a[n-1][k])k=q;const r=new Int16Array(n);for(let i=n-1;i>=0;i--){r[i]=k;k+=b[i][k]}return r};
// Lays a window of the painting over rows y0..y1 of one side: seams where it differs least from what is there, then its light is led to that of its neighbours.
// `way`: rows and the span the seam has to keep to, so that it runs between two trunks. `dusk`: no evening glow in this piece, the sun goes down in the middle of the scene. Between the trunks the cloud and the hill of the
// left edge go on instead; leaves and the birch in front of them stay.
const BIRCH=[448,0,468,0,466,55,461,80,457,110,450,145,445,180,446,260,424,260,426,180,429,160,433.5,130,440,102,447,78,451,60];
// Down to the old edge of the hill the new one covers the glow, below it goes over into the painted slope, which gets paler towards the mist.
const EDGE=[345,145,357,150,375,160,400,172,425,175,447,180,462,185,480,189,497,192,560,199],edge=x=>{let i=0;while(i<EDGE.length-4&&EDGE[i+2]<x)i+=2;return EDGE[i+1]+(EDGE[i+3]-EDGE[i+1])*(x-EDGE[i])/(EDGE[i+2]-EDGE[i])},down=(x,y)=>ease((edge(x)+42-y)/36);
const hill=(x,y,c,v,l)=>{if(x<345||y>245)return v;let own=0;for(let j=0;j<4;j++)for(let i=0;i<4;i++)own+=hit(BIRCH,x-.75+i*.83,y-.75+j*.83)/16;if(own===1)return v;const ridge=145+(469-x)*.05+2.5*Math.sin(x/17)+1.2*Math.sin(x/6.3),t=ease((y-ridge)/7+.5),sky=[49,54,57][c]+30*Math.exp(-(((ridge-9-y)/8)**2)),s=9*ease((y-ridge)/48),b=sky*(1-t)+([36,40,45][c]+s)*t,bl=(49+54+57)/3*(1-t)+(40+s)*t+30*(1-t)*Math.exp(-(((ridge-9-y)/8)**2));
 const k=ease((l-bl)/8+.5);return v+(b-v)*k*(1-own)*ease((x-345)/12)*down(x,y)};
const CUTS=[];
function lay(side,y0,y1,flip,off,dy,over,dusk,from=0,way=null){const gate=(i,k)=>{if(k<from)return 1e4;if(!way||i<way[0][0]||i>=way[way.length-1][0])return 0;let j=0;while(way[j+1][0]<=i)j++;const u=(i-way[j][0])/(way[j+1][0]-way[j][0]),q=c=>way[j][c]+(way[j+1][c]-way[j][c])*u;return k<q(1)||k>q(2)?1e3:0};const w=E+O,h=y1-y0,bx=side<0?0:X-w,raw=(x,y,c)=>src(flip?off+w-1-x:off+x,y+y0+dy,c),
 get=(x,y,c)=>{const v=raw(x,y,c);return dusk?hill(off+x,y+y0+dy,c,v,(raw(x,y,0)+raw(x,y,1)+raw(x,y,2))/3):v},was=(x,y,c)=>o[((y+y0)*X+x+bx)*3+c],diff=(x,y)=>{let e=0;for(let c=0;c<3;c++)e+=Math.abs(get(x,y,c)-was(x,y,c));return e+2};
 const D=new Float32Array(w*h*3),v=seam(h,O,(i,k)=>diff(side<0?E+k:k,i)+gate(i,k)),top=over?seam(w,over,(i,k)=>done[(k+y0)*X+i+bx]?diff(i,k):0):null,m=new Uint8Array(w*h);
 for(let y=0;y<h;y++)for(let x=0;x<w;x++)m[y*w+x]=(side<0?x<E+v[y]:x>v[y])&&(!top||y>=top[x])?1:0;
 // blurred difference at the seam, spread smoothly inside
 const R=5,mean=(f,x,y,c)=>{let s=0,n=0;for(let j=-R;j<=R;j+=2)for(let i=-R;i<=R;i+=2){const a=x+i,b=y+j;if(a<0||b<0||a>=w||b>=h||!done[(b+y0)*X+a+bx])continue;s+=f(a,b,c);n++}return n?s/n:null};
 for(let c=0;c<3;c++){const d=new Float32Array(w*h),fix=new Uint8Array(w*h);for(let y=0;y<h;y++)for(let x=0;x<w;x++){const i=y*w+x;if(!m[i])continue;let rim=false;for(const [p,q] of [[1,0],[-1,0],[0,1],[0,-1]]){const a=x+p,b=y+q;if(a>=0&&b>=0&&a<w&&b<h&&!m[b*w+a])rim=true}if(!rim)continue;const a=mean(was,x,y,c),b=mean(get,x,y,c);if(a!==null){d[i]=Math.max(-26,Math.min(26,a-b));fix[i]=1}}
  for(let k=0;k<500;k++)for(let y=0;y<h;y++)for(let x=0;x<w;x++){const i=y*w+x;if(!m[i]||fix[i])continue;let s=0,n=0;if(x&&m[i-1]){s+=d[i-1];n++}if(x<w-1&&m[i+1]){s+=d[i+1];n++}if(y&&m[i-w]){s+=d[i-w];n++}if(y<h-1&&m[i+w]){s+=d[i+w];n++}if(n)d[i]+=1.8*(s/n-d[i])}
  for(let y=0;y<h;y++)for(let x=0;x<w;x++){const i=y*w+x;if(m[i])o[((y+y0)*X+x+bx)*3+c]=get(x,y,c)+(D[i*3+c]=d[i])}}
 for(let y=0;y<h;y++)for(let x=0;x<w;x++)if(m[y*w+x]){const i=y*w+x,rim=[[1,0],[-1,0],[0,1],[0,-1]].some(([p,q])=>x+p>=0&&x+p<w&&y+q>=0&&y+q<h&&!m[(y+q)*w+x+p]);if(rim&&y+y0<CUT)CUTS.push((y+y0)*X+x+bx);done[(y+y0)*X+x+bx]=1;put(x+bx,y+y0,flip?off+w-1-x:off+x,y+y0+dy,dusk,[D[i*3],D[i*3+1],D[i*3+2]]);if(y0>=440||(side>0&&y0===310))mask[((y+y0)*X+x+bx)*2]=0}}
// Along a seam nothing moves, or a hair-thin gap would open there.
const cut=new Float32Array(X*CUT);
const PLAN=[[-1,0,500,0,207,24,0,1],[-1,460,700,0,1354,150,40],[-1,660,941,0,1354,-20,40],[1,0,350,0,532,0,0,0,0,[[150,20,26],[160,19,22],[170,17,20],[185,12,15],[200,6,26],[240,0,28],[340,0,38]]],[1,310,490,0,240,0,40,0,44],[1,450,650,0,1354,72,40],[1,610,941,0,1354,-30,40]];
for(const p of PLAN)lay(...p);
for(const i of CUTS)cut[i]=1;{const b=box(cut,X,CUT,3,2);for(let i=0;i<X*CUT;i++)matte[i*2+1]*=1-Math.min(1,b[i]*7)}
// The shade under the blades that are drawn over the painted grass.
const lawn=box(raster((x,y)=>hit(GRASS,x-E,y),X,H),X,H,46,3);
const all=(h,f)=>{const q=new Uint8Array(X*h*4);for(let i=0;i<X*h;i++)f(i).forEach((v,c)=>q[i*4+c]=Math.max(0,Math.min(255,Math.round(v))));return {w:X,h,d:q}};
// mask: what the near mist passes behind, the shade on the grass, what the far mist passes behind.
return {image:all(H,i=>[o[i*3],o[i*3+1],o[i*3+2],255]),sky:all(CUT,i=>[sky[i*3],sky[i*3+1],sky[i*3+2],255]),matte:all(CUT,i=>[matte[i*2],matte[i*2+1],0,255]),
 mask:all(H,i=>[mask[i*2]*255,lawn[i]*255,mask[i*2+1]*255,255]),stalks:all(H,i=>stalk[i*4+3]>0?[stalk[i*4],stalk[i*4+1],stalk[i*4+2],stalk[i*4+3]]:[0,0,0,0])}};
