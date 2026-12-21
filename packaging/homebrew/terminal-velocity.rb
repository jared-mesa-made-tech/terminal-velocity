# Homebrew cask template, filled at release: the Release workflow sets `version`
# and `sha256` (the SHA-256 of TerminalVelocity-macOS.dmg as listed in SHA256SUMS) and
# attaches the filled terminal-velocity.rb to the release. The zero placeholder below
# never matches a real download, so an unfilled cask fails closed.
cask "terminal_velocity" do
  version "0.0.0"
  sha256 "0000000000000000000000000000000000000000000000000000000000000000"

  url "https://github.com/jared-mesa-made-tech/terminal-velocity/releases/download/v#{version}/TerminalVelocity-macOS.dmg",
      verified: "github.com/jared-mesa-made-tech/terminal-velocity/"
  name "Terminal Velocity"
  desc "Open-source voice and screen agent that clicks and types in your apps"
  homepage "https://terminal_velocity.run/"

  livecheck do
    url :url
    strategy :github_latest
  end

  depends_on arch: :arm64
  depends_on macos: ">= :sonoma"

  app "TerminalVelocity.app"

  zap trash: [
    "~/.config/terminal_velocity",
    "~/.terminalvelocity",
    "~/Library/Application Support/TerminalVelocity",
    "~/Library/Logs/TerminalVelocity",
    "~/Library/Preferences/ai.terminal_velocity.app.plist",
  ]

  caveats <<~EOS
    Terminal Velocity is not notarized yet. The first time you open it, macOS blocks it:
    open System Settings > Privacy & Security and click Open Anyway.
  EOS
end
