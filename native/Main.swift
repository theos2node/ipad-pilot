import AppKit
import Foundation
import Security

@main final class PilotApp: NSObject, NSApplicationDelegate {
    var window: NSWindow!
    var label: NSTextField!
    var backend: Process?
    var timer: Timer?
    var token = ""
    var polling = false
    var connection = ""
    let directory = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Application Support/iPad Pilot")
    static func main() {
        let app = NSApplication.shared
        let delegate = PilotApp()
        app.delegate = delegate
        app.setActivationPolicy(.regular)
        app.run()
    }
    func applicationDidFinishLaunching(_ notification: Notification) {
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 440, height: 250), styleMask: [.titled, .closable, .miniaturizable], backing: .buffered, defer: false)
        window.title = "iPad Pilot · Lite"
        window.isReleasedWhenClosed = false
        label = NSTextField(wrappingLabelWithString: "Starting…")
        label.frame = NSRect(x: 20, y: 90, width: 400, height: 140)
        label.font = .monospacedSystemFont(ofSize: 12, weight: .regular)
        window.contentView?.addSubview(label)
        for (i, item) in [("Reconnect", #selector(reconnect)), ("Stop", #selector(stop)), ("Copy MCP URL", #selector(copyURL)), ("Quit", #selector(quit))].enumerated() {
            let button = NSButton(title: item.0, target: self, action: item.1)
            button.frame = NSRect(x: 15 + i * 105, y: 25, width: 105, height: 32)
            window.contentView?.addSubview(button)
        }
        let menu = NSMenu()
        let root = NSMenuItem(); menu.addItem(root)
        let submenu = NSMenu(); root.submenu = submenu
        submenu.addItem(withTitle: "Show status", action: #selector(show), keyEquivalent: "s").target = self
        submenu.addItem(withTitle: "Stop control", action: #selector(stop), keyEquivalent: ".").target = self
        submenu.addItem(withTitle: "Quit", action: #selector(quit), keyEquivalent: "q").target = self
        NSApp.mainMenu = menu
        window.center(); window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        start()
        timer = Timer.scheduledTimer(withTimeInterval: 10, repeats: true) { [weak self] _ in self?.poll() }
        timer?.tolerance = 3
        poll()
    }
    func start() {
        do {
            try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
            if FileManager.default.fileExists(atPath: directory.appendingPathComponent("service.json").path) {
                return // launchd owns the backend; closing this UI must not stop it.
            }
            var bytes = [UInt8](repeating: 0, count: 32)
            guard SecRandomCopyBytes(kSecRandomDefault, bytes.count, &bytes) == errSecSuccess else { throw NSError(domain: "Random", code: 1) }
            token = bytes.map { String(format: "%02x", $0) }.joined()
            let tokenFile = directory.appendingPathComponent("admin.token")
            try token.write(to: tokenFile, atomically: true, encoding: .utf8)
            try FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: tokenFile.path)
            let process = Process()
            let candidates = ["/opt/homebrew/bin/python3", "/opt/homebrew/bin/python3.14", "/usr/bin/python3"]
            process.executableURL = URL(fileURLWithPath: candidates.first { FileManager.default.isExecutableFile(atPath: $0) } ?? "/usr/bin/python3")
            process.arguments = [Bundle.main.resourceURL!.appendingPathComponent("backend.py").path, "--data-dir", directory.path, "--admin-token-file", tokenFile.path, "--parent-pid", String(ProcessInfo.processInfo.processIdentifier)]
            var env = ProcessInfo.processInfo.environment
            env["PATH"] = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
            env["PYTHONDONTWRITEBYTECODE"] = "1"
            env["DEVELOPER_DIR"] = "/Applications/Xcode-27.1.0-Beta.app/Contents/Developer"
            process.environment = env
            let log = directory.appendingPathComponent("app.log")
            FileManager.default.createFile(atPath: log.path, contents: nil, attributes: [.posixPermissions: 0o600])
            let handle = try FileHandle(forWritingTo: log)
            process.standardOutput = handle; process.standardError = handle
            try process.run(); backend = process
        } catch { label.stringValue = "Service failed: \(error.localizedDescription)" }
    }
    func request(_ path: String, body: [String: Any]? = nil, completion: @escaping (Data?) -> Void) {
        token = (try? String(contentsOf: directory.appendingPathComponent("admin.token"), encoding: .utf8).trimmingCharacters(in: .whitespacesAndNewlines)) ?? ""
        var request = URLRequest(url: URL(string: "http://127.0.0.1:8769/local/" + path)!)
        request.timeoutInterval = 5
        request.setValue(token, forHTTPHeaderField: "X-Pilot-Admin")
        if let body = body {
            request.httpMethod = "POST"; request.setValue("application/json", forHTTPHeaderField: "Content-Type")
            request.httpBody = try? JSONSerialization.data(withJSONObject: body)
        }
        URLSession.shared.dataTask(with: request) { data, response, _ in DispatchQueue.main.async { completion((response as? HTTPURLResponse)?.statusCode == 200 ? data : nil) } }.resume()
    }
    func poll() {
        guard !polling else { return }
        polling = true
        request("status") { [weak self] data in
            guard let self = self else { return }; self.polling = false
            guard let data = data, let s = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] else {
                self.label.stringValue = "Service: \(self.backend?.isRunning == true ? "starting / unavailable" : "stopped")\nCheck ~/Library/Application Support/iPad Pilot/app.log"; return
            }
            self.connection = s["mcp_url"] as? String ?? ""
            let phase = s["phase"] as? String ?? "waiting"
            let tunnel = s["tunnel_ready"] as? Bool ?? false
            let device = (s["device"] as? [String: Any])?["model"] as? String ?? ((s["usb_detected"] as? Bool == true) ? "Detected · preparing control" : "No wired iPad")
            let profile = (s["profile"] as? [String: Any])?["name"] as? String ?? "General"
            let summary = "\(phase == "ready" && tunnel && s["control_verified"] as? Bool == true ? "All systems up" : "Needs attention")\n\nUSB: \(device)\nControl: \(s["message"] as? String ?? phase)\nMCP: \(s["tunnel_message"] as? String ?? "unconfigured")\nProfile: \(profile)"
            if self.label.stringValue != summary { self.label.stringValue = summary }
        }
    }
    @objc func reconnect() { request("resume", body: [:]) { _ in self.poll() } }
    @objc func stop() { request("stop", body: [:]) { _ in self.poll() } }
    @objc func show() { window.makeKeyAndOrderFront(nil); poll() }
    @objc func copyURL() { guard !connection.isEmpty else { return }; NSPasteboard.general.clearContents(); NSPasteboard.general.setString(connection, forType: .string) }
    @objc func quit() { NSApp.terminate(nil) }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { false }
    func applicationWillTerminate(_ notification: Notification) { timer?.invalidate(); if backend?.isRunning == true { backend?.terminate() } }
}
