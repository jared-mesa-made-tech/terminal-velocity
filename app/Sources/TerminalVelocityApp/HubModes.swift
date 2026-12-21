import TerminalVelocityClient
import TerminalVelocityCore
import SwiftUI

/// The main panel's switches: Claude on or off, Overlays, and how it uses the mouse.
struct HubModes: View {
    @ObservedObject var state: AppState
    @ObservedObject var tv: TerminalVelocity

    static let modes: [InputMode] = [.background, .drive]

    var body: some View {
        VStack(alignment: .leading, spacing: 7) {
            row("Claude", tv.statusLine, on: tv.on && tv.running && tv.problem == nil,
                isOn: Binding(get: { tv.on }, set: { tv.on = $0 }), label: "Claude")
            row("Overlays", state.overlaysPreferred ? "Shows what it is doing on every job" : "Only when you ask or they help",
                on: state.overlaysPreferred, isOn: $state.overlaysPreferred, label: "Overlays preferred")
                .disabled(!tv.on).opacity(tv.on ? 1 : 0.4)
                .padding(.bottom, 3)
            ModeSegments(mode: $state.mode, driveAllowed: state.driveConsent, modes: Self.modes)
            Text(state.mode == .drive ? "Uses your real mouse and keyboard. Move to take over."
                 : "Works inside the app in front. Your pointer stays put.")
                .font(T.callout).foregroundStyle(P.ink2)
        }
    }

    func row(_ title: String, _ detail: String, on: Bool, isOn: Binding<Bool>, label: String) -> some View {
        HStack(spacing: 8) {
            Circle().fill(on ? P.canopy : P.ink3).frame(width: 6, height: 6)
            VStack(alignment: .leading, spacing: 1) {
                Text(title).font(T.label).foregroundStyle(P.ink)
                Text(detail).font(T.caption).foregroundStyle(P.ink2).lineLimit(2)
            }
            Spacer()
            Toggle("", isOn: isOn).toggleStyle(.switch).controlSize(.small).labelsHidden().tint(P.canopy)
                .accessibilityLabel(label)
        }
    }
}
