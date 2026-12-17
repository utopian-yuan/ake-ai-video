// Frame-addressable, single playback. An animated reaction stops on its last frame.
const ctx=document.querySelector('canvas').getContext('2d')
const asset=new Image()
window.seek=async ({f,first,actions})=>{
  ctx.clearRect(0,0,1920,1080)
  let index=0
  if(cfg.durations){
    const time=(f-first)*1000/30
    let elapsed=0
    for(const ms of cfg.durations){
      elapsed+=ms
      if(elapsed>time||index===cfg.durations.length-1)break
      index++
    }
  }
  asset.src=cfg.durations?cfg.frames[index]:cfg.src
  await asset.decode()
  const w=asset.naturalWidth,h=asset.naturalHeight
  const factor=Math.min(1260/w,764/h),W=w*factor,H=h*factor,x=(1920-W)/2,y=481-H/2
  ctx.save()
  ctx.shadowColor='#4a271325';ctx.shadowBlur=28;ctx.shadowOffsetY=12
  ctx.fillStyle='#fffef9'
  ctx.fillRect(x-14,y-14,W+28,H+28)
  ctx.restore()
  ctx.drawImage(asset,x,y,W,H)
  if(!cfg.durations){
    // Reaction strokes occupy the edge of the matte. Leave the image legible.
    const p=actions[0].p
    ctx.lineWidth=15;ctx.strokeStyle='#ce4c25';ctx.lineCap='round'
    for(let i=0;i<3;i++){
      const a=(i-1)*.52-.22,u=ease((p-i*.11)*3)
      if(!u)continue
      ctx.beginPath()
      ctx.moveTo(x+W+50,y+107+i*24)
      ctx.lineTo(x+W+50+Math.cos(a)*u*98,y+107+i*24+Math.sin(a)*u*98)
      ctx.stroke()
    }
  }
}
