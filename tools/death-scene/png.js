// Minimal PNG reader and writer (8 bit RGB / RGBA), only zlib.
const z=require("zlib"),fs=require("fs");
exports.read=f=>{const b=fs.readFileSync(f);let p=8,w,h,ct,id=[];while(p<b.length){const n=b.readUInt32BE(p),t=b.toString("latin1",p+4,p+8),d=b.subarray(p+8,p+8+n);if(t==="IHDR"){w=d.readUInt32BE(0);h=d.readUInt32BE(4);ct=d[9];if(d[8]!==8||d[12])throw Error("format")}if(t==="IDAT")id.push(d);p+=12+n}
 const bpp={2:3,6:4,0:1}[ct],r=z.inflateSync(Buffer.concat(id)),s=w*bpp,o=new Uint8Array(w*h*4),cur=new Uint8Array(s);let prev=new Uint8Array(s);
 for(let y=0,q=0;y<h;y++){const ft=r[q++];for(let i=0;i<s;i++){const a=i>=bpp?cur[i-bpp]:0,u=prev[i],c=i>=bpp?prev[i-bpp]:0;let v=r[q++];if(ft===1)v+=a;else if(ft===2)v+=u;else if(ft===3)v+=(a+u)>>1;else if(ft===4){const e=a+u-c,pa=Math.abs(e-a),pb=Math.abs(e-u),pc=Math.abs(e-c);v+=pa<=pb&&pa<=pc?a:pb<=pc?u:c}cur[i]=v&255}
  for(let x=0;x<w;x++){const k=(y*w+x)*4;for(let j=0;j<3;j++)o[k+j]=cur[x*bpp+(bpp>=3?j:0)];o[k+3]=bpp===4?cur[x*4+3]:255}prev.set(cur)}
 return {w,h,d:o}};
const T=new Int32Array(256).map((_,n)=>{let c=n;for(let k=0;k<8;k++)c=c&1?0xedb88320^(c>>>1):c>>>1;return c});
const crc=b=>{let c=-1;for(const x of b)c=T[(c^x)&255]^(c>>>8);return(c^-1)>>>0};
exports.write=(f,w,h,d,ch=4)=>{const s=w*ch,r=Buffer.alloc((s+1)*h);let prev=Buffer.alloc(s);for(let y=0;y<h;y++){const L=Buffer.alloc(s);for(let x=0;x<w;x++)for(let j=0;j<ch;j++)L[x*ch+j]=d[(y*w+x)*4+j];r[y*(s+1)]=2;for(let i=0;i<s;i++)r[y*(s+1)+1+i]=(L[i]-prev[i])&255;prev=L}
 const chunk=(t,b)=>{const o=Buffer.alloc(12+b.length);o.writeUInt32BE(b.length,0);o.write(t,4,"latin1");b.copy(o,8);o.writeUInt32BE(crc(o.subarray(4,8+b.length)),8+b.length);return o};
 const ih=Buffer.alloc(13);ih.writeUInt32BE(w,0);ih.writeUInt32BE(h,4);ih[8]=8;ih[9]=ch===4?6:2;
 fs.writeFileSync(f,Buffer.concat([Buffer.from([137,80,78,71,13,10,26,10]),chunk("IHDR",ih),chunk("IDAT",z.deflateSync(r,{level:9})),chunk("IEND",Buffer.alloc(0))]))};
