import Foundation
import PDFKit
import Vision
import CoreGraphics

// OCR a PDF with macOS Vision. Rasterises each page at `scale`x, runs accurate
// text recognition, then reassembles observations into reading order by
// clustering on the vertical midpoint of each bounding box.
let args = CommandLine.arguments
guard args.count >= 2 else { FileHandle.standardError.write("usage: ocr <pdf> [scale]\n".data(using:.utf8)!); exit(2) }
let path = args[1]
let scale: CGFloat = args.count > 2 ? CGFloat(Double(args[2]) ?? 3.0) : 3.0

guard let doc = PDFDocument(url: URL(fileURLWithPath: path)) else {
    FileHandle.standardError.write("cannot open \(path)\n".data(using:.utf8)!); exit(1)
}

for i in 0..<doc.pageCount {
    guard let page = doc.page(at: i) else { continue }
    let rect = page.bounds(for: .mediaBox)
    let w = Int(rect.width * scale), h = Int(rect.height * scale)
    guard w > 0, h > 0,
          let ctx = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8,
                              bytesPerRow: 0, space: CGColorSpaceCreateDeviceRGB(),
                              bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)
    else { continue }
    ctx.setFillColor(CGColor(red:1, green:1, blue:1, alpha:1))
    ctx.fill(CGRect(x:0, y:0, width:CGFloat(w), height:CGFloat(h)))
    ctx.scaleBy(x: scale, y: scale)
    ctx.translateBy(x: -rect.origin.x, y: -rect.origin.y)
    page.draw(with: .mediaBox, to: ctx)
    guard let img = ctx.makeImage() else { continue }

    let req = VNRecognizeTextRequest()
    req.recognitionLevel = .accurate
    req.usesLanguageCorrection = false          // financial tables: do not "fix" digits
    req.recognitionLanguages = ["en-US"]
    let handler = VNImageRequestHandler(cgImage: img, options: [:])
    do { try handler.perform([req]) } catch { continue }
    guard let obs = req.results else { continue }

    // group observations into lines by vertical position
    var items: [(y: CGFloat, x: CGFloat, s: String)] = []
    for o in obs {
        guard let c = o.topCandidates(1).first else { continue }
        let b = o.boundingBox
        items.append((y: b.midY, x: b.minX, s: c.string))
    }
    items.sort { $0.y > $1.y }
    print("=== PAGE \(i+1) ===")
    var line: [(y: CGFloat, x: CGFloat, s: String)] = []
    func flush() {
        guard !line.isEmpty else { return }
        print(line.sorted { $0.x < $1.x }.map { $0.s }.joined(separator: "  "))
        line = []
    }
    for it in items {
        if let f = line.first, abs(f.y - it.y) > 0.006 { flush() }
        line.append(it)
    }
    flush()
}
