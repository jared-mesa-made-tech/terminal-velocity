import AppKit
import SwiftUI

/// The comet logo, in a 28 pt box: three flames and a round head. It mirrors exactly across the diagonal, so only one
/// half is stored. The cursor has a thin cream outline with one soft end, which fills the gaps between
/// the flames; its tip, by (3, 3), is the hotspot. scripts/make_icon.swift has the same numbers.
public struct CometShape: Shape {
    public static let center = CGPoint(x: 17.423, y: 17.423)
    public static let coreRadius: CGFloat = 4.375
    // comet-points-begin
    static let comet: [(CGFloat, CGFloat)] = [
        (3.95, 3.95), (3.94, 3.98), (3.98, 4.05), (5.18, 6.02), (6.77, 8.43), (8.68, 11.17), (11.22, 14.59),
        (11.18, 14.60), (10.56, 14.33), (10.15, 14.12), (9.49, 13.73), (8.73, 13.19), (7.59, 12.26), (6.64, 11.31),
        (5.93, 10.53), (4.28, 8.52), (4.28, 8.55), (4.81, 9.80), (5.71, 11.74), (6.49, 13.19), (7.18, 14.38),
        (8.15, 15.91), (9.69, 18.15), (10.83, 19.65), (11.82, 20.76), (12.17, 21.10), (12.85, 21.70), (13.51, 22.16),
        (13.95, 22.43), (14.68, 22.77), (15.11, 22.92), (15.95, 23.13), (16.53, 23.20), (17.20, 23.23), (17.87, 23.17),
        (18.46, 23.07), (18.97, 22.93), (19.67, 22.64), (20.12, 22.41), (20.66, 22.06), (21.41, 21.41),
    ]
    /// The cursor's flames: the comet with its sides following the outline, so the cream stays thin and even.
    static let flames: [(CGFloat, CGFloat)] = [
        (3.95, 3.95), (3.98, 4.05), (5.18, 6.02), (6.77, 8.43), (8.68, 11.17), (11.22, 14.59), (11.18, 14.60),
        (10.56, 14.33), (10.15, 14.12), (9.49, 13.73), (8.73, 13.19), (7.59, 12.26), (6.64, 11.32), (5.93, 10.53),
        (3.76, 7.90), (3.92, 8.62), (4.12, 9.34), (4.38, 10.15), (4.67, 10.91), (5.38, 12.51), (6.28, 14.23),
        (7.28, 15.89), (8.45, 17.56), (9.59, 18.99), (10.22, 19.70), (10.79, 20.30), (11.47, 20.94), (12.17, 21.53),
        (12.84, 22.02), (13.50, 22.43), (14.17, 22.76), (14.84, 23.01), (15.50, 23.19), (16.20, 23.30), (16.92, 23.34),
        (17.63, 23.29), (18.34, 23.17), (19.03, 22.97), (19.70, 22.69), (20.33, 22.34), (20.93, 21.91), (21.44, 21.44),
    ]
    static let outline: [(CGFloat, CGFloat)] = [
        (3.15, 3.15), (2.99, 3.35), (2.87, 3.58), (2.72, 4.28), (2.65, 5.35), (2.71, 6.59), (2.85, 7.70),
        (3.08, 8.83), (3.41, 9.96), (3.83, 11.14), (4.39, 12.45), (5.01, 13.70), (5.74, 15.02), (6.56, 16.36),
        (7.43, 17.64), (8.32, 18.80), (9.23, 19.89), (10.18, 20.91), (10.94, 21.63), (11.69, 22.25), (12.43, 22.79),
        (13.15, 23.22), (13.89, 23.58), (14.64, 23.85), (15.39, 24.05), (16.17, 24.16), (16.99, 24.20), (17.79, 24.14),
        (18.57, 24.01), (19.35, 23.77), (20.08, 23.47), (20.80, 23.07), (21.45, 22.60), (22.06, 22.06),
    ]
    // comet-points-end

    public enum Part: Sendable {
        /// The flames and head; the same with the round core cut out (the menu bar); the cream around it all, which
        /// fills the gaps between the flames (the cursor).
        case comet, hollow, flames, outline
    }
    let part: Part
    public init(_ part: Part = .comet) { self.part = part }

    public func path(in rect: CGRect) -> Path {
        let k = rect.width / 28
        let half = part == .outline ? Self.outline : part == .flames ? Self.flames : Self.comet
        var path = Path()
        path.addLines((half + half.dropFirst().dropLast().reversed().map { ($0.1, $0.0) })
            .map { CGPoint(x: rect.minX + $0.0 * k, y: rect.minY + $0.1 * k) })
        path.closeSubpath()
        if part == .hollow {
            let r = Self.coreRadius * k, c = Self.center
            path.addEllipse(in: CGRect(x: rect.minX + c.x * k - r, y: rect.minY + c.y * k - r, width: 2 * r, height: 2 * r))
        }
        return path
    }
}

/// The logo on no background: an orange comet with a cream core, and a cream outline when it is the cursor.
public struct CometLogo<S: ShapeStyle>: View {
    let trail: S
    let outlined: Bool
    public init(trail: S, outlined: Bool = false) {
        self.trail = trail
        self.outlined = outlined
    }
    public var body: some View {
        GeometryReader { g in
            let k = g.size.width / 28
            if outlined { CometShape(.outline).fill(Theme.Palette.cream) }
            CometShape(outlined ? .flames : .comet).fill(trail)
            Circle().fill(Theme.Palette.cream)
                .frame(width: 2 * CometShape.coreRadius * k, height: 2 * CometShape.coreRadius * k)
                .position(x: CometShape.center.x * k, y: CometShape.center.y * k)
        }
    }
}

/// Inner glyph: pause bars, check or "!".
struct BuddyGlyph: View {
    let state: BuddyState
    var body: some View {
        Group {
            switch state {
            case .paused, .waiting:
                HStack(spacing: 2.2) {
                    RoundedRectangle(cornerRadius: 0.8).frame(width: 2.2, height: 7)
                    RoundedRectangle(cornerRadius: 0.8).frame(width: 2.2, height: 7)
                }
            case .error:
                Text("!").font(.system(size: 10, weight: .heavy))
            case .done:
                Image(systemName: "checkmark").font(.system(size: 7.5, weight: .heavy))
            default:
                EmptyView()
            }
        }
        .foregroundStyle(Theme.Palette.coreInk)
        .position(CometShape.center)
        .transition(.scale.combined(with: .opacity))
    }
}

/// The companion: the logo with its state effects. 28 x 28, tip at (3, 3).
public struct BuddyView: View {
    public let state: BuddyState
    public var micLevel: Double = 0
    public var time: Double = 0
    public var breath: Double = 0
    public var burst: Double? = nil  // seconds since a done burst started

    public init(state: BuddyState, micLevel: Double = 0, time: Double = 0, breath: Double = 0, burst: Double? = nil) {
        self.state = state
        self.micLevel = micLevel
        self.time = time
        self.breath = breath
        self.burst = burst
    }

    var glow: (Color, CGFloat, CGFloat) {
        switch state {
        case .waiting, .paused: return (Theme.Palette.hold.opacity(0.45), 7, 4)
        case .error: return (Theme.Palette.cutaway.opacity(0.4), 6, 4)
        case .working: return (Theme.Palette.canopy.opacity(0.55), 10, 6)
        default: return (Theme.Palette.canopy.opacity(0.40), 6, 4)
        }
    }

    public var body: some View {
        let reduce = Theme.Motion.reduce
        ZStack {
            if state == .listening {
                let lv = micLevel
                Circle().stroke(Theme.Palette.canopy, lineWidth: 1.6)
                    .frame(width: 22, height: 22)
                    .scaleEffect(reduce ? 1.3 : 1 + lv * 0.9)
                    .opacity(reduce ? 0.2 + lv * 0.5 : 0.55)
                    .position(CometShape.center)
                if !reduce {
                    Circle().stroke(Theme.Palette.canopy, lineWidth: 1.2)
                        .frame(width: 22, height: 22)
                        .scaleEffect(1.3 + lv * 1.3)
                        .opacity(0.22)
                        .position(CometShape.center)
                }
            }
            if let b = burst, b < 0.6 {
                Circle().stroke(Theme.Palette.landed, lineWidth: 2)
                    .frame(width: 22, height: 22)
                    .scaleEffect(0.6 + 1.6 * (b / 0.6))
                    .opacity(0.5 * (1 - b / 0.6))
                    .position(CometShape.center)
            }
            // Two stacked fills so state colour crossfades instead of interpolating gradients.
            CometLogo(trail: Theme.Gradient.body(for: .idle), outlined: true).opacity(state.usesCanopy ? 1 : 0)
            CometLogo(trail: Theme.Gradient.body(for: state), outlined: true).opacity(state.usesCanopy ? 0 : 1)
            if state == .thinking {
                ShimmerBand(time: time).frame(width: 28, height: 28).clipped().mask(CometShape())
            }
            if Theme.Accessibility.increaseContrast {
                CometShape(.outline).stroke(Theme.Palette.ink.opacity(0.6), lineWidth: 1.4)
            }
            BuddyGlyph(state: state)
        }
        .frame(width: 28, height: 28)
        .compositingGroup()
        .shadow(color: .black.opacity(0.35), radius: 1.2, y: 0.6)  // keeps the cream edge visible on white
        .shadow(color: glow.0, radius: glow.1, y: glow.2)
        .scaleEffect(1 + 0.035 * breath, anchor: UnitPoint(x: CometShape.center.x / 28, y: CometShape.center.y / 28))
        .offset(y: -1.5 * breath)
        .animation(.easeInOut(duration: Theme.Duration.fast), value: state)
        .accessibilityHidden(true)
    }
}

extension BuddyState {
    var usesCanopy: Bool { !(self == .waiting || self == .paused || self == .error) }
}

/// A light band sweeping across at 115 degrees every 1.1 s.
struct ShimmerBand: View {
    let time: Double
    var body: some View {
        let phase: Double = time.truncatingRemainder(dividingBy: 1.1) / 1.1
        let colors: [Color] = [Color.clear, Color.white.opacity(0.8), Theme.Palette.sky.opacity(0.5), Color.clear]
        let x: CGFloat = -24 + 48 * CGFloat(phase)
        return LinearGradient(colors: colors, startPoint: .leading, endPoint: .trailing)
            .frame(width: 14, height: 48)
            .rotationEffect(.degrees(25))
            .offset(x: x)
            .frame(width: 28, height: 28)
    }
}

/// Capsule under the buddy: state dot, word, stop button.
public struct LabelPill: View {
    public let state: BuddyState
    public let text: String
    public var time: Double = 0
    public var onStop: () -> Void

    public init(state: BuddyState, text: String, time: Double = 0, onStop: @escaping () -> Void) {
        self.state = state
        self.text = text
        self.time = time
        self.onStop = onStop
    }

    public var body: some View {
        HStack(spacing: 7) {
            Circle().fill(state.dot).frame(width: 6, height: 6)
                .opacity(state == .listening ? 0.55 + 0.45 * cos(2 * .pi * time / 1.2) : 1)
            labelText
            Button(action: onStop) {
                ZStack {
                    Circle().fill(Theme.Palette.ink.opacity(0.10))
                    RoundedRectangle(cornerRadius: 1.5).fill(Theme.Palette.ink).frame(width: 7, height: 7)
                }
                .frame(width: 18, height: 18)
            }
            .buttonStyle(.plain)
            .accessibilityLabel("Stop task")
        }
        .padding(.leading, 10)
        .padding(.trailing, 4)
        .frame(height: 26)
        .floatingSurface(Capsule(), material: .ultraThinMaterial)
        .fixedSize()
        .accessibilityElement(children: .combine)
        .accessibilityLabel("Terminal Velocity, \(text)")
    }

    @ViewBuilder var labelText: some View {
        let t = Text(text).font(Theme.Typography.label).foregroundStyle(Theme.Palette.ink)
        if state == .thinking && !Theme.Motion.reduce {
            let phase = time.truncatingRemainder(dividingBy: 1.1) / 1.1
            t.overlay(
                LinearGradient(stops: [.init(color: .clear, location: max(0, phase - 0.25)),
                                       .init(color: Theme.Palette.sky, location: phase),
                                       .init(color: .clear, location: min(1, phase + 0.25))],
                               startPoint: .leading, endPoint: .trailing)
                    .mask(t)
            )
        } else {
            t.contentTransition(.interpolate)
        }
    }
}

/// Countdown ring + summary + Cancel / Now. Replaces the label pill.
public struct ConfirmPill: View {
    public let summary: String
    public let remaining: Double
    public let total: Double
    public var hovering = false
    public var onApprove: (BuddyModel.ConfirmSource) -> Void
    public var onCancel: () -> Void

    public init(summary: String, remaining: Double, total: Double, hovering: Bool = false,
                onApprove: @escaping (BuddyModel.ConfirmSource) -> Void, onCancel: @escaping () -> Void)
    {
        self.summary = summary
        self.remaining = remaining
        self.total = total
        self.hovering = hovering
        self.onApprove = onApprove
        self.onCancel = onCancel
    }

    public var body: some View {
        let secs = Int(remaining.rounded(.up))
        HStack(spacing: 8) {
            ZStack {
                Circle().stroke(hovering ? Theme.Palette.hold.opacity(0.2) : Theme.Palette.ink.opacity(0.12), lineWidth: 2.2)
                Circle().trim(from: 0, to: total > 0 ? remaining / total : 0)
                    .stroke(Theme.Palette.hold, style: StrokeStyle(lineWidth: 2.2, lineCap: .round))
                    .rotationEffect(.degrees(-90))
                Text("\(secs)").font(Theme.Typography.monoStrong).foregroundStyle(Theme.Palette.ink)
            }
            .frame(width: 22, height: 22)
            Text(summary).font(Theme.Typography.label).foregroundStyle(Theme.Palette.ink).lineLimit(1)
            Text("in \(secs) s").font(Theme.Typography.callout.monospacedDigit()).foregroundStyle(Theme.Palette.ink2)
            Rectangle().fill(Theme.Palette.hairlineStrong).frame(width: 0.5, height: 18)
            Button("Cancel", action: onCancel)
                .buttonStyle(PillTextButton(color: Theme.Palette.ink, filled: true))
                .keyboardShortcut(.cancelAction)
            // No Return shortcut: a Return still on its way from the agent's
            // own typed line must never approve. Esc still cancels.
            Button("Now") { onApprove(Self.buttonSource()) }
                .buttonStyle(PillTextButton(color: Theme.Palette.canopy, filled: false))
        }
        .padding(.leading, 6)
        .padding(.trailing, 6)
        .frame(height: 34)
        .floatingSurface(Capsule(), material: .ultraThinMaterial)
        .fixedSize()
        .accessibilityElement(children: .contain)
        .accessibilityLabel("Terminal Velocity wants to \(summary.lowercased()) in \(secs) seconds")
        .accessibilityAction(named: "Cancel", onCancel)
        .accessibilityAction(named: "Do it now") { onApprove(.accessibility) }
    }

    /// A click, or a key on the focused button (full keyboard access).
    static func buttonSource() -> BuddyModel.ConfirmSource {
        switch (NSApp as NSApplication?)?.currentEvent?.type {
        case .keyDown?, .keyUp?: return .key
        default: return .click
        }
    }
}

struct PillTextButton: ButtonStyle {
    let color: Color
    let filled: Bool
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(Theme.Typography.label)
            .foregroundStyle(color)
            .padding(.horizontal, 9)
            .frame(height: 22)
            .background(Capsule().fill(filled ? Theme.Palette.ink.opacity(configuration.isPressed ? 0.14 : 0.07) : .clear))
            .contentShape(Capsule())
    }
}

/// Rounded bubble with a tail toward the buddy.
public struct BubbleShape: Shape {
    public var tailOnLeft: Bool
    public func path(in r: CGRect) -> Path {
        let tail: CGFloat = 8
        let rect = CGRect(x: tailOnLeft ? r.minX + tail : r.minX, y: r.minY, width: r.width - tail, height: r.height)
        var p = Path(roundedRect: rect, cornerRadius: min(Theme.Radius.bubble, rect.height / 2), style: .continuous)
        let cy = r.midY
        if tailOnLeft {
            p.move(to: CGPoint(x: rect.minX + 1, y: cy - 5))
            p.addQuadCurve(to: CGPoint(x: r.minX, y: cy), control: CGPoint(x: rect.minX - 2, y: cy - 1))
            p.addQuadCurve(to: CGPoint(x: rect.minX + 1, y: cy + 5), control: CGPoint(x: rect.minX - 2, y: cy + 1))
        } else {
            p.move(to: CGPoint(x: rect.maxX - 1, y: cy - 5))
            p.addQuadCurve(to: CGPoint(x: r.maxX, y: cy), control: CGPoint(x: rect.maxX + 2, y: cy - 1))
            p.addQuadCurve(to: CGPoint(x: rect.maxX - 1, y: cy + 5), control: CGPoint(x: rect.maxX + 2, y: cy + 1))
        }
        return p
    }
}

public struct SpeechBubble: View {
    public let bubble: BuddyModel.Bubble
    public let time: Double
    public let tailOnLeft: Bool

    public var body: some View {
        let shown = String(bubble.text.prefix(bubble.visible(at: time)))
        HStack(spacing: 1) {
            Text(shown)
                .font(Theme.Typography.bubble)
                .foregroundStyle(bubble.style == .transcript ? Theme.Palette.ink2 : Theme.Palette.ink)
            if bubble.style == .transcript {
                Rectangle().fill(Theme.Palette.canopy).frame(width: 1.5, height: 15)
                    .opacity(time.truncatingRemainder(dividingBy: 1) < 0.5 ? 1 : 0)
            }
        }
        .lineLimit(4)
        .frame(maxWidth: 240 - 24, alignment: .leading)
        .fixedSize(horizontal: false, vertical: true)
        .padding(.vertical, 9)
        .padding(.leading, 12 + (tailOnLeft ? 8 : 0))
        .padding(.trailing, 12 + (tailOnLeft ? 0 : 8))
        .floatingSurface(BubbleShape(tailOnLeft: tailOnLeft), material: .regularMaterial)
        .opacity(bubble.opacity(at: time))
        .offset(y: -4 * (1 - bubble.opacity(at: time)))
        .accessibilityHidden(true)
    }
}
