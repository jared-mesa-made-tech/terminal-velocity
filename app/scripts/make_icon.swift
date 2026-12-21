#!/usr/bin/env swift
// Generate Terminal Velocity's macOS AppIcon.icns from the comet logo (CometShape in UI/BuddyViews.swift).
// Usage: swift app/scripts/make_icon.swift [output.icns]
import AppKit
import CoreGraphics
import Foundation

let outPath = CommandLine.arguments.count > 1 ? CommandLine.arguments[1] : "app/Resources/AppIcon.icns"

func color(_ hex: UInt32, alpha: CGFloat = 1.0) -> CGColor {
    CGColor(
        colorSpace: CGColorSpace(name: CGColorSpace.sRGB)!,
        components: [
            CGFloat((hex >> 16) & 0xFF) / 255.0,
            CGFloat((hex >> 8) & 0xFF) / 255.0,
            CGFloat(hex & 0xFF) / 255.0,
            alpha,
        ]
    )!
}

// One half of the comet (CometShape.comet in UI/BuddyViews.swift); the other half swaps x and y.
let comet: [(CGFloat, CGFloat)] = [
    (3.95, 3.95), (3.94, 3.98), (3.98, 4.05), (5.18, 6.02), (6.77, 8.43), (8.68, 11.17), (11.22, 14.59),
    (11.18, 14.60), (10.56, 14.33), (10.15, 14.12), (9.49, 13.73), (8.73, 13.19), (7.59, 12.26), (6.64, 11.31),
    (5.93, 10.53), (4.28, 8.52), (4.28, 8.55), (4.81, 9.80), (5.71, 11.74), (6.49, 13.19), (7.18, 14.38),
    (8.15, 15.91), (9.69, 18.15), (10.83, 19.65), (11.82, 20.76), (12.17, 21.10), (12.85, 21.70), (13.51, 22.16),
    (13.95, 22.43), (14.68, 22.77), (15.11, 22.92), (15.95, 23.13), (16.53, 23.20), (17.20, 23.23), (17.87, 23.17),
    (18.46, 23.07), (18.97, 22.93), (19.67, 22.64), (20.12, 22.41), (20.66, 22.06), (21.41, 21.41),
]

func drawIcon(size px: Int) -> NSBitmapImageRep {
    let s = CGFloat(px)
    let rep = NSBitmapImageRep(
        bitmapDataPlanes: nil,
        pixelsWide: px,
        pixelsHigh: px,
        bitsPerSample: 8,
        samplesPerPixel: 4,
        hasAlpha: true,
        isPlanar: false,
        colorSpaceName: .deviceRGB,
        bytesPerRow: 0,
        bitsPerPixel: 0
    )!
    rep.size = NSSize(width: s, height: s)

    NSGraphicsContext.saveGraphicsState()
    let ctx = NSGraphicsContext(bitmapImageRep: rep)!.cgContext
    let cs = CGColorSpace(name: CGColorSpace.sRGB)!

    // Flip to top-left origin so CometShape coordinates match SwiftUI directly.
    ctx.translateBy(x: 0, y: s)
    ctx.scaleBy(x: 1, y: -1)

    // Standard macOS Big Sur+ icon inset (~9.7% margin, continuous-feel rounded rect).
    let inset = s * (100.0 / 1024.0)
    let box = CGRect(x: inset, y: inset, width: s - 2 * inset, height: s - 2 * inset)
    let radius = box.width * 0.225
    let squircle = CGPath(roundedRect: box, cornerWidth: radius, cornerHeight: radius, transform: nil)

    // Subtle outer elevation shadow.
    ctx.saveGState()
    ctx.setShadow(offset: CGSize(width: 0, height: -s * 0.018), blur: s * 0.032, color: color(0x000000, alpha: 0.32))
    ctx.addPath(squircle)
    ctx.setFillColor(color(0x1F1E1D))
    ctx.fillPath()
    ctx.restoreGState()

    // Clip to squircle for background + glow + rim.
    ctx.saveGState()
    ctx.addPath(squircle)
    ctx.clip()

    // Claude dark mode charcoal.
    let bgGrad = CGGradient(
        colorsSpace: cs,
        colors: [color(0x3A3936), color(0x262624), color(0x1F1E1D)] as CFArray,
        locations: [0.0, 0.55, 1.0]
    )!
    ctx.drawLinearGradient(
        bgGrad,
        start: CGPoint(x: box.minX, y: box.minY),
        end: CGPoint(x: box.maxX, y: box.maxY),
        options: []
    )

    // Subtle crisp glass inner rim.
    ctx.addPath(squircle)
    ctx.setStrokeColor(color(0xFFFFFF, alpha: 0.14))
    ctx.setLineWidth(max(1.0, s * 0.008))
    ctx.strokePath()

    // The comet, centred: it covers 3.94 to 23.23 of its 28 pt box.
    let k = box.width * 0.66 / 19.29
    let origin = CGPoint(x: box.midX - 13.583 * k, y: box.midY - 13.583 * k)
    func pt(_ p: (CGFloat, CGFloat)) -> CGPoint { CGPoint(x: origin.x + p.0 * k, y: origin.y + p.1 * k) }
    let path = CGMutablePath()
    path.addLines(between: (comet + comet.dropFirst().dropLast().reversed().map { ($0.1, $0.0) }).map(pt))
    path.closeSubpath()
    ctx.addPath(path)
    ctx.setFillColor(color(0xD97757))
    ctx.fillPath()
    let core = pt((17.423, 17.423)), r = 4.375 * k
    ctx.setFillColor(color(0xFAF9F5))
    ctx.fillEllipse(in: CGRect(x: core.x - r, y: core.y - r, width: 2 * r, height: 2 * r))

    ctx.restoreGState()  // unclip squircle
    NSGraphicsContext.restoreGraphicsState()
    return rep
}

let fm = FileManager.default
let tmpDir = URL(fileURLWithPath: NSTemporaryDirectory()).appendingPathComponent("Terminal Velocity-\(ProcessInfo.processInfo.processIdentifier).iconset")
try? fm.removeItem(at: tmpDir)
try fm.createDirectory(at: tmpDir, withIntermediateDirectories: true)

// iconset names: icon_<pt>x<pt>.png and the 2x variant with an "@2x" suffix.
let specs: [(String, Int)] = [16, 32, 128, 256, 512].flatMap { pt in
    [1, 2].map { scale in ("icon_\(pt)x\(pt)\(scale == 2 ? "@" + "2x" : "").png", pt * scale) }
}

for (name, px) in specs {
    let rep = drawIcon(size: px)
    let data = rep.representation(using: .png, properties: [:])!
    try data.write(to: tmpDir.appendingPathComponent(name))
}

let outURL = URL(fileURLWithPath: outPath)
try fm.createDirectory(at: outURL.deletingLastPathComponent(), withIntermediateDirectories: true)

let proc = Process()
proc.executableURL = URL(fileURLWithPath: "/usr/bin/iconutil")
proc.arguments = ["-c", "icns", tmpDir.path, "-o", outURL.path]
try proc.run()
proc.waitUntilExit()
guard proc.terminationStatus == 0 else {
    fputs("iconutil failed with status \(proc.terminationStatus)\n", stderr)
    exit(1)
}

// Keep a 512px preview copy only if TERMINAL_VELOCITY_ICON_PREVIEW is set.
if let preview = ProcessInfo.processInfo.environment["TERMINAL_VELOCITY_ICON_PREVIEW"], !preview.isEmpty {
    try? fm.removeItem(atPath: preview)
    try fm.copyItem(at: tmpDir.appendingPathComponent("icon_512x512.png"), to: URL(fileURLWithPath: preview))
}

try? fm.removeItem(at: tmpDir)
print("wrote \(outURL.path)")
