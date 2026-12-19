// チャンネルのアイコン(800×800)とバナー(2048×1152)を描く: node brand/shot.js
const {chromium}=require("playwright"),fs=require("fs"),path=require("path");
(async()=>{const root=path.join(__dirname,"..");
const q=JSON.parse(fs.readFileSync(path.join(root,"data/quakes_m5.json"))).filter(e=>e.m>=6&&e.t>="1923"&&e.t<"2025");
const d={map:JSON.parse(fs.readFileSync(path.join(root,"data/japan_map.json"))),eq:q};
const b=await chromium.launch();const p=await b.newPage({viewport:{width:2048,height:2000}});
await p.goto("file://"+__dirname+"/b.html");await p.evaluate(()=>document.fonts.ready);
await p.evaluate(d=>draw(d),d);
await (await p.$("#icon")).screenshot({path:__dirname+"/icon.png"});
await (await p.$("#banner")).screenshot({path:__dirname+"/banner.png"});await b.close();})();
