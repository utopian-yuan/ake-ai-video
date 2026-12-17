/** Bake an offline Motion Canvas page for the existing 制作/画面.cjs frame clock.
 * Usage: node 构建.cjs <entry.js> <output.html> [handoff.png]
 * This adapter never launches a server or an encoder. */
const fs=require('node:fs'),path=require('node:path')
const cli=process.argv.slice(2)
if(cli.length<2||cli.length>3||!cli[1].endsWith('.html')||path.resolve(cli[0])===path.resolve(cli[1]))
  throw Error('参数为 源文件 输出页.html [交接帧.png]')
const modules=path.resolve(process.env.MC_MODULES||path.join(__dirname,'node_modules'))
for(const [key,expected] of Object.entries(require('./package.json').dependencies)){
  const pkg=path.join(modules,key,'package.json')
  if(!fs.existsSync(pkg)||require(pkg).version!==expected)
    throw Error('需要 '+key+'@'+expected+'，在项目根目录执行 npm ci --prefix 制作/原理动画 --ignore-scripts')
}
const {buildSync}=require(path.resolve(modules,'esbuild'))
let data=''
if(cli[2]){
  const png=fs.readFileSync(cli[2])
  if(png.length<24||png.toString('hex',0,8)!=='89504e470d0a1a0a'||png.readUInt32BE(16)!==1920||png.readUInt32BE(20)!==1080)
    throw Error('交接请用同版本三维镜头的 1920×1080 PNG 原帧，避免缩放错位')
  data='data:image/png;base64,'+png.toString('base64')
}
const js=buildSync({entryPoints:[path.resolve(cli[0])],write:false,platform:'browser',bundle:true,format:'iife',target:'es2022',
  loader:{'.glsl':'text','.vert':'text','.frag':'text','.css':'empty'},legalComments:'inline',nodePaths:[path.resolve(modules)],
  define:{'import.meta.hot':'undefined','process.env.NODE_ENV':'"production"',HANDOFF:JSON.stringify(data)}}).outputFiles[0].text
const html='<!DOCTYPE html><html lang="zh-CN"><meta charset="utf-8"><style>html,body{margin:0;overflow:hidden;background:#08282d}canvas{display:block}</style><body><script>'+js.replaceAll(/<\/script/gi,'<\\/script')+'</script></body></html>'
fs.writeFileSync(cli[1],html)
