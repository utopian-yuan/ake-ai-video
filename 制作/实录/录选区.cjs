// A clean, offline, synthetic document. No desktop capture, browser profile or live account.
const { chromium }=require('playwright-core')
const fs=require('node:fs'),path=require('node:path'), assert=require('node:assert/strict')
const root=path.resolve(__dirname,'../node_modules/monaco-editor/min/vs')
// Input comes from the local shot plan, already checked by 片场.py.
const {dest,lines}=JSON.parse(fs.readFileSync(0,'utf8'))
const target=path.join(dest,'选区.webm'),logfile=path.join(dest,'出处/选区.json')
assert(!fs.existsSync(target)&&!fs.existsSync(logfile),'保留录屏原件，请另选素材目录')
fs.mkdirSync(path.dirname(logfile),{recursive:true})
const origin='https://local-test.invalid'
const filename=path.join(__dirname,'独立编辑器.html')
const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));
const capture=true
const errors=[],seen=new Set()
const begin=lines.join('\n')
;(async()=>{
 const browser=await chromium.launch({headless:true,args:['--disable-background-networking','--disable-sync','--disable-extensions','--no-first-run']})
 try {
  const viewport={width:640,height:360},size={width:1920,height:1080}
  const c=await browser.newContext({offline:true,serviceWorkers:'block',permissions:[],viewport:size,deviceScaleFactor:1,acceptDownloads:false,locale:'zh-CN',recordVideo:capture?{dir:path.join(dest,'出处/缓存'),size}:undefined})
  await c.route('**/*',async r=>{
    const u=new URL(r.request().url()),sub=u.pathname
    if(u.href===origin+'/stage'&&r.request().method()==='GET'){
      return r.fulfill({contentType:'text/html',body:'<!doctype html><meta charset="UTF-8"><style>*{border:none;margin:0;overflow:hidden}html,body{height:100%;width:100%;position:fixed;inset:0;background:#fcf7e9}iframe{display:block;position:fixed;inset:0;transform:scale(3);transform-origin:0 0;}</style><iframe src="/" width="640" height="360"></iframe>'})
    }
    const file=sub==='/'?filename:path.resolve(root,sub.slice(4)+(sub==='/vs/nls.messages.zh-cn.js'?'.js':''))
    if(u.origin!==origin||u.search||r.request().method()!=='GET'||(sub!=='/'&&
       !(sub.startsWith('/vs/')&&file.startsWith(root+'/')&&/\.(js|css|ttf)$/.test(file)&&fs.existsSync(file)&&fs.realpathSync(file)===file))){
       errors.push('非许可请求 '+(u.origin===origin&&/^[a-zA-Z0-9/._-]+$/.test(sub)?sub.slice(0,80):'外部'));return r.abort()
    }
    seen.add(sub);return r.fulfill({path:file})
  })
  const page=await c.newPage()
  page.setDefaultTimeout(5500)

  page.on('popup',p=>{errors.push('弹窗');p.close()})
  page.on('pageerror',()=>errors.push('编辑器发生错误'))
  await page.goto(origin+'/stage')
  const frame=page.frames().find(f=>f.url()===origin+'/'); assert(frame)
  await frame.waitForFunction(()=>!!window.demo)
  await frame.evaluate(async text=>{
    const area=document.querySelector('#code')
    Object.assign(area.style,{width:'510px',height:'202px',margin:'77px 0 0 80px'})
    demo.updateOptions({fontSize:36,lineHeight:68,fontFamily:'Menlo, PingFang SC, monospace',
      lineNumbers:'on',lineNumbersMinChars:1,lineDecorationsWidth:16,padding:{top:7},
      roundedSelection:true,occurrencesHighlight:'off',stickyScroll:{enabled:false}})
    demo.setValue(text)
    await document.fonts.ready
    demo.layout()
    demo.focus()
  },begin)
  await sleep(480)
  const pts=await frame.evaluate(()=>{
    const {left:x,top:y}=demo.getDomNode().getBoundingClientRect()
    const point=(lineNumber,column)=>{
      const p=demo.getScrolledVisiblePosition({lineNumber,column})
      return {x:3*(x+p.left+2),y:3*(y+p.top+p.height/2)}
    }
    return [point(1,1),point(1,demo.getModel().getLineMaxColumn(1)),point(2,demo.getModel().getLineMaxColumn(2))]
  })
  assert(pts.every(p=>p.x<1850&&p.y<860),'内容超出取景')
  const log=[],t0=Date.now()
  let last={x:148,y:904}
  await page.mouse.move(last.x,last.y)
  const motion=async (p,n)=>{
    for(let i=1;i<=n;i++){
      const t=(1-Math.cos(Math.PI*i/n))/2
      await page.mouse.move(last.x+(p.x-last.x)*t,last.y+(p.y-last.y)*t)
    }
    last=p
  }
  const observe=async (action,expect)=>{
    const selection=await frame.evaluate(()=>demo.getModel().getValueInRange(demo.getSelection()))
    assert.equal(selection.replaceAll('\r',''),expect)
    log.push({action,selection,ms:Date.now()-t0})
  }
  await observe('等待选择','')
  await sleep(1450)
  await motion(pts[0],23)
  await sleep(220)
  await page.mouse.down()
  await motion(pts[1],45)
  await page.mouse.up()
  await observe('第一行',lines[0])
  await sleep(2350)
  await page.keyboard.down('Shift')
  await motion(pts[2],37)
  await sleep(110)
  await page.mouse.click(last.x,last.y)
  await page.keyboard.up('Shift')
  await observe('两行',begin)
  await motion({x:1580,y:824},16)
  await sleep(2100)
  assert.deepEqual(errors,[])
  assert.equal(c.pages().length,1)
  assert.equal(page.url(),origin+'/stage')
  const video=page.video()
  const meta={version:1,browser:browser.version(),monaco:'0.55.1',viewport,size,offline:true,lines,pts,log,
     requests:seen.size,denied:errors.length,note:'时刻相对页面就绪，入点另按录屏定位。只实录选择，无上传或模型调用。'}
  await c.close()
  fs.renameSync(await video.path(),target)
  meta.sha256=require('node:crypto').createHash('sha256').update(fs.readFileSync(target)).digest('hex')
  fs.writeFileSync(logfile,JSON.stringify(meta,null,2))
  console.log('已录选区，原文两行，原生选择核对通过',pts,log.map(x=>x.ms))
 }finally{await browser.close()}
})().catch(e=>{console.error(e.message.slice(0,500),errors);process.exitCode=1})
