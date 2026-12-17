// Transparent type layers for a horizontal edit. CoreText uses the installed CJK font.
import Foundation
import CoreText
import CoreGraphics
import ImageIO

struct Cue: Decodable {
    let id: String
    let text: String
    let accent: [String]
    let note: String
    // Optional in-frame reading position, measured from the top left at 1080p.
    let reading: [Double]?
    let position: [Double]?
}
let args = CommandLine.arguments
let url = URL(fileURLWithPath: args[1])
let cues = try JSONDecoder().decode([Cue].self, from: Data(contentsOf: url))
let w=1920, h=1080
let space = CGColorSpace(name:CGColorSpace.sRGB)!
func color(_ r:CGFloat,_ g:CGFloat,_ b:CGFloat,_ a:CGFloat=1) -> CGColor {
    CGColor(colorSpace:space,components:[r/255,g/255,b/255,a])!
}
let cream=color(255,247,225)
let gold=color(255,202,100)
func line(_ txt:String, _ size:CGFloat, _ emphasis:[String], _ base:CGColor) -> CTLine {
    let font=CTFontCreateWithName("PingFangSC-Semibold" as CFString,size,nil)
    let attrs:[NSAttributedString.Key:Any]=[
        NSAttributedString.Key(kCTFontAttributeName as String):font,
        NSAttributedString.Key(kCTForegroundColorAttributeName as String):base,
        NSAttributedString.Key(kCTKernAttributeName as String):1.4]
    let run=NSMutableAttributedString(string:txt,attributes:attrs)
    for s in emphasis {
        let r=(txt as NSString).range(of:s)
        if r.location != NSNotFound {
            run.addAttribute(NSAttributedString.Key(kCTForegroundColorAttributeName as String),value:gold,range:r)
        }
    }
    return CTLineCreateWithAttributedString(run)
}
for item in cues {
  try autoreleasepool {
    let c=CGContext(data:nil,width:w,height:h,bitsPerComponent:8,bytesPerRow:4*w,space:space,bitmapInfo:CGImageAlphaInfo.premultipliedLast.rawValue)!
    func draw(_ txt:String,_ emph:[String],_ cx:Double,_ cy:Double,_ maxw:Double,_ point:Double,_ sub:Bool,_ base:CGColor=cream) {
        if txt.isEmpty {return}
        var fs=point
        var l=line(txt,fs,emph,base)
        var tw=CTLineGetTypographicBounds(l,nil,nil,nil)
        if tw>maxw {
            fs=fs*maxw/tw
            l=line(txt,fs,emph,base);tw=CTLineGetTypographicBounds(l,nil,nil,nil)
        }
        precondition(fs>42)
        let rect=CGRect(x:cx-tw/2-30,y:cy-(fs+33)/2,width:tw+60,height:fs+33)
        if sub {
            c.setFillColor(color(12,22,27,0.82))
            c.addPath(CGPath(roundedRect:rect,cornerWidth:18,cornerHeight:18,transform:nil))
            c.fillPath()
        } else {
            c.saveGState();c.setShadow(offset:CGSize(width:1,height:-2),blur:7,color:color(0,8,12,0.96))
        }
        c.textPosition=CGPoint(x:cx-tw/2,y:cy-fs*0.365)
        CTLineDraw(l,c)
        if !sub {c.restoreGState()}
    }
    if let p=item.position {
        precondition(p.count==4)
        draw(item.text,item.accent,p[0],Double(h)-p[1],p[2],p[3],true)
    } else if let r=item.reading {
        precondition(r.count == 4)
        draw(item.text,[],r[0],Double(h)-r[1],r[2],r[3],false,gold)
    } else {
        draw(item.text,item.accent,960,97,1540,62,true)
    }
    draw(item.note,["上下文窗口","本轮输入"],676,492,839,51,false)
    let file=url.deletingLastPathComponent().appendingPathComponent(item.id+".png")
    let dest=CGImageDestinationCreateWithURL(file as CFURL,"public.png" as CFString,1,nil)!
    CGImageDestinationAddImage(dest,c.makeImage()!,nil)
    guard CGImageDestinationFinalize(dest) else {throw CocoaError(.fileWriteUnknown)}
  }
}
