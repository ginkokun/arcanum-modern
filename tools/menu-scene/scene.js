/* The wide main menu, calculated from upstream's own main-menu.png, menu-background.png and
 * single-player.png.
 *
 * Every thing stands where main-menu.png has it and looks as it does there; what the edges of
 * that picture cut off is completed from menu-background.png. The table is upstream's wood,
 * made longer, in the light of one lamp on the left, one orb on the right and a dim room, with
 * the shadows and the mirrors of the things on it. There is a table without the board, and the
 * shade of the board as a picture of its own. export.py runs this in a headless browser and
 * layers.js cuts the result into the files the engine loads. Coordinates are pixels of the
 * 1672x941 picture main-menu.png; on wide screens the things reach beyond its edges. */
const load=s=>new Promise(r=>{const i=new Image();i.onload=()=>r(i);i.src=s});
const mk=(w,h)=>{const c=document.createElement("canvas");c.width=Math.round(w);c.height=Math.round(h);return c};
const clamp=(v,a,b)=>v<a?a:v>b?b:v, sst=(a,b,v)=>{v=clamp((v-a)/(b-a),0,1);return v*v*(3-2*v)};
// all light is added and multiplied in linear light, not in screen values
const LIN=Float32Array.from({length:256},(_,i)=>Math.pow(i/255,2.2));
const ENC=Uint8ClampedArray.from({length:4097},(_,i)=>Math.round(255*Math.pow(i/4096,1/2.2)));
const enc=v=>v<.02?Math.round(255*Math.pow(v<0?0:v,1/2.2)):ENC[v>=1?4096:(v*4096)|0];      // in the dark the table is too coarse
const rnd=s=>()=>{s|=0;s=s+0x6D2B79F5|0;let t=Math.imul(s^s>>>15,1|s);t=t+Math.imul(t^t>>>7,61|t)^t;return((t^t>>>14)>>>0)/4294967296};

let bg,mm,art,plaque,Wb,wood,dial,g;
const PW=1672,PH=941,MX=837;                     // size of the picture, and where its left edge stands in the scene
const SIDE=110,WIDE=PW+2*SIDE;                   // the things are kept on a canvas with this much room beside the picture
const T0=576,TR=PH-T0,TOP=580;                   // first row of the table in menu-background.png, its rows, first row of the table here
const shape=(x,p)=>{x.beginPath();p.forEach((q,i)=>i?x.lineTo(...q):x.moveTo(...q));x.closePath();};
const round=(x,p)=>{const m=i=>[0,1].map(k=>(p[i%p.length][k]+p[(i+1)%p.length][k])/2);x.beginPath();x.moveTo(...m(0));for(let i=1;i<=p.length;i++)x.quadraticCurveTo(...p[i%p.length],...m(i));x.closePath();};   // the same without corners

/* ---------- the things of main-menu.png, whole ---------- */
// What the edges of the picture cut off comes from menu-background.png, which has the same things a little smaller:
// moved, turned and scaled as a whole to where the two agree best, in the light of main-menu.png.
const FIT={                      // scale, turn (sine × scale), shift: from menu-background.png to main-menu.png
  shade:[1.2063,.0068,-92.63,-126.39],rim:[1.2063,0,-95.4,-198.5,1.395],grip:[1.1495,0,-121.4,-82.4],skull:[1.2172,-.0091,-329.0,-126.4]};
function part(fit,box,like,crisp,warm=[0,0,0],blue=9){     // a box of the fitted picture; its colours are fitted where both pictures show the thing
  const [s,r,dx,dy,t=s]=FIT[fit],[X,Y,w,h]=box,c=mk(w,h),x=c.getContext("2d",{willReadFrequently:true});x.imageSmoothingQuality="high";
  x.setTransform(s,r,-r,t,dx-X,dy-Y);x.drawImage(bg,0,0);x.resetTransform();
  const m=mk(w,h),y=m.getContext("2d",{willReadFrequently:true});y.drawImage(mm,-X,-Y);
  const im=x.getImageData(0,0,w,h),d=im.data,e=y.getImageData(0,0,w,h).data,[a,b,p,q]=like,S=[0,0,0],M=[0,0,0];
  for(let j=b-Y;j<b-Y+q;j++)for(let i=a-X;i<a-X+p;i++)for(let k=0;k<3;k++){S[k]+=LIN[d[(j*w+i)*4+k]];M[k]+=LIN[e[(j*w+i)*4+k]];}
  const v=[0,1,2].map(k=>Float32Array.from({length:w*h},(_,i)=>LIN[d[i*4+k]]*M[k]/S[k])),soft=v.map(a=>gaussCols(gaussRows(a,w,h,1.6),w,h,1.6));
  for(let i=0;i<w*h;i++)for(let k=0;k<3;k++)d[i*4+k]=enc(Math.max(warm[k]*v[0][i],v[k][i]+crisp*(v[k][i]-soft[k][i])));      // as sharp as the picture beside it
  if(blue<9)for(let i=0;i<w*h*4;i+=4){const [r,g,b]=[0,1,2].map(k=>LIN[d[i+k]]),m=sst(blue*.8,blue*1.2,b/(r+1e-5));if(m)for(let k=0,l=.2126*r+.7152*g+.0722*b;k<3;k++)d[i+k]=enc([r,g,b][k]*(1-m)+m*l*[1.36,.93,.62][k]);}      // only the lamp shines there
  x.putImageData(im,0,0);return {c,X,Y,w,h,d,e};
}
function join(x,p,from,to,soft=1.2){      // put a part beside the picture; between the columns from and to it is cut where the two differ least
  const {c,X,Y,w,h,d,e}=p,n=Math.abs(to-from),side=Math.sign(from-to)||1,col=i=>(from<to?from+i:from-1-i)-X,E=new Float32Array(n*h),B=new Int8Array(n*h);      // from: the edge of the picture
  for(let y=0;y<h;y++)for(let i=0;i<n;i++){let v=0,m=0,q=0;for(let k=0;k<3;k++){const o=(y*w+col(i))*4+k;v+=(Math.sqrt(d[o]/255)-Math.sqrt(e[o]/255))**2;}
    if(y){m=1e9;for(let a=-1;a<2;a++){const r=i+a;if(r>=2&&r<n-2&&E[(y-1)*n+r]<m){m=E[(y-1)*n+r];q=a;}}}E[y*n+i]=v+m;B[y*n+i]=q;}
  let s=2;for(let i=2;i<n-2;i++)if(E[(h-1)*n+i]<E[(h-1)*n+s])s=i;
  const a=c.getContext("2d"),im=a.getImageData(0,0,w,h);
  for(let y=h-1;y>=0;y--){for(let i=0;i<w;i++){const u=from<to?i+X-from:from-1-i-X;im.data[(y*w+i)*4+3]*=1-sst(s-soft,s+soft,u);}s+=B[y*n+s];}
  a.putImageData(im,0,0);x.drawImage(c,X,Y);
}
// the left end of the shade: its glass ends in a narrow strip of panes; the cut rose is closed by its own other half, seen flatter there
const PANES=[[0,262],[-6.5,274.5],[-12.5,288],[-17.5,303],[-22,320],[-25,341.5]],EDGE=[[1,257],[-5,266],[-12,279],[-18,291],[-23,302],[-27.5,315],[-31,328],[-33.5,338],[-34,342],[1,342]];
function wholeThings(){
  const c=mk(WIDE,PH),x=c.getContext("2d",{willReadFrequently:true});x.translate(SIDE,0);x.drawImage(mm,0,0);
  const inside=(p,b,f)=>{const m=mk(WIDE,PH),y=m.getContext("2d");y.translate(SIDE,0);y.filter="blur("+b+"px)";shape(y,p);y.fill();y.filter="none";y.globalCompositeOperation="source-in";f(y);x.drawImage(m,-SIDE,0);};
  {const p=part("shade",[-60,180,110,166],[0,270,40,70],.6);inside(EDGE,.5,y=>y.drawImage(p.c,p.X,p.Y));
   x.save();shape(x,[[1,261],...PANES,[1,342]]);x.clip();for(let i=0;i<26;i++)x.drawImage(mm,1+i*1.12+i*i*.022,0,1.12+i*.044,341.6,-i,i*.05,1,341.6-i*.05);x.restore();
   x.filter="blur(.45px)";x.strokeStyle="#4a1c0c";x.lineWidth=1.7;x.lineJoin="round";x.beginPath();PANES.forEach((q,i)=>i?x.lineTo(...q):x.moveTo(...q));x.stroke();x.filter="none";}
  join(x,part("rim",[-60,341,110,28],[0,345,40,18],.7),0,14);
  // the wood of the grip is redder in the other picture
  join(x,part("grip",[-109,690,180,160],[0,735,60,60],.15,[0,.2,.06],.42),0,46,5);
  join(x,part("skull",[1600,455,100,250],[1655,540,17,70],.7),1672,1652);
  // behind its clamp the ramrod is painted a little too high and ever thicker: both its edges go back into their lines
  {const e=mk(WIDE,PH),z=e.getContext("2d");z.imageSmoothingQuality="high";z.translate(SIDE,0);
   for(let i=474;i<513;i++){const [u,l,U,L]=[...ROD.painted,...ROD.straight].map(([a,b])=>a+b*(i+.5-480));let o=u-5,O=o;
     for(const [q,Q] of [[u,U],[l,L],[l+5,l+5]]){z.drawImage(mm,i,o,1,q-o,i,O,1,Q-O);o=q;O=Q;}}
   inside(ROD.box,.4,y=>y.drawImage(e,-SIDE,0));}
  // The orb would fall over backwards on the three legs one sees. menu-background.png shows the others: one beside the skull, here the left one turned over, and two behind
  const leg=(hide,light,black,draw)=>{const e=mk(WIDE,PH),z=e.getContext("2d",{willReadFrequently:true});z.translate(SIDE,0);draw(z);      // light: how much is left of it at a point, black: what is darker than this goes to black
    const im=z.getImageData(1160+SIDE,590,240,150),d=im.data;for(let i=0;i<d.length;i+=4){if(!d[i+3])continue;const v=.2126*LIN[d[i]]+.7152*LIN[d[i+1]]+.0722*LIN[d[i+2]],l=v*v/(v+black)*light(1160+i/4%240,590+(i/960|0)),t=ramp(BRASS,l);for(let c=0;c<3;c++)d[i+c]=enc(l*t[c]);}
    z.putImageData(im,1160+SIDE,590);z.globalCompositeOperation="destination-out";z.filter="blur(.5px)";z.fillStyle="#fff";fill(z,hide);x.drawImage(e,-SIDE,0);};
  const copy=(z,n,...m)=>{z.save();z.imageSmoothingQuality="high";z.transform(...m);z.filter="blur(.5px)";z.fillStyle="#fff";fill(z,[n]);z.filter="none";z.globalCompositeOperation="source-in";z.drawImage(mm,0,0);z.restore();};
  for(const n in REAR){const [of,k,X,Y]=REAR[n];x.filter="blur(1px)";x.fillStyle=x.strokeStyle="#050200";x.lineWidth=5;shape(x,OUT[n]);x.fill();x.stroke();x.filter="none";
    leg(["leg1","leg2","leg3","stand"],(X,Y)=>.10+.34*sst(632,690,Y),.06,z=>copy(z,of,k,0,0,k,X,Y));}
  leg(["leg3","stand","skull"],X=>.62-.34*sst(1318,1348,X),.012,z=>{copy(z,"leg1",-1,0,0,1,2561,0);
    z.filter="blur(.8px)";const u=z.createLinearGradient(1316,627,1333,615);u.addColorStop(0,"#120601");u.addColorStop(.36,"#4e2606");u.addColorStop(.48,"#8a4f16");u.addColorStop(.58,"#4e2606");u.addColorStop(1,"#120601");z.fillStyle=u;shape(z,[[1325.5,636.5],[1305,609],[1321,600],[1341.5,633]]);z.fill();});
  // what the front legs and the ring looked like before is drawn again over the dark that was laid under the new ones
  {const m=mk(WIDE,PH),y=m.getContext("2d");y.translate(SIDE,0);y.filter="blur(.5px)";y.fillStyle="#fff";fill(y,["leg1","leg2","leg3","stand"]);y.filter="none";y.globalCompositeOperation="source-in";y.drawImage(mm,0,0);x.drawImage(m,-SIDE,0);}
  return c;
}
const ROD={box:[[475.8,799],[485,795.9],[509.6,800.5],[509.6,815.5],[475.8,807.5]],painted:[[799.31,.1907],[804.85,.2354]],straight:[[800.18,.2274],[805.96,.2334]]};      // upper and lower edge: height at x=480, slope

/* ---------- the board on its stand, cut out of main-menu.png or single-player.png ---------- */
const BOARD=[[45.5,66],[47,59],[49,53],[51,47.5],[54,42],[58,35],[64,29],[69.5,24.5],[76,19.5],[82,16],[87,14],[150,13.6],[640,13.6],[643,15.5],[649,19.5],[654,23.5],[662,31.5],[668,39.5],[672.5,48],[675,56],[677.3,65],[677.5,757],
  [674,766.5],[669,778],[665,784],[660,790],[652,797.5],[643,803],[625,804.5],[98,804.5],[80,803],[71,797.5],[63,790],[58,784],[54,778],[49,766.5],[45.5,757]];
const STAND=[[24,850],[25,840],[28,828],[34,814],[43,804],[60,790],[80,778],[660,778],[680,790],[697,804],[706,813],[712,828],[716,846],[715,860],[710,870],[700,880],[684,893],[664,902],[634,911],[604,918],[554,925],[480,932],[420,935],[364,936],
  [300,934.5],[230,930],[184,921.5],[164,918],[144,914],[124,909],[104,903],[89,898],[74,894],[59,888],[46,881],[34,872],[27,862]];
function makePlaque(){
  const c=mk(720,941),x=c.getContext("2d",{willReadFrequently:true});
  x.filter="blur(.7px)";round(x,STAND);x.fill();shape(x,BOARD);x.fill();
  x.filter="none";x.globalCompositeOperation="source-in";x.drawImage(mm,476,0,720,941,0,0,720,941);
  // what upstream's gun hides is the right side turned over: the same wood, but in the light of the lamp, not of the orb
  const m=mk(720,941),y=m.getContext("2d",{willReadFrequently:true});
  for(const [axis,p,path] of [[740,STAND,round],[723,BOARD,shape]]){y.save();path(y,p);y.clip();y.translate(axis,0);y.scale(-1,1);y.drawImage(c,0,0);y.restore();}
  const own=x.getImageData(24,846,140,72).data,S=new Float32Array(3*64),n=new Float32Array(3*64),im=y.getImageData(0,700,160,180),d=im.data;
  for(let i=0;i<own.length;i+=4)if(own[i+3]===255){const b=(own[i]>>2)*3;for(let q=0;q<3;q++){S[b+q]+=own[i+q];n[b+q]++;}}
  const sum=gaussRows(S,3,64,3),count=gaussRows(n,3,64,3);
  for(let i=0;i<d.length;i+=4){const b=(d[i]>>2)*3;for(let q=1;q<3;q++)d[i+q]=d[i]*Math.min(1,sum[b+q]/sum[b]);}
  y.putImageData(im,0,700);
  y.globalCompositeOperation="destination-in";y.filter="blur(4px)";shape(y,[[-20,722],[46,732],[90,741],[113,752],[120,776],[126,800],[118,822],[92,838],[66,847],[-20,847]]);y.fill();
  x.globalCompositeOperation="source-atop";x.drawImage(m,0,0);
  x.globalCompositeOperation="source-over";lightBoard(x);
  // the stand presses on the table: a narrow dark line along its lower edge
  x.globalCompositeOperation="destination-over";x.filter="blur(1.6px)";x.globalAlpha=.9;x.translate(0,2);round(x,STAND);x.fill();x.resetTransform();
  return c;
}
// The board keeps the colour that every pixel of it is painted with; only the light on it is changed. Upstream painted cold
// gleams on the lamp's side: they become warm. Beside the orb its blue light on the wood stays, and the brass gets a little of
// it, on the faces that look there and beside the warm gleams, not over them. The title and the plaques stay as they are.
const NEAR={lamp:[-308,275,170],orb:[805,275,150]};      // where the lights are, in pixels of the board
const BRASS=[[3.84,.26,.002],[3.37,.40,.003],[2.96,.52,.009],[2.60,.62,.043],[2.20,.73,.109],[1.31,.96,.48]],                // painted colour in warm light, from the dark to the light, by steps of four times the light: brass, wood
  WOOD=[[3.1,.46,.10],[2.75,.56,.16],[2.51,.63,.21],[2.53,.62,.21],[2.61,.61,.15],[2.3,.70,.20]];
const FITTINGS=[[[116.5,82],[190,82],[190,103],[179,103],[175.3,107],[178.4,117.5],[178.4,127.5],[174,139],[165,146.5],[152,150],[143.5,154],[143.5,746],[116.5,746]],         // the brass by its place: left with its corner, right, top, bottom
  [[534,82],[606,82],[606,746],[577,746],[577,154],[564,150],[550,145.5],[542.5,137.5],[539.6,127.5],[539.6,116],[541.5,107],[534,103]],[[180,82],[540,82],[540,108],[180,108]],[[130,721],[590,721],[590,746],[130,746]]];
const ramp=(m,l)=>{const t=clamp(Math.log2(l+1e-5)/2+5,0,4.999),i=t|0;return [0,1,2].map(c=>m[i][c]+(m[i+1][c]-m[i][c])*(t-i));};
function lightBoard(x){
  const w=720,h=PH,im=x.getImageData(0,0,w,h),d=im.data,v=new Float32Array(w*h),m=mk(w,h),t=m.getContext("2d",{willReadFrequently:true});
  t.filter="blur(.7px)";for(const p of FITTINGS){shape(t,p);t.fill();}const metal=t.getImageData(0,0,w,h).data,half=(t,m,r)=>clamp((t-m)/r,-.96,.96);
  for(let i=0;i<w*h;i++)v[i]=.2126*LIN[d[i*4]]+.7152*LIN[d[i*4+1]]+.0722*LIN[d[i*4+2]];
  const b=gaussCols(gaussRows(v,w,h,5),w,h,5);
  for(let y=0;y<h;y++)for(let X=0;X<w;X++){const i=y*w+X,k=i*4,brass=metal[k+3]/255,l=v[i];if(!d[k+3]||X>=143&&X<=577&&y>=108&&y<=721&&!brass)continue;
    const side=X<143?1:X>577?2:0;
    // which way the surface looks: the brass is a half-round rope, the edge of the board is rounded, the stand is a disc
    let nx=0,ny=0;
    if(brass>.5){if(side)nx=half(X,side===1?129.5:592.5,14);else if(y<108||y>720)ny=half(y,y<108?95:734,13);}
    else if(y>804)nx=half(X,370,360);
    else{if(X<80)nx=-half(80,X,36);else if(X>643)nx=half(X,643,36);if(y<50)ny=-half(50,y,38);else if(y>768)ny=half(y,768,38);}
    const nn=Math.max(1,Math.hypot(nx,ny)/.98);nx/=nn;ny/=nn;const nz=Math.sqrt(1-nx*nx-ny*ny);
    const from=([lx,ly,lz],near)=>{const a=lx-X,c=ly-y,q=a*a+c*c+lz*lz,m=Math.sqrt(q),e=Math.min(1.6,near*near/q),hx=a/m,hy=c/m,hz=lz/m+1,hm=Math.sqrt(hx*hx+hy*hy+hz*hz);
      return [e*Math.max(0,(nx*a+ny*c+nz*lz)/m*.85+.15),e*Math.pow(Math.max(0,(nx*hx+ny*hy+nz*hz)/hm),40)];};
    const [ld]=from(NEAR.lamp,330),[,os]=from(NEAR.orb,215),fine=clamp(l/(b[i]+.003),0,2),wm=ramp(WOOD,l),br=ramp(BRASS,l),warm=[0,1,2].map(c=>wm[c]+(br[c]-wm[c])*brass);
    const cold=sst(560,330,X)*sst(1.1,2.2,LIN[d[k+2]]/(LIN[d[k]]+1e-5)/(warm[2]/warm[0])),tar=clamp(sst(.42,.72,noise(X*.09+3,y*.09))*.8+.5*(noise(X*.4,y*.4)-.4),0,1)*sst(2,1.1,fine);
    const light=(.90+.45*ld)*(1-brass*(.35*tar+.22*l)),blue=brass*os*.16*fine*sst(.03,.003,l);       // brass that was used for years: dull in places, its gleams not quite white
    for(let c=0;c<3;c++)d[k+c]=enc((LIN[d[k+c]]*(1-cold)+l*warm[c]*cold)*light+blue*COLD[c]);}
  x.putImageData(im,0,0);
}
function putFront(){             // the gun lies on the stand, as in the game of 2001; the board stands behind it
  const c=mk(720,PH),x=c.getContext("2d");x.drawImage(plaque,0,0);
  const at=MX-SIDE-(Wb/2-364),m=cut(["gun"],.6),t=m.getContext("2d"),s=mk(WIDE,PH),q=s.getContext("2d");
  q.fillStyle="#040201";q.drawImage(m,0,0);q.globalCompositeOperation="source-in";q.fillRect(0,0,WIDE,PH);
  t.setTransform(1,0,0,1,0,0);t.globalCompositeOperation="source-in";t.drawImage(dial.clean,0,0);
  x.globalCompositeOperation="source-atop";
  for(const [ox,oy,b,a,k] of [[10,8,12,.6,1.5],[5,3,5,.6,1],[1,2,1.5,.75,.5]]){const lift=.07*k;      // the gun rests on the edge of the stand and rises from there, so does the distance to its shadow
    x.filter="blur("+b+"px)";x.globalAlpha=a;x.setTransform(1,lift,0,1,ox,oy-42*lift);x.drawImage(s,at,0);}
  x.resetTransform();x.filter="none";x.globalAlpha=1;x.drawImage(m,at,0);
  return c;
}

/* ---------- outlines of the things (coordinates of main-menu.png) ---------- */
const OUT={
 lamp:[[148.6,366],[149,372],[151.5,378],[151,383],[150,390],[150.5,398],[153,408],[156.5,418],[157.3,428],[156,437],[152,446],[146,453],[139.5,461],[135.5,470],[133.5,480],[133.7,490],[135.5,500],[138.5,511],[142,525],[145.5,540],[148.3,553],[149.6,565],[151.3,590],[150.6,597],[148,604],[143,610],[136,615.2],[126,620.2],[118.5,624],[110,627],[100,630.2],[85,634],[75,637.3],[67.5,640.3],[63.5,643.8],[63.6,648.5],[67.5,652.3],[76,655.6],[87.5,657.9],[105,659.5],[125,660.4],[145,660.5],[165,660],[185,659],[203,657.5],[225,655],[240,652],
   [240,627],[235,626.3],[220,624],[209,620.2],[200,615.3],[193,610],[187.5,604],[184,597],[183.7,590],[185.6,565],[187.6,553],[190,540],[193.5,525],[197,511],[200.5,500],[202.6,490],[203.3,480],[201,470],[196.5,461],[190,453],[184.5,446],[181.5,437],[180.8,428],[182,418],[185,408],[187.5,398],[189.3,390],[188.8,383],[187,378],[190,372],[190.5,366]],
 machine:[[240.5,400],[501.5,401],[501.3,486],[498.8,487],[498.5,624],[498,685.5],[512.3,685.5],[512.5,702.5],[500,705.5],[457,711.8],[420,714],[389,715.5],[380,715],[300,700],[236,690],[236,617],[241,617]],
 gun:[[-97.5,805],[-101,798],[-101.5,790],[-99,782.5],[-94,776],[-86,770],[-77,765.8],[-60,757.5],[-45,748.5],[-32,741.5],[-15,733.5],[0,727.7],[10,724],[25,719],[40,715.3],[50,712.3],[56,711.5],[64,709],[71,704.5],[78,698.5],[86,694.5],[95,693],[105,693.3],[113.5,694.3],[117,692.3],[121,690],[130,688],[138,686],[142.5,684.5],[143.5,681],[146.5,677],[151,672.8],[157,669],[164,666],[172,664],[180,662.7],[188,662.8],[193,664],[196,665.7],[198,667.3],[204,662.2],[211,657.7],[218,653],[225,648.6],[228,647.2],[231,648.2],[236,647],[241,644],[246,640],[250,636],[256,633],[261,631],[263,629.7],[264.7,631.3],[264.7,634],[267.5,637],[270.3,641.5],[269.2,644.7],[264,649],[262,651],[268,652],[272,650.5],[274,653],[272,656],[280,656.5],[283,660],[300,663],[320,668],[340,671],[355,672.8],[361,675.5],[364,673],[375,672.3],[383,676.7],[388.5,685],[389.5,695],[388,705],[385,709.5],
   [400,714],[420,718.2],[450,724.5],[480,730.8],[495,734],[507,736.5],[525,740.3],[545,744.3],[555,746.5],[561,748.3],[566,747.8],[573,750.8],[579.5,757.3],[583,765],[584.2,775],[583,785.5],[580,795.5],[576,803],[570,809.2],[563,812.7],[557,813.3],[551,810.8],[546,805.3],[542.5,798.5],[541,794],[535,795],[533.5,800],[535,805],[533.8,809.5],[541.3,813.5],[541.5,815.5],[538,819.8],[533,818.5],[532.5,820],[531,823.5],[528,828.2],[523,831.9],[519,831.9],[515,828.8],[511.5,823.3],[510,818.5],[506,820],[502,821.8],[498,819],[494.7,820],[491.7,824.5],[489.7,829.3],[486.5,831],[484,833.4],[480,833.7],[476.3,831.2],[474.2,827],[473.7,822],[476,817],[480,813.8],[474,813.2],[466,811.5],[443,805.7],[417,799.1],[390,792.2],[378,789.4],[367,788.5],[345,789],[335,790.5],[325,791],[318,790.7],[314,791.7],[308,794.7],[300,797.6],[290,798.7],[275,797.7],[255,795.2],[236,791.7],[226,789.7],[221.5,788.2],[222,785.5],[210,779],[197,775],[195.5,771],[190,767],[180.5,763.5],[175,764],[173,768.2],[167,775.2],[157,783.2],[145,790.2],[130,797.8],[118,801.2],[105,803.3],[95,803.2],[88,801.2],[83,797.2],[81,792],[81,786],[83,780.5],
   [75,781],[62,785],[45,791.5],[25,801.5],[10,811],[0,816.5],[-10,822],[-20,827.5],[-31,832],[-44,834.8],[-56,834.8],[-68,832.5],[-78,828],[-87,821],[-94,813]],
 watch:[[148.3,849],[150.7,843.7],[156.7,838.6],[160.4,833.2],[167.1,828.1],[176.8,823.3],[188.8,819.1],[202.9,815.6],[218.6,812.9],[235.1,811.2],[252.0,810.5],[268.6,810.7],[284.3,812.0],[298.5,814.3],[310.8,817.4],[320.5,821.3],[327.5,825.8],[333,834.4],[336.9,838.1],[338.9,843.7],[338.2,850.3],[337.3,852.6],[354,852.9],[355,855.5],[352,857.5],[350,861],[350.5,866],[356,865.5],[357,868],[353,871.4],[345,875.1],[335,877.4],[332.5,877.5],[333,880],[327,880.8],[318.7,882.7],[308,886.7],[297.3,890.6],[284,894.3],[270.7,897],[254.7,899],[238.7,900],[222.7,900.2],[206.7,899.3],[193.3,897.4],[180,894.4],[169.3,890.7],[160,885.1],[153.1,879.3],[148.4,871.2],[146,862.3],[146,855.7],[147.5,851]],
 stand:[[1266,560],[1294,560],[1294.4,592.5],[1300,591.7],[1310,592.8],[1322.5,595.3],[1332.5,596.5],[1338.3,599.8],[1339.3,603.1],[1337.1,607.5],[1331.6,614.4],[1324,619.7],[1313.8,624.1],[1301.3,628.4],[1285,631.3],[1267.5,632.4],[1247.5,632.2],[1230,630.3],[1217.5,627.8],[1206.3,624.1],[1200,621.6],[1196.3,618.1],[1193.6,613.8],[1192.9,611.3],[1194.8,606.7],[1200,603.5],[1206.3,602.8],[1212,605.3],[1214.8,610],[1221.3,614],[1225.4,616.5],[1225.4,606.7],[1229.4,603.5],[1234.4,602.8],[1236.1,598.1],[1241.3,594.5],[1247.5,594.5],[1253.1,596.6],[1258.8,595.3],[1262.5,595.3],[1265.6,596.6],[1266.5,590],[1258,586.3],[1253.7,580.6],[1250.3,571],[1250.3,560]],
 leg1:[[1223.8,628],[1240.5,630],[1237.5,637],[1229.4,643.8],[1225,649.4],[1220,656.3],[1212.5,660.8],[1208.1,665],[1206.5,669.5],[1208.2,671.3],[1207.5,676.3],[1204.4,680],[1203.8,690],[1208.8,697.5],[1211.2,701.3],[1210.8,705.6],[1206.3,709],[1200,710.5],[1190,709],[1184.8,705.8],[1184.1,701.3],[1186.3,696.5],[1187.6,692],[1187.6,684],[1186.4,676],[1185.9,671.5],[1187.3,668.5],[1186.2,664],[1186.6,659],[1188.8,655.5],[1193.5,652.4],[1200.6,649],[1201.2,645],[1201.9,640.6],[1206.3,636.9],[1213.1,635.8],[1217,635],[1221.3,631.5]],
 leg2:[[1256.3,630],[1273.1,630],[1273.8,635],[1271.3,645],[1271,653.8],[1270.7,660],[1267.5,665],[1263.8,670],[1262.8,677.5],[1260.7,682.5],[1261.1,692.5],[1259.5,698.8],[1255.8,702.5],[1255.4,711.3],[1257.6,718.8],[1259.9,725],[1259.5,729.4],[1255,732.6],[1247.5,733],[1238.8,731.4],[1235.8,728.1],[1235.9,723.8],[1238,718.8],[1239.2,711],[1238.9,701],[1238.2,693],[1237.8,687],[1238.6,682],[1241.3,676.3],[1246.2,667.5],[1247.4,660],[1245.9,655],[1246.8,650],[1252.4,645],[1254.4,638.8]],
 leg3:[[1292.5,628],[1308.8,626],[1311.9,636.3],[1315.7,643.8],[1316.4,648.8],[1320.1,653.1],[1321.4,657.5],[1319.5,663.8],[1318.9,667.5],[1322.6,672.5],[1327,681.3],[1327.9,688.8],[1325.7,696.3],[1323.9,702.5],[1324.5,711.3],[1327.6,717.5],[1328.6,721.9],[1326.3,725.7],[1318.1,727],[1308.8,725.1],[1305.2,721.9],[1304.9,718.1],[1308,712.5],[1309.2,706],[1309.8,698],[1308.8,690],[1307.6,683],[1306.2,676.3],[1305.5,672.5],[1303.7,668.8],[1298.7,663.1],[1296.8,656.3],[1297.4,650],[1294.3,643.8],[1292.4,637.5]],
 skull:[[1348,580],[1350.8,570.6],[1357,557],[1363.3,545.6],[1366.1,528.9],[1371.7,512.2],[1377,501],[1385.6,489.6],[1395,477.5],[1405,467.4],[1424.4,453.5],[1452.2,445.2],[1480,443.8],[1507.8,441],[1530,439],[1549.4,441],[1568.9,443.8],[1580,447.9],[1596.7,452.1],[1621.7,461.8],[1643.9,478.5],[1660.6,495.2],[1672,517.5],[1677,534],[1680,552],[1681.3,572],[1681,592],[1679.3,612],[1676,632],[1672,646],[1667.5,658],[1660.6,676.5],[1649.4,698.5],[1638.8,704.8],[1631.3,711],[1622.5,717.2],[1613,729.2],[1588,733],[1578,739],[1575,741.8],[1564.4,741.8],[1560,744.2],[1552.5,745.4],[1540,744.8],[1530,743],[1520,741.8],[1515,741.5],[1509.5,742],
   [1508.9,749.2],[1506,754.3],[1498.8,754.9],[1493.7,758.8],[1481,762.6],[1470.4,765.7],[1465,768],[1450.4,766.9],[1442,765.7],[1434.2,767.5],[1427.3,764.9],[1416.5,765.3],[1408.5,764.1],[1401,763.1],[1392,762.1],[1384.2,760.6],[1376.5,759.5],[1369.6,756],[1364,752.4],[1362.2,744.6],[1363.4,737],[1365.6,733],[1363.8,726],[1365.6,718.5],[1370.8,709],[1372.5,700.8],[1362.7,700],[1357.1,697.9],[1353.3,692.5],[1347.1,687.9],[1341.8,680],[1338.6,667.7],[1337.8,660],[1341.8,646],[1346.3,637],[1348.6,627.7],[1351,612.3],[1351,600],[1348.3,590.8]],
 dagger:[[1174.3,941],[1200,924.7],[1220,915.4],[1240,905.4],[1260,896.1],[1280,885.4],[1300,876.1],[1320,869],[1338.6,859.7],[1350,854.2],[1370,848.4],[1380,842.6],[1400,833],[1417,824],[1429,818.5],[1443.6,811.7],[1429,809.5],[1406.6,805.9],[1398.8,806.4],[1390.2,811.6],[1384.1,815.4],[1376.4,813.3],[1371.8,808],[1372.2,795.9],[1376.2,788.8],[1382.2,782.7],[1387.6,781.8],[1403,784],[1429,786.1],[1448,788.3],[1461.7,790.4],[1474.4,791.4],[1478.8,785.3],[1487.4,778.4],[1497.5,774],[1505,773.1],[1513.8,772.6],[1520,767.6],[1532.5,762.6],[1542.5,758.3],[1551.3,754.5],[1560,751.4],[1567.5,747.6],[1574.2,744.6],[1578.6,738.4],[1587.5,733.4],[1596.3,730.9],[1605,728.5],[1616.3,728.7],[1626.3,731.5],[1634,734.7],[1636.8,740],[1636.6,748.8],[1634,760],[1630.2,767.7],[1622.7,774.1],[1617.6,779.1],[1609.5,782.2],[1601.4,783.3],[1596.2,780.6],[1582.4,790.1],[1563.4,799.6],[1551.4,807],[1563.4,810.3],[1584.1,816.4],[1606.6,824],[1614.9,828.3],[1616,833.8],[1615.4,846.9],[1601.4,853.9],[1587.6,857.9],[1573.8,857.9],[1561.7,856.5],[1557.1,853],[1557.1,837.4],[1532.4,830.6],[1511.7,826.3],[1503.1,826.9],[1491,833.2],[1477.4,839.3],[1480.9,841.6],[1490.5,850.5],[1479,856.5],[1463.4,861.7],[1437.6,869.4],[1411.7,880.1],[1380,894.6],[1360,901.7],[1340,911],[1318.6,918.9],[1300,927.4],[1280,933.2],[1261.4,941.5]]
};
// the chain of the watch, link by link: lines with their width
const LINKS=[[2.6,[350.7,866.5],[350,862],[352,857.7],[356,855.3],[359.5,855],[363.5,856.4],[367,859.4],[368.4,863.5],[368.4,869]],[2.6,[362.5,871.5],[359,868],[357.6,864.5],[359,862.2],[362,861.8],[364.5,864]],[3.4,[364.7,864],[365.3,868],[365.5,873],[365.2,877.5]],
 [3.2,[369,871],[370,876],[370.4,880],[368,883.3],[364,885.5],[361.4,886.8]],[3.2,[363.5,877.3],[359.5,878.2],[356.9,882],[356.3,887],[357.4,891.3]],[2.6,[361,883],[361.5,883.4]],[3.2,[363.6,890.7],[363.4,894],[361,896.5],[357,898.4],[354,899.2]],[3.2,[354,891],[350.5,892.7],[348.3,896.5],[348.1,901],[348.8,905]],[2.6,[354.6,893.7],[355,894.3]],
 [3,[346,903.2],[343,905],[341.6,908],[343,911],[347,912]],[4,[348,911.2],[356,914]],[3,[347.5,915],[350,918.3],[354,919.4],[358,918.3]],[2.4,[351.5,909],[352.6,905]],[2.4,[356.6,904],[356,910.5]],[4,[357,915.6],[362,914.6],[368.3,913]],[3,[359.6,911.2],[360.2,911.4]],
 [3,[364,911.8],[365.5,909],[369,907],[373,906.3],[377,908],[380,910.5],[382,913.4]],[3,[363.5,918.4],[366.5,920.9],[371,921.8],[375.5,920.5]],[4.4,[373.4,915],[381,916.3],[389,917.3],[395,916.9]],[3.4,[385.4,913.5],[386.2,913.7]],
 [3,[393,914],[395,911.8],[399.5,911],[404,912.3],[407.5,915],[410,918.6]],[3,[389,924],[393,925.4],[398,925.5],[403,923.5]],[4,[402.7,921],[408,922.1],[415,924],[418.8,925]],[3,[412.7,919.8],[413.5,920]],[3,[406.5,928],[409.5,930.4],[413.5,930],[416.5,928]],
 [3.2,[418.7,921],[420.7,919.2],[424,918.9],[428,920.5],[431,924],[432.2,929]],[4,[420.3,928.2],[425,931.5],[429,933.5],[433.4,935]],[3.4,[418,932],[420,935],[423.5,935.4]],[2.6,[428.8,928.5],[429,928.9]],[3.6,[436,928.7],[439.5,929.6],[442,933],[443.2,937]],[3.8,[427,939.2],[433,939.8],[439,939.4],[443,939.8],[446.4,938.7]]];
function fill(x,names){          // the named things, or the chain, in the colour that is set
  for(const n of names)if(n==="chain"){x.strokeStyle=x.fillStyle;x.lineCap=x.lineJoin="round";for(const [w,...p] of LINKS){x.lineWidth=w+.3;x.beginPath();p.forEach((q,i)=>i?x.lineTo(...q):x.moveTo(...q));x.stroke();}}
    else{shape(x,OUT[n]);x.fill();}
}
// the legs of the orb's stand that hardly show in the picture: one beside the skull, two behind
OUT.leg4=[...OUT.leg1.slice(2).map(([x,y])=>[2561-x,y]),[1341.5,633],[1321,600],[1305,609],[1320.5,631]];
const REAR={back1:["leg2",.91,1225-.91*1248,696-.91*732.5],back2:["leg3",.91,1287.5-.91*1316.5,691-.91*726.5]};      // copies of the front ones, farther away: scale, shift
for(const n in REAR){const [of,k,x,y]=REAR[n];OUT[n]=OUT[of].map(q=>[q[0]*k+x,q[1]*k+y]);}
OUT.chain=[];
function cut(names,blur){        // soft-edged silhouettes of the named things
  const c=mk(WIDE,PH),x=c.getContext("2d",{willReadFrequently:true});x.translate(SIDE,0);x.fillStyle="#fff";if(blur)x.filter="blur("+blur+"px)";
  fill(x,names);x.filter="none";return c;
}

/* ---------- the look of the things: as painted, every line a little crisper ---------- */
const WARM=[1.55,.92,.42],COLD=[.32,.62,3.6],DIM=[1.30,.95,.60];      // the lamp, the orb, the room: colours of the same brightness
function polish(c,path,{crisp=.3,gleam=0,hue,mix=0}){  // gleam: how much the brightest gleams are taken back, as on metal that was rubbed for years; hue: a colour to come nearer to
  const m=mk(WIDE,PH),y=m.getContext("2d",{willReadFrequently:true});y.translate(SIDE,0);y.fillStyle="#fff";y.filter="blur(1px)";path(y);
  const x=c.getContext("2d",{willReadFrequently:true}),im=x.getImageData(0,0,WIDE,PH),d=im.data,a=y.getImageData(0,0,WIDE,PH).data;
  let y0=PH,y1=0,x0=WIDE,x1=0;for(let i=0;i<WIDE*PH;i++)if(a[i*4+3]){const X=i%WIDE,Y=i/WIDE|0;x0=Math.min(x0,X);x1=Math.max(x1,X);y0=Math.min(y0,Y);y1=Math.max(y1,Y);}
  const W=x1-x0+1,H=y1-y0+1,v=new Float32Array(W*H),n=new Float32Array(W*H),soft=(a,s)=>gaussCols(gaussRows(a,W,H,s),W,H,s);
  for(let j=0;j<H;j++)for(let i=0;i<W;i++){const k=((j+y0)*WIDE+i+x0)*4;n[j*W+i]=a[k+3]/255+1e-4;v[j*W+i]=.2126*LIN[d[k]]+.7152*LIN[d[k+1]]+.0722*LIN[d[k+2]];}
  const around=r=>{const m=soft(n,r);return soft(v.map((q,i)=>q*n[i]),r).map((q,i)=>q/m[i]);},near=around(1.1),far=around(3);
  for(let j=0;j<H;j++)for(let i=0;i<W;i++){const k=((j+y0)*WIDE+i+x0)*4,q=j*W+i,al=a[k+3]/255;if(!al)continue;
    let u=v[q]*Math.exp(clamp(crisp*Math.log((v[q]+.012)/(near[q]+.012)),-.35,.3)+clamp(crisp*.35*Math.log((v[q]+.012)/(far[q]+.012)),-.2,.2));u/=1+gleam*u;
    for(let c=0;c<3;c++){const e=LIN[d[k+c]];d[k+c]=enc(e*(1-al)+al*(e*u/(v[q]+1e-5)*(1-mix)+(hue?u*hue[c]*mix:0)));}}
  x.putImageData(im,0,0);
}
function lookOfThings(c){
  const box=(x,...b)=>x.fillRect(...b);
  polish(c,x=>{fill(x,["lamp"]);box(x,-60,340,430,28);},{gleam:.35});
  polish(c,x=>{fill(x,["machine"]);box(x,283,270,190,132);},{crisp:.25});
  polish(c,x=>{for(const p of [HOLDER,...DRAGON]){shape(x,p);x.fill();}fill(x,["stand","leg1","leg2","leg3","leg4","back1","back2"]);},{crisp:.25});
  polish(c,x=>fill(x,["gun","watch","chain","dagger","skull"]),{crisp:.25});
}

/* ---------- the table: real wood with its light taken out, then lit again ---------- */
// camera read from the watch, a circle seen as an ellipse: horizon at y=330, focal length 1690 px, height above the table = 1
const YH=330,FL=1690;
function gaussRows(a,w,h,s){     // vertical blur, normalised at the ends
  const r=Math.ceil(s*2.6),k=[];for(let i=-r;i<=r;i++)k.push(Math.exp(-i*i/(2*s*s)));
  const o=new Float32Array(a.length);
  for(let y=0;y<h;y++){let n=0;for(let i=-r;i<=r;i++){const q=y+i;if(q<0||q>=h)continue;const f=k[i+r];n+=f;for(let x=0;x<w;x++)o[y*w+x]+=a[q*w+x]*f;}
    for(let x=0;x<w;x++)o[y*w+x]/=n;}
  return o;
}
function gaussCols(a,w,h,s){
  const r=Math.ceil(s*2.6),k=[];for(let i=-r;i<=r;i++)k.push(Math.exp(-i*i/(2*s*s)));
  const o=new Float32Array(a.length);
  for(let x=0;x<w;x++){let n=0;for(let i=-r;i<=r;i++){const q=x+i;if(q<0||q>=w)continue;const f=k[i+r];n+=f;for(let y=0;y<h;y++)o[y*w+x]+=a[y*w+q]*f;}
    for(let y=0;y<h;y++)o[y*w+x]/=n;}
  return o;
}
function makeWood(){             // the pattern of the painted boards without the light on them, read where nothing stands on them
  const c=mk(PW,TR),x=c.getContext("2d",{willReadFrequently:true});x.drawImage(bg,0,-T0);const d=x.getImageData(0,0,PW,TR).data,N=PW*TR,E=2e-4,Y=new Float32Array(N),W=new Float32Array(N),V=new Float32Array(N);
  for(let i=0;i<N;i++){Y[i]=.2126*LIN[d[i*4]]+.7152*LIN[d[i*4+1]]+.0722*LIN[d[i*4+2]];W[i]=i%PW>=650&&i%PW<1215?1:1e-4;V[i]=Y[i]*W[i];}
  const a=gaussCols(gaussRows(V,PW,TR,12),PW,TR,30),b=gaussCols(gaussRows(W,PW,TR,12),PW,TR,30),P=Y.map((v,i)=>clamp((v+E)/(a[i]/b[i]+E),.05,4.5));
  // colour of dark and light grain
  const nb=14,s=new Float32Array(nb*4),bin=t=>clamp((Math.log(t)+2.2)/3.4*(nb-1),0,nb-1.001);
  for(let y=20;y<TR-10;y++)for(let x=700;x<1000;x++){const i=y*PW+x,q=Math.round(bin(P[i]))*4;for(let c=0;c<3;c++)s[q+c]+=LIN[d[i*4+c]];s[q+3]+=Y[i];}
  const hue=new Float32Array(nb*3);for(let q=0;q<nb;q++)for(let c=0;c<3;c++)hue[q*3+c]=s[q*4+3]>0?s[q*4+c]/s[q*4+3]:[1.9,.85,.25][c];
  const h0=[0,1,2].map(c=>{let q=0,n=0;for(let i=0;i<nb;i++){q+=s[i*4+c];n+=s[i*4+3];}return q/n;});
  return {hue,bin,h0,P};
}
/* ---------- the wood: upstream's own seven boards, made longer ---------- */
const hash=(i,j)=>{let h=Math.imul(i,374761393)+Math.imul(j,668265263)|0;h=Math.imul(h^h>>>13,1274126177);return((h^h>>>16)>>>0)/4294967296};
const BANDS=[576,612,658,685,710,785,885,941].map(v=>v-T0);     // the joints between the boards
const FREE=[690,1192];           // here nothing stands on the painted table and no lamp is mirrored in it
function longer(w,h){            // every board is continued with pieces of itself, every second one turned by half a circle, each a little longer or shorter and cut along the line where it fits best
  const {P}=wood,o=new Float32Array(w*h);
  for(let b=0;b+1<BANDS.length;b++){const y0=BANDS[b],y1=Math.min(h,BANDS[b+1]),n=y1-y0,R=rnd(77+b*31),lap=56;let X=-Math.floor(R()*200),end=X,last=[],turn=true,from=0,L=0,k=1;
    const read=(y,u)=>{const i=u|0,j=(y+y0)*PW+from+i;return P[j]+(P[j+1]-P[j])*(u-i);},at=(y,i)=>{const f=turn?sst(2,5,Math.min(y,n-1-y)):0;return (f<1?read(y,i*k)*(1-f):0)+(f?read(n-1-y,(L-1-i)*k)*f:0);};      // the joints stay as they are
    while(end<w){
      L=240+Math.floor(R()*160);k=.8+.4*R();turn=!turn;const first=!last.length;let best=1e9,pick=0;
      for(let t=0;t<(first?1:26);t++){from=FREE[0]+Math.floor(R()*(FREE[1]-FREE[0]-L*k));if(last.length>1&&Math.abs(last[0]-from)<45)continue;
        let e=0;for(let y=0;y<n;y+=2)for(let i=0;i<lap&&!first;i+=2){const p=end-lap+i;if(p>=0&&p<w)e+=(o[(y+y0)*w+p]-at(y,i))**2;}
        if(e<best){best=e;pick=from;}}
      if(pick)from=pick;
      X=first?end:end-lap;const seam=new Float32Array(n).fill(-9);
      if(!first){const E=new Float32Array(n*lap),B=new Int8Array(n*lap);                            // the cheapest cut from the top of the board to its bottom
        for(let y=0;y<n;y++)for(let i=0;i<lap;i++){const p=X+i,v=p>=0&&p<w?(o[(y+y0)*w+p]-at(y,i))**2:0;let m=0,q=0;if(y){m=1e9;for(let a=-1;a<2;a++){const r=i+a;if(r>=3&&r<lap-3&&E[(y-1)*lap+r]<m){m=E[(y-1)*lap+r];q=a;}}}E[y*lap+i]=v+m;B[y*lap+i]=q;}
        let i=3;for(let a=3;a<lap-3;a++)if(E[(n-1)*lap+a]<E[(n-1)*lap+i])i=a;for(let y=n-1;y>=0;y--){seam[y]=i;i+=B[y*lap+i];}}
      for(let y=0;y<n;y++)for(let i=0;i<L;i++){const p=X+i;if(p<0||p>=w)continue;const q=(y+y0)*w+p,f=first?1:sst(seam[y]-2.5,seam[y]+2.5,i);o[q]=o[q]*(1-f)+at(y,i)*f;}
      end=X+L;last=[...last,from].slice(-2);}}
  return o;
}
function marks(w,h){             // what the years have left on the table: scratches, cuts, dents, rings of mugs, burns. Red: pale scratch, green: dark, blue: depth
  const layer=()=>{const c=mk(w,h);return c.getContext("2d",{willReadFrequently:true});},pale=layer(),dark=layer(),deep=layer(),R=rnd(1885),near=FL/(PH-YH),far=FL/(TOP-YH);
  const put=(x,z,f,...on)=>{for(const c of on){c.setTransform(FL/z,0,-x*FL/z/z,-FL/z/z,w/2+x*FL/z,YH+FL/z-TOP);f(c);}};              // the table around (x,z) as the camera sees it
  const spot=()=>{const z=Math.sqrt(near*near+R()*(far*far-near*near));return [(R()-.5)*2*z,z];};
  const line=(l,a,b,wd,al)=>c=>{c.globalAlpha=al;c.lineWidth=wd;c.lineCap="round";c.beginPath();c.moveTo(-l/2*Math.cos(a),-l/2*Math.sin(a));c.quadraticCurveTo(b,b,l/2*Math.cos(a),l/2*Math.sin(a));c.stroke();};
  for(let i=0;i<1700;i++){const [x,z]=spot(),along=R()<.55,a=along?(R()-.5)*.5:R()*Math.PI,f=line(.04+.42*R()*R(),a,(R()-.5)*.016,.0014+.0028*R(),.2+.7*R()*R());put(x,z,f,pale,deep);}
  for(let i=0;i<60;i++){const [x,z]=spot(),a=R()*Math.PI,l=.05+.2*R(),b=(R()-.5)*.03*l,wd=.0035+.005*R();put(x,z,line(l,a,b,wd,.75),dark,deep);put(x,z,line(l,a,b,wd*2.6,.3),pale);}
  for(let i=0;i<260;i++){const [x,z]=spot(),r=.004+.016*R()*R(),e=.5+.5*R(),t=R()*3;put(x,z,c=>{c.rotate(t);c.beginPath();c.ellipse(0,0,r,r*e,0,0,7);c.globalAlpha=.75;c.fill();},deep);put(x,z,c=>{c.rotate(t);c.beginPath();c.ellipse(0,0,r,r*e,0,0,7);c.globalAlpha=.22;c.fill();},dark);}
  const ring=(x,z,r,a,al)=>{for(let k=0;k<5;k++)put(x,z,c=>{c.globalAlpha=al*(.45+.6*R());c.lineWidth=.004+.007*R();c.beginPath();const s=a+R()*5;c.arc((R()-.5)*.006,(R()-.5)*.006,r+(R()-.5)*.008,s,s+1.5+3*R());c.stroke();},dark);};
  for(const [x,z,r,al] of [[-2.05,3.75,.125,.5],[-1.86,3.62,.125,.35],[-3.1,4.5,.13,.45],[.62,3.5,.12,.35],[2.35,3.45,.125,.5],[2.95,4.3,.13,.45],[-.75,4.7,.12,.4]])ring(x,z,r,R()*6,al);
  for(const [x,z,r] of [[-2.55,3.3,.030],[2.75,3.75,.036],[.35,5.0,.035],[-3.9,5.1,.04]])for(let k=0;k<6;k++)put(x+(R()-.5)*r,z+(R()-.5)*r,c=>{c.globalAlpha=.24;c.beginPath();c.ellipse(0,0,r*(.4+.8*R()),r*(.4+.7*R()),R()*3,0,7);c.fill();},dark);
  return [pale,dark,deep].map(c=>{const d=c.getImageData(0,0,w,h).data,o=new Float32Array(w*h);for(let i=0;i<o.length;i++)o[i]=d[i*4+3]/255;return o;});
}
// An old dark table, used for many years: the ridges of its grain are rubbed, its varnish is worn off in places and at the
// edges of the boards, dirt sits in its pores and joints, and it is covered with scratches.
function makeTable(w){
  const h=PH-TOP,F=()=>new Float32Array(w*h),T=longer(w,h),long=gaussCols(T,w,h,6),G=F(),N=F(),K=F(),H=F(),Sx=F(),Sz=F(),[pale,dark,deep]=marks(w,h);let sum=0;
  for(let y=0;y<h;y++){const z=FL/(y+.5+TOP-YH);let b=0;while(b+1<BANDS.length-1&&y>=BANDS[b+1])b++;const edge=Math.min(y-BANDS[b],BANDS[b+1]-y)/(FL/z/z);      // how far it is to the next joint
    for(let X=0;X<w;X++){const j=y*w+X,u=(X-w/2)*z/FL,g=.6*T[j]+.4*long[j],t=(1.35*g/(1+.35*g))**.9,line=noise(X*.038+b*31,y*1.4)+.7*noise(X*.10+9,y*2.9+b)-.85;      // painted gleams are no colour of the wood; line: its finest fibres
      const rub=.60*noise(u*.7+41+b*7,z*1.3+17)+.30*noise(u*1.3+9,z*15)+.20*(t-.8)+.22*Math.exp(-Math.max(0,edge)/.02)+.04*(3.6-z),bare=sst(.46,.74,rub),dirt=sst(.50,.78,noise(u*1.1+70,z*2.2+90));
      T[j]=t*Math.exp(.95*line+.5*(hash(b,3)-.5)+.5*(noise(u*.5+b*9,z*2.6)-.5)-.45*dirt)*(1+.9*pale[j])*(1-.7*dark[j]);sum+=T[j];
      K[j]=Math.max(.75*bare*sst(.45,1.1,t),.7*pale[j]);G[j]=(1-.72*bare)*(.12+1.05*sst(.30,.70,noise(u*2.6+b*5,z*8))*(.5+noise(u*7+3,z*23)))*1.2*(.25+.75*sst(.3,1.7,t))*Math.exp(1.9*line-.45)*(1-.5*pale[j])*(1-.7*dark[j]);N[j]=(1-.72*bare)*Math.min(2.4,Math.exp(1.7*line-.1))*(1-.6*dark[j]);
      H[j]=.0018*t+.0009*line-.008*deep[j];}}
  for(let i=0;i<w*h;i++)T[i]*=MEAN*w*h/sum;
  for(let y=0;y<h;y++){const z=n=>FL/(n+TOP-YH+.5),a=Math.max(0,y-1),b=Math.min(h-1,y+1),dz=z(a)-z(b),dx=2*z(y)/FL;                    // how steep it is, to the right and away
    for(let X=1;X<w-1;X++){const j=y*w+X;Sx[j]=(H[j+1]-H[j-1])/dx;Sz[j]=(H[a*w+X]-H[b*w+X])/dz;}}
  return {T,G,N,K,Sx,Sz};
}
// the lamp: the bulbs light the table from under the shade, the glass around them glows too.
// the orb: a glowing ball in a cup, the cup keeps its own shadow around the foot.
// the lamp: the bulbs light the table from under the shade, the glass around them glows too.
// the orb: a glowing ball in a cup, the cup keeps its own shadow around the foot.
const spots=(n,r,f)=>Array.from({length:n},(_,i)=>{const a=i*2.39996,d=r*Math.sqrt((i+.5)/n);return f(d*Math.cos(a),d*Math.sin(a),d);});   // points spread evenly over a round light
const LIGHTS={
  lamp:{at:[168,637],pts:spots(18,.50,(x,z,d)=>[x,.90+.14*(1-d*d/.25),z]),hue:[1,.54,.185],I:.050,gloss:25,shine:[1,.24,.03]},
  orb:{at:[1280,690],pts:spots(9,.24,(x,z,d)=>[x,1.128+Math.sqrt(.072-d*d),z]),hue:[.06,.20,1],I:.20,gloss:1.6,shine:[.10,.22,1]}};
const ROOM={pts:spots(16,1.1,(x,z)=>[.1+x,1.35,1.5+z*.6]),I:3.5,hue:[1,.60,.30]};      // it comes from the front, where the player sits: behind the things the table is black
const MEAN=.787;               // of the painted wood against the light on it
const TABLE=[[3.8,.27,.003],[3.36,.40,.009],[3.15,.46,.014],[2.95,.52,.025],[2.5,.65,.055],[1.75,.87,.165]];      // colour of the painted table in warm light, from the dark to the light
const ALB=[.018,.0032,.00045],BARE=[.026,.0083,.0018],EXPO=5.2;     // varnished wood and bare old wood: almost black, one sees what the varnish mirrors
// The things as bodies, so that their shadows have depth. One unit is the height of the camera above the table.
const ball=(x,h,z,a,b,c)=>[0,x,h,z,a,b,c],drum=(x,z,a,c,h0,h1)=>[1,x,z,a,c,h0,h1],block=(x0,x1,z0,z1,h,lean)=>[2,x0,x1,z0,z1,h,lean];
const rod=(a,b,r)=>{const n=Math.ceil(Math.hypot(b[0]-a[0],b[1]-a[1],b[2]-a[2])/r);return Array.from({length:n+1},(_,i)=>ball(...a.map((v,k)=>v+(b[k]-v)*i/n),r,r,r));};
function dark(B,sx,sh,sz,X,Z){   // does one of the bodies keep the light at (sx,sh,sz) off the table at (X,Z)?
  for(let i=0;i<B.length;i+=7){const p1=B[i+1],p2=B[i+2],p3=B[i+3],p4=B[i+4],p5=B[i+5],p6=B[i+6];
    if(B[i]===0){const px=(X-p1)/p4,py=-p2/p5,pz=(Z-p3)/p6,dx=(sx-X)/p4,dy=sh/p5,dz=(sz-Z)/p6,t=clamp(-(px*dx+py*dy+pz*dz)/(dx*dx+dy*dy+dz*dz),0,1),a=px+t*dx,b=py+t*dy,c=pz+t*dz;if(a*a+b*b+c*c<1)return true;}
    else if(B[i]===1){const px=(X-p1)/p3,pz=(Z-p2)/p4,dx=(sx-X)/p3,dz=(sz-Z)/p4,t0=p5/sh,t1=Math.min(1,p6/sh);if(t0<t1){const t=clamp(-(px*dx+pz*dz)/(dx*dx+dz*dz),t0,t1),a=px+t*dx,c=pz+t*dz;if(a*a+c*c<1)return true;}}
    else{const x=X-p6*(Z-p3)-p1,dx=(sx-X)-p6*(sz-Z)||1e-9,z=Z-p3,dz=sz-Z||1e-9,a=-x/dx,b=(p2-p1-x)/dx,c=-z/dz,d=(p4-p3-z)/dz;if(Math.max(0,Math.min(a,b),Math.min(c,d))<Math.min(1,p5/sh,Math.max(a,b),Math.max(c,d)))return true;}}
  return false;
}
function bodies(cx){              // read from the picture: a point (x,y) of it that stands on the table is at depth FL/(y-YH)
  const at=(x,y)=>{const z=FL/(y-YH);return [(MX+x-cx)*z/FL,z];},[lx,lz]=at(168,637),[bx,bz]=at(296,718),[cX]=at(512,718),[ox,oz]=at(1280,690),[sx]=at(1515,737);
  const feet=[[1198,706],[1247,729],[1317,723],[1364,706],[1225,694],[1288,689]].map(p=>at(...p));
  return {
    lamp:[drum(lx,lz,.34,.34,0,.03),drum(lx,lz,.16,.16,0,.09),drum(lx,lz,.06,.06,0,.9)],
    others:[block(bx,cX,bz,bz+.40,.82,-.77),drum(bx+.12,bz+.2,.15,.15,.8,1.12),drum(bx+.35,bz+.15,.14,.14,.8,1.12),                 // the clockwork, its springs
      ball(sx,.37,4.15,.415,.36,.42),ball(sx-.28,.2,3.98,.2,.2,.2),drum(sx-.24,3.95,.19,.15,0,.2)],                               // the skull, its cheek, its jaw
    stand:[drum(ox,oz,.05,.05,.2,.87),ball(ox,.93,oz,.28,.10,.28),ball(ox,1.128,oz,.282,.282,.282),drum(ox,oz,.2,.16,.2,.27),...feet.flatMap(([x,z])=>rod([ox+(x-ox)*.35,.23,oz+(z-oz)*.35],[x,.028,z],.032))],
    board:[drum(.02,3.2,.645,.44,0,.07),drum(.02,3.2,.58,.37,.07,.13),block(-.595,.595,3.12,3.26,1.59,0)]};
}
function lightTable(){           // light and gloss of both lights on the table, without the board and with it; half size
  const w=Math.ceil(Wb/2)+1,h=Math.ceil((PH-TOP)/2)+1,H=Math.ceil(PH/2),cx=Wb/2;
  const layer=(f,blur)=>{const c=mk(w,H),x=c.getContext("2d",{willReadFrequently:true});x.filter="blur("+blur+"px)";x.setTransform(.5,0,0,.5,0,0);f(x);const d=x.getImageData(0,0,w,H).data,o=new Float32Array(w*H);for(let i=0;i<o.length;i++)o[i]=d[i*4+3]/255;return o;};
  const put=(x,...n)=>{x.save();x.translate(MX,0);fill(x,n);x.restore();};
  // low things: outline and height above the table
  const low=[{h:.30,m:layer(x=>put(x,"gun"),1)},{h:.075,m:layer(x=>put(x,"watch"),1)},{h:.035,m:layer(x=>put(x,"dagger"),1)},{h:.02,m:layer(x=>put(x,"chain"),1)}];
  const all=x=>put(x,...Object.keys(OUT)),foot=x=>{x.save();x.translate(cx-364,0);round(x,STAND);x.fill();x.restore();};
  const [touch,near,far,wide]=[1.5,5,14,45].map(b=>layer(all,b)),[near2,far2]=[5,14].map(b=>layer(foot,b)),gun=layer(x=>put(x,"gun"),12);
  const at=(m,X,Y)=>{X=X/2|0;Y=Y/2|0;return X<0||Y<0||X>=w||Y>=H?0:m[Y*w+X];};
  const o={w,h};for(const k of ["ld","ls","od","os","ao","room","Ld","Ls","Od","Os","Ao","Room","belly"])o[k]=new Float32Array(w*h);
  const src=l=>{const z=FL/(l.at[1]-YH),x=(l.at[0]+MX-cx)*z/FL;return l.pts.map(p=>({x:x+p[0],h:p[1],z:z+p[2],x0:x,z0:z}));};
  const B=bodies(cx),flat=(...b)=>Float64Array.from(b.flat(2)),board=flat(B.board),lamp={S:src(LIGHTS.lamp),solid:flat(B.lamp,B.others,B.stand)},orb={S:src(LIGHTS.orb),solid:flat(B.others),orb:true},room={S:ROOM.pts.map(p=>({x:p[0],h:p[1],z:p[2],x0:p[0],z0:p[2]})),solid:lamp.solid,room:true};
  const lobe=(s2,m)=>Math.exp(-s2/(2*m*m))/(2*Math.PI*m*m),q=[0,0,0,0];
  for(let j=0;j<h;j++){const Y=TOP+j*2+.5,z=FL/(Y-YH);
    for(let i=0;i<w;i++){const X=i*2+.5,x=(X-cx)*z/FL,k=j*w+i,vl=1/Math.hypot(x,1,z),vy=vl,on=at(near,X,Y)>.98||at(wide,X,Y)<.004;
      const one=l=>{q.fill(0);const n=l.S.length;let free=1;
        if(!on)for(let i=1;i<n;i+=3){const s=l.S[i],dx=s.x-x,dz=s.z-z,D=Math.sqrt(dx*dx+dz*dz)||1e-3;let sh=0;       // low things: every third point of the light will do
          for(const b of low){const m=b.h*D/s.h;for(let q=1;q<=6;q++){const e=m*(q-.4)/6/D,gz=z+dz*e;sh=Math.max(sh,at(b.m,cx+(x+dx*e)*FL/gz,YH+FL/gz)*(1-.15*q/6));}}
          free-=.97*sh/(n/3);}
        for(const s of l.S){
        const dx=s.x-x,dz=s.z-z,r2=dx*dx+dz*dz+s.h*s.h,r=Math.sqrt(r2),d=Math.hypot(s.x0-x,s.z0-z);
        const v=dark(l.solid,s.x,s.h,s.z,x,z)?.003*free:free,vb=dark(board,s.x,s.h,s.z,x,z)?.003*v:v;
        const shade=l.room?1:l.orb?.12+.88*sst(.35,1.7,d):1-.5*sst(2.1,3.8,d);
        const E=s.h/(r2*r)*shade/n;q[0]+=E*v;q[2]+=E*vb;if(l.room)continue;
        const hx=dx/r-x*vl,hy=s.h/r+vy,hz=dz/r-z*vl,s2=(hx*hx+hz*hz)/(hy*hy),vh=(hx*-x*vl+hy*vy+hz*-z*vl)/Math.hypot(hx,hy,hz),F=.04+.96*Math.pow(1-vh,5);
        const P=(.85*lobe(s2,.036)+.15*lobe(s2,.09))*F/(4*Math.max(vy,.12))*shade/r2/n;q[1]+=P*v;q[3]+=P*vb;}};
      one(lamp);[o.ld[k],o.ls[k],o.Ld[k],o.Ls[k]]=q;one(orb);[o.od[k],o.os[k],o.Od[k],o.Os[k]]=q;one(room);[o.room[k],,o.Room[k]]=q;
      const gap=1-.93*sst(560,525,X-MX)*sst(492,502,X-MX)*sst(735,700,Y),deep=.10+.90*sst(585,700,Y);      // between the clockwork and the board, and at the far edge of the table, there is hardly any light
      for(const q of ["ld","od","room"]){const Q=q[0].toUpperCase()+q.slice(1);o[Q][k]*=gap*deep;o[q][k]*=deep;}
      const under=(m,d)=>at(m,X,Y-d)*sst(-.35,.45,at(m,X,Y-d)-at(m,X,Y+d));  // in front of a thing, not behind it
      o.belly[k]=(1-.96*sst(.05,.50,at(gun,X,Y-28)))*(1-.72*Math.exp(-(((X-MX-1284)/78)**4)-(((Y-662)/40)**2)));       // the barrel lies across a gap: hardly any light gets under it
      o.ao[k]=(1-.6*under(near,5))*(1-.35*under(far,14))*(1-.6*under(touch,3));o.Ao[k]=o.ao[k]*(1-.7*under(near2,5))*(1-.4*under(far2,14));
    }}
  for(const k of ["ld","ls","Ld","Ls","od","os","Od","Os","room","Room"])o[k]=gaussCols(gaussRows(o[k],w,h,.8),w,h,1.6);      // between the points of a light its shadow is even
  return o;
}
// where the things touch the table, in the picture: no light gets in there, so nothing floats
const TOUCH=[[[66,650],[76,654.5],[105,658.5],[145,659.5],[185,658],[236,652]],[[389,714.5],[420,713],[457,711],[500,704.5],[512,701.5]],                         // the lamp, the clockwork
    [[-96,810],[-86,820],[-72,830],[-50,834],[-25,829],[0,815.5],[25,800.5],[46,790.5],[75,780.5]],[[81,791],[88,800.5],[105,802.7],[130,797],[157,782.5],[175,765]],      // the gun: its butt, the guard, the barrel
    [[185,767],[198,775],[225,789],[255,794.7],[290,798.2],[314,791],[345,788.5],[400,794.8],[450,807.5],[472,813]],[[475,828],[482,833.4],[491,825]],[[513,826],[521,831.7],[530,824.5]],[[545,804],[557,812.8],[572,807]],
    [[147.5,868],[153,879],[162,886],[180,893.8],[206,898.8],[238,899.6],[270,896.5],[297,890.2],[327,880.4]],
    [[1184.5,704],[1190,708.5],[1200,710],[1210,706]],[[1236,727],[1239,731],[1247,732.5],[1255,732],[1259.5,728]],[[1305.5,721],[1309,725],[1318,726.5],[1326,725],[1328.5,721]],[[1350,705.5],[1359,709.5],[1370,709.5],[1377,706]],[[1215,692],[1220,695.5],[1231,695.5],[1235,693]],[[1278,687.5],[1282,690.5],[1293,690.5],[1298,687.5]],    // the feet of the orb
    [[1363,747],[1366,754.3],[1377,759.2],[1401,762.8],[1427,764.7],[1450,766.6],[1470,765.4],[1494,758.4],[1507,752.5]],[[1514,738],[1520,741.5],[1540,744.5],[1560,744],[1575,741.4]],                                   // the skull
    [[1372,805],[1377,813],[1384,815],[1399,806]],[[1557,850],[1562,856],[1587,857.6],[1602,853.4],[1615,846.4]],[[1490,834],[1512,827],[1557,838]],            // the dagger: its guard, grip and blade
    [[1551,806],[1582,790],[1597,780.5],[1610,782],[1622,773.6],[1634,759]],[[1262,940.6],[1300,927],[1360,901.3],[1412,879.7],[1463,861.3],[1490,850.5]]];
// what lies hollow: the blade, held up by its guard, the bow of the watch, the skull behind its teeth. No light gets under it
const UNDER=[[[1240,950],[1300,925],[1360,900],[1412,878],[1463,860],[1487,850],[1490,834],[1512,826],[1552,836],[1556,846],[1530,851],[1500,866],[1450,888],[1400,908],[1340,933],[1300,955]],[[1552,808],[1582,792],[1600,782],[1616,782],[1628,774],[1622,786],[1600,799],[1570,815]],
  [[1370,790],[1384,797],[1440,803],[1490,812],[1452,832],[1430,842],[1420,836],[1398,822],[1376,822]],[[1505,745],[1575,738],[1612,730],[1660,700],[1672,720],[1625,746],[1580,752],[1512,757]],[[1180,945],[1290,893],[1345,870],[1400,848],[1470,822],[1462,811],[1395,836],[1335,860],[1280,882],[1170,930]],
  [[150,872],[165,889],[206,901],[240,902.5],[272,899.5],[300,893],[330,882],[328,888],[300,899],[272,906],[238,909],[204,907.5],[170,897],[150,880]],[[318,884],[340,868],[352,872],[345,884],[322,892]]];
function contact(rows){          // 1 where a thing presses on the table, fading out within a few pixels
  const o=new Float32Array(Wb*rows).fill(1);
  for(const [wide,soft,dark,down] of [[5,1.1,.92,1],[14,4,.80,4],[34,12,.54,8]]){const c=mk(Wb,rows),x=c.getContext("2d",{willReadFrequently:true});x.filter="blur("+soft+"px)";x.lineJoin=x.lineCap="round";
    x.setTransform(1,0,0,1,MX,down-TOP);
    for(const p of TOUCH){x.lineWidth=wide;x.beginPath();p.forEach((q,i)=>i?x.lineTo(...q):x.moveTo(...q));x.stroke();}
    for(const [,...p] of LINKS){x.lineWidth=wide*.5;x.beginPath();p.forEach((q,i)=>i?x.lineTo(...q):x.moveTo(...q));x.stroke();}
    const d=x.getImageData(0,0,Wb,rows).data;for(let i=0;i<o.length;i++)o[i]*=1-dark*d[i*4+3]/255;}
  {const c=mk(Wb,rows),x=c.getContext("2d",{willReadFrequently:true});x.setTransform(1,0,0,1,MX,-TOP);x.filter="blur(5px)";for(const p of UNDER){shape(x,p);x.fill();}
    const d=x.getImageData(0,0,Wb,rows).data;for(let i=0;i<o.length;i++)o[i]*=1-.93*d[i*4+3]/255;}
  return o;
}
// Where a thing stands: how high the side is that looks down on the table, and the row of the table under each of its columns. A flat table shows it turned over at that row.
const GROUND=[["lamp",300,[-60,651],[66,651],[76,654.5],[105,658.5],[145,659.5],[185,658],[236,652],[400,651]],["machine",240,[240,717],[389,714.5],[457,711],[512,701.5]],["back1",60,[1208,693],[1215,693],[1220,696],[1231,696],[1240,693]],["back2",60,[1270,688],[1278,688],[1282,691],[1293,691],[1303,688]],["stand",215,[1170,709],[1390,709]],["leg1",90,[1176,704],[1185,707],[1200,710.5],[1212,710],[1240,708]],
  ["leg4",60,[1320,708],[1349,709],[1361,710.5],[1376,707],[1381,700]],["leg2",110,[1228,729],[1238,731],[1247,733],[1259,729],[1275,728]],["leg3",110,[1298,721],[1306,723],[1318,727],[1328,722]],
  ["skull",130,[1335,752],[1363,752],[1377,759.2],[1427,764.7],[1450,766.6],[1470,765.4],[1494,758.4],[1507,752.5],[1514,742],[1540,744.5],[1575,741.4],[1700,738]],["gun",16,[-105,806],[-96,811],[-72,830],[-50,834],[-25,829],[0,815.5],[46,790.5],[81,795],[105,803],[130,797],[185,790],[255,812],[298,815],[345,808],[400,816],[472,834],[530,836],[575,822]],
  ["watch",30,[143,858],[147.5,868],[153,879],[162,886],[180,893.8],[206,898.8],[238,899.6],[270,896.5],[297,890.2],[327,880.4],[350,868]],["dagger",22,[1551,806],[1582,792],[1597,783],[1610,784],[1622,775],[1640,758]],["dagger",5,[1150,962],[1262,941],[1300,927.5],[1360,901.8],[1412,880.2],[1463,861.8],[1487,853]],["dagger",32,[1490,836],[1512,829],[1553,838],[1557,850.5],[1562,856.5],[1587,858],[1602,854],[1614,847]]];
const VARNISH=[1.9,.84,.24];     // old varnish is brown
const TURNED={skull:.6,dagger:3};      // the teeth turn their dark side to the table, the guard its bright one
function reflections(rows){      // what is left of the varnish mirrors a little, softer and weaker with every pixel away from the foot
  const layer=()=>[0,1,2].map(()=>new Float32Array(WIDE*rows)),near=layer(),far=layer();
  for(const [name,high,...p] of GROUND){const c=cut([name],.5),y=c.getContext("2d");y.setTransform(1,0,0,1,0,0);y.globalCompositeOperation="source-in";y.drawImage(dial.clean,0,0);const d=y.getImageData(0,0,WIDE,PH).data;
    for(let i=0;i+1<p.length;i++)for(let X=Math.max(-SIDE,Math.ceil(p[i][0]));X<p[i+1][0]&&X<WIDE-SIDE;X++){const b=p[i][1]+(p[i+1][1]-p[i][1])*(X-p[i][0])/(p[i+1][0]-p[i][0]);
      for(let r=Math.max(0,Math.ceil(b-TOP));r<rows;r++){const h=r+.5+TOP-b,s=b-h-.5,j=Math.floor(s),f=s-j,k=(j*WIDE+X+SIDE)*4,n=k+WIDE*4,q=r*WIDE+X+SIDE;if(j<0)break;
        const al=(d[k+3]*(1-f)+d[n+3]*f)/255;if(!al)continue;             // the whole thing hides what stands behind it, only its lower part is seen in the table
        const v=[0,1,2].map(c=>LIN[d[k+c]]*(1-f)+LIN[d[n+c]]*f),t=sst(0,60,h),g=al*(TURNED[name]||1)*(.35+1.7*v[0])*sst(high,high*.75,h)*sst(1,13,h)*Math.exp(-h/42);      // a gleam is brighter than a picture can show
        for(let c=0;c<3;c++){near[c][q]=near[c][q]*(1-al)+v[c]*VARNISH[c]*g*(1-t);far[c][q]=far[c][q]*(1-al)+v[c]*VARNISH[c]*g*t;}}}}
  const blur=(a,s,t)=>gaussCols(gaussRows(a,WIDE,rows,t),WIDE,rows,s);
  const o=[0,1,2].map(()=>new Float32Array(Wb*rows)),m=o.map((_,c)=>{const a=blur(near[c],.9,1.4),b=blur(far[c],2.2,6);return a.map((v,i)=>v+b[i]);});
  for(let r=0;r<rows;r++){const z=FL/(r+.5+TOP-YH),F=.04+.96*Math.pow(1-1/Math.hypot(1,z),5);for(let i=0;i<WIDE;i++){const q=r*WIDE+i,l=(.2126*m[0][q]+.7152*m[1][q]+.0722*m[2][q])*.62*F,t=ramp(TABLE,l);
    for(let c=0;c<3;c++)o[c][r*Wb+i+MX-SIDE]=.2*m[c][q]*.62*F+.8*l*t[c];}}      // the old varnish is as brown as the wood
  return o;
}
// The air around the lamp and the orb glows: brightest at the glass, then fading without an end that one could see.
const DOME=[[-43,357],[-43,346],[-40,342.5],[-35,341],[-34,335],[-30,322],[-24,304],[-13,282],[0,259],[12,246],[24,235],[37,223.5],[50,214],[65,205.7],[93.5,193.7],[121.7,184.5],[172,178],[226,186],[250,198],[280.4,215.4],[304.3,235],[321.7,250.2],[334.8,267.6],[343,279],[354,300],[361,320],[366,341],[374,345],[374,357],[300,364.5],[168,367],[30,364.5]];
const CAP=[[121,186],[139,179.8],[152,173],[160.5,164.6],[167.8,161],[168,152.6],[163.5,151.6],[167.5,146],[166.3,143],[172.8,133.8],[179,143],[177.7,146],[182.5,151.6],[178,152.6],[178.2,161],[185,164.6],[193.5,174.3],[202,179],[226,187]];
const COILS=[[302.5,287],[304,284],[321,279.3],[344,278.7],[346,276.6],[349,279],[360,280],[372.5,284.3],[376,281],[397.5,274.5],[406,272.4],[422.5,277.4],[439,280.6],[438.5,285],[426,289],[426,299],[429,322],[433,342],[439,354],[444,363],[449,373],[454,382],[461,390],[461,397],[470,396],[471,401],[283,401],[283,391],[290,381.5],[296,372.5],[301,360],[308,340],[315,310],[328,295],[318,291]];
const BALL={x:1279.7,y:283.6,a:101.6,b:101.4};
const HOLDER=[[1174,314],[1175.6,311.6],[1181,311.3],[1280,310.8],[1380,312],[1380.6,316.4],[1378.5,327.7],[1372,329.4],[1369.7,339.8],[1366.7,350.5],[1350,362.8],[1334.7,370.4],[1323.5,375.5],[1321.2,382.3],[1317.4,391.4],[1310.6,404.2],[1301.5,417.3],[1297.7,424.7],[1296.2,436.8],[1293,461.7],[1290.2,489.7],[1289.5,513.7],[1301.5,516],[1298.3,521.7],[1294.3,526.7],[1300.7,528],[1308.7,522],[1322,521.4],[1324.3,529],[1316.7,533.3],[1307.5,535],[1309.2,539],[1307.5,547],[1300.9,555],[1292.9,561.9],[1293.5,575],[1294.7,600],
  [1264,600],[1266,589.9],[1258,585.9],[1253.7,580.3],[1250.4,571],[1250.7,563.2],[1236.4,558.5],[1238,557],[1250,560],[1245,553.7],[1243.3,547],[1251.3,543.4],[1265,551.5],[1267,546.3],[1267.4,535],[1270,533],[1269,525.9],[1263,521.2],[1251,508.5],[1241.7,493.9],[1235.7,479],[1232.7,464.3],[1235,453.3],[1227,452.2],[1222.2,445.2],[1233.7,446],[1230.6,435.3],[1232.1,429],[1237.7,426.4],[1249.6,433.6],[1253.8,428],[1253.3,420.7],[1258.7,418.4],[1255.7,402],[1248,386.8],[1243.6,379.4],[1218,370.4],[1201.2,359.7],[1187.5,347.6],[1179.9,335.3],[1176.9,320.2]];
const DRAGON=[[[1226.2,193.4],[1228,189.3],[1231.8,188.2],[1235.3,184],[1243.3,182.8],[1243.7,174.7],[1244.8,168.4],[1249.5,161],[1253.7,149.4],[1256.9,137.8],[1261.2,131.9],[1265.4,129.3],[1269.6,124.5],[1278.1,119.3],[1282.2,111.5],[1285,105],[1287.8,110.4],[1290.2,115.5],[1290.1,109.7],[1292.5,108.7],[1295.6,114.2],[1298.5,112.8],[1296.4,108.1],[1298.9,108.7],[1301.4,111.7],[1302.6,111.2],[1299.8,105],[1301.7,104.4],[1304.6,109.1],[1307.5,106.5],[1312.7,103.4],[1309,101],[1305.5,95.8],[1304.2,89.6],[1301,86.4],[1299.8,81.4],[1302.2,81],[1304.7,87.6],[1308.8,86.2],[1314.1,91.5],[1320.2,97.5],[1321,91.6],[1319.7,82],[1322.9,81.6],[1325.8,88.3],[1328.6,93],[1329.3,89.8],[1332.6,88.6],[1334.1,93.5],[1337.8,96.6],[1339,101.4],[1344.1,103],[1346.7,107.9],[1344.7,113.9],[1340.8,115.9],[1336.2,115],[1334.2,119],[1334.8,126.3],[1335.8,132.6],[1334,134.8],[1328.6,129.8],[1322.4,126.1],[1318.9,131.8],[1311.9,140.2],[1306.8,146.4],[1304.2,153.8],[1301.5,166.4],[1295.2,177],[1287.7,182],[1287,188],[1240,197],[1228,197]],
  [[1309.7,144.5],[1312.6,148.3],[1313.6,160],[1314.7,169.4],[1321.5,176.7],[1324.7,184.1],[1326.2,192.3],[1335,192.3],[1344.5,195],[1355.2,201.8],[1362,209.5],[1367.5,220],[1367.6,228.5],[1361,221.5],[1344,204],[1320,192],[1313.8,183.3],[1309,172.7],[1305.3,160],[1304.2,152.6]]];
const AIR={lamp:{hue:[1,.24,.004],fade:[[.034,10],[.018,28],[.0010,60]]},orb:{hue:[0,.010,1],fade:[[.0035,8],[.0055,26],[.0002,60]]}};      // read from main-menu.png
function airGlow(o){
  const h=TOP,R=rnd(1701),fall=l=>Float32Array.from({length:Wb},(_,d)=>l.fade.reduce((s,[k,r])=>s+k*Math.exp(-d/r),0)*(1-sst(25,190,d))**2),lamp=fall(AIR.lamp),orb=fall(AIR.orb);
  const toDome=(x,y)=>{let m=1e9,out=false;for(let i=0;i<DOME.length;i++){const [a,b]=DOME[i],[c,d]=DOME[(i+1)%DOME.length],u=c-a,v=d-b,t=clamp(((x-a)*u+(y-b)*v)/(u*u+v*v),0,1);
    m=Math.min(m,(x-a-t*u)**2+(y-b-t*v)**2);if(u*(y-b)-v*(x-a)<0)out=true;}return out?Math.sqrt(m):0;};
  const at=(f,d)=>{const i=Math.min(Wb-2,d|0);return Math.max(0,f[i]+(f[i+1]-f[i])*(d-i));};
  // the things stay painted: those with an outline, and all that is brighter than the air
  const c=mk(Wb,h),t=c.getContext("2d",{willReadFrequently:true});t.filter="blur(.6px)";t.translate(MX,0);
  fill(t,["lamp","machine","stand","skull"]);for(const q of [DOME,CAP,HOLDER,...DRAGON]){shape(t,q);t.fill();if(q===DOME){t.lineWidth=2;t.stroke();}}
  t.beginPath();t.ellipse(BALL.x,BALL.y,BALL.a,BALL.b,0,0,7);t.fill();
  t.filter="blur(9px)";t.globalAlpha=.6;shape(t,COILS);t.fill();             // one sees through the coils, their wires are brighter than the air
  const body=t.getImageData(0,0,Wb,h).data,own=art.getContext("2d").getImageData(0,0,WIDE,h).data,G=new Float32Array(Wb*h*3),a=new Float32Array(Wb*h);
  for(let y=0;y<h;y++)for(let X=0;X<Wb;X++){const i=y*Wb+X,l=at(lamp,toDome(X-MX,y)),p=X-MX-BALL.x,q=y-BALL.y,b=at(orb,Math.max(0,Math.hypot(p,q)*(1-1/(Math.hypot(p/BALL.a,q/BALL.b)||1))));let e=0;
    for(let q=0;q<3;q++){const v=G[i*3+q]=l*AIR.lamp.hue[q]+b*AIR.orb.hue[q];e+=LIN[o[i*4+q]]-1.7*v;}
    if(X-MX<282||X-MX>513&&(X-MX<1164||y<345))e=0;                                             // around the lamp and the orb, and where the board stood in the picture, there is only air beside the outlines
    a[i]=Math.max(body[i*4+3]/255,sst(.0006,.002,e));}
  // dark folds inside of a thing belong to it
  const far=(m,sign)=>{const n=new Float32Array(m.length),k=3;for(const [p,q] of [[m,1],[n,Wb]]){const s=p.slice();for(let i=k*q;i<s.length-k*q;i++){let v=s[i];for(let j=-k;j<=k;j++)v=Math.max(v*sign,s[i+j*q]*sign)*sign;n[i]=v;}}return n;};
  const full=far(far(a.map(v=>v>.5?1:0),1),-1);
  for(let i=0;i<Wb*h;i++){const f=Math.max(a[i],full[i]),X=i%Wb-MX+SIDE,edge=X>=0&&X<WIDE?own[(i/Wb|0)*WIDE+X<<2|3]/255:1,b=1-f*edge;if(b>0)for(let q=0;q<3;q++)o[i*4+q]=Math.floor(o[i*4+q]*f+255*Math.pow(G[i*3+q],1/2.2)*b+R());}      // rounded at random, or a dark glow would show its steps as rings
}
function makeScene(){
  const rows=PH-TOP,c=mk(Wb,PH),x=c.getContext("2d",{willReadFrequently:true});x.fillStyle="#000";x.fillRect(0,0,Wb,PH);
  x.drawImage(dial.clean,MX-SIDE,0);
  const im=x.getImageData(0,0,Wb,PH),o=im.data,A=new Float32Array(Wb*rows),{hue,bin}=wood,{T,G,N,K,Sx,Sz}=makeTable(Wb);
  {const d=cut(Object.keys(OUT),.6).getContext("2d").getImageData(0,TOP,WIDE,rows).data;for(let y=0;y<rows;y++)for(let i=0;i<WIDE;i++)A[y*Wb+i+MX-SIDE]=d[(y*WIDE+i)*4+3]/255;}      // painted things keep their own light
  const E=lightTable(),layer=()=>{const c=mk(Wb,PH),t=c.getContext("2d");const im=t.createImageData(Wb,PH);return {c,t,im,d:im.data};},lampT=layer(),orbT=layer(),shade=layer();
  const {lamp:La,orb:Oa}=LIGHTS,kd=EXPO/Math.PI,w=E.w,seat=l=>{const z=FL/(l.at[1]-YH);return [(l.at[0]+MX-Wb/2)*z/FL,z];},[lx,lz]=seat(La),[ox,oz]=seat(Oa),mirror=reflections(rows),free=contact(rows);
  for(let y=0;y<rows;y++){const j=y>>1,fy=(y&1)/2,far=y<2?.35+.4*y:1,z=FL/(y+TOP-YH+.5);           // the far edge of a table is round, not a knife
    for(let X=0;X<Wb;X++){const i=X>>1,fx=(X&1)/2,a=j*w+i,w0=(1-fx)*(1-fy),w1=fx*(1-fy),w2=(1-fx)*fy,w3=fx*fy,g=m=>m[a]*w0+m[a+1]*w1+m[a+w]*w2+m[a+w+1]*w3;
      const t=T[y*Wb+X],q=bin(t),b=q|0,f=q-b,open=free[y*Wb+X]*g(E.belly),gl=G[y*Wb+X]*EXPO*open,ao=g(E.ao),Ao=g(E.Ao),J=y*Wb+X,px=(X+.5-Wb/2)*z/FL,bare=K[J];
      const rl=clamp(1-(Sx[J]*(lx-px)+Sz[J]*(lz-z))/1.4,.3,1.8)*open,ro=clamp(1-(Sx[J]*(ox-px)+Sz[J]*(oz-z))/1.05,.15,2.2)*open;          // what leans towards a light is brighter
      const ld=g(E.ld)*La.I*ao**.5*rl,ls=g(E.ls)*La.I*La.gloss*gl*rl,od=g(E.od)*Oa.I*ao**.5*ro,os=g(E.os)*Oa.I*Oa.gloss*gl*ro,rm=g(E.room)*ROOM.I*open*ao;
      const Ld=g(E.Ld)*La.I*Ao**.5*rl,Ls=g(E.Ls)*La.I*La.gloss*gl*rl,Od=g(E.Od)*Oa.I*Ao**.5*ro,Os=g(E.Os)*Oa.I*Oa.gloss*gl*ro,Rm=g(E.Room)*ROOM.I*open*Ao;
      const k=((y+TOP)*Wb+X)*4,al=A[y*Wb+X];
      const alb=[0,1,2].map(c=>(ALB[c]*(hue[b*3+c]*(1-f)+hue[b*3+3+c]*f)/wood.h0[c]*(1-bare)+BARE[c]*bare)*t),Y=f=>.2126*f(0)+.7152*f(1)+.0722*f(2);
      const lm=Y(c=>alb[c]*kd*La.hue[c])*ld+Y(c=>La.shine[c])*ls,Lm=Y(c=>alb[c]*kd*La.hue[c])*Ld+Y(c=>La.shine[c])*Ls,room1=Y(c=>alb[c]*kd*ROOM.hue[c]),tone=ramp(TABLE,lm+room1*rm);      // in warm light the table has the colours it is painted with
      for(let c=0;c<3;c++){
        const l=lm*tone[c]*far,r=(alb[c]*od*kd*Oa.hue[c]+os*Oa.shine[c])*far,m=room1*rm*tone[c]*far;
        const n=mirror[c][J]*far*N[J]*open,v=l+r+m+n,V=((Lm+room1*Rm)*tone[c]+alb[c]*Od*Oa.hue[c]*kd+Os*Oa.shine[c])*far+n;
        o[k+c]=enc(v*(1-al)+LIN[o[k+c]]*al);
        lampT.d[k+c]=enc(l);orbT.d[k+c]=enc(r);shade.d[k+c]=enc((V+1e-7)/(v+1e-7)*(1-al)+al);
      }
      o[k+3]=shade.d[k+3]=255;lampT.d[k+3]=orbT.d[k+3]=255*(1-al);
    }}
  airGlow(o);
  x.putImageData(im,0,0);for(const l of [lampT,orbT,shade])l.t.putImageData(l.im,0,0);
  return {c,lampT:lampT.c,orbT:orbT.c,shade:shade.c};
}

/* ---------- the watch: a clean dial under the painted rim, in the painted light ---------- */
const W0={x:244.2,y:840.5,a:78.2,b:22.7,rot:-.047,k:.045,xii:12*Math.PI/180};      // the drawing on the dial
const GLASS={a:84,b:24.4},LIP={up:2.2,a:86.2,b:25.6,t:1.55};     // the glass over it lies sunk in the case, the round edge of the case stands up around it
const WA=W0.a*Math.sqrt(1-W0.k*W0.k),WB=W0.b*(1-W0.k*W0.k),WY=-W0.b*W0.k; // circle seen in perspective
function onDial(ang,r,lift=0){   // a point of the dial (clock angle, radius) on the picture
  const t=ang+W0.xii,u=Math.sin(t)*r,v=Math.cos(t)*r,w=1+W0.k*v,X=WA*u/w,Y=WY-WB*v/w-lift,c=Math.cos(W0.rot),s=Math.sin(W0.rot);
  return [W0.x+X*c-Y*s,W0.y+X*s+Y*c];
}
function makeDial(){
  const Z=4,w=184,h=62,x0=152,y0=809,d=art.getContext("2d").getImageData(0,0,WIDE,PH).data;
  const inside=(x,y,e=GLASS)=>{const c=Math.cos(W0.rot),s=Math.sin(W0.rot),X=(x-W0.x)*c+(y-W0.y)*s,Y=-(x-W0.x)*s+(y-W0.y)*c;return [X,Y,Math.hypot(X/e.a,Y/e.b)];};
  // light on the enamel: take the painted dial, close the ink lines, blur
  let L=[0,1,2].map(q=>{const a=new Float32Array(w*h);for(let y=0;y<h;y++)for(let x=0;x<w;x++)a[y*w+x]=inside(x+x0+.5,y+y0+.5)[2]<.93?LIN[d[((y+y0)*WIDE+x+x0+SIDE)*4+q]]:0;return a;});
  const M=Float32Array.from({length:w*h},(_,i)=>inside(i%w+x0+.5,(i/w|0)+y0+.5)[2]<.93?1:0);
  const morph=(a,rx,ry,mx)=>{const o=new Float32Array(a.length);for(let y=0;y<h;y++)for(let x=0;x<w;x++){if(!M[y*w+x])continue;let v=mx?0:9;
    for(let j=-ry;j<=ry;j++)for(let i=-rx;i<=rx;i++){const X=x+i,Y=y+j;if(X<0||Y<0||X>=w||Y>=h||!M[Y*w+X]||(i*i)/(rx*rx)+(j*j)/(ry*ry)>1.01)continue;const q=a[Y*w+X];v=mx?Math.max(v,q):Math.min(v,q);}o[y*w+x]=v;}return o;};
  const n=gaussCols(gaussRows(M,w,h,2.2),w,h,6);
  L=L.map(a=>{const b=gaussCols(gaussRows(morph(morph(a,6,3,true),6,3,false),w,h,2.2),w,h,6);return b.map((v,i)=>v/Math.max(n[i],1e-3));});
  // the drawing on the enamel, flat, already squeezed to the height it is seen at
  const A=mk(2*WA*Z,2*W0.b*Z),t=A.getContext("2d");
  t.fillStyle="#fff";t.fillRect(0,0,A.width,A.height);t.filter="blur(.9px)";
  t.setTransform(WA*Z,0,0,A.height/2,A.width/2,A.height/2);t.rotate(W0.xii);
  const ring=(r,l,c)=>{t.strokeStyle=c;t.lineWidth=l;t.beginPath();t.arc(0,0,r,0,7);t.stroke();};
  ring(.955,.012,"#6d5c50");ring(.885,.010,"#6d5c50");ring(.5,.010,"#a99683");
  for(let i=0;i<60;i++){t.save();t.rotate(i*Math.PI/30);t.fillStyle="#2a2019";const f=i%5?.008:.013;t.fillRect(-f,-.955,2*f,.07);t.restore();}
  t.fillStyle="#241a14";t.textAlign="center";t.textBaseline="middle";t.font="700 .3px Georgia";
  const flat=(txt,i)=>{t.save();t.rotate(i*Math.PI/6);t.translate(0,-.7);t.scale(.0082*(txt.length>3?.62:txt.length>2?.7:.82),.0100);t.font="700 27px Georgia";t.fillText(txt,0,0);t.restore();};
  ["XII","I","II","III","IIII","V","","VII","VIII","IX","X","XI"].forEach((s,i)=>s&&flat(s,i));
  t.save();t.translate(0,.56);t.fillStyle="#f3ece4";t.beginPath();t.arc(0,0,.3,0,7);t.fill();{const f=t.createLinearGradient(-.2,-.25,.2,.25);f.addColorStop(0,"rgba(50,30,20,.75)");f.addColorStop(.5,"rgba(120,95,80,.35)");f.addColorStop(1,"#fff");ring(.29,.035,f);}ring(.31,.010,"#8d7866");      // it lies a little deeper
  for(let i=0;i<12;i++){t.save();t.rotate(i*Math.PI/6);t.fillStyle="#2a2019";t.fillRect(-.012,-.29,.024,.08);t.restore();}t.restore();
  const ad=t.getImageData(0,0,A.width,A.height).data;
  // put it on the picture: perspective, painted light, thin shadow of the rim
  const O=mk(w*Z,h*Z),ot=O.getContext("2d"),im=ot.createImageData(w*Z,h*Z);
  const samp=(a,X,Y)=>{X=clamp(X,0,w-1.01);Y=clamp(Y,0,h-1.01);const i=X|0,j=Y|0,f=X-i,e=Y-j,k=j*w+i;return (a[k]*(1-f)+a[k+1]*f)*(1-e)+(a[k+w]*(1-f)+a[k+w+1]*f)*e;};
  for(let j=0;j<h*Z;j++)for(let i=0;i<w*Z;i++){
    const X=x0+(i+.5)/Z,Y=y0+(j+.5)/Z,k=(j*w*Z+i)*4,[u0,v0,r]=inside(X,Y),[p,q0,rr]=inside(X,Y+LIP.up,LIP),gx=p/LIP.a**2,gy=q0/LIP.b**2,gl=Math.hypot(gx,gy)/rr||1e-6,s=(rr-1)/gl;
    if(s>LIP.t+2)continue;
    const nx=gx/rr/gl,ny=gy/rr/gl,V=[0,0,0];let al=1;                // away from the middle of the dial
    if(s>-LIP.t){const e=clamp(s/LIP.t,-1,1),z=Math.sqrt(Math.max(.02,1-e*e));lit(nx*e/z,ny*e/z,KL,.95,.325,.060,.34,0,1,out);for(let c=0;c<3;c++)V[c]=out[c]*(.95+.5*noise(X*.09+5,Y*.12));al=sst(LIP.t+.3,LIP.t-.3,s);
      if(s>LIP.t){V.fill(.004);al=Math.max(al,.55*sst(LIP.t+2,LIP.t,s));}}
    else if(r>=1){const down=clamp((-LIP.t-s)/2,0,1),face=.35+.65*clamp(nx*.9+.15,0,1);for(let c=0;c<3;c++)V[c]=[.42,.17,.030][c]*face*(.30+.55*down)*(1-.75*sst(.75,1,down));}      // its inner side goes down to the glass
    else{const yy=v0-WY,v=-yy/(WB+W0.k*yy),u=u0*(1+W0.k*v)/WA,ai=(clamp(Math.round((v*-.5+.5)*A.height),0,A.height-1)*A.width+clamp(Math.round((u*.5+.5)*A.width),0,A.width-1))*4;
      const edge=(1-r)*GLASS.b,up=clamp(-v0/GLASS.b*.75-u0/GLASS.a*.45+.30,0,1),low=clamp(v0/GLASS.b,0,1),ao=(1-(.72*up+.10)*Math.exp(-Math.max(0,edge)/2)-.30*up*Math.exp(-edge/7))*(1-.5*low*Math.exp((s+LIP.t)/1.3))*(.93+.12*noise(X*.13,Y*.3));
      for(let c=0;c<3;c++)V[c]=samp(L[c],X-x0-.5,Y-y0-.5)*LIN[ad[ai+c]]*ao;}
    for(let c=0;c<3;c++)im.data[k+c]=enc(V[c]);im.data[k+3]=255*al;
  }
  ot.putImageData(im,0,0);
  const clean=mk(WIDE,PH),fx=clean.getContext("2d");fx.drawImage(art,0,0);fx.imageSmoothingQuality="high";fx.drawImage(O,x0+SIDE,y0,w,h);
  // the glass: it mirrors the lamp that stands behind it, bent along the edge, and very little else
  const gc=mk(w*Z,h*Z),gt=gc.getContext("2d"),gi=gt.createImageData(w*Z,h*Z);
  for(let j=0;j<h*Z;j++)for(let i=0;i<w*Z;i++){const X=x0+(i+.5)/Z,Y=y0+(j+.5)/Z,k=(j*w*Z+i)*4,[u0,v0,r]=inside(X,Y),rr=inside(X,Y+LIP.up,LIP)[2];if(r>1||rr>1-LIP.t/LIP.b)continue;
    const U=u0/GLASS.a,V=v0/GLASS.b,at=Math.atan2(V,U),turn=Math.abs(Math.atan2(Math.sin(at+2.55),Math.cos(at+2.55))),band=(a,b,r0,r1,e)=>sst(r0-e,r0,r)*sst(r1+.015,r1-.015,r)*sst(b,a,turn);
    const lamp=band(.10,.72,.775,.885,.035)*(.75+.5*noise(X*.35+3,Y*.9)),soft=sst(1.15,.1,Math.hypot(U+.55,(V+.42)*.9))*.13,back=sst(.93,.945,r)*sst(.975,.96,r)*(.10+.45*sst(.6,1,Math.cos(at+2.55))+.35*sst(.75,1,-Math.cos(at+2.55)));
    const a=clamp(.60*lamp+soft+back,0,.85);gi.data[k]=255;gi.data[k+1]=218;gi.data[k+2]=168;gi.data[k+3]=255*a;}
  gt.putImageData(gi,0,0);
  return {clean,O,glass:gc,x0,y0,w,h};
}

/* ---------- the clockwork: four wheels, one train ---------- */
function opening(c){             // the window in the case, everything in front of it stays painted
  shape(c,[[321,492],[343.5,491.3],[351.5,494.8],[457.3,493.2],[458.5,489.3],[478.7,489.3],[479,619],[455.6,620],[453.6,615],[354,620.5],[352.2,628],[350,628.3],[345,628.6],[322,629.4],[320.4,600]]);
}
// N teeth, m tooth size; two wheels mesh only if m is the same and the distance is m(N1+N2)/2
const MF=2.904,MB=2.56,MD=2.3;
const WH={
  small:{N:20,m:MF,x:364.6,y:520,kind:"cup"},
  big:{N:32,m:MF,x:363.4,y:595.5,kind:"disc"},
  ring:{N:38,m:MB,x:398,y:542.4,kind:"spokes"},
  side:{N:40,m:MB,x:497.8,y:539.6,kind:"spokes",dim:.55},
  // deep in the case, where hardly any light gets: a pinion on the axle of the ring wheel drives two more
  axle:{N:14,m:MD,x:398,y:542.4,kind:"plain"},deepA:{N:36,m:MD,x:436,y:499,kind:"spokes"},deepB:{N:30,m:MD,x:352,y:564,kind:"spokes"}};
const DEPTH={front:5,back:14,deep:30};      // how far behind the window they turn
const PINION=13;                 // sits behind the big wheel on its axle and is driven by the ring wheel
{const s=WH.small,b=WH.big,d=Math.hypot(b.x-s.x,b.y-s.y),k=MF*52/2/d;s.x=b.x+(s.x-b.x)*k;s.y=b.y+(s.y-b.y)*k;
 const r=WH.ring,p=WH.side,e=Math.hypot(p.x-r.x,p.y-r.y),q=MB*78/2/e;p.x=r.x+(p.x-r.x)*q;p.y=r.y+(p.y-r.y)*q;
 for(const d of [WH.deepA,WH.deepB]){const f=MD*(WH.axle.N+d.N)/2/Math.hypot(d.x-r.x,d.y-r.y);d.x=r.x+(d.x-r.x)*f;d.y=r.y+(d.y-r.y)*f;}}
const TW=Math.PI*2;
const meshed=(a,b,ta)=>{const f=Math.atan2(b.y-a.y,b.x-a.x);return f+Math.PI-Math.PI/b.N+a.N/b.N*(f-ta);};
function angles(t){              // the ring wheel drives; one turn of the smallest wheel takes 90 s
  const r=t*TW/(90*(38/PINION)*(32/20));
  const big=-r*38/PINION+.31;
  return {ring:r,side:meshed(WH.ring,WH.side,r),big,small:meshed(WH.big,WH.small,big),axle:r,deepA:meshed(WH.axle,WH.deepA,r),deepB:meshed(WH.axle,WH.deepB,r)};
}
const noise=(()=>{const R=rnd(5),p=Float32Array.from({length:4096},()=>R());const v=(x,y)=>{const i=Math.floor(x),j=Math.floor(y),f=x-i,e=y-j,a=f*f*(3-2*f),b=e*e*(3-2*e),q=(i,j)=>p[((i&63)+(j&63)*64)];
  return (q(i,j)*(1-a)+q(i+1,j)*a)*(1-b)+(q(i,j+1)*(1-a)+q(i+1,j+1)*a)*b;};return (x,y)=>.55*v(x,y)+.3*v(x*2.1+7,y*2.1+3)+.15*v(x*4.3+1,y*4.3+9);})();
const Q=5;                       // points of the wheel drawing per picture pixel
const BRONZE=[.60,.262,.082],GRIME=[.030,.020,.012];
function makeWheel(w){           // cut out of old plate, turned on a lathe; dirt sits in the corners, the teeth are rubbed bright
  const rp=w.m*w.N/2,tip=rp+w.m*.92,root=rp-w.m*1.1,R=Math.ceil(tip+2),n=2*R*Q,H=new Float32Array(n*n),tx=new Float32Array(n*n*7);
  const spokes=w.kind==="spokes",rim=spokes?root-6.4:0,hub=8,plate=35,groove=38.4,mark=w.kind==="disc"&&engraving();
  for(let j=0;j<n;j++)for(let i=0;i<n;i++){
    const x=(i+.5)/Q-R,y=(j+.5)/Q-R,r=Math.hypot(x,y),a=Math.atan2(y,x);
    let p=a*w.N/TW;p=Math.abs(p-Math.round(p));
    const half=.188+(rp-r)/w.m*.100;                         // a tooth is wider at the root
    const side=(half-p)*TW*r/w.N,out=Math.min(tip-r,side);
    let d=Math.max(root-r,out);if(root-r<0&&out<0)d=out;
    if(spokes){let web=1e9;for(let s=0;s<5;s++){const b=s*TW/5,c=Math.cos(b),q=Math.sin(b),al=x*c+y*q;if(al>0)web=Math.min(web,Math.abs(-x*q+y*c)-1.5-.02*r);}d=Math.min(d,Math.max(r-rim,-web,hub-r));}
    let h=1.1*sst(0,1.7,d),own=BRONZE,dirt=0,m=1;
    if(spokes&&r>rim-.3&&r<root)h+=.45*sst(rim,rim+1,r)*sst(root+.4,root-1,r);
    const spots=noise(x*.17+40+w.N,y*.17+11),fine=noise(x*1.7+w.N,y*1.7+5),turn=noise(r*2.3,w.N+3),edge=Math.max(sst(1.5,.3,d),sst(root-.5,tip,r)*.55);
    if(mark&&r<groove+.6){                                   // the engraved plate in the middle, a dark groove around it
      const pit=sst(plate-.3,plate+.3,r)*sst(groove+.5,groove-.3,r);h+=.8*Math.sqrt(1-Math.min(1,r/plate)**2*.9)-2*pit;
      if(r<plate){m=1.25*mark(x,y);own=[.52,.325,.185];}dirt=pit;
    }else dirt=clamp(.9*sst(.52,.76,spots)*(1-edge)-.35*fine+.10,0,.8);
    H[j*n+i]=h+.03*turn+.05*fine+.10*spots;const k=(j*n+i)*7;
    m*=(.70+.34*edge+.20*(turn-.5)+.25*(fine-.5))*(mark&&r>groove||w.kind==="cup"?.50:1);
    tx[k]=clamp(d*Q*.5+.5,0,1);for(let c=0;c<3;c++)tx[k+3+c]=own[c]*m*(1-dirt)+GRIME[c]*(mark&&r<groove+.6?.1:2.2)*dirt;tx[k+6]=.43+.28*dirt-.10*edge;
  }
  for(let j=1;j<n-1;j++)for(let i=1;i<n-1;i++){const k=(j*n+i)*7;tx[k+1]=-(H[j*n+i+1]-H[j*n+i-1])*Q/2;tx[k+2]=-(H[j*n+n+i]-H[j*n-n+i])*Q/2;}
  return Object.assign(w,{R,n,tx});
}
const PLATE=[361,595.5];         // the middle of the engraved plate in main-menu.png
function engraving(){            // its drawing with the painted light taken out; the case hides the lower part, there the opposite half stands in
  const n=84,x0=PLATE[0]-n/2+SIDE,y0=PLATE[1]-n/2,d=caseArt.getContext("2d").getImageData(x0,y0,n,n).data,Y=new Float32Array(n*n),W=new Float32Array(n*n),mark=new Float32Array(n*n);
  for(let j=0;j<n;j++)for(let i=0;i<n;i++){const X=i+.5-n/2,Z=j+.5-n/2,r=Math.hypot(X,Z),k=(j*n+i)*4;if(r<35&&Math.hypot(X-6.2,Z+.2)>16&&Z<19-X*.05){W[j*n+i]=1;Y[j*n+i]=.2126*LIN[d[k]]+.7152*LIN[d[k+1]]+.0722*LIN[d[k+2]];}}
  const bl=a=>gaussCols(gaussRows(a,n,n,6),n,n,6),b=bl(Y),wb=bl(W);
  for(let i=0;i<n*n;i++)mark[i]=W[i]?clamp((Y[i]*wb[i]/b[i])**1.35,.15,2.6):0;
  for(let i=0;i<n*n;i++)if(!W[i])mark[i]=W[n*n-1-i]?mark[n*n-1-i]:1;
  return (x,y)=>{const u=x+n/2-.5,v=y+n/2-.5,i=u|0,j=v|0,f=u-i,e=v-j,k=j*n+i;return (mark[k]*(1-f)+mark[k+1]*f)*(1-e)+(mark[k+n]*(1-f)+mark[k+n+1]*f)*e;};
}
// what metal of this colour and roughness sends to the eye: the lamp itself, its shade as a wide soft light above on the left,
// a little from the table below; dull is the part that scatters like rust or dirt
const KL=(()=>{const v=[-.36,-.74,.57],l=Math.hypot(...v);return v.map(c=>c/l)})(),GLOWS=[1.32,.935,.58];
function lit(nx,ny,l,r,gc,b,rough,dull,shade,out){
  const z=1/Math.sqrt(nx*nx+ny*ny+1),x=nx*z,y=ny*z,nl=Math.max(0,x*l[0]+y*l[1]+z*l[2]),nh=Math.max(0,(x*l[0]+y*l[1]+z*(l[2]+1))/Math.sqrt(2+2*l[2]));
  const a=rough*rough,q=nh*nh*(a*a-1)+1,sp=Math.min(1.6,a*a/(4*q*q))*nl,rx=2*z*x,ry=2*z*y;
  const sky=.045+.62*sst(-.15,1,-ry*.8-rx*.5)+.13*sst(.15,.95,ry),v=(1-dull)*(sp*2.1*shade+sky*(.35+.65*shade))+(.10+1.3*dull)*nl*shade+.10*dull;
  out[0]=r*v*GLOWS[0];out[1]=gc*v*GLOWS[1];out[2]=b*v*GLOWS[2];
}
const GB={x:319,y:488,w:162,h:142,Z:4};
let gBack,gFront,gDeep,gCv,hubs,caseArt,winMask;
function wheelsInit(){
  for(const k in WH)makeWheel(WH[k]);
  const w=GB.w*GB.Z,h=GB.h*GB.Z;gBack=mk(w,h);gFront=mk(w,h);gDeep=mk(w,h);gCv=mk(w,h);
  {const c=mk(w,h),t=c.getContext("2d");t.setTransform(GB.Z,0,0,GB.Z,-GB.x*GB.Z,-GB.y*GB.Z);opening(t);t.lineWidth=2;t.fill();t.stroke();const m=t.getImageData(0,0,w,h).data;winMask=Uint8Array.from({length:w*h},(_,i)=>m[i*4+3]>0?1:0);}
  // the lamp shines in from above on the left: the deeper a wheel sits, the more of it lies in the shadow of the case
  for(const [c,D,tone] of [[gBack,DEPTH.back,.56],[gFront,DEPTH.front,.88],[gDeep,DEPTH.deep,.045]]){c.tone=tone;c.t=c.getContext("2d");c.im=c.t.createImageData(w,h);
    const e=mk(w,h),t=e.getContext("2d");t.setTransform(GB.Z,0,0,GB.Z,-GB.x*GB.Z,-GB.y*GB.Z);t.filter="blur("+.42*D*GB.Z+"px)";t.translate(.45*D,.85*D);opening(t);t.fill();const m=t.getImageData(0,0,w,h).data;c.light=Float32Array.from({length:w*h},(_,i)=>.10+.90*m[i*4+3]/255);}
  // round smooth middle parts look the same at any angle: they stay the painted ones
  const spot=(X,Y,r,w)=>{const Z=8,n=Math.ceil(r+2)*2,c=mk(n*Z,n*Z),t=c.getContext("2d");t.imageSmoothingQuality="high";t.setTransform(Z,0,0,Z,n/2*Z,n/2*Z);
    t.filter="blur("+.3*Z+"px)";t.beginPath();t.arc(0,0,r,0,7);t.fill();t.filter="none";t.globalCompositeOperation="source-in";t.drawImage(caseArt,-X-SIDE,-Y);return {c,x:w.x-n/2,y:w.y-n/2,s:n,r};};
  hubs={small:spot(364.6,520,23.2,WH.small),big:spot(367.2,595.3,14,WH.big),ring:spot(398,542.5,12,WH.ring)};
}
function emptyWindow(){          // where wheels turn the window is black and deep; the small dim parts at the right stay the painted ones
  const e=mk(WIDE,PH),y=e.getContext("2d");y.translate(SIDE,0);y.save();opening(y);y.clip();y.filter="blur(1px)";y.fillStyle="#010000";
  for(const [X,Y,r] of [[398,542.5,54],[364.6,520,35],[361,595.5,53]]){y.beginPath();y.arc(X,Y,r,0,7);y.fill();}
  shape(y,[[448,484],[484,484],[484,600],[474,597],[468,583],[461,573],[448,566]]);y.fill();
  y.filter="none";y.globalCompositeOperation="destination-over";y.fillStyle="rgba(0,0,0,.35)";y.fillRect(300,480,200,170);y.restore();
  const x=art.getContext("2d");x.save();x.resetTransform();x.drawImage(e,0,0);x.restore();
}
const smp=new Float32Array(7);
function sample(w,c,s,X,Y,full){ // picture point → turned wheel drawing
  const dx=X-w.x,dy=Y-w.y,u=(dx*c+dy*s+w.R)*Q-.5,v=(-dx*s+dy*c+w.R)*Q-.5;
  if(u<1||v<1||u>=w.n-2||v>=w.n-2)return 0;
  const i=u|0,j=v|0,f=u-i,e=v-j,a=(1-f)*(1-e),b=f*(1-e),d=(1-f)*e,q=f*e,k=(j*w.n+i)*7,z=w.n*7,t=w.tx;
  const al=t[k]*a+t[k+7]*b+t[k+z]*d+t[k+z+7]*q;
  if(full&&al>.004)for(let m=1;m<7;m++)smp[m]=t[k+m]*a+t[k+7+m]*b+t[k+z+m]*d+t[k+z+7+m]*q;
  return al;
}
const out=[0,0,0],SOFT=[[3,5.6],[1.6,8.2],[5.6,6.2],[4,8.4],[4.6,11.4],[7.2,9]];      // the shadow of the front wheels on those behind: moved and softened by the distance
function plane(cvs,list,ang,over){
  const {x,y,w,h,Z}=GB,d=cvs.im.data,W=w*Z,hid=over&&gFront.im.data,tone=cvs.tone;d.fill(0);
  for(const key of list){const q=WH[key],c=Math.cos(ang[key]),s=Math.sin(ang[key]),R=q.R+4;
    const i0=Math.max(0,Math.floor((q.x-R-x)*Z)),i1=Math.min(W,Math.ceil((q.x+R-x)*Z)),j0=Math.max(0,Math.floor((q.y-R-y)*Z)),j1=Math.min(h*Z,Math.ceil((q.y+R-y)*Z));
    for(let j=j0;j<j1;j++)for(let i=i0;i<i1;i++){
      const n=j*W+i,k=n*4;if(!winMask[n]||hid&&hid[k+3]>251)continue;
      const X=x+(i+.5)/Z,Y=y+(j+.5)/Z,al=sample(q,c,s,X,Y,true);
      let wall=0,deep=0;if(al<.99&&!cvs.flat)for(let u=1;u<4;u++){const v=sample(q,c,s,X+.6*u,Y+.38*u,false);if(v>wall){if(!deep)deep=u;wall=v;}}      // the plate is thick: we see the sides of it that look to the left and up, to the lamp
      const all=al+(1-al)*wall;if(all<=.004)continue;
      let sd=1;if(over)for(const o of over){const p=WH[o[0]];for(const [a,b] of SOFT)sd-=.16*sample(p,o[1],o[2],X-a,Y-b,false);}
      sd=Math.max(.06,sd)*cvs.light[n];const f0=tone*(q.dim||1),was=d[k+3]/255,V=[0,0,0];
      if(al>.004){const nx=smp[1]*c-smp[2]*s,ny=smp[1]*s+smp[2]*c;     // the relief turns, the light does not
        lit(nx,ny,KL,smp[3],smp[4],smp[5],smp[6],0,sd,out);
        // metal turned on a lathe: two bright fans that stay in place while the wheel turns
        const rx=X-q.x,ry=Y-q.y,rr=Math.hypot(rx,ry)||1,fan=Math.pow((rx*KL[0]+ry*KL[1])/rr/.823,2),f=(.70+1.05*fan*fan)*(1.25-.0036*(X-324)-.0026*(Y-492))*(.25+.75*sd)*f0;
        const top=1/(1+.9*Math.max(0,out[0]*f-.24));for(let u=0;u<3;u++)V[u]=al*out[u]*f*top*[.92,.74,.56][u];}      // rubbed bronze has no white gleams
      const e=(1-al)*wall*f0*sd*(over?2:1)*[0,.22,.13,.07][deep];for(let u=0;u<3;u++)V[u]+=e*[1,.32,.06][u];
      const a=all+was*(1-all);for(let u=0;u<3;u++)d[k+u]=enc((V[u]+LIN[d[k+u]]*was*(1-all))/a);d[k+3]=255*a;
    }}
  cvs.t.putImageData(cvs.im,0,0);
}
function wheels(t){
  const a=angles(t),{x,y,w,h,Z}=GB,c=gCv.getContext("2d"),ov=["big","small"].map(k=>[k,Math.cos(a[k]),Math.sin(a[k])]);
  plane(gFront,["big","small"],a,null);plane(gBack,["side","ring"],a,ov);plane(gDeep,["deepA","deepB","axle"],a,null);
  c.setTransform(1,0,0,1,0,0);c.globalCompositeOperation="source-over";c.clearRect(0,0,w*Z,h*Z);c.imageSmoothingQuality="high";
  const kn=k=>{const q=hubs[k];c.drawImage(q.c,(q.x-x)*Z,(q.y-y)*Z,q.s*Z,q.s*Z);};
  c.drawImage(gBack,0,0);kn("ring");c.drawImage(gFront,0,0);kn("big");kn("small");
  // the wheels sit deep in the case: its edges keep the light off them
  c.setTransform(Z,0,0,Z,-x*Z,-y*Z);c.globalCompositeOperation="source-atop";c.filter="blur("+3.2*Z+"px)";c.strokeStyle="rgba(0,0,0,.85)";c.lineWidth=8.5;c.save();c.translate(1,2.2);opening(c);c.stroke();c.restore();c.filter="none";c.setTransform(1,0,0,1,0,0);
  c.globalCompositeOperation="destination-in";c.setTransform(Z,0,0,Z,-x*Z,-y*Z);c.filter="blur(.7px)";opening(c);c.fillStyle="#000";c.fill();c.filter="none";
  const q=gDeep.t;q.save();q.globalCompositeOperation="destination-in";q.setTransform(Z,0,0,Z,-x*Z,-y*Z);q.filter="blur(.7px)";opening(q);q.fill();q.restore();
}

/* ---------- the hands of the watch ---------- */
function hands(d){
  const m=d.getMinutes()+d.getSeconds()/60,h=d.getHours()%12+m/60;
  const sec=d.getSeconds()+Math.floor(d.getMilliseconds()/200)/5;   // five small beats a second, like a real lever watch
  const path=(ang,pts,lift,dx=0,dy=0)=>{g.beginPath();pts.forEach(([s,r],i)=>{const a=Math.atan2(s,r),q=Math.hypot(s,r),[x,y]=onDial(ang+a,q,lift);i?g.lineTo(x+dx,y+dy):g.moveTo(x+dx,y+dy);});g.closePath();};
  const spade=(L,w)=>[[-w*.7,-.13],[-w,0],[-w*.62,L*.62],[-w*2.1,L*.72],[-w*1.5,L*.8],[0,L],[w*1.5,L*.8],[w*2.1,L*.72],[w*.62,L*.62],[w,0],[w*.7,-.13]];
  const bat=(L,w)=>[[-w*.8,-.16],[-w,0],[-w*.75,L*.75],[0,L],[w*.75,L*.75],[w,0],[w*.8,-.16]];
  const set=[[h*Math.PI/6,spade(.5,.036),.7],[m*Math.PI/30,bat(.86,.03),1.1]];
  g.save();g.beginPath();g.ellipse(W0.x,W0.y-.4,GLASS.a-3,GLASS.b-2.6,W0.rot,0,7);g.clip();
  // the small seconds dial
  const c=onDial(Math.PI,.56),s0=sec*Math.PI/30,tip=onDialAt(.56,s0,.25),tail=onDialAt(.56,s0+Math.PI,.09);
  g.strokeStyle="rgba(23,17,14,.9)";g.lineWidth=.75;g.lineCap="round";g.beginPath();g.moveTo(...tail);g.lineTo(...tip);g.stroke();
  g.fillStyle="#17110e";g.beginPath();g.ellipse(c[0],c[1],1.1,.6,0,0,7);g.fill();
  for(const [a,p,l] of set){g.fillStyle="rgba(40,18,8,.34)";path(a,p,0,l*1.1,l*.35);g.fill();}   // shadow falls away from the lamp
  for(const [a,p,l] of set){path(a,p,l);const f=g.createLinearGradient(W0.x-70,0,W0.x+70,0);f.addColorStop(0,"#3a2417");f.addColorStop(.5,"#181420");f.addColorStop(1,"#101019");g.fillStyle=f;g.fill();}
  const o=onDial(0,0,1.2),f=g.createRadialGradient(o[0]-1,o[1]-.8,.2,o[0],o[1],3.4);f.addColorStop(0,"#ffe2a0");f.addColorStop(.6,"#9a6a26");f.addColorStop(1,"#4a2d0c");
  g.fillStyle=f;g.beginPath();g.ellipse(o[0],o[1],3.2,1.5,W0.rot,0,7);g.fill();
  g.restore();
}
function onDialAt(off,ang,r){    // a point of the small dial, which sits at VI
  const x=Math.sin(ang)*r,y=Math.cos(ang)*r-off;return onDial(Math.atan2(x,y),Math.hypot(x,y),.4);
}
