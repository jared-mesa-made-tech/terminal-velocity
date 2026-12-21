import AppKit
import TerminalVelocityClient
import TerminalVelocityCore
import SwiftUI

/// Step 1, Claude Code: is it installed, is it signed in, and does it answer. The page checks by itself every two
/// seconds, so it moves on as soon as the Terminal window is done. Continue needs all but the test, which is optional.
extension OnboardingView {
    var claude: TerminalVelocity { state.terminalVelocity }

    @ViewBuilder var agentStep: some View { ClaudeSetupStep(tv: state.terminalVelocity) }
}

struct ClaudeSetupStep: View {
    @ObservedObject var tv: TerminalVelocity
    @Environment(\.onboardingStatic) var isStatic

    var installed: Bool { ![.missing, .checking].contains(tv.account) }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            step(1, "Install Claude Code",
                 installed ? "Found on this Mac." : tv.account == .checking ? "Looking for it on this Mac."
                    : "Opens Terminal and runs Anthropic's own installer. It takes about a minute.",
                 done: installed, current: tv.account == .missing) {
                Button("Install") { TerminalVelocity.runInTerminal(TerminalVelocity.installCommand, name: "Install Claude Code") }
                    .buttonStyle(OBPrimaryButton())
                    .obControl("Install Claude Code", hint: "Opens Terminal and runs \(TerminalVelocity.installCommand)")
            }
            step(2, "Sign in with your Claude account",
                 tv.account.signedIn ? "Signed in. No API key needed."
                    : "Opens Terminal and your browser. Sign in there, then come back here.",
                 done: tv.account.signedIn, current: installed && !tv.account.signedIn) {
                Button("Sign in") { TerminalVelocity.runInTerminal("claude auth login", name: "Sign in to Claude") }
                    .buttonStyle(OBPrimaryButton())
                    .obControl("Sign in to Claude", hint: "Opens Terminal and runs claude auth login")
            }
            step(3, "Test it", tv.testLine, done: tv.test == .passed, current: tv.account.signedIn) {
                Button(tv.test == .running ? "Testing" : "Test Claude") { tv.runTest() }
                    .buttonStyle(OBPrimaryButton())
                    .disabled(tv.test == .running)
                    .obControl("Test Claude", hint: "Sends one short hello to Claude. Nothing from your screen is sent.")
            }
            VStack(alignment: .leading, spacing: 12) {
                fact("bolt.fill", "Runs on Claude Haiku",
                     "Claude's fastest model stays ready in the background, so it reacts right away.")
                fact("brain.head.profile", "Learns your requests",
                     "When a job takes 3 or more steps, it remembers how it did it. Next time you ask, it's faster. "
                         + "What it learns is saved on this Mac.")
            }
            .padding(.vertical, 6)
            Text("Terminal Velocity only asks Claude Code whether it is signed in. It never opens your sign-in files.")
                .font(.callout).foregroundStyle(OB.ink2).fixedSize(horizontal: false, vertical: true)
        }
        .task {
            guard !isStatic else { return }
            while !Task.isCancelled {
                tv.checkAccount()
                try? await Task.sleep(for: .seconds(2))
            }
        }
    }

    /// How it works, in a line each.
    func fact(_ icon: String, _ title: String, _ detail: String) -> some View {
        HStack(alignment: .top, spacing: 14) {
            Image(systemName: icon).font(.system(size: 16, weight: .semibold)).foregroundStyle(OB.action)
                .frame(width: 40).padding(.top, 2).accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 2) {
                Text(title).font(.system(.body, weight: .semibold)).foregroundStyle(OB.ink)
                Text(detail).font(.callout).foregroundStyle(OB.ink2).fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(.horizontal, 14)
        .accessibilityElement(children: .combine)
    }

    func step<B: View>(_ n: Int, _ title: String, _ detail: String, done: Bool, current: Bool,
                       @ViewBuilder button: () -> B) -> some View {
        HStack(spacing: 14) {
            Group {
                if done { Image(systemName: "checkmark").font(.system(size: 15, weight: .bold)) } else {
                    Text("\(n)").font(.system(.title3, weight: .bold))
                }
            }
            .foregroundStyle(OB.ink).frame(width: 40, height: 40)
            .background(RoundedRectangle(cornerRadius: 10).fill(OB.surface)).accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 3) {
                Text(title).font(.system(.title3, weight: .semibold)).foregroundStyle(OB.ink)
                Text(detail).font(.callout).foregroundStyle(OB.ink2).fixedSize(horizontal: false, vertical: true)
            }
            .accessibilityElement(children: .combine)
            Spacer(minLength: 8)
            if done { OBStatusTag(on: true, onText: "Done") } else if current { button() }
        }
        .padding(14)
        .background(RoundedRectangle(cornerRadius: 14).fill(current && !done ? OB.cardOn : OB.card))
        .overlay(RoundedRectangle(cornerRadius: 14).stroke(done ? OB.ok : current ? OB.action : OB.line, lineWidth: current || done ? 2 : 1))
        .opacity(done || current ? 1 : 0.55)
    }
}
