import AppKit

let outputPath = CommandLine.arguments.dropFirst().first ?? "build/AppIcon.icns"
let root = URL(fileURLWithPath: outputPath).deletingLastPathComponent()
let iconset = root.appendingPathComponent("AppIcon.iconset")
try? FileManager.default.removeItem(at: iconset)
try FileManager.default.createDirectory(at: iconset, withIntermediateDirectories: true)

let sizes: [(String, CGFloat)] = [
    ("icon_16x16.png", 16),
    ("icon_16x16@2x.png", 32),
    ("icon_32x32.png", 32),
    ("icon_32x32@2x.png", 64),
    ("icon_128x128.png", 128),
    ("icon_128x128@2x.png", 256),
    ("icon_256x256.png", 256),
    ("icon_256x256@2x.png", 512),
    ("icon_512x512.png", 512),
    ("icon_512x512@2x.png", 1024),
]

for (name, size) in sizes {
    let image = NSImage(size: NSSize(width: size, height: size))
    image.lockFocus()
    drawIcon(size: size)
    image.unlockFocus()
    guard
        let tiff = image.tiffRepresentation,
        let bitmap = NSBitmapImageRep(data: tiff),
        let png = bitmap.representation(using: .png, properties: [:])
    else {
        fatalError("Could not render icon \(name)")
    }
    try png.write(to: iconset.appendingPathComponent(name))
}

let process = Process()
process.executableURL = URL(fileURLWithPath: "/usr/bin/iconutil")
process.arguments = ["-c", "icns", iconset.path, "-o", outputPath]
if let devNull = FileHandle(forWritingAtPath: "/dev/null") {
    process.standardOutput = devNull
    process.standardError = devNull
}
try process.run()
process.waitUntilExit()
if process.terminationStatus != 0 {
    let tiffPath = root.appendingPathComponent("AppIcon.tiff")
    let pngPath = iconset.appendingPathComponent("icon_512x512@2x.png")
    let sips = Process()
    sips.executableURL = URL(fileURLWithPath: "/usr/bin/sips")
    sips.arguments = ["-s", "format", "tiff", pngPath.path, "--out", tiffPath.path]
    if let devNull = FileHandle(forWritingAtPath: "/dev/null") {
        sips.standardOutput = devNull
        sips.standardError = devNull
    }
    try sips.run()
    sips.waitUntilExit()

    let tiff2icns = Process()
    tiff2icns.executableURL = URL(fileURLWithPath: "/usr/bin/tiff2icns")
    tiff2icns.arguments = [tiffPath.path, outputPath]
    if let devNull = FileHandle(forWritingAtPath: "/dev/null") {
        tiff2icns.standardOutput = devNull
        tiff2icns.standardError = devNull
    }
    try tiff2icns.run()
    tiff2icns.waitUntilExit()

    try? FileManager.default.removeItem(at: tiffPath)
    if tiff2icns.terminationStatus != 0 {
        print("icon generation failed; PNG iconset is still available at \(iconset.path)")
        exit(0)
    }
}

func drawIcon(size: CGFloat) {
    let rect = CGRect(x: 0, y: 0, width: size, height: size)
    NSColor(red: 0.91, green: 0.96, blue: 1.00, alpha: 1).setFill()
    rect.fill()

    let inset = size * 0.12
    let markRect = rect.insetBy(dx: inset, dy: inset)
    let radius = size * 0.22
    let markPath = NSBezierPath(roundedRect: markRect, xRadius: radius, yRadius: radius)
    let gradient = NSGradient(colors: [
        NSColor(red: 0.04, green: 0.17, blue: 0.32, alpha: 1),
        NSColor(red: 0.04, green: 0.38, blue: 0.68, alpha: 1),
    ])!
    gradient.draw(in: markPath, angle: -35)

    let wave = NSBezierPath()
    wave.lineWidth = size * 0.065
    wave.lineCapStyle = .round
    wave.lineJoinStyle = .round
    wave.move(to: CGPoint(x: size * 0.27, y: size * 0.42))
    wave.curve(
        to: CGPoint(x: size * 0.41, y: size * 0.61),
        controlPoint1: CGPoint(x: size * 0.32, y: size * 0.42),
        controlPoint2: CGPoint(x: size * 0.33, y: size * 0.61)
    )
    wave.curve(
        to: CGPoint(x: size * 0.56, y: size * 0.42),
        controlPoint1: CGPoint(x: size * 0.49, y: size * 0.61),
        controlPoint2: CGPoint(x: size * 0.48, y: size * 0.42)
    )
    wave.curve(
        to: CGPoint(x: size * 0.76, y: size * 0.68),
        controlPoint1: CGPoint(x: size * 0.66, y: size * 0.42),
        controlPoint2: CGPoint(x: size * 0.65, y: size * 0.68)
    )
    NSColor(red: 0.20, green: 0.78, blue: 0.95, alpha: 1).setStroke()
    wave.stroke()

    let paragraph = NSMutableParagraphStyle()
    paragraph.alignment = .center
    let attributes: [NSAttributedString.Key: Any] = [
        .font: NSFont.systemFont(ofSize: size * 0.42, weight: .black),
        .foregroundColor: NSColor(white: 1, alpha: 0.92),
        .paragraphStyle: paragraph,
    ]
    let textRect = CGRect(x: size * 0.25, y: size * 0.25, width: size * 0.50, height: size * 0.48)
    "M".draw(in: textRect, withAttributes: attributes)

    let arrow = NSBezierPath()
    arrow.move(to: CGPoint(x: size * 0.61, y: size * 0.64))
    arrow.line(to: CGPoint(x: size * 0.76, y: size * 0.64))
    arrow.move(to: CGPoint(x: size * 0.70, y: size * 0.72))
    arrow.line(to: CGPoint(x: size * 0.78, y: size * 0.64))
    arrow.line(to: CGPoint(x: size * 0.70, y: size * 0.56))
    arrow.lineWidth = size * 0.035
    arrow.lineCapStyle = .round
    arrow.lineJoinStyle = .round
    NSColor(red: 0.46, green: 0.78, blue: 1.00, alpha: 1).setStroke()
    arrow.stroke()
}
