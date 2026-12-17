// Fixed full-bleed illustration, optional hand marks. The photograph itself never moves.
const photo=new Image()
photo.src=cfg.src
if(cfg.meme) Object.assign(photo.style,{inset:'120px 400px',width:'1120px',height:'750px'})
else photo.style.objectFit='cover'
stage.before(photo)
window.seek=async ({actions})=>{
 await photo.decode()
 stage.replaceChildren()
 for(const [i,[x,y,w,h]] of cfg.marks.entries()){
   const u=ease(actions[i].p*1.5)
   if(!u)continue
   const curve=document.createElementNS(stage.namespaceURI,'path')
   curve.setAttribute('d','M.72 .025C.28 -.04 .02 .056 .025 .48S.18 .992 .51 .969S.965 .971 .974 .545S.998 .034 .51 .061')
   curve.setAttribute('transform','translate('+x+' '+y+') scale('+w+' '+h+')')
   curve.setAttribute('vector-effect','non-scaling-stroke')
   curve.setAttribute('stroke','#ffdd80')
   curve.setAttribute('stroke-width','8')
   curve.setAttribute('fill','none')
   curve.setAttribute('pathLength','1')
   curve.setAttribute('stroke-dasharray',u+' 2')
   stage.append(curve)
 }
}
