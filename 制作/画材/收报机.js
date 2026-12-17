// The flip is a sequence from the practical 3D model. No tweening the digits.
const radio=new Image()
stage.before(radio)
const faces=cfg.radio.map(src=>{const f=new Image();f.src=src;return f})
const ready=Promise.all(faces.map(i=>i.decode()))
textNode('界面示意',1640,95,49,'#493727')
window.seek=async o=>{
 await ready
 const {from,to,u}=turn(o)
 let pose
 if(from===2||to===2)pose=(u<.5?from:to)===2?10:9
 else{
   const step=Math.round(9*clamp((u-.22)/.59))
   pose=from===1?step:9-step
 }
 radio.src=cfg.radio[pose]
 await radio.decode()
 stage.dataset.mask=u<.5?from:to
 stage.dataset.frame=pose+1
}
