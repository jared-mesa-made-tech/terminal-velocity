import Foundation
import TerminalVelocityClient
import TerminalVelocityCore
import Testing
@testable import TerminalVelocityApp

/// Claude Code is the only brain: whatever an older version saved, the app starts on it, with no key and no first pick.
@MainActor @Test(arguments: [nil, "OpenAI", "Demo", "Local"] as [String?])
func theAppAlwaysStartsOnClaudeCode(saved: String?) {
    KeychainStore.service = "ai.terminalvelocity.first-model-tests"  // never the real keys
    let suite = "ai.terminalvelocity.app.first-model-tests.\(saved ?? "none")"
    let store = UserDefaults(suiteName: suite)!
    store.removePersistentDomain(forName: suite)
    defer { store.removePersistentDomain(forName: suite) }
    if let saved {
        store.set(saved, forKey: "provider")
        store.set("some-model", forKey: "model")
        store.set(true, forKey: "onboarded")
    }
    let s = AppState(store: store)
    #expect(s.provider == BrainLaunch.claudeCode)
    #expect(s.providerSpec == "claude-code:claude-haiku-5-5")
    #expect(!s.providerPickedForMe)
    #expect(s.recipients(includeLive: false) == ["Anthropic"])
    #expect(BrainLaunch.brainKeyAccounts(provider: s.provider, liveProvider: "openai").isEmpty)
    #expect(s.brainArguments.suffix(4) == ["--stt", "off", "--decider", "local"])
}
