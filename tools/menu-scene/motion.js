/* The moving parts of the table. The light stands still while the wheels turn, so a
 * wheel is stored evenly lit, and the light that falls on it as a picture of its own.
 * The sides of the thick wheels look to the lamp at any angle: the engine draws them. */
const SCALE=2;                   // points of menu-clockwork.png per pixel of the scene
const ATLAS={w:500,h:466,        // the same places as in modern_menu_motion.inc
  side:[0,0,112,112],ring:[114,0,106,106],big:[222,0,104,104],deepA:[328,0,92,92],deepB:[422,0,78,78],
  back:[0,114,162,142],backLight:[164,114,162,142],frontLight:[328,114,162,142],
  front:[0,258,162,142],deepLight:[164,258,162,142],small:[328,258,68,68],axle:[398,258,42,42],cap:[442,258,8,8],mote:[452,258,8,8],
  dial:[0,402,184,62],glass:[186,402,184,62]};
const LIFT=4;                    // the wheels deep in the case are so dark that they are stored this much brighter, and their light darker
const GLOW=3;                    // the glow pictures are this much brighter than what is added at most
const TURNS=96,STEP=4.71;        // moments of the train that the light is learned from; no tooth returns to its place

function layerData(draw){const c=mk(GB.w*SCALE,GB.h*SCALE),t=c.getContext("2d",{willReadFrequently:true});t.imageSmoothingQuality="high";t.setTransform(SCALE,0,0,SCALE,-GB.x*SCALE,-GB.y*SCALE);draw(t);return t.getImageData(0,0,c.width,c.height).data;}
// picture = light at this point × wheel at the point that is there now; both by turns, least squares
function separate(){
  const W=GB.w*SCALE,n=W*GB.h*SCALE,one=mk(W,GB.h*SCALE),pairs={front:["big","small"],back:["side","ring"],deep:["deepA","deepB","axle"]},plate={front:gFront,back:gBack,deep:gDeep},res={};one.flat=true;one.t=one.getContext("2d");one.im=one.t.createImageData(W,GB.h*SCALE);
  const pts=[];for(let i=0;i<n;i++)if(winMask[i])pts.push(i);
  const hub={};for(const k in hubs)hub[k]=layerData(t=>t.drawImage(hubs[k].c,hubs[k].x,hubs[k].y,hubs[k].s,hubs[k].s));
  const seen=Object.fromEntries(Object.values(pairs).flat().map(k=>[k,[]]));
  for(let m=0;m<TURNS;m++){const a=angles(m*STEP),ov=pairs.front.map(k=>[k,Math.cos(a[k]),Math.sin(a[k])]);plane(gFront,pairs.front,a,null);
    for(const side in pairs)for(const k of pairs[side]){one.light=plate[side].light;one.tone=plate[side].tone;plane(one,[k],a,side==="back"?ov:null);const d=one.im.data,h=hub[k],v=new Uint8Array(pts.length*4);
      pts.forEach((p,j)=>{const f=h?h[p*4+3]/255:0;for(let q=0;q<3;q++)v[j*4+q]=d[p*4+q]*(1-f)+(h?h[p*4+q]*f:0);v[j*4+3]=255*(1-(1-d[p*4+3]/255)*(1-f));});seen[k].push([Math.cos(a[k]),Math.sin(a[k]),v]);}}
  for(const side in pairs){
    const light=new Float32Array(n*3).fill(1),wheel={},grid={};
    for(const k of pairs[side]){const s=ATLAS[k][2]*SCALE;grid[k]=s;wheel[k]=new Float32Array(s*s*3);}
    const walk=(k,f)=>{const s=grid[k],w=WH[k];for(const [c,sn,v] of seen[k])for(let j=0;j<pts.length;j++){const al=v[j*4+3];if(al<8)continue;
      const p=pts[j],dx=GB.x+(p%W+.5)/SCALE-w.x,dy=GB.y+((p/W|0)+.5)/SCALE-w.y,u=(dx*c+dy*sn)*SCALE+s/2-.5,z=(-dx*sn+dy*c)*SCALE+s/2-.5,i=Math.floor(u),l=Math.floor(z);
      if(i<0||l<0||i>=s-1||l>=s-1)continue;f(p,l*s+i,u-i,z-l,v,j*4,al/255,s);}};
    for(let round=0;round<6;round++){
      for(const k of pairs[side]){const s=grid[k],up=new Float32Array(s*s*3),dn=new Float32Array(s*s*3);
        walk(k,(p,i,x,y,v,j,al,s)=>{for(const [o,g] of [[i,(1-x)*(1-y)],[i+1,x*(1-y)],[i+s,(1-x)*y],[i+s+1,x*y]])for(let q=0;q<3;q++){const m=light[p*3+q];up[o*3+q]+=g*al*v[j+q]*m;dn[o*3+q]+=g*al*m*m;}});
        for(let i=0;i<up.length;i++)wheel[k][i]=dn[i]>1e-4?up[i]/dn[i]:-1;}
      const up=new Float32Array(n*3),dn=new Float32Array(n*3);
      for(const k of pairs[side])walk(k,(p,i,x,y,v,j,al,s)=>{for(let q=0;q<3;q++){const at=o=>Math.max(0,wheel[k][o*3+q]),a=(at(i)*(1-x)+at(i+1)*x)*(1-y)+(at(i+s)*(1-x)+at(i+s+1)*x)*y;up[p*3+q]+=al*v[j+q]*a;dn[p*3+q]+=al*a*a;}});
      for(let i=0;i<n*3;i++)light[i]=dn[i]>50?up[i]/dn[i]:-1;
    }
    balance(light,wheel,pts,W);res[side]={light,wheel};
  }
  return res;
}
// The product stays the same if a ring of a wheel gets brighter and the light on that ring darker by
// as much. So the light is at most 1 on every ring; the teeth of two wheels meet and share one factor.
function balance(light,wheel,pts,W){
  const keys=Object.keys(wheel),root=k=>WH[k].m*(WH[k].N/2-1.1),ring={},teeth=[[],[],[]],far=(k,p)=>Math.hypot(GB.x+(p%W+.5)/SCALE-WH[k].x,GB.y+((p/W|0)+.5)/SCALE-WH[k].y);
  for(const k of keys)ring[k]=Array.from({length:100},()=>[0,0,0]);
  for(const p of pts){if(light[p*3]<0)continue;const k=keys.find(k=>far(k,p)<root(k)),r=k&&far(k,p);
    for(let q=0;q<3;q++)if(k)for(const b of [-1,0,1])ring[k][Math.max(0,(r*2|0)+b)][q]=Math.max(ring[k][Math.max(0,(r*2|0)+b)][q],light[p*3+q]);else teeth[q].push(light[p*3+q]);}
  const edge=teeth.map(v=>v.sort((a,b)=>a-b)[v.length*.995|0]);
  const factor=(k,r,q)=>{const u=clamp(r*2-.5,0,98),i=u|0,g=ring[k],v=g[i][q]*(1-u+i)+g[i+1][q]*(u-i)||edge[q],t=sst(root(k)-4,root(k)-1,r);return v*(1-t)+edge[q]*t;};
  for(const p of pts){const k=keys.find(k=>far(k,p)<root(k));for(let q=0;q<3;q++)if(light[p*3+q]>=0)light[p*3+q]/=k?factor(k,far(k,p),q):edge[q];}
  for(const k of keys){const a=wheel[k],s=Math.sqrt(a.length/3);for(let i=0;i<s*s;i++){const r=Math.hypot(i%s+.5-s/2,(i/s|0)+.5-s/2)/SCALE;for(let q=0;q<3;q++)if(a[i*3+q]>=0)a[i*3+q]*=r<root(k)?factor(k,r,q):edge[q];}}
}
// carry the known values outwards over the unknown ones (-1), each step nearer to full light
const spread=(a,w,times,rise)=>{
  for(;times--;){const b=a.slice();for(let i=0;i<a.length;i++)if(a[i]<0){let s=0,m=0;for(const o of [-3,3,-3*w,3*w,-3*w-3,-3*w+3,3*w-3,3*w+3])if(a[i+o]>=0){s+=a[i+o];m++;}if(m)b[i]=s/m+(1-s/m)*rise;}a.set(b);}return a;};

function clockwork(){            // everything that moves, in one picture
  const S=SCALE,atlas=mk(ATLAS.w*S,ATLAS.h*S),x=atlas.getContext("2d"),W=GB.w*S,n=W*GB.h*S,{front,back,deep}=separate();
  const put=(name,f)=>{const [X,Y,w,h]=ATLAS[name],im=x.createImageData(w*S,h*S);for(let i=0;i<w*h*S*S;i++){const c=f(i,(i%(w*S)+.5)/S,((i/(w*S)|0)+.5)/S);im.data.set(c,i*4);}x.putImageData(im,X*S,Y*S);};
  // the deep case keeps the light off the edges of the window; the wheels alone get darker there
  const edge=layerData(t=>{t.fillStyle="#fff";t.fillRect(GB.x,GB.y,GB.w,GB.h);t.filter="blur("+3.2*S+"px)";t.strokeStyle="rgba(0,0,0,.85)";t.lineWidth=8.5;t.translate(1,2.2);opening(t);t.stroke();});
  const open=layerData(t=>{t.filter="blur(.7px)";opening(t);t.fill();}),still=layerData(t=>t.drawImage(dial.clean,-SIDE,0));
  // the front light also falls on what shows between the front teeth: the back light allows for it
  const shade=i=>edge[(i/3|0)*4]/255,full=a=>{spread(a,W,16,.2);for(let i=0;i<n*3;i++)if(a[i]<0)a[i]=1;return a;};
  const F=full(front.light.map((v,i)=>v<0?-1:clamp(v*shade(i),.02,1))),B=full(back.light.map((v,i)=>v<0?-1:clamp(v*shade(i)/F[i],.02,1))),D=full(deep.light.map((v,i)=>v<0?-1:clamp(v/LIFT/F[i]/B[i],.02,1)));
  put("frontLight",i=>[255*F[i*3],255*F[i*3+1],255*F[i*3+2],255]);
  put("backLight",i=>[255*B[i*3],255*B[i*3+1],255*B[i*3+2],255]);
  put("deepLight",i=>[255*D[i*3],255*D[i*3+1],255*D[i*3+2],255]);
  put("back",i=>[0,1,2].map(q=>still[i*4+q]/(open[i*4+3]?F[i*3+q]*B[i*3+q]*D[i*3+q]:1)).concat(255));
  put("front",i=>[still[i*4],still[i*4+1],still[i*4+2],255-open[i*4+3]]);
  for(const side of [front,back,deep])for(const k in side.wheel){
    const w=WH[k],s=ATLAS[k][2]*S,c=spread(side.wheel[k],s,4,0).map(v=>side===deep?v*LIFT:v),r=hubs[k]?hubs[k].r-.2:0;
    put(k,(i,X,Y)=>{const dx=X-ATLAS[k][2]/2,dy=Y-ATLAS[k][2]/2;let a=0;for(let j=0;j<9;j++)a+=sample(w,1,0,w.x+dx+(j%3-1)/3/S,w.y+dy+((j/3|0)-1)/3/S)/9;
      a=Math.max(a,r?sst(r+.5,r-.5,Math.hypot(dx,dy)):0);const m=255/Math.max(255,c[i*3],c[i*3+1],c[i*3+2]);return [0,1,2].map(q=>Math.max(0,c[i*3+q]*m)).concat(255*a);});      // a gleam too bright for the picture keeps its colour
  }
  x.setTransform(S,0,0,S,0,0);x.imageSmoothingQuality="high";
  {const [X,Y,w,h]=ATLAS.dial,[a,b]=onDial(Math.PI,.56);x.drawImage(dial.O,X,Y,w,h);x.drawImage(dial.glass,ATLAS.glass[0],ATLAS.glass[1],w,h);x.fillStyle="#17110e";x.beginPath();x.ellipse(X+a-dial.x0,Y+b-dial.y0,1.1,.6,0,0,7);x.fill();}
  {const [X,Y]=ATLAS.cap,f=x.createRadialGradient(X+3,Y+3.2,.2,X+4,Y+4,3.4);f.addColorStop(0,"#ffe2a0");f.addColorStop(.6,"#9a6a26");f.addColorStop(1,"#4a2d0c");x.fillStyle=f;x.beginPath();x.ellipse(X+4,Y+4,3.2,1.5,W0.rot,0,7);x.fill();}
  {const [X,Y]=ATLAS.mote;x.fillStyle="#fff";x.beginPath();x.arc(X+4,Y+4,3,0,7);x.fill();}
  return atlas;
}
// what the lamp and the orb add at the top of their slow swell: their part of the light on every
// point and on the air around them; half size, nothing in it is sharp. The window of the clockwork is
// still empty here and gets nothing, so its depth stays black: the engine lights the wheels themselves
function glows(made){
  const w=WIDTH/2,h=Math.ceil(PH/2),full=made.c.getContext("2d").getImageData(0,0,WIDTH,PH).data,at=new Uint8Array(w*h*4);      // the brightest point under each point of the glow
  for(let j=0;j<h;j++)for(let i=0;i<w;i++)for(let Y=Math.max(0,j*2-1);Y<Math.min(PH,j*2+3);Y++)for(let X=Math.max(0,i*2-1);X<Math.min(WIDTH,i*2+3);X++)for(let q=0;q<3;q++){const o=(j*w+i)*4+q;at[o]=Math.max(at[o],full[(Y*WIDTH+X)*4+q]);}
  // a point takes no more than half of what is left up to full light, in all three colours alike, so the glass keeps its picture
  const R=rnd(1702),glow=(X,Y,reach,table,part)=>{
    const c=mk(w,h),t=c.getContext("2d",{willReadFrequently:true}),k=PH/h;t.fillStyle="#000";t.fillRect(0,0,w,h);
    const im=t.getImageData(0,0,w,h),d=im.data,own=table.getContext("2d").getImageData(0,0,WIDTH,PH).data,v=[0,0,0];
    for(let j=0;j<h;j++)for(let i=0;i<w;i++){const o=(j*w+i)*4;let f=1;v.fill(0);
      for(let n=0;n<4;n++){const x=i*2+(n&1),y=Math.min(PH-1,Math.floor(j*k)+(n>>1)),p=(y*WIDTH+x)*4,a=own[p+3]/255,s=(1-sst(.1,1,Math.hypot(x-X,y-Y)/reach))*(1-a);for(let q=0;q<3;q++)v[q]+=part*(full[p+q]*s+own[p+q]*a)/4;}
      for(let q=0;q<3;q++){const a=v[q],room=(255-at[o+q])/2;if(a>0)f=Math.min(f,room*(1-Math.exp(-a/Math.max(room,.01)))/a);}
      for(let q=0;q<3;q++)d[o+q]=at[o+q]<80?GLOW*Math.floor(v[q]*f+R()):v[q]*f*GLOW;}      // rounded at random in the dark, or it would show its steps as rings
    t.putImageData(im,0,0);return c;};
  return {"menu-lamp.png":glow(MX+174,273,917,made.lampT,.17),
    "menu-orb.png":glow(MX+BALL.x,BALL.y,675,made.orbT,.2)};
}
