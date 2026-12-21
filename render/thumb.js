// node render/thumb.js out/data.json out/thumb.jpg
const fs=require("fs"),path=require("path"),{chromium}=require("playwright");
(async()=>{const [dp,out]=process.argv.slice(2);const d=JSON.parse(fs.readFileSync(dp));
const b=await chromium.launch();const p=await b.newPage({viewport:{width:d.thumb_w||1280,height:d.thumb_h||720}});
await p.goto("file://"+path.join(__dirname,d.thumb_page||"thumb.html"));await p.evaluate(()=>document.fonts.ready);
await p.evaluate(d=>draw(d),d);await p.screenshot({path:out,type:"jpeg",quality:90});await b.close();})();
