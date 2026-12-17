// Render trusted, self-contained episode pages against the common 30 fps clock.
const {chromium} = require('playwright-core');
const fs = require('node:fs'), path = require('node:path');

async function shoot(browser, spec) {
    const {src, out, marks, first, last, frames, size, type} = spec;
    const page = await browser.newPage({
        viewport: {width:1920, height:1080}, deviceScaleFactor: size/1920,
        offline:true, serviceWorkers:'block'
    });
    const errors = [];
    await page.route('**/*', route => {
        errors.push('仅可使用内嵌的本地资源');
        return route.abort();
    });
    page.on('pageerror', e => errors.push(e.message));
    const source = fs.readFileSync(src,'utf8');
    await page.setContent(source, {waitUntil:'load',timeout:10000});
    const filename = f => path.join(out,String(f).padStart(4,'0')+'.png');
    async function frame(f) {
        await page.evaluate(async ({f,marks,first,last,type,actions})=>{
            if(typeof window.seek!=='function') throw Error('定义 window.seek(shot)');
            const clamp=t=>Math.max(0,Math.min(1,t));
            const progress=([a,m,b])=>f<=m ? clamp((f-a)/(m-a))/2 : .5+clamp((f-m)/(b-m))/2;
            const moves=actions.map(act=>({...act,p:progress(act.keys)}));
            const active=moves.findLast(act=>act.keys[0]<=f)||moves[0];
            await window.seek({f,first,last,marks,type,fps:30,t:(f-first)/30,
                p:progress(marks), actions:moves, active});
            await document.fonts.ready;
            await Promise.all([...document.images].map(im=>im.decode()));
            await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
            if(document.getAnimations().some(a=>a.playState==='running'))
                throw Error('暂停自主动画，改用 seek 设置进度');
            if(window.scrollY || window.scrollX || document.documentElement.scrollWidth>1920 ||
               document.documentElement.scrollHeight>1080) throw Error('超出画布或发生滚屏');
            const boxes=[];
            for(const el of document.querySelectorAll('[data-label]')){
                if(!el.checkVisibility({opacityProperty:true,visibilityProperty:true})) continue;
                const r=el.getBoundingClientRect(), style=getComputedStyle(el);
                if(!r.width || !r.height) continue;
                const label=el.textContent.trim();
                if(r.x<0 || r.y<0 || r.right>1920 || r.bottom>920 ||
                   parseFloat(style.fontSize)<48 || r.height<42 ||
                   (el.clientWidth>0 && el.scrollWidth>el.clientWidth+1))
                    throw Error('标注过小、被截断或越界 '+label);
                for(const b of boxes) {
                    if(Math.min(b.right,r.right)-Math.max(b.x,r.x)>2 &&
                       Math.min(b.bottom,r.bottom)-Math.max(b.y,r.y)>2)
                        throw Error('标注重叠 '+label);
                }
                boxes.push(r);
            }
        }, {f,marks,first,last,type,actions:spec.actions||[]});
        if(errors.length) throw Error(errors.join(', '));
        return page.screenshot({type:'png',timeout:10000});
    }
    for (const f of frames) {
        try {fs.writeFileSync(filename(f), await frame(f));}
        catch (e) {throw Error(src+' @ '+f+' '+e.message);}
    }
    for (const f of [marks[1],marks[0]]) {
        const second = await frame(f);
        if(!second.equals(fs.readFileSync(filename(f)))) {
            fs.writeFileSync(filename(f)+'.repeat.png',second);
            throw Error(src+' 同帧回跳画面不一致，请清空旧状态并去掉随机数和系统时钟');
        }
    }
    await page.close();
}

(async()=>{
    // Repaint whole tiles on seek so anti-aliased edges do not depend on the last draw.
    const browser=await chromium.launch({headless:true,args:['--disable-partial-raster','--disable-gpu-rasterization']});
    try {await shoot(browser, JSON.parse(fs.readFileSync(0,'utf8')));}
    finally {await browser.close();}
})().catch(e=>{ console.error(e.message); process.exitCode=1; });
