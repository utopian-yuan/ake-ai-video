// Same fixed paper, fibers, binding and pen strokes as the original notebook.
// The paper and binding are fixed scenery. One seeded grain field for the whole take.
function paper(){
 const ctx=document.querySelector('canvas').getContext('2d')
 const base=ctx.createLinearGradient(0,0,1920,1040)
 for(let [a,c] of [[0,'#f8eccf'],[.25,'#fff8e6'],[.7,'#fff6df'],[1,'#f7e9c8']])base.addColorStop(a,c)
 ctx.fillStyle=base;ctx.fillRect(0,0,1920,1080)
 let seed=721
 const roll=()=>{seed=(Math.imul(seed,1664525)+1013904223)>>>0;return seed/4294967296}
 const fibers=ctx.getImageData(0,0,1920,1080),data=fibers.data
 for(let j=0;j<data.length;j+=4){
  const k=5*(roll()+roll()-1)
  for(let l=0;l<3;l++)data[j+l]+=k
 }
 ctx.putImageData(fibers,0,0)
 for(let x=100;x<1920;x+=52)for(let y=22;y<1080;y+=52){
  ctx.beginPath();ctx.arc(x,y,1.6,0,Math.PI*2);ctx.fillStyle='#ae8a5032';ctx.fill()
 }
 ctx.fillStyle='#183e40';ctx.fillRect(0,0,24,1080)
 const side=ctx.createLinearGradient(21,0,125,0)
 for(const [s,col] of [[0,'#30271877'],[.036,'#fff7d3'],[.068,'#94764488'],[.11,'#f8e5bd'],[.22,'#b5885433'],[1,'#cc9b5700']])side.addColorStop(s,col)
 ctx.fillStyle=side;ctx.fillRect(21,0,106,1080)
 ctx.fillStyle='#aa906532';ctx.fillRect(103,0,2,1080)
 for(let y=-65;y<1190;y+=135){
   ctx.save()
   ctx.shadowColor='#70461747';ctx.shadowOffsetY=6;ctx.shadowBlur=5
   ctx.beginPath();ctx.ellipse(65,y,12,14,0,0,Math.PI*2);ctx.fillStyle='#735a42';ctx.fill()
   ctx.beginPath();ctx.ellipse(64,y+2,11,11,0,0,Math.PI*2);ctx.fillStyle='#183438';ctx.fill()
   ctx.lineCap='round';ctx.lineWidth=12
   const br=ctx.createLinearGradient(0,y-14,0,y+5)
   for(let [q,c] of [[0,'#6f4822'],[.32,'#b78249'],[.50,'#ffda8e'],[.78,'#9c6e32'],[1,'#654222']])br.addColorStop(q,c)
   ctx.strokeStyle=br;ctx.beginPath();ctx.moveTo(-4,y+1);ctx.bezierCurveTo(10,y-7,50,y-9,65,y+1);ctx.stroke()
   ctx.restore()
 }
}
paper()
const art=stage,ns=art.namespaceURI
const node=(tag,attrs,par=art)=>{const n=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))n.setAttribute(k,v);par.append(n);return n}
function line(d,st,w,alpha=1,u=1){
 if(alpha<=.001||u<=0)return
 let el=node('path',{d,stroke:st,'stroke-width':w,opacity:alpha,fill:'none'})
 if(u<1){const len=el.getTotalLength();el.setAttribute('stroke-dasharray',len+' '+len);el.setAttribute('stroke-dashoffset',len*(1-u))}
 return el
}
const blue='#174e8e',teal='#173c45',red='#bc4126'
function note(s,x,y,col,amount){
 if(amount<.01)return
 const n=textNode(s,x,y,68,col)
 n.setAttribute('font-family','Kaiti SC, STKaiti, serif')
 n.setAttribute('opacity',amount)
 n.setAttribute('transform','rotate(-3 '+x+' '+y+')')
}
window.seek=({actions})=>{
 art.replaceChildren()
 const [first,second]=actions.map(a=>a.p)
 // Match the actual 3x Monaco fixture at the two baselines, then draw in the margin.
 const fonts='Menlo, PingFang SC, monospace'
 const ink=cfg.lines.map((s,i)=>{
    const n=textNode(s,354,391+i*204,108,teal)
    n.setAttribute('font-family',fonts)
    n.setAttribute('font-weight',700)
    if(n.getComputedTextLength()>990)throw Error('手稿行宽超出，缩短原文或另排')
    const num=textNode(String(i+1),242,391+i*204,97,i?teal:blue)
    num.setAttribute('font-family',fonts)
    return n
 })
 const W=ink[0].getComputedTextLength()
 const wash=node('rect',{x:348,y:252,width:W+12,height:204,rx:13,fill:'#9addd6',opacity:.81})
 art.insertBefore(wash,ink[0])
 const end=354+W+25
 if(end>1345)throw Error('手稿首行过长')
 line('M'+end+' 353 Q'+(end+85)+' 358 1388 318',blue,8,1,ease(first*1.9))
 line('M1351 299 L1388 318 L1358 343',blue,8,1,ease((first-.48)*5))
 note('本轮输入',1432,355,blue,ease((first-.49)*3.7))
 const j=cfg.lines[1].indexOf(cfg.value)
 const left=354+ink[1].getSubStringLength(0,j)
 const w=ink[1].getSubStringLength(j,cfg.value.length)
 const mid=left+w/2
 const g=node('g',{transform:'translate('+mid+' 555) scale('+((w+70)/402)+' 1)'})
 const d='M88 -81 C-35 -110 -194 -77 -200 -7 C-209 72 -91 94 40 84 C237 72 261 -62 36 -91'
 const ring=line(d,red,9,1,ease(second*1.61))
 if(ring)g.append(ring)
 line('M'+mid+' 664 q10 102 172 105',red,7,1,ease((second-.58)*4))
 note('留在原文',mid+202,803,red,ease((second-.74)*5))
}
