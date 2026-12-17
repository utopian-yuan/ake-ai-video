import {Logger, PlaybackManager, PlaybackStatus, PlaybackState, Stage, Vector2, SharedWebGLContext, createSignal, waitFor} from '@motion-canvas/core'
import {ReadOnlyTimeEvents} from '@motion-canvas/core/lib/scenes/timeEvents/ReadOnlyTimeEvents'
import {makeScene2D} from '@motion-canvas/2d/lib/scenes/makeScene2D'
export {Node} from '@motion-canvas/2d/lib/components/Node'
export {Circle} from '@motion-canvas/2d/lib/components/Circle'
export {Rect} from '@motion-canvas/2d/lib/components/Rect'
export {Line} from '@motion-canvas/2d/lib/components/Line'
export {Txt} from '@motion-canvas/2d/lib/components/Txt'
export {Img} from '@motion-canvas/2d/lib/components/Img'
export {Gradient} from '@motion-canvas/2d/lib/partials/Gradient'
export const unit=t=>Math.min(1,Math.max(0,t))
export function ease(t,a,b){const u=unit((t-a)/(b-a));return u*u*(3-2*u)}
export const lerp=(a,b,u)=>a+(b-a)*u
export function timeline(draw,first=1){
 const init=async(initial)=>{
  const fps=30, size=new Vector2(1920,1080), manager=new PlaybackManager(), stage=new Stage(), logger=new Logger()
  const errors=[]
  logger.onLogged.subscribe(m=>{if(m.level==='error') errors.push(m.message)})
  manager.fps=fps;manager.state=PlaybackState.Rendering
  stage.configure({size,resolutionScale:1,colorSpace:'srgb',background:HANDOFF?null:'#08282d'})
  const f=createSignal(first), shot=createSignal(initial)
  const sceneDef=makeScene2D(function*(view){draw(view,f,shot); yield* waitFor(1)})
  const scene=new sceneDef.klass({...sceneDef,name:'ake-mechanism',meta:sceneDef.meta.clone(),logger,playback:new PlaybackStatus(manager),
    timeEventsClass:ReadOnlyTimeEvents,sharedWebGLContext:new SharedWebGLContext(logger),size,resolutionScale:1,experimentalFeatures:false})
  manager.setup([scene]);await manager.recalculate();await manager.reset()
  if(HANDOFF){
    const plate=document.createElement('img')
    plate.src=HANDOFF
    plate.width=1920;plate.height=1080
    plate.style.cssText='position:absolute;left:0;top:0'
    document.body.append(plate)
    await plate.decode()
    stage.finalBuffer.style.position='relative'
  }
  document.body.append(stage.finalBuffer)
  await stage.render(scene,null)
  return async spec=>{
    // All properties read the global absolute frame. No incremental tween or wall clock.
    shot(spec);f(spec.f);await stage.render(scene,null)
    if(errors.length)throw Error(errors.join(' / '))
  }
 }
 let ready
 window.seek=async spec=>{ready??=init(spec);const paint=await ready;await paint(spec)}
}
