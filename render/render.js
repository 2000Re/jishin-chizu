// data.json を受け取り、30fps でコマを描いて動画(音なし)にする。
//   node render/render.js out/data.json out/video.mp4          全部描く
//   node render/render.js out/data.json out/test 30,90          その秒のコマだけ PNG にする(確認用)
const fs=require("fs"),path=require("path"),{execFileSync}=require("child_process"),{chromium}=require("playwright");
(async()=>{
  const [dataPath,outPath,only]=process.argv.slice(2);
  const d=JSON.parse(fs.readFileSync(dataPath));
  const b=await chromium.launch();const p=await b.newPage({viewport:{width:d.w||1920,height:d.h||1080}});
  await p.goto("file://"+path.join(__dirname,d.page||"eq.html"));await p.evaluate(()=>document.fonts.ready);
  await p.evaluate(d=>setData(d),d);
  if(only){fs.mkdirSync(outPath,{recursive:true});
    for(const t of only.split(",")){await p.evaluate(t=>render(t),+t);await p.screenshot({path:path.join(outPath,`f_${t}.png`)});}
    await b.close();return;}
  const FPS=30,N=Math.round(d.length*FPS);
  // コマは ffmpeg に直接流す(PNG を大量に書かない)
  const {spawn}=require("child_process");
  const ff=spawn("ffmpeg",["-y","-loglevel","error","-f","image2pipe","-framerate",String(FPS),"-i","-","-c:v","libx264","-pix_fmt","yuv420p","-crf","20",outPath],{stdio:["pipe","inherit","inherit"]});
  const done=new Promise((ok,ng)=>ff.on("close",c=>c===0?ok():ng(new Error("ffmpeg "+c))));
  for(let i=0;i<N;i++){await p.evaluate(t=>render(t),i/FPS);
    const buf=await p.screenshot({type:"png"});
    if(!ff.stdin.write(buf))await new Promise(r=>ff.stdin.once("drain",r));
    if(i%900===0)console.log(`frame ${i}/${N}`);}
  ff.stdin.end();await done;await b.close();
})().catch(e=>{console.error(e);process.exit(1);});
