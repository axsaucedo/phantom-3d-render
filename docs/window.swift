// Records one window of one program, and nothing else of the screen: window PID SECONDS RATE OUT.rgb
// Prints the size of a picture, then its time in seconds for each. A window that lies under others is recorded whole.
import CoreGraphics
import Foundation

@_silgen_name("CGWindowListCreateImage") func look(_ r: CGRect, _ o: UInt32, _ w: UInt32, _ i: UInt32) -> Unmanaged<CGImage>?
let words = CommandLine.arguments
let pid = Int(words[1])!, seconds = Double(words[2])!, rate = Double(words[3])!
let all = CGWindowListCopyWindowInfo(.optionAll, kCGNullWindowID) as! [[String: Any]]
func high(_ w: [String: Any]) -> Double { (w[kCGWindowBounds as String] as! [String: Double])["Height"]! }
let own = all.filter { $0[kCGWindowOwnerPID as String] as! Int == pid && $0[kCGWindowLayer as String] as! Int == 0 && high($0) > 200 }
guard let window = own.max(by: { high($0) < high($1) }) else { print("no window"); exit(1) }
let id = UInt32(window[kCGWindowNumber as String] as! Int)
FileManager.default.createFile(atPath: words[4], contents: nil)
let out = FileHandle(forWritingAtPath: words[4])!
let start = Date()
var page: CGContext?
for i in 0..<Int(seconds * rate) {
  Thread.sleep(until: start.addingTimeInterval(Double(i) / rate))
  let time = Date().timeIntervalSince(start)
  // 8 asks for this window alone, 1 leaves its shadow out.
  guard let image = look(.null, 8, id, 1)?.takeRetainedValue() else { print("no picture"); exit(1) }
  if page == nil {
    // Half the size on a screen with two pixels for a point. Even, since a film asks for that.
    let wide = image.width / 4 * 2, tall = image.height / 4 * 2
    page = CGContext(data: nil, width: wide, height: tall, bitsPerComponent: 8, bytesPerRow: wide * 4, space: CGColorSpace(name: CGColorSpace.sRGB)!, bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)
    page!.interpolationQuality = .medium
    print(wide, tall)
  }
  page!.draw(image, in: CGRect(x: 0, y: 0, width: page!.width, height: page!.height))
  out.write(Data(bytes: page!.data!, count: page!.bytesPerRow * page!.height))
  print(time)
}
