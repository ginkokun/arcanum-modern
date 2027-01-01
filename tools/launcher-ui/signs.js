/* The signs of the website, Discord and GitHub in the launcher: cast in old brass and laid in round
 * keys like those of the panel at the bottom of the game. 44 x 44 units each. The signs themselves
 * keep the shape their owners gave them (https://discord.com/branding, https://github.com/logos);
 * only the material is ours. bench.js of the windows of the game models and lights them. */
const bright=o=>metal([.76,.465,.175],{rough:.46,age:.30,green:.10,...o}),pit=()=>lacquer([.010,.0065,.0045],{r:.7,s:.25,chip:0});
const GIT=new Path2D('M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82a7.6 7.6 0 0 1 4 0c1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8z');
const DIS=new Path2D('M20.317 4.3698a19.7913 19.7913 0 00-4.8851-1.5152.0741.0741 0 00-.0785.0371c-.211.3753-.4447.8648-.6083 1.2495-1.8447-.2762-3.68-.2762-5.4868 0-.1636-.3933-.4058-.8742-.6177-1.2495a.077.077 0 00-.0785-.037 19.7363 19.7363 0 00-4.8852 1.515.0699.0699 0 00-.0321.0277C.5334 9.0458-.319 13.5799.0992 18.0578a.0824.0824 0 00.0312.0561c2.0528 1.5076 4.0413 2.4228 5.9929 3.0294a.0777.0777 0 00.0842-.0276c.4616-.6304.8731-1.2952 1.226-1.9942a.076.076 0 00-.0416-.1057c-.6528-.2476-1.2743-.5495-1.8722-.8923a.077.077 0 01-.0076-.1277c.1258-.0943.2517-.1923.3718-.2914a.0743.0743 0 01.0776-.0105c3.9278 1.7933 8.18 1.7933 12.0614 0a.0739.0739 0 01.0785.0095c.1202.099.246.1981.3728.2924a.077.077 0 01-.0066.1276 12.2986 12.2986 0 01-1.873.8914.0766.0766 0 00-.0407.1067c.3604.698.7719 1.3628 1.225 1.9932a.076.076 0 00.0842.0286c1.961-.6067 3.9495-1.5219 6.0023-3.0294a.077.077 0 00.0313-.0552c.5004-5.177-.8382-9.6739-3.5485-13.6604a.061.061 0 00-.0312-.0286zM8.02 15.3312c-1.1825 0-2.1569-1.0857-2.1569-2.419 0-1.3332.9555-2.4189 2.157-2.4189 1.2108 0 2.1757 1.0952 2.1568 2.419 0 1.3332-.9555 2.4189-2.1569 2.4189zm7.9748 0c-1.1825 0-2.1569-1.0857-2.1569-2.419 0-1.3332.9554-2.4189 2.1569-2.4189 1.2108 0 2.1757 1.0952 2.1568 2.419 0 1.3332-.946 2.4189-2.1568 2.4189Z');
const C=44,N=3;
function sign(T,i,cx,cy,s){const B=[cx-s,cy-s,2*s,2*s],put=(p,w,h,k)=>g=>{g.save();g.translate(cx-w*k/2,cy-h*k/2);g.scale(k,k);g.fill(p,'evenodd');g.restore()};
 if(i===1){const k=s*1.78/24;T.part({box:B,draw:g=>{g.save();g.translate(cx-12*k,cy-12*k);g.scale(k,k);g.fill(DIS);g.restore()},z:'on',prof:P.round(s*.15,s*.13),m:bright({x:90})})}
 if(i===2){const k=s*1.72/16;T.part({box:B,draw:put(GIT,16,16,k),z:'on',prof:P.round(s*.14,s*.10),m:bright({x:170})})}
 if(i===0){const r=s*.60,y=cy-s*.17,m=bright({x:20}),q=-.41;                       // a desk globe in its meridian ring, on a turned foot
  T.part({box:B,draw:g=>{g.beginPath();g.moveTo(cx-s*.10,y+r);g.lineTo(cx+s*.10,y+r);g.lineTo(cx+s*.13,cy+s*.74);g.lineTo(cx-s*.13,cy+s*.74);g.closePath();g.fill();g.beginPath();g.roundRect(cx-s*.46,cy+s*.71,s*.92,s*.17,s*.07);g.fill()},z:'on',prof:P.round(s*.13,s*.09),m});
  T.part({box:B,draw:g=>{g.lineWidth=s*.125;g.lineCap='round';g.beginPath();g.arc(cx,y,r+s*.17,Math.PI/2-1.0+q+.25,-Math.PI/2+q+.02,false);g.stroke();g.beginPath();g.arc(cx,y,r+s*.17,-Math.PI/2+q,Math.PI/2+q+.3,false);g.stroke()},z:'on',prof:P.round(s*.12,s*.06),m});
  T.part({box:B,draw:disc(cx,y,r),at:[cx,y,r],z:'on',prof:P.dome(s*.36,r),m:bright({x:44,age:.5})});
  const land=g=>{g.save();g.beginPath();g.arc(cx,y,r*.97,0,7);g.clip();g.translate(cx,y);g.rotate(q);g.scale(r,r);g.lineWidth=.12;for(const a of[-.42,.42]){g.beginPath();g.ellipse(0,a,Math.sqrt(1-a*a),.14*(1+Math.abs(a)),0,0,Math.PI);g.stroke()}for(const a of[.6]){g.beginPath();g.ellipse(0,0,a,1,0,0,7);g.stroke()}g.beginPath();g.moveTo(0,-1);g.lineTo(0,1);g.stroke();g.restore()};
  T.part({box:B,draw:land,z:'on',follow:true,prof:()=>-s*.055,m:pit()})}}
function layers(){const T=new Kit(N*C,C,K);wearMap(N*C,C,6,.12);
 for(let i=0;i<N;i++){const cx=C*(i+.5),cy=C/2,r=20;
  T.part({box:pad(cx-r,cy-r,2*r,2*r),draw:disc(cx,cy,r),at:[cx,cy,r],z:0,prof:P.round(3,1.45),m:brass({x:i*31,age:.6})});
  T.part({box:pad(cx-r,cy-r,2*r,2*r),draw:disc(cx,cy,17.3),z:{cut:2.6},prof:P.flat(0),m:pit()});
  sign(T,i,cx,cy,14.4)}
 return{'signs.png':T.render(O)}}
