import AppKit
import Foundation
struct Mark {
 var kind: String; var points: [NSPoint]; var color: NSColor; var width: CGFloat; var text: String
}
class Canvas: NSView {
 var image: NSImage!; var marks = [Mark](); var redo = [[Mark]](); var undo = [[Mark]]()
 var tool = "畫筆"; var ink = NSColor.systemRed; var thickness: CGFloat = 4; var active: Mark?
 override var isFlipped: Bool { true }
 var frameRect: NSRect { let s = image.size; let k = min(bounds.width/s.width,bounds.height/s.height); return NSRect(x:(bounds.width-s.width*k)/2,y:(bounds.height-s.height*k)/2,width:s.width*k,height:s.height*k) }
 func point(_ e:NSEvent)->NSPoint { let p=convert(e.locationInWindow,from:nil); let r=frameRect; return NSPoint(x:max(0,min(1,(p.x-r.minX)/r.width)),y:max(0,min(1,(p.y-r.minY)/r.height))) }
 func checkpoint(){ undo.append(marks); redo.removeAll() }
 func back(){ if let m=undo.popLast(){redo.append(marks);marks=m;needsDisplay=true} }
 func forward(){if let m=redo.popLast(){undo.append(marks);marks=m;needsDisplay=true}}
 override func mouseDown(with e:NSEvent){
  guard frameRect.contains(convert(e.locationInWindow,from:nil)) else{return}; let p=point(e)
  if tool == "橡皮擦" { if let i=marks.indices.reversed().first(where:{ hit(marks[$0],p) }) {checkpoint();marks.remove(at:i);needsDisplay=true};return }
  if tool == "文字" { let a=NSAlert();a.messageText="輸入畫面文字";let f=NSTextField(frame:NSRect(x:0,y:0,width:320,height:26));a.accessoryView=f;a.addButton(withTitle:"確定");a.addButton(withTitle:"取消");a.window.initialFirstResponder=f;if a.runModal() == .alertFirstButtonReturn && !f.stringValue.isEmpty {checkpoint();marks.append(Mark(kind:tool,points:[p],color:ink,width:thickness,text:f.stringValue));needsDisplay=true};return }
  active=Mark(kind:tool,points:[p,p],color:ink,width:thickness,text:"");needsDisplay=true
 }
 func hit(_ m:Mark,_ p:NSPoint)->Bool { let r=frameRect; let xs=m.points.map{$0.x};let ys=m.points.map{$0.y};let pad:CGFloat=18/max(1,min(r.width,r.height));return p.x >= (xs.min() ?? 0)-pad && p.x <= (xs.max() ?? 0)+pad+(m.kind == "文字" ? 0.2:0) && p.y >= (ys.min() ?? 0)-pad && p.y <= (ys.max() ?? 0)+pad+(m.kind == "文字" ? 0.06:0) }
 override func mouseDragged(with e:NSEvent){guard var m=active else{return};if m.kind == "畫筆"{m.points.append(point(e))}else{m.points[1]=point(e)};active=m;needsDisplay=true}
 override func mouseUp(with e:NSEvent){guard active != nil else{return};mouseDragged(with:e);if let m=active{checkpoint();marks.append(m)};active=nil;needsDisplay=true}
 func render(_ r:NSRect, _ list:[Mark]){
  image.draw(in:r,from:.zero,operation:.sourceOver,fraction:1,respectFlipped:true,hints:nil)
  NSGraphicsContext.saveGraphicsState();NSBezierPath(rect:r).addClip()
  for m in list {let ps=m.points.map{NSPoint(x:r.minX+$0.x*r.width,y:r.minY+$0.y*r.height)};guard let a=ps.first,let b=ps.last else{continue};let w=m.width*r.width/900;m.color.setStroke();m.color.setFill();let path=NSBezierPath();path.lineWidth=max(1,w);path.lineCapStyle = .round;path.lineJoinStyle = .round
   let rect=NSRect(x:min(a.x,b.x),y:min(a.y,b.y),width:abs(a.x-b.x),height:abs(a.y-b.y))
   switch m.kind {case "文字": (m.text as NSString).draw(at:a,withAttributes:[.font:NSFont.boldSystemFont(ofSize:max(12,w*5)),.foregroundColor:m.color,.strokeColor:NSColor.black,.strokeWidth:-2]);case "圓圈":path.appendOval(in:rect);path.stroke();case "方框":path.appendRect(rect);path.stroke();case "箭頭":path.move(to:a);path.line(to:b);let angle=atan2(b.y-a.y,b.x-a.x);let l=max(12,w*4);for d in [-0.55,0.55]{path.move(to:b);path.line(to:NSPoint(x:b.x-l*cos(angle+d),y:b.y-l*sin(angle+d)))};path.stroke();default:path.move(to:a);for p in ps.dropFirst(){path.line(to:p)};path.stroke()}
  };NSGraphicsContext.restoreGraphicsState()
 }
 override func draw(_ dirtyRect:NSRect){NSColor.black.setFill();bounds.fill();if image != nil{render(frameRect,marks+(active.map{[$0]} ?? []))}}
 func png()->Data? {guard let cg=image.cgImage(forProposedRect:nil,context:nil,hints:nil),let rep=NSBitmapImageRep(bitmapDataPlanes:nil,pixelsWide:cg.width,pixelsHigh:cg.height,bitsPerSample:8,samplesPerPixel:4,hasAlpha:true,isPlanar:false,colorSpaceName:.deviceRGB,bytesPerRow:0,bitsPerPixel:0),let ctx=NSGraphicsContext(bitmapImageRep:rep) else{return nil};NSGraphicsContext.saveGraphicsState();NSGraphicsContext.current=NSGraphicsContext(cgContext:ctx.cgContext,flipped:true);let tr=NSAffineTransform();tr.translateX(by:0,yBy:CGFloat(cg.height));tr.scaleX(by:1,yBy:-1);tr.concat();render(NSRect(x:0,y:0,width:cg.width,height:cg.height),marks);NSGraphicsContext.restoreGraphicsState();return rep.representation(using:.png,properties:[:]) }
}
struct Entry:Codable {var time:String;var seconds:Double;var note:String;var image:String;var original:String;var source:String}
class Studio:NSObject,NSApplicationDelegate,NSWindowDelegate {
 let args=CommandLine.arguments;let canvas=Canvas();let note=NSTextView();let location=NSTextField(labelWithString:"");let remember=NSButton(checkboxWithTitle:"記住此影片的儲存位置",target:nil,action:nil);let prefs=UserDefaults.standard
 var folder:URL!;var win:NSWindow!;var source="";var tc="";var seconds=0.0;var shot:URL!;var jump:URL!;var stem:String{URL(fileURLWithPath:source).deletingPathExtension().lastPathComponent};var key:String{"folder:"+source};var historyURL:URL{folder.appendingPathComponent(stem+"_修改註解.txt")}
 func alert(_ s:String){let a=NSAlert();a.messageText=s;a.runModal()}
 func button(_ title:String,_ action:Selector)->NSButton{NSButton(title:title,target:self,action:action)}
 func row(_ views:[NSView])->NSStackView{let s=NSStackView(views:views);s.orientation = .horizontal;s.spacing=8;return s}
 func applicationDidFinishLaunching(_ n:Notification){
  guard args.count>=6 else{NSApp.terminate(nil);return};shot=URL(fileURLWithPath:args[1]);source=args[2];tc=args[3];seconds=Double(args[4]) ?? 0;jump=URL(fileURLWithPath:args[5]);guard let img=NSImage(contentsOf:shot) else{alert("無法讀取截圖");NSApp.terminate(nil);return};canvas.image=img
  folder=URL(fileURLWithPath:prefs.string(forKey:key) ?? URL(fileURLWithPath:source).deletingLastPathComponent().path);location.stringValue=folder.path;location.lineBreakMode = .byTruncatingMiddle;remember.state = .on
  let tools=NSPopUpButton();tools.addItems(withTitles:["畫筆","箭頭","圓圈","方框","文字","橡皮擦"]);tools.target=self;tools.action=#selector(changeTool(_:));let color=NSColorWell();color.color=canvas.ink;color.target=self;color.action=#selector(changeColor(_:));let width=NSSlider(value:4,minValue:1,maxValue:20,target:self,action:#selector(changeWidth(_:)))
  let toolbar=row([tools,color,NSTextField(labelWithString:"粗細"),width,button("復原",#selector(back)),button("重做",#selector(forward)),button("清除",#selector(clear)),button("歷史紀錄",#selector(history))]);width.widthAnchor.constraint(equalToConstant:110).isActive=true
  let scroll=NSScrollView();scroll.documentView=note;scroll.hasVerticalScroller=true;scroll.borderType = .bezelBorder;note.isRichText=false;note.font=NSFont.systemFont(ofSize:15);note.autoresizingMask=[.width];scroll.heightAnchor.constraint(equalToConstant:75).isActive=true
  let pathRow=row([location,button("選擇資料夾…",#selector(choose))]);location.setContentCompressionResistancePriority(.defaultLow,for:.horizontal)
  let bottom=row([remember,NSView(),button("取消",#selector(cancel)),button("儲存修改紀錄",#selector(save))]);let stack=NSStackView(views:[NSTextField(labelWithString:stem+"   |   "+tc),toolbar,canvas,NSTextField(labelWithString:"修改意見"),scroll,pathRow,bottom]);stack.orientation = .vertical;stack.alignment = .leading;stack.spacing=8;stack.edgeInsets=NSEdgeInsets(top:12,left:12,bottom:12,right:12)
  win=NSWindow(contentRect:NSRect(x:0,y:0,width:1000,height:740),styleMask:[.titled,.closable,.resizable,.miniaturizable],backing:.buffered,defer:false);win.title="IINA Review Studio";win.contentView=stack;win.minSize=NSSize(width:760,height:540);win.delegate=self;for v in [toolbar as NSView,canvas,scroll,pathRow,bottom]{v.widthAnchor.constraint(equalTo:stack.widthAnchor,constant:-24).isActive=true};canvas.setContentHuggingPriority(.defaultLow,for:.vertical);canvas.heightAnchor.constraint(greaterThanOrEqualToConstant:240).isActive=true;win.level = .floating;win.center();win.makeKeyAndOrderFront(nil);win.orderFrontRegardless();NSApp.activate(ignoringOtherApps:true)
  if prefs.string(forKey:key)==nil{choose()}
 }
 @objc func changeTool(_ s:NSPopUpButton){canvas.tool=s.titleOfSelectedItem ?? "畫筆"}
 @objc func changeColor(_ s:NSColorWell){canvas.ink=s.color}
 @objc func changeWidth(_ s:NSSlider){canvas.thickness=CGFloat(s.doubleValue)}
 @objc func back(){canvas.back()};@objc func forward(){canvas.forward()};@objc func clear(){canvas.checkpoint();canvas.marks=[];canvas.needsDisplay=true}
 @objc func choose(){let p=NSOpenPanel();p.canChooseDirectories=true;p.canChooseFiles=false;p.canCreateDirectories=true;p.directoryURL=folder;if p.runModal() == .OK,let u=p.url{folder=u;location.stringValue=u.path}}
 func entries() throws->[Entry]{
  guard FileManager.default.fileExists(atPath:historyURL.path) else{return []}
  let content=try String(contentsOf:historyURL,encoding:.utf8)
  let regex=try NSRegularExpression(pattern:"(?m)^\\[([0-9]+:[0-9]+:[0-9]+\\.[0-9]+)\\] ([\\s\\S]*?)\\n圖片：([^\\n]+)$")
  let ns=content as NSString
  return regex.matches(in:content,range:NSRange(location:0,length:ns.length)).compactMap{m in
   let t=ns.substring(with:m.range(at:1));let p=t.split(separator:":").compactMap{Double($0)}
   guard p.count==3 else{return nil}
   return Entry(time:t,seconds:p[0]*3600+p[1]*60+p[2],note:ns.substring(with:m.range(at:2)),image:ns.substring(with:m.range(at:3)),original:"",source:source)
  }
 }
 @objc func history(){do{let list=try entries().filter{$0.source==source};if list.isEmpty{alert("此資料夾尚無本影片的紀錄");return};let a=NSAlert();a.messageText="選擇歷史紀錄";let p=NSPopUpButton(frame:NSRect(x:0,y:0,width:440,height:28));p.addItems(withTitles:list.map{$0.time+"  "+String($0.note.prefix(50))});a.accessoryView=p;a.addButton(withTitle:"跳轉影片");a.addButton(withTitle:"開啟標示圖片");a.addButton(withTitle:"取消");let r=a.runModal();let e=list[p.indexOfSelectedItem];if r == .alertFirstButtonReturn{try String(e.seconds).write(to:jump,atomically:true,encoding:.utf8);NSApp.terminate(nil)}else if r == .alertSecondButtonReturn{NSWorkspace.shared.open(folder.appendingPathComponent(e.image))}}catch{alert(error.localizedDescription)}}
 @objc func cancel(){NSApp.terminate(nil)}
 func windowWillClose(_ n:Notification){NSApp.terminate(nil)}
 @objc func save(){do{guard let data=canvas.png() else{alert("無法輸出 PNG");return};let fm=FileManager.default;let base=stem+"_"+tc.replacingOccurrences(of:":",with:"-");var name=base;var i=2;while fm.fileExists(atPath:folder.appendingPathComponent(name+".png").path) || fm.fileExists(atPath:folder.appendingPathComponent(name+"_原始.png").path){name=base+"_\(i)";i+=1};let image=name+".png";let text=note.string.isEmpty ? "請參考畫面標示":note.string;let txt=folder.appendingPathComponent(stem+"_修改註解.txt");let old=fm.fileExists(atPath:txt.path) ? try String(contentsOf:txt,encoding:.utf8):"";try data.write(to:folder.appendingPathComponent(image),options:.withoutOverwriting);try (old+"[\(tc)] \(text)\n圖片：\(image)\n\n").write(to:txt,atomically:true,encoding:.utf8);if remember.state == .on{prefs.set(folder.path,forKey:key)}else{prefs.removeObject(forKey:key)};NSApp.terminate(nil)}catch{alert("儲存失敗（可能已有部分檔案寫入）：\n"+error.localizedDescription)}}
}
let app=NSApplication.shared;let delegate=Studio();app.delegate=delegate;app.setActivationPolicy(.regular);app.run()
