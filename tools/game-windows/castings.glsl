#version 300 es
/* Places for worn things: small castings of darkened bronze, let into the wool. Modelled in the round
 * (signed distances), so light, shade and the shadow on the cloth come from the real shape. 1 unit = 1 pixel of the window, y down, z to the eye */
precision highp float; out vec4 C; uniform vec2 R,C0; uniform float S;
const vec3 L=vec3(-.5015,-.5552,.6627);
/* whole numbers only: the same knot gives the same value in every cell, so no stains with a hard edge */
float h1(vec3 p){uvec3 q=uvec3(ivec3(floor(p+.5)))*uvec3(1597334673u,3812015801u,2798796415u);return float(((q.x^q.y^q.z)*1597334673u)>>8)/16777216.;}
float ns(vec3 x){vec3 i=floor(x),f=fract(x);f=f*f*(3.-2.*f);return mix(mix(mix(h1(i),h1(i+vec3(1,0,0)),f.x),mix(h1(i+vec3(0,1,0)),h1(i+vec3(1,1,0)),f.x),f.y),mix(mix(h1(i+vec3(0,0,1)),h1(i+vec3(1,0,1)),f.x),mix(h1(i+vec3(0,1,1)),h1(i+vec3(1,1,1)),f.x),f.y),f.z);}
float fb(vec3 p){float s=0.,a=.5;for(int i=0;i<5;i++){s+=a*ns(p);p=p*2.03+7.1;a*=.5;}return s;}
float smin(float a,float b,float k){float h=max(k-abs(a-b),0.)/k;return min(a,b)-h*h*k*.25;}
float smax(float a,float b,float k){return -smin(-a,-b,k);}
float cap(vec3 p,vec3 a,vec3 b,float r){vec3 q=p-a,d=b-a;return length(q-d*clamp(dot(q,d)/dot(d,d),0.,1.))-r;}
float cone(vec3 p,vec3 a,vec3 b,float r,float s){vec3 q=p-a,d=b-a;float t=clamp(dot(q,d)/dot(d,d),0.,1.);return length(q-d*t)-mix(r,s,t);}
float ell(vec3 p,vec3 r){float k=length(p/r),j=length(p/(r*r));return k*(k-1.)/max(j,1e-4);}
float box(vec3 p,vec3 b,float r){vec3 q=abs(p)-b+r;return length(max(q,0.))+min(max(q.x,max(q.y,q.z)),0.)-r;}
float seg(vec2 p,vec2 a,vec2 b){vec2 q=p-a,d=b-a;return length(q-d*clamp(dot(q,d)/dot(d,d),0.,1.));}
float dome(vec3 p,vec3 c,float r){return length((p-c)*vec3(1,1,1.25))-r;}
mat2 rot(float a){float c=cos(a),s=sin(a);return mat2(c,-s,s,c);}
/* a plate with a rounded edge: outline d (2D distance), top surface h, thickness of the edge k */
float plate(float z,float d,float h,float k){return smax(d,(z-h)*.80,k);}
float poly(vec2 p,vec2 v[24],int n){float d=dot(p-v[0],p-v[0]),s=1.;for(int i=0,j=n-1;i<n;j=i,i++){vec2 e=v[j]-v[i],w=p-v[i],b=w-e*clamp(dot(w,e)/dot(e,e),0.,1.);d=min(d,dot(b,b));bvec3 c=bvec3(p.y>=v[i].y,p.y<v[j].y,e.x*w.y>e.y*w.x);if(all(c)||all(not(c)))s*=-1.;}return s*sqrt(d);}

/* the helm of the game: domed crown, the slit in the shape of a T, open at the bottom */
float helm(vec3 p){vec2 q=vec2(abs(p.x),p.y);float t=(p.y+58.)/118.,w=mix(40.,51.5,smoothstep(.0,1.,t)),u=clamp(q.x/w,0.,1.);
 float top=-59.+q.x*q.x*.0066,bot=57.-q.x*q.x*.0030;
 float side=(q.x-w)*.985,out2=smax(smax(side,top-p.y,9.),p.y-bot,3.);
 float h=33.*sqrt(max(1.-u*u*.985,0.))*mix(.80,1.,smoothstep(-.05,.35,t))+3.4*exp(-q.x*q.x*.035)-2.*smoothstep(.75,1.,t)*(1.-u);
 h-=1.1*fb(vec3(p.xy*.055,3.));float d=plate(p.z,out2,h,5.);
 // band of the crown and the band above the eyes
 float cr=plate(p.z,max(out2-.7,p.y+43.-q.x*q.x*.0040),h+1.7,1.6);d=min(d,cr);
 // the slit
 float eye=smax(abs(p.y+17.+q.x*.05)-(7.6-q.x*.055),q.x-32.,2.),nose=smax(q.x-7.4-.9*smoothstep(0.,60.,p.y),-(p.y+18.),1.),T=smin(eye,nose,5.);
 float rim=plate(p.z,abs(T-2.6)-2.3,h+2.1,2.2);d=min(d,max(rim,p.y-bot));
 d=smax(d,-T,1.2);
 // the back of the helm inside
 d=min(d,max(out2+3.,p.z+9.-.004*q.x*q.x));
 // rolled lower edge
 float roll=length(vec2(p.y-bot+1.6,(p.z-h+.6)))-2.3;d=min(d,max(max(roll,side),-T));
 for(int i=0;i<3;i++){float a=float(i)*13.5+7.;vec2 c=vec2(a,-47.5+a*a*.0045);float hh=33.*sqrt(max(1.-pow(c.x/41.,2.),0.))*.86+2.6;d=min(d,dome(vec3(q,p.z),vec3(c,hh),2.1));}
 for(int i=0;i<3;i++){vec2 c=vec2(17.+float(i)*13.,49.-float(i)*1.3);float hh=33.*sqrt(max(1.-pow(c.x/51.,2.),0.))-.4;d=min(d,dome(vec3(q,p.z),vec3(c,hh),1.9));}
 // holes for breath
 vec2 g=q-vec2(20.,14.);vec2 id=clamp(floor(g/7.5+.5),vec2(0),vec2(2,3));vec2 b=g-id*7.5;if(id.x+id.y<4.5)d=smax(d,-(length(b)-1.55),.8);
 return d;}

/* a leather gauntlet of a rider or driver, laid flat: soft hand with three sewn points, stiff wide cuff, open below */
float gf(vec3 p,vec2 k,float an,float len,float r){p.xy-=k;p.xy=rot(an)*p.xy;float t=-p.y,u=clamp(t/len,0.,1.),j=exp(-pow((t-len*.47)/3.4,2.));float z=7.4+1.6*sin(u*3.)-2.6*u*u;
 float rr=r*(1.-.13*u)+.34*j-j*.16*(.5+.5*sin(t*1.7+p.x*.45+4.*ns(vec3(p.xy*.23,r))))-.14*sin(t*.7+r*9.)*u;
 return length(vec3(p.x,p.y+clamp(t,-4.,len-r*.85),(p.z-z)*1.18))-rr;}
float fist(vec3 p){vec2 q=p.xy;float x=q.x,y=q.y;
 float f0=gf(p,vec2(-13.4,-9.),-.075,24.5,4.5),f1=gf(p,vec2(-4.7,-11.5),-.022,32.,4.95),f2=gf(p,vec2(4.3,-12.),.020,34.5,5.05),f3=gf(p,vec2(12.9,-10.),.080,29.5,4.85);
 float d=smin(smin(f0,f1,1.5),smin(f2,f3,1.5),1.5);
 // the hand
 float w=mix(14.4,18.6,smoothstep(14.,-8.,y)),u=min(abs(x-.3)/w,1.),h=12.2*pow(max(1.-u*u*.985,0.),.42)*mix(.90,1.,smoothstep(-16.,-2.,y));
 float ha=plate(p.z,smax(abs(x-.3)-w,max(-(y+15.),y-16.),5.),h,4.);d=smin(d,ha,4.5);
 // thumb beside it
 float th=smin(cone(p,vec3(12.5,9.,6.),vec3(22.8,-4.5,6.6),6.6,5.5),cone(p,vec3(22.8,-4.5,6.6),vec3(25.6,-17.5,5.6),5.4,4.5),3.);d=smin(d,th,3.6);
 // creases of worn leather: across the wrist, from the root of the thumb, over the knuckles
 float k1=exp(-pow((y-9.5)/3.6,2.)),k2=exp(-pow(length(q-vec2(15.,0.))/7.,2.)),k3=exp(-pow((y+9.5+.012*x*x)/2.6,2.));
 d+=.34*k1*sin(y*1.55+x*.16+2.*ns(vec3(q*.12,1.)))+.34*k2*sin((x*.8+y*.6)*1.25)+.20*k3*sin(y*1.3+x*.22+4.*ns(vec3(q*.17,5.)))-.8*(fb(p*.11+4.)-.5);
 // three points on the back, sewn
 for(int i=0;i<3;i++){float s=float(i)-1.;vec2 a=vec2(s*8.7,-6.5-1.5*(1.-abs(s))),b=vec2(s*6.3,7.);vec2 v=normalize(b-a);float c=seg(q,a,b),t=dot(q-a,v);d-=(.85+.28*sin(t*3.4))*exp(-c*c*1.7)*smoothstep(4.,8.,p.z);}
 // cuff
 float kk=clamp((y-12.)/42.,0.,1.),cw=mix(15.6,29.6,kk)+.5*sin(y*.11+1.),cu=min(abs(x)/cw,1.),bt=53.-.0042*x*x;float ch=mix(13.4,15.6,kk)*pow(max(1.-cu*cu*.985,0.),.40)-1.*(fb(vec3(q*.075,3.))-.4)-.5*kk*sin(x*.13+1.);
 float o=max(max(abs(x)-cw,11.4+.006*x*x-y),y-bt);float cf=plate(p.z,o,ch,1.5);
 float se=y-11.9-.006*x*x;cf=min(cf,max(length(vec2(se,p.z-ch+.2))-1.05-.09*sin(x*3.1),abs(x)-cw+.6));
 float bn=max(max(abs(x)-cw,y-bt-.4),bt-3.6-y);cf=min(cf,plate(p.z,bn,ch+.75,.9));
 float l1=bt-5.2-y,l2=abs(x)-cw+2.6;cf+=.5*exp(-l1*l1*3.)*(.55+.45*sin(x*3.))+.45*exp(-l2*l2*3.)*(.55+.45*sin(y*3.))*step(y,bt-4.5);
 d=min(d,cf);
 // the lower side of the cuff shows under the edge
 float b2=58.-.0036*x*x;d=min(d,plate(p.z,max(max(abs(x)-cw-.8,20.-y),y-b2),3.4,1.2));
 for(int i=0;i<2;i++){vec2 c=vec2(i==0?-21.5:21.5,45.4);d=min(d,dome(p,vec3(c,11.4),1.8));}
 return d*.9;}

float ring_(vec3 p){vec3 q=p-vec3(0,0,10.);q.yz=rot(-.62)*q.yz;q.xy=rot(.2)*q.xy;float r=length(q.xy);float w=3.9+1.1*smoothstep(-8.,16.,q.y);float d=box(vec3(r-15.8,q.z,0),vec3(1.75,w,1.),1.5);
 // a worn line round each edge
 d=max(d,-(length(vec2(r-17.7,abs(q.z)-w+1.7))-.55));return d*.9;}

uniform vec4 LK[72]; uniform int NL;
float link(vec3 p){vec3 q=p;q.x-=clamp(q.x,-1.75,1.75);return length(vec2(length(q.xy)-1.75,q.z))-.78;}
float neck(vec3 p){float d=1e3;for(int i=0;i<NL;i++){vec2 e=p.xy-LK[i].xy;float f=dot(e,e);if(f>90.){d=min(d,sqrt(f+p.z*p.z*.8)-5.);continue;}vec3 q=vec3(rot(LK[i].z)*e,p.z-2.6);q.yz=rot(LK[i].w)*q.yz;d=min(d,link(q));}
 vec3 q=p-vec3(14,16,0);float r=length(q.xy),a=atan(q.y,q.x)+.3927;float st=1e3;
 // eight rays, each with a ridge
 float k=mod(a+.3927,.7854)-.3927;vec2 s=vec2(cos(k),abs(sin(k)))*r;float e=dot(s-vec2(23.5,0),normalize(vec2(.36,1.)));float ray=smax(e,(q.z-5.6+s.y*.55+max(r-9.,0.)*.12)*.8,.8);st=ray;
 st=min(st,max(abs(r-9.6)-1.7,(length(vec2(r-9.6,q.z-5.4))-1.9)));st=min(st,plate(q.z,r-8.6,5.6,1.));st=min(st,ell(q-vec3(0,0,5.4),vec3(5.6,5.6,4.4)));
 for(int i=0;i<8;i++){float b=float(i)*.7854;st=min(st,dome(q,vec3(cos(b)*7.6,sin(b)*7.6,6.2),.95));}
 d=min(d,st);vec3 o=p-vec3(14,-8.6,4.2);d=min(d,length(vec2(length(o.xy)-3.1,o.z))-1.);return d;}

/* a laced boot, really standing: toe -x, y down, z to the side. It is turned and seen a little from above, as on the sign of the game */
float footp(vec2 q){float a=length(q-vec2(23.,0.))-12.6,w1,w2;{vec2 e=q-vec2(23.,0.);float t=clamp(-e.x/25.,0.,1.);w1=length(e+vec2(25.*t,0.))-mix(12.6,10.6,t);}{vec2 e=q-vec2(-2.,0.);float t=clamp(-e.x/27.,0.,1.);w2=length(e+vec2(27.*t,0.))-mix(10.6,16.,t);}float c=length((q-vec2(-41.,-1.))*vec2(1.,1.05))-14.;return smin(smin(min(a,w1),w2,4.),c,9.);}
float seat(float x){return 57.4+8.*(1.-smoothstep(-24.,13.,x))-5.2*pow(1.-smoothstep(-62.,-27.,x),1.4);}
float boot1(vec3 p){float x=p.x,y=p.y,z=p.z;
 float bb=box(p-vec3(-8.,16.,0.),vec3(52.,59.,24.),4.);if(bb>14.)return bb;
 float sy=y-(seat(x)-57.4);vec3 q=vec3(x,sy,z);
 // leg
 float cx=16.8-2.*sin((y+60.)*.034),rx=17.6-3.6*smoothstep(-46.,4.,y)+2.2*smoothstep(8.,34.,y),rz=15.8-4.2*smoothstep(-40.,8.,y)+1.2*smoothstep(12.,36.,y);
 float sh=(length(vec2((x-cx)/rx,z/rz))-1.)*min(rx,rz);sh=smax(sh,-(y+32.),2.);sh=smax(sh,y-36.,8.);
 // foot
 float heel=ell(q-vec3(20.6,45.,0.),vec3(16.4,27.,13.8)),ins=cone(q,vec3(9.5,22.,0.),vec3(-23.,46.5,0.),13.6,11.2),toe=ell(q-vec3(-37.,53.,-1.),vec3(19.5,15.5,15.6)),mid=ell(q-vec3(-13.,52.,0.),vec3(32.,20.,15.6));
 float f=smin(smin(toe,mid,9.),smin(ins,heel,12.),11.);float fp=footp(vec2(x,z));f=smin(f,smax(fp+1.2,abs(sy-54.)-4.5,3.),4.);f=smax(f,fp+.5,3.);f=smax(f,sy-57.8,.8);
 float up=smin(sh,f,11.);
 float t=smoothstep(-8.,26.,y),s=mix(y,-.76*x+.65*y+2.8,t),fr=smoothstep(cx-1.,cx-7.,x)*smoothstep(33.,30.,s); // along the lacing
 // creases where a foot bends, at the ankle and over the toes
 float an=exp(-pow((y-9.-(x-10.)*.30)/13.,2.));up+=an*(1.-fr*.6)*(.85*sin((y-(x-14.)*.62)*.58+1.6*ns(vec3(p*.10)))+.35*sin(y*1.15+x*.5+z*.2));
 up+=exp(-pow((x+21.+.012*z*z)/6.5,2.))*smoothstep(60.,44.,sy)*.55*sin(x*1.05+.03*z*z);up-=1.1*(fb(p*.075+2.)-.5);
 // cap of the toe and the seam of the quarter, both stitched twice
 float s1=abs(x+36.-.028*z*z),s2=abs(x-20.-7.*sin((y-4.)*.035));up+=.8*exp(-s1*s1*1.5)*step(y,64.)+.55*exp(-s2*s2*1.5)*step(-12.,y);
 // the slit with the tongue under it
 float gp=smoothstep(4.0,2.9,abs(z))*fr*step(-12.6,s);float d=up+1.9*gp;
 if(up<4.&&fr>.02&&s>-14.6&&s<33.){float n=8.6,m=mod(s+12.6,n);for(int i=0;i<2;i++){float zz=i==0?-6.2:6.2;float a=length(vec2(m-min(1.,floor(m/n+.5))*n,z-zz));d=min(d,length(vec2(a-1.55,up-.15))-.62);}
  float l1=seg(vec2(m,z),vec2(0.,-6.2),vec2(n,6.2)),l2=seg(vec2(m,z),vec2(0.,6.2),vec2(n,-6.2)),mm=1.-smoothstep(0.,4.4,abs(z));d=min(d,length(vec2(l1,up-.8-.3*mm))-.92);d=min(d,length(vec2(l2,up-.8-2.0*mm))-.92);}
 // welt, sole with its spring at the toe, heel of three lifts
 float ys=seat(x);float so=smax(fp-1.5,abs(y-ys-2.1)-2.2,1.3);so+=.30*exp(-pow((y-ys-1.5)*2.2,2.));d=min(d,so);
 float hb=smax(smax(fp-.5+(y-62.)*.05,abs(y-65.6)-4.9,.9),12.5+.030*z*z+(y-62.)*.22-x,1.);hb+=.28*(1.-smoothstep(0.,.55,abs(mod(y-61.2,3.1)-1.55)));d=min(d,hb);
 // turned-down top, open and hollow
 float wv=.7*sin(atan(z,x-cx)*3.+1.);float cu=(length(vec2((x-cx)/20.6,z/18.6))-1.)*18.6;cu=smax(cu,abs(y+28.5+wv)-11.,3.2);cu-=.9*(fb(p*.11+5.)-.5);float cs=abs(y+20.6+wv);cu+=.5*exp(-cs*cs*2.2);d=min(d,cu);
 float ho=(length(vec2((x-cx)/15.6,z/13.6))-1.)*13.6;d=smax(d,-max(ho,y+15.),2.2);
 return d;}
vec3 turn(vec3 p,float a,float b){p.yz=vec2(p.y*cos(b)-p.z*sin(b),p.y*sin(b)+p.z*cos(b));p.xz=vec2(p.x*cos(a)-p.z*sin(a),p.x*sin(a)+p.z*cos(a));return p;}
float boots(vec3 p){vec3 a=turn(p-vec3(25.,-12.,28.),2.15,.36)/.94,b=turn(p-vec3(-25.,-12.,28.),.99,.36)/.94;return min(boot1(a)*.94,boot1(b)*.94)*.66;}

/* a cavalry sword of the time: slightly curved, one broad groove, a guard of three bars */
float bow(vec3 p,vec3 a,vec3 b,vec3 c,float r){float d=1e3;vec3 q=a;for(int i=1;i<=9;i++){float t=float(i)/9.;vec3 n=mix(mix(a,b,t),mix(b,c,t),t);d=min(d,cap(p,q,n,r));q=n;}return d;}
float sword(vec3 p){float H=132.,y=p.y,x=p.x-.00026*(y-84.)*(y-84.)*step(y,84.);
 // back on the right, edge on the left
 float wb=mix(4.6,6.0,smoothstep(-H,60.,y)),tp=max(0.,(-H+30.-y))/30.;float L=-wb+(tp*tp)*wb*2.1,Rr=wb-tp*tp*.4;float o=max(L-x,x-Rr);o=max(o,-H-y);
 float s=clamp((x-L)/(Rr-L),0.,1.);float h=1.4+4.6*smoothstep(0.,.42,s)-.4*smoothstep(.8,1.,s);float fu=(1.-smoothstep(.13,.21,abs(s-.63)))*smoothstep(-H+30.,-H+44.,y);h-=2.0*fu;
 float d=plate(p.z,max(o,y-84.),h,.7);
 // plate of the guard and its three bars
 d=min(d,box(p-vec3(-2.5,86.4,5.),vec3(13.5,1.7,8.),1.4));d=min(d,bow(p,vec3(10.,86.,5.),vec3(17.,86.,5.),vec3(16.,92.5,5.),1.7));d=min(d,length(p-vec3(16.,93.,5.))-2.6);
 d=min(d,bow(p,vec3(-14.,86.6,4.),vec3(-24.,104.,4.),vec3(-3.5,127.,4.5),1.95));
 d=min(d,bow(p,vec3(-8.,87.,11.),vec3(-13.,98.,14.),vec3(-14.6,111.,6.),1.6));d=min(d,bow(p,vec3(5.,87.,11.),vec3(-6.,95.,18.),vec3(-12.6,116.,6.),1.6));
 // grip with its wire, the strap on its back, the cap
 float gx=p.x-1.6-.010*(y-106.)*(y-106.)*.35,gr=(length(vec2(gx/4.6,(p.z-5.)/4.8))-1.)*4.6-.7*exp(-pow((y-104.)/8.,2.));float ribs=.42*abs(sin(y*1.15+gx*.22));d=min(d,smax(gr-ribs,abs(y-106.)-17.8,1.));
 d=min(d,smax(smax(gr-1.0,1.6-gx,.6),abs(y-107.)-19.,1.));d=min(d,smax(gr-.9,abs(y-89.6)-1.9,.6));
 d=min(d,smin(ell(p-vec3(1.5,126.5,5.),vec3(6.2,4.6,5.8)),length(p-vec3(-.6,130.6,5.))-1.9,1.5));
 return d*.8;}

/* breastplate of heavy cavalry about 1854: short and full, high collar, wide openings for the arms, turned-out lower edge, belt,
 * chains over the shoulders that hook on two studs. Seen from the left and a little from above, set into the lining */
float cuir(vec3 p){const float ZS=.62;p/=1.10;p.z/=ZS;vec3 q=turn(p-vec3(0.,1.,CZ),0.,.24);float x=q.x,y=q.y,z=q.z,ax=abs(x);
 float fl=pow(smoothstep(56.,71.,y),1.5);
 float a=66.-13.*smoothstep(-6.,54.,y)-3.*(1.-smoothstep(-70.,-30.,y))+6.*fl,b=z>0.?41.+14.*exp(-pow((y-4.)/36.,2.))+6.*fl:36.+5.*fl;
 float n=length(vec2(x/a,z/b)),D=n*(n-1.)/max(length(vec2(x/(a*a),z/(b*b))),1e-3);D-=z>0.?1.9*exp(-x*x*.016)*smoothstep(-66.,-30.,y):0.;D-=.9*(fb(q*.045+6.)-.45);
 float so=smax(D,-69.+.0042*x*x-y,24.);
 float ah=(length(vec2((z+3.)/31.,(y+22.)/32.))-1.)*31.+max(0.,20.-ax)*3.,nk=(length(vec2(x/29.,(z-7.)/27.))-1.)*27.+max(0.,y+32.)*3.;
 float d=abs(so+1.3)-1.3;d=smax(d,-ah,1.);d=smax(d,-nk,1.);d=max(d,y-71.);
 // turned edges and the riveted bands along them
 d=min(d,length(vec2(ah+.2,so+.2))-2.5);d=min(d,length(vec2(y-70.4,so+.5))-1.8);
 d=min(d,smax(smax(abs(nk+.6)-1.3,so-3.6,1.),-so-3.,1.));d=min(d,length(vec2(nk+.6,so-3.6))-1.75);
 d=min(d,smax(smax(so-1.1,ah-8.6,.8),-so-2.,.5)+max(0.,-ah)*2.);d=min(d,smax(smax(so-1.1,nk-7.6,.8),-so-2.,.5)+max(0.,-nk)*2.);
 {float t=atan(y+22.,z+3.)*31.5;d=min(d,length(vec3(mod(t,14.13)-7.07,ah-5.,(so-1.)*1.2))-1.7);t=atan(x,z-7.)*28.;d=min(d,length(vec3(mod(t+7.3,14.66)-7.33,nk-4.2,(so-1.)*1.2))-1.6);t=atan(x/a,z/b)*56.;d=min(d,length(vec3(mod(t+8.8,17.59)-8.8,y-64.8,(so-.3)*1.2))-1.6);}
 // belt
 {float s=abs(y-46.);float be=smax(so-2.5,s-5.3,1.);be+=.45*exp(-pow((s-3.9)*1.8,2.))*(.6+.4*sin(atan(x,z)*150.));d=min(d,max(be,-so-2.));float zz=z>0.?0.:50.;vec2 c=vec2(x+3.,y-46.);float fr=abs(smax(abs(c.x)-7.2,abs(c.y)-7.4,2.5))-1.35;d=min(d,smax(fr,abs(so-3.6)-1.5,.9)+zz);d=min(d,max(seg(c,vec2(-7.,0.),vec2(7.6,0.))-1.05,abs(so-4.8)-1.)+zz);
  float kp=max(abs(x-15.)-2.4,s-6.4);d=min(d,smax(kp,abs(so-3.)-1.4,.8)+zz);}
 // chains of the shoulders: scales of brass on leather, a plate with two keyholes at the end
 if(z>-8.){vec2 A=vec2(43.,-68.),B=vec2(30.,-25.);vec2 v=normalize(B-A),e=vec2(ax,y)-A;float t=dot(e,v),s=dot(e,vec2(-v.y,v.x)),L=length(B-A);
  float tt=t-.085*s*s,sc=fract(tt/6.2);float st=smax(so-2.3-1.5*sc,abs(s)-5.9+.8*(1.-sc),.8);d=min(d,max(max(st,-so-2.),max(-t+2.,t-L)));
  float te=t-L,wd=7.4+.9*cos(te*.52);float pl=smax(so-3.3,max(abs(s)-wd,abs(te-10.5)-12.),1.);vec2 k1=vec2(s,te-6.),k2=vec2(s,te-15.);float kh=min(min(length(k1)-2.7,max(abs(k1.x)-1.25,abs(k1.y+3.2)-2.4)),min(length(k2)-2.7,max(abs(k2.x)-1.25,abs(k2.y+3.2)-2.4)));pl=smax(pl,-kh,.6);d=min(d,max(pl,-so-2.));
  d=min(d,length(vec3(s,te-2.8,(so-4.6)*1.1))-2.5);for(int i=0;i<4;i++){vec2 c=vec2((i&1)==0?-5.2:5.2,i<2?0.6:20.6);d=min(d,length(vec3(s-c.x,te-c.y,(so-3.2)*1.2))-1.75);}
  float tg=smax(so-2.,max(abs(s)-5.2+max(0.,te-24.)*.75,abs(te-25.)-6.),.8);d=min(d,max(tg,-so-2.));}
 return d*ZS*1.10*.62;}

float shield(vec3 p){vec2 q=vec2(abs(p.x),p.y);vec2 v[24];int n=14;v[0]=vec2(-1,-104);v[1]=vec2(50,-101.5);v[2]=vec2(50.2,-80);v[3]=vec2(49.6,-55);v[4]=vec2(47.8,-28);v[5]=vec2(44.6,0);v[6]=vec2(39.6,28);v[7]=vec2(32.6,55);v[8]=vec2(23.6,79);v[9]=vec2(15.,95);v[10]=vec2(7.,105.5);v[11]=vec2(0,110);v[12]=vec2(-1,110);v[13]=vec2(-1,0);
 float e=1e3,w=-1.;for(int i=1;i<11;i++){e=min(e,seg(q,v[i],v[i+1]));if(q.y>=v[i].y&&q.y<v[i+1].y)w=mix(v[i].x,v[i+1].x,(q.y-v[i].y)/(v[i+1].y-v[i].y));}e=min(e,seg(q,vec2(0,-104.),v[1]));
 if(q.y<v[1].y&&q.y>-104.)w=mix(0.,50.,(q.y+104.)/2.5);float o=q.x<w?-e:e;float h=17.-.0052*q.x*q.x-.00042*(p.y+10.)*(p.y+10.)-.55*fb(vec3(p.xy*.06,4.));
 float gr=.5*smoothstep(.0,.6,abs(mod(p.x+7.3,14.6)-7.3))-.5+.35*fb(vec3(p.x*1.1,p.y*.05,0.));float d=plate(p.z,o,h+gr,2.);
 float rim=plate(p.z,max(o,-(o+7.2)),h+3.,2.2);d=min(d,rim);
 float cr=min(q.x-6.8,abs(p.y+20.)-6.8);d=min(d,plate(p.z,max(cr,o+3.),h+2.4,1.8));
 vec3 b=p-vec3(0,-20,16.4);d=min(d,plate(b.z,length(b.xy)-18.5,3.6,2.));d=min(d,ell(b-vec3(0,0,2.),vec3(12.6,12.6,13.)));d=min(d,length(vec2(length(b.xy)-13.8,b.z-3.6))-1.2);
 for(int i=0;i<8;i++){float a=float(i)*.7854+.39;d=min(d,dome(b,vec3(cos(a)*16.2,sin(a)*16.2,3.6),1.35));}
 vec2 c[7];c[0]=vec2(46.3,-97.6);c[1]=vec2(24.,-99.4);c[2]=vec2(46.1,-62.);c[3]=vec2(43.5,-26.);c[4]=vec2(38.,14.);c[5]=vec2(29.,49.);c[6]=vec2(16.,80.);for(int i=0;i<7;i++)d=min(d,dome(vec3(q,p.z),vec3(c[i],17.-.0052*c[i].x*c[i].x-.00042*pow(c[i].y+10.,2.)+2.7),1.9));
 return d*.85;}

float map(vec3 p){
#if WHAT==0
return helm(p)*.8;
#elif WHAT==1
return fist(p)*.85;
#elif WHAT==2
return ring_(p);
#elif WHAT==3
return neck(p)*.9;
#elif WHAT==4
return boots(p);
#elif WHAT==5
vec3 q=p;q.xy=rot(-ANG)*q.xy;return sword(q);
#elif WHAT==6
return cuir(p);
#else
return shield(p);
#endif
}
vec3 nor(vec3 p,float e){vec2 k=vec2(1,-1);return normalize(k.xyy*map(p+k.xyy*e)+k.yyx*map(p+k.yyx*e)+k.yxy*map(p+k.yxy*e)+k.xxx*map(p+k.xxx*e));}
float shade(vec3 p,vec3 l){float r=1.,t=.6;for(int i=0;i<44;i++){float h=map(p+l*t);r=min(r,PEN*h/t);t+=clamp(h,.35,5.);if(r<.01||p.z+l.z*t>92.)break;}return smoothstep(0.,1.,clamp(r,0.,1.));}
float ao(vec3 p,vec3 n){float o=0.,s=1.;for(int i=1;i<7;i++){float h=.5+1.55*float(i);o+=max(0.,h-map(p+n*h))*s;s*=.72;}return clamp(1.-.105*o,0.,1.);}
void main(){vec2 u=vec2(gl_FragCoord.x,R.y-gl_FragCoord.y)/S-C0;vec3 p=vec3(u,95.);bool hit=false;for(int i=0;i<190;i++){float h=map(p);if(h<.02){hit=true;break;}p.z-=min(h,8.);if(p.z<GZ)break;}
 if(!hit||p.z<GZ){vec3 g=vec3(u,GZ+.02);// on the cloth every one of them is a low relief: the same short shade as under the things that lie there
 float s=shade(g,normalize(vec3(L.xy,L.z*SQ))),e=1e3;for(int i=0;i<12;i++)e=min(e,map(vec3(u,GZ+1.+float(i)*TOP/11.)));float k=1.-(.34+.66*s)*(1.-.62*exp(-max(e,0.)/3.4));vec2 m=C0-abs(u);C=vec4(0,0,0,clamp(k-.03,0.,.90)*smoothstep(0.,12.,min(m.x,m.y)));return;}
 vec3 n=nor(p,.10),nb=nor(p,1.2);
 // grain of the casting and old scratches
 float g1=fb(p*.85),g2=ns(p*3.1);vec3 q=p;vec3 b=vec3(ns(q*2.3)-.5,ns(q*2.3+31.)-.5,ns(q*2.3+77.)-.5)*.075+vec3(ns(q*.7)-.5,ns(q*.7+13.)-.5,0.)*.085;n=normalize(n+b);
 float big=fb(p*.045+3.);
 float cv=clamp((map(p+nb*1.7)-1.7)*-.9,0.,1.),ex=clamp((1.5+map(p-nb*1.5))*1.1,0.,1.); // hollow, edge
 float o=ao(p,nb),s=shade(p+nb*.35,L);
 float wear=clamp(ex*1.15+smoothstep(.55,.82,big)*.16,0.,1.)*smoothstep(.25,.62,g1+.12)*o;
 vec3 pat=mix(vec3(.036,.0215,.0115),vec3(.025,.0205,.0130),smoothstep(.42,.66,fb(p*.10+9.))),bz=vec3(.30,.205,.112);
 vec3 dif=mix(pat,bz*.30,wear);dif*=.84+.32*g1;dif=mix(dif,vec3(.020,.016,.011),cv*.7);
 float ro=mix(.56,.43,wear)+.10*(g1-.5);vec3 f0=mix(vec3(.160,.105,.058),bz*1.15,.10+.80*wear);
 vec3 v=vec3(0,0,1),hv=normalize(L+v);float nl=max(dot(n,L),0.),nh=max(dot(n,hv),0.),nv=max(n.z,.05),a=ro*ro,a2=a*a,dd=nh*nh*(a2-1.)+1.,D=a2/(3.1416*dd*dd),k=(ro+1.)*(ro+1.)/8.,G=(nl/(nl*(1.-k)+k))*(nv/(nv*(1.-k)+k));vec3 F=f0+(1.-f0)*pow(1.-max(dot(hv,v),0.),5.);
 vec3 lc=vec3(1.,.90,.74)*3.6;vec3 c=(dif/3.1416*3.1416+F*D*G/max(4.*nl*nv,.02)*1.2)*lc*nl*s;
 // light of the room: a little from above, almost nothing from below
 vec3 r=reflect(-v,n);float sky=.5+.5*dot(n,normalize(vec3(-.4,-.7,.5))),rs=smoothstep(-.3,1.,dot(r,normalize(vec3(-.45,-.75,.45))));c+=dif*mix(vec3(.10,.085,.075),vec3(.62,.58,.52),sky)*o;c+=f0*rs*vec3(.60,.55,.48)*o*.55;
 c*=GAIN;c=c*(1.+c*.12)/(1.+c);C=vec4(pow(c,vec3(1./2.2)),1.);}
