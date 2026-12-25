// Looks at one window, by its number, as often as it can, and counts the looks in which the picture is missing: gaps WINDOW X Y SECONDS
// X and Y are where the picture of probe.py starts. Its sky is purple in every frame, and the empty terminal is not.
import CoreGraphics
import Foundation
@_silgen_name("CGWindowListCreateImage") func look(_ r: CGRect, _ o: UInt32, _ w: UInt32, _ i: UInt32) -> Unmanaged<CGImage>?
let a = CommandLine.arguments.dropFirst().map { Double($0)! }
let end = Date().addingTimeInterval(a[3])
var looks = 0, none = 0, part = 0, last = Data(), kinds = Set<Int>()
while Date() < end {
  guard let image = look(.null, 8, UInt32(a[0]), 1)?.takeRetainedValue(), let data = image.dataProvider?.data as Data? else { continue }
  var sky = 0, hash = Hasher()
  // Points of the sky above and beside the scene in all four frames, and a row through the truck to tell the frames apart.
  for (dx, dy) in [(20, 15), (500, 8), (1000, 15), (20, 300), (1000, 300), (20, 620), (500, 620), (1000, 620)] {
    let at = (Int(a[2]) + dy) * image.bytesPerRow + (Int(a[1]) + dx) * 4
    if Int(data[at]) > Int(data[at + 1]) + 10 { sky += 1 }
  }
  let row = (Int(a[2]) + 250) * image.bytesPerRow
  hash.combine(data[row..<row + 4000])
  kinds.insert(hash.finalize())
  looks += 1
  none += sky == 0 ? 1 : 0
  part += sky > 0 && sky < 8 ? 1 : 0
}
print("looks \(looks), nothing there \(none), a part there \(part), different pictures \(kinds.count)")
