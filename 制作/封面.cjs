// Separate compositions with an optional local background.
const {chromium}=require('playwright-core');
const fs=require('node:fs'),path=require('node:path');
const root=path.resolve(__dirname,'..'), episode=path.resolve(process.argv[2]);
const read=p=>JSON.parse(fs.readFileSync(path.join(episode,p),'utf8'));
const job=read('制作单.json'),{cover}=read('后期.json');
const stylesheet=fs.readFileSync(path.join(root,'制作/封面排版.html'),'utf8').match(/<style>([\s\S]+?)<\/style>/)[1];
const destination=path.join(episode,process.argv[3]||'交付');
const clean=s=>s.replace(/\s/g,'');
if(!['sand','archive','photo'].includes(cover.style))throw Error('缺少封面主题');
if(clean(cover.wide_title.join(''))!==clean(job.title))throw Error('横版标题与稿件不一致');
function tag(s){return String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replace(/([A-Za-z]+)/g,'<em>$1</em>')}
(async()=>{
    const browser=await chromium.launch({headless:true});
    try {
        const page=await browser.newPage({viewport:{width:1460,height:1460},deviceScaleFactor:1});
        await page.route('**/*',r=>r.request().url().startsWith('data:')?r.continue():r.abort());
        fs.mkdirSync(destination,{recursive:true});
        for(const wide of [false,true]){
            const name=wide?'封面-分享卡片-4x3':'封面-个人主页-3x4';
            const file=path.join(root,cover.art,job.poster+(wide?'-横':'')+'.png');
            const demo=job.poster==='placeholder';
            if(!demo && !fs.existsSync(file)) throw Error('缺少封面底图，请按 IP设计/README.md 准备两张本地图。');
            const art=demo?'<div class="demo"></div>':'<img src="data:image/png;base64,'+fs.readFileSync(file).toString('base64')+'">';
            const title=(wide?cover.wide_title:[job.title]).map(tag).join('<br>');
            const html='<!DOCTYPE html><meta charset="utf-8"><style>'+stylesheet+'</style><article class="'+cover.style+(wide?' wide':'')+'">'+art+'<div class="mast"><b>'+tag(cover.brand||'视频片场')+'</b><i></i><span>'+tag(job.section)+'</span></div><h1 class="title">'+title+'</h1></article>';
            await page.setContent(html);
            const metric=await page.evaluate(async w=>{
                await document.fonts.ready;
                const image=document.querySelector('img');if(image)await image.decode();
                const h=document.querySelector('h1'),tag=document.querySelector('article'),size=tag.getBoundingClientRect();
                const extra=h.textContent.endsWith('？')?54:0;
                const scale=w?Math.min(1,755/h.offsetWidth):Math.min(1.11,(954+extra)/h.offsetWidth);
                h.style.transform='scaleX('+scale+')';
                const box=h.getBoundingClientRect();
                return {width:size.width,height:size.height,bottom:box.bottom,ratio:scale,image:image?[image.naturalWidth,image.naturalHeight]:null};
            },wide);
            const [w,h]=wide?[1440,1080]:[1080,1440];
            if(metric.width!==w||metric.height!==h||metric.bottom>(wide?812:427)||metric.ratio<.70)throw Error('需缩短标题或重排 '+JSON.stringify(metric));
            if(metric.image && (metric.image[0]>metric.image[1])!==wide)throw Error('底图方向不符');
            const png=await page.locator('article').screenshot();
            fs.writeFileSync(path.join(destination,name+'.png'),png);
            console.log(name,metric);
        }
    } finally {await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1});
