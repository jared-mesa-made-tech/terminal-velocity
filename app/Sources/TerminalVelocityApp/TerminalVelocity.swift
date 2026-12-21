import TerminalVelocityClient
import TerminalVelocityCore
import SwiftUI

/// Terminal Velocity: Terminal Velocity's fast mode. Runs `terminal-velocity talk`, one live Claude Code session
/// (Haiku by default) that drives the Mac through Terminal Velocity's one-call act-and-look tool, and turns on
/// hands-free listening (tap the talk shortcut). Uses the Claude plan Claude Code is signed in with.
final class TerminalVelocity: ObservableObject {
    /// The one model: fast enough to feel live. There is no picker on purpose.
    static let model = "claude-haiku-5-5"
    static let installCommand = "curl -fsSL https://claude.ai/install.sh | bash"
    static let flag = NSHomeDirectory() + "/.config/terminalvelocity/talk-forward"
    static let port = 8870
    static let changed = Notification.Name("TerminalVelocityChanged")
    static let screenChanged = Notification.Name("TerminalVelocityScreenChanged")

    struct Screen: Identifiable {
        let id: UInt32
        let name: String
    }

    /// The displays to pick from, main first. id 0 = follow the mouse.
    static func screens() -> [Screen] {
        NSScreen.screens.compactMap { s in
            guard let n = s.deviceDescription[NSDeviceDescriptionKey("NSScreenNumber")] as? NSNumber else { return nil }
            let size = "\(Int(s.frame.width))×\(Int(s.frame.height))"
            return Screen(id: n.uint32Value, name: "\(s.localizedName) (\(size))")
        }
    }

    private let defaults = UserDefaults.standard
    @Published var on: Bool {
        didSet {
            guard on != oldValue else { return }
            defaults.set(on, forKey: "terminalVelocity")
            on ? start() : stop()
            NotificationCenter.default.post(name: Self.changed, object: nil)
        }
    }
    /// Terminal Velocity v2: the display Terminal Velocity works on (0 = the one your mouse is on, as before).
    @Published var screen: UInt32 {
        didSet {
            guard screen != oldValue else { return }
            defaults.set(Int(screen), forKey: "terminalVelocityScreen")
            NotificationCenter.default.post(name: Self.screenChanged, object: nil)
        }
    }
    @Published private(set) var running = false
    @Published private(set) var problem: String?
    private var process: Process?

    /// Claude Code on this Mac: missing, signed out, signed in.
    @Published var account: AgentAccount = .checking
    private var checkingAccount = false

    enum Test: Equatable { case idle, running, passed, failed(String) }
    @Published var test: Test = .idle

    var testLine: String {
        switch test {
        case .idle: return "Sends one short hello and waits for the answer."
        case .running: return "Waiting for Claude to answer."
        case .passed: return "Claude answered. You are ready."
        case .failed(let why): return why
        }
    }

    /// One line for the main panel and Settings.
    var statusLine: String {
        guard on else { return "Off" }
        switch account {
        case .missing: return "Claude Code is not installed. See Settings"
        case .signedOut: return "Claude Code is signed out. See Settings"
        default: return problem ?? (running ? "Ready: talk or type" : "Starting")
        }
    }

    /// Asks Claude Code itself (`claude auth status`); its sign-in files are never opened.
    func checkAccount() {
        guard !checkingAccount else { return }
        checkingAccount = true
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            let home = NSHomeDirectory()
            let nvm = (try? FileManager.default.contentsOfDirectory(atPath: home + "/.nvm/versions/node"))?
                .map { "\(home)/.nvm/versions/node/\($0)/bin" } ?? []
            let found = AgentAccounts.check(.claude, env: ProcessInfo.processInfo.environment, home: home, nvmBins: nvm)
            DispatchQueue.main.async {
                guard let self else { return }
                self.checkingAccount = false
                // A slow answer is not a sign-out: keep what was known.
                if found == .timedOut, self.account != .checking { return }
                if self.account != found { self.account = found }
            }
        }
    }

    /// A real round trip, so an expired sign-in shows up in setup and not on the first request.
    func runTest() {
        guard test != .running else { return }
        test = .running
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            let home = NSHomeDirectory()
            var env = Self.environment()
            env["HOME"] = home
            let r = CLIProbe.run("/usr/bin/env", ["claude", "-p", "--model", Self.model, "--tools", "", "--setting-sources", "",
                                                   "Reply with the one word: ready"],
                                 environment: env, directory: home, timeout: 45)
            DispatchQueue.main.async {
                guard let self else { return }
                if let r, r.exitCode == 0, !r.output.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                    self.test = .passed
                } else {
                    self.test = .failed(r == nil ? "Claude did not answer in 45 seconds. Check your internet and try again."
                                        : "Claude Code could not answer. Sign in again, then test once more.")
                }
            }
        }
    }

    /// The environment Claude runs in: the usual install folders on PATH, and no API key, so it always uses the
    /// account Claude Code is signed in with.
    static func environment() -> [String: String] {
        var env = ProcessInfo.processInfo.environment
        let home = NSHomeDirectory()
        let nvm = ((try? FileManager.default.contentsOfDirectory(atPath: home + "/.nvm/versions/node")) ?? [])
            .sorted(by: >).map { "\(home)/.nvm/versions/node/\($0)/bin" }
        let dirs = ["\(home)/.local/bin", "/opt/homebrew/bin", "/usr/local/bin", "\(home)/.npm-global/bin", "\(home)/.bun/bin",
                    "\(home)/.volta/bin"] + nvm
        env["PATH"] = dirs.joined(separator: ":") + ":" + (env["PATH"] ?? "/usr/bin:/bin")
        env["ANTHROPIC_API_KEY"] = nil
        env["ANTHROPIC_AUTH_TOKEN"] = nil
        return env
    }

    /// Opens Terminal on one command the user can read and answer. No Automation permission is needed.
    static func runInTerminal(_ command: String, name: String) {
        let file = FileManager.default.temporaryDirectory.appendingPathComponent("\(name).command")
        let path = "$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$HOME/.npm-global/bin:$HOME/.bun/bin:$HOME/.volta/bin"
        let script = "#!/bin/zsh -l\nexport PATH=\"\(path):$PATH\"\necho '\(command)'\n\(command)\n"
            + "echo\necho 'You can close this window and go back to Terminal Velocity.'\n"
        guard (try? script.write(to: file, atomically: true, encoding: .utf8)) != nil else { return }
        try? FileManager.default.setAttributes([.posixPermissions: 0o700], ofItemAtPath: file.path)
        NSWorkspace.shared.open(file)
    }

    init() {
        on = defaults.object(forKey: "terminalVelocity") as? Bool ?? true
        screen = UInt32(max(0, defaults.integer(forKey: "terminalVelocityScreen")))
    }

    /// At app launch: start it again when it was on.
    /// The look of a running session, for pictures of the panel; starts nothing.
    func showReady() {
        account = .signedIn
        running = true
    }

    func resume() {
        checkAccount()
        if on { start() }
    }

    func start() {
        guard process?.isRunning != true else { return }
        Self.freePort()
        do {
            let cmd = try BrainProcess.tool(["talk", "--model", Self.model, "--exit-with-parent"])
            let p = Process()
            p.executableURL = URL(fileURLWithPath: cmd.executable)
            p.arguments = cmd.arguments
            let env = Self.environment()
            p.environment = env
            let logURL = URL(fileURLWithPath: NSHomeDirectory() + "/Library/Logs/TerminalVelocity/talk.log")
            FileManager.default.createFile(atPath: logURL.path, contents: nil)
            if let log = try? FileHandle(forWritingTo: logURL) {
                p.standardOutput = log
                p.standardError = log
            }
            p.terminationHandler = { [weak self] _ in
                DispatchQueue.main.async {
                    guard let self, self.process === p else { return }
                    self.running = false
                    self.process = nil
                    if self.on { self.problem = "Claude stopped. Switch it off and on again. Details: ~/Library/Logs/TerminalVelocity/talk.log" }
                }
            }
            try p.run()
            process = p
            running = true
            problem = nil
        } catch {
            running = false
            problem = "Could not start Terminal Velocity: \(error.localizedDescription)"
        }
    }

    func stop() {
        let p = process
        process = nil
        p?.terminate()
        running = false
        problem = nil
        try? FileManager.default.removeItem(atPath: Self.flag)
    }

    /// A Terminal Velocity left over from an earlier run holds the port: end it first.
    static func freePort() {
        let lsof = Process()
        lsof.executableURL = URL(fileURLWithPath: "/usr/sbin/lsof")
        lsof.arguments = ["-ti", "tcp:\(port)", "-sTCP:LISTEN"]
        let pipe = Pipe()
        lsof.standardOutput = pipe
        lsof.standardError = FileHandle.nullDevice
        guard (try? lsof.run()) != nil else { return }
        lsof.waitUntilExit()
        let out = String(data: pipe.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8) ?? ""
        for pid in out.split(whereSeparator: \.isNewline).compactMap({ Int32($0) }) { kill(pid, SIGTERM) }
        if !out.isEmpty { usleep(400_000) }
    }
}

/// Settings > Claude Code.
struct ClaudePane: View {
    @ObservedObject var tv: TerminalVelocity

    var body: some View {
        Form {
            Section(header: FormHeader("Claude Code")) {
                Toggle("Claude is on", isOn: $tv.on)
                LabeledContent("Status") { Text(tv.statusLine).foregroundStyle(tv.running ? P.landed : P.ink3) }
                LabeledContent("Account") {
                    HStack(spacing: 8) {
                        Text(accountText).foregroundStyle(P.ink2)
                        if tv.account == .missing {
                            Button("Install") { TerminalVelocity.runInTerminal(TerminalVelocity.installCommand, name: "Install Claude Code") }
                        } else if !tv.account.signedIn && tv.account != .checking {
                            Button("Sign in") { TerminalVelocity.runInTerminal("claude auth login", name: "Sign in to Claude") }
                        }
                        Button("Check again") { tv.checkAccount() }
                    }
                }
                LabeledContent("Test") {
                    Button(tv.test == .running ? "Testing" : "Test Claude") { tv.runTest() }.disabled(tv.test == .running)
                }
                Text(tv.testLine).font(T.callout).foregroundStyle(P.ink2)
            }
            Section(header: FormHeader("How it runs")) {
                Text("It uses the Claude account Claude Code is signed in with, on Claude Haiku for speed. There is no API key.")
                    .font(T.callout).foregroundStyle(P.ink2)
                LabeledContent("Start fresh") {
                    Button("Restart Claude") { tv.stop(); tv.start() }.disabled(!tv.on)
                }
            }
        }
        .onAppear { tv.checkAccount() }
    }

    var accountText: String {
        switch tv.account {
        case .checking: return "Checking"
        case .missing: return "Not installed"
        case .signedIn: return "Signed in"
        case .signedOut: return "Signed out"
        default: return "Could not check"
        }
    }
}

/// Settings > General: the display it works on.
struct ScreenSection: View {
    @ObservedObject var tv: TerminalVelocity
    var body: some View {
        Section(header: FormHeader("Screen")) {
            Picker("Works on", selection: $tv.screen) {
                Text("The screen my mouse is on").tag(UInt32(0))
                ForEach(TerminalVelocity.screens()) { Text($0.name).tag($0.id) }
            }
        }
    }
}
