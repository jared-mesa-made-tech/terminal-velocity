import AppKit
import TerminalVelocityClient
import TerminalVelocityCore
import SwiftUI
import Testing
@testable import TerminalVelocityApp

// MARK: - Contrast (WCAG 2.1 AA)

@Test func onboardingTextMeetsAAContrastInLightAndDark() {
    #expect(abs(OB.contrast(0x000000, 0xFFFFFF) - 21) < 0.01)
    for p in OB.textPairs {
        let light = OB.contrast(p.text.light, p.on.light)
        let dark = OB.contrast(p.text.dark, p.on.dark)
        #expect(light >= 4.5, "\(p.name), light: \(light)")
        #expect(dark >= 4.5, "\(p.name), dark: \(dark)")
    }
}

@Test func heroTextAndControlsStandOut() {
    // The welcome's words sit on the sky; every stop of it passes AA.
    for stop in OB.skyLight { #expect(OB.contrast(OB.heroInkHex.light, stop) >= 4.5) }
    for stop in OB.skyDark { #expect(OB.contrast(OB.heroInkHex.dark, stop) >= 4.5) }
    // Buttons and selected borders against the page: 3:1 for non-text (WCAG 1.4.11).
    #expect(OB.contrast(OB.actionHex.light, OB.surfaceHex.light) >= 3)
    #expect(OB.contrast(OB.actionHex.dark, OB.surfaceHex.dark) >= 3)
    #expect(OB.contrast(OB.okHex.light, OB.cardHex.light) >= 3)
    #expect(OB.contrast(OB.okHex.dark, OB.cardHex.dark) >= 3)
}

// MARK: - VoiceOver labels on every screen
//
// SwiftUI builds its AppKit accessibility tree only for a connected
// accessibility client, so a test process sees an empty tree. Instead every
// onboarding control sets its label and hint through `obControl` (and every
// heading or status through `obLabel`), which records what it set while the
// real view body runs. Each screen is rendered once and the record checked.

@MainActor
func onboardingState() -> AppState {
    KeychainStore.service = "ai.terminal_velocity.onboarding-tests"  // never the real keys
    let suite = "ai.terminal_velocity.app.onboarding-tests"
    let store = UserDefaults(suiteName: suite)!  // never the real settings
    store.removePersistentDomain(forName: suite)
    let s = AppState(store: store)
    s.keyIsSaved = { _ in false }
    s.chatgptSignIn = .chatgpt  // no `codex` process in tests
    s.agentAccounts = [.codex: .signedIn, .claude: .missing, .antigravity: .missing]  // no CLI runs in tests
    s.terminalVelocity.account = .signedIn
    s.speechModel = ""
    s.provider = "OpenAI"
    s.model = "gpt-6-luna"
    s.captureMode = .screen
    s.voiceOn = true
    s.consent = Disclosure.Consent(accepted: Set(s.recipients(includeLive: false)))
    return s
}

/// Renders one screen and returns what it gave VoiceOver. Yields the main
/// actor first, so tests in other suites waiting on the main queue keep running.
@MainActor
func spoken(_ step: OnboardingStep, _ state: AppState) async -> [OBAccessibilityLog.Entry] {
    try? await Task.sleep(nanoseconds: 2_000_000)
    _ = NSApplication.shared
    OBAccessibilityLog.entries = []
    OBAccessibilityLog.recording = true
    defer { OBAccessibilityLog.recording = false }
    var install = SpeechInstall()  // no brain is asked in tests
    for m in LocalSpeechModel.all { install.status(line: "\(m.id) missing") }
    let r = ImageRenderer(content: OnboardingView(state: state, flow: .walked(to: step), previewGrants: [true, false, false],
                                                  speechPreview: install)
        .environment(\.onboardingStatic, true))
    r.scale = 0.25  // only the view bodies matter here, not the pixels
    let image = r.cgImage
    #expect(image != nil, "\(step.name): did not render")
    return OBAccessibilityLog.entries
}

/// What each screen must give VoiceOver, controls and text.
let expectedLabels: [OnboardingStep: [String]] = [
    .agent: ["Step 1 of 3: Claude Code", "Connect Claude Code", "Test Claude", "Continue"],
    .share: ["Step 1 of 3: Claude Code, what is sent", "What is sent, and to whom", "Terminal Velocity sends your screen",
             "Share: Whole screen", "Share: Private mode: one app", "Back", "I understand"],
    .permissions: ["Step 2 of 3: Permissions", "Let Terminal Velocity see, hear and act", "Accessibility: ", "Screen Recording: ",
                   "Microphone: ", "Back", "Continue"],
    .voice: ["Step 3 of 3: Voice", "Talk to it", "to talk, in any app", "Speech to text", "Download Parakeet v3",
             "Skip", "Continue"],
    .practice: ["Practice, optional", "Ready to go", "Mouse: Background", "Mouse: Drive", "Ask what is on my screen",
                "Press Escape twice to stop everything", "asks first", "to open Terminal Velocity from any app",
                "Open Terminal Velocity at login", "Back", "Done"],
]

@MainActor
@Test func everyOnboardingScreenGivesVoiceOverLabelsAndHints() async {
    let state = onboardingState()
    for step in OnboardingStep.allCases {
        let entries = await spoken(step, state)
        let labels = entries.map(\.label)
        #expect(entries.contains { $0.control }, "\(step.name): no controls")
        for want in expectedLabels[step] ?? [] {
            #expect(labels.contains { $0.contains(want) }, "\(step.name): nothing labelled \"\(want)\"")
        }
        for e in entries {
            #expect(!e.label.isEmpty, "\(step.name): an element with no label")
            if e.control { #expect(!(e.hint ?? "").isEmpty, "\(step.name): \"\(e.label)\" has no hint") }
        }
    }
}

@MainActor
@Test func skipIsNeverOfferedOnTheDisclosureOrPermissions() async {
    let state = onboardingState()
    for step in OnboardingStep.allCases {
        let offersSkip = await spoken(step, state).contains { $0.control && $0.label == "Skip" }
        #expect(offersSkip == OnboardingFlow.walked(to: step).canSkip, "\(step.name)")
        if step == .share || step == .permissions { #expect(!offersSkip, "\(step.name) offers Skip") }
    }
}

@MainActor
@Test func theDisclosureShownIsTheDisclosureTextWordForWord() async {
    let state = onboardingState()
    let entries = await spoken(.share, state)
    #expect(entries.contains { $0.label == state.disclosureText })
}

@MainActor
@Test func theFirstPageAsksForTheOneThingMissing() async {
    let state = onboardingState()
    let buttons = ["Install Claude Code", "Sign in to Claude", "Test Claude"]
    for (account, want) in [(AgentAccount.missing, "Install Claude Code"), (.signedOut, "Sign in to Claude"), (.signedIn, "Test Claude")] {
        state.terminalVelocity.account = account
        let controls = await spoken(.agent, state).filter(\.control).map(\.label)
        #expect(controls.filter(buttons.contains) == [want])
    }
}
