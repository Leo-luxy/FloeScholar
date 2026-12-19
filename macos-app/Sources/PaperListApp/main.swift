import AppKit
import Foundation
import UniformTypeIdentifiers
import WebKit

final class PaperListWindowController: NSWindowController, NSWindowDelegate, WKUIDelegate, WKNavigationDelegate, WKScriptMessageHandler {
    let webView: WKWebView
    private let baseURL: String
    private var topConstraint: NSLayoutConstraint?

    init(urlString: String, title: String = "FloeScholar") {
        self.baseURL = urlString

        let contentController = WKUserContentController()
        let config = WKWebViewConfiguration()
        config.userContentController = contentController
        config.preferences.setValue(true, forKey: "developerExtrasEnabled")

        self.webView = WKWebView(frame: NSRect(x: 0, y: 0, width: 1440, height: 900), configuration: config)
        self.webView.setValue(false, forKey: "drawsBackground")
        self.webView.translatesAutoresizingMaskIntoConstraints = false

        let window = NSWindow(
            contentRect: NSRect(x: 0, y: 0, width: 1440, height: 900),
            styleMask: [.titled, .closable, .miniaturizable, .resizable, .fullSizeContentView],
            backing: .buffered,
            defer: false
        )
        window.title = title
        window.titleVisibility = .hidden
        window.titlebarAppearsTransparent = true
        window.isMovableByWindowBackground = false
        window.isOpaque = false
        window.backgroundColor = .clear
        window.minSize = NSSize(width: 960, height: 620)

        // 原生 macOS 窗口底层透景磨砂（Liquid Glass Window Underlay），配合 WebView 透明玻璃层次
        let glassBaseView = NSVisualEffectView(frame: NSRect(x: 0, y: 0, width: 1440, height: 900))
        glassBaseView.material = .underWindowBackground
        glassBaseView.blendingMode = .behindWindow
        glassBaseView.state = .active
        glassBaseView.wantsLayer = true
        glassBaseView.addSubview(self.webView)

        let topCons = self.webView.topAnchor.constraint(equalTo: glassBaseView.topAnchor, constant: 0)
        NSLayoutConstraint.activate([
            topCons,
            self.webView.leadingAnchor.constraint(equalTo: glassBaseView.leadingAnchor),
            self.webView.trailingAnchor.constraint(equalTo: glassBaseView.trailingAnchor),
            self.webView.bottomAnchor.constraint(equalTo: glassBaseView.bottomAnchor),
        ])
        self.topConstraint = topCons

        window.contentView = glassBaseView
        window.center()

        super.init(window: window)
        window.delegate = self
        contentController.add(self, name: "paperlistNative")
        self.webView.uiDelegate = self
        self.webView.navigationDelegate = self

        if let url = URL(string: urlString) {
            self.webView.load(URLRequest(url: url))
        }
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) {
        fatalError("init(coder:) has not been implemented")
    }

    private func updateSafeTopInset() {
        DispatchQueue.main.async { [weak self] in
            guard let self = self, let win = self.window else { return }
            let isFS = win.styleMask.contains(.fullScreen)
            if isFS {
                let inset = max(0, win.frame.height - win.contentLayoutRect.maxY)
                self.topConstraint?.constant = inset
                self.webView.evaluateJavaScript("document.documentElement.dataset.nativeFullscreen = 'true';", completionHandler: nil)
            } else {
                self.topConstraint?.constant = 0
                self.webView.evaluateJavaScript("document.documentElement.dataset.nativeFullscreen = 'false';", completionHandler: nil)
            }
        }
    }

    func windowDidEnterFullScreen(_ notification: Notification) {
        updateSafeTopInset()
    }

    func windowDidExitFullScreen(_ notification: Notification) {
        updateSafeTopInset()
    }

    func windowDidResize(_ notification: Notification) {
        if window?.styleMask.contains(.fullScreen) == true {
            updateSafeTopInset()
        }
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        updateSafeTopInset()
    }

    func openPaper(paperId: String) {
        let escaped = paperId.replacingOccurrences(of: "'", with: "\\'")
        let js = "window.__paperlistOpenPaper && window.__paperlistOpenPaper('\(escaped)');"
        webView.evaluateJavaScript(js, completionHandler: nil)
    }

    func windowWillClose(_ notification: Notification) {
        webView.configuration.userContentController.removeScriptMessageHandler(forName: "paperlistNative")
        AppDelegate.shared?.removeWindowController(self)
    }

    // 支持网页 <input type="file"> 唤起原生 macOS NSOpenPanel
    func webView(
        _ webView: WKWebView,
        runOpenPanelWith parameters: WKOpenPanelParameters,
        initiatedByFrame frame: WKFrameInfo,
        completionHandler: @escaping ([URL]?) -> Void
    ) {
        let panel = NSOpenPanel()
        panel.canChooseFiles = true
        panel.canChooseDirectories = false
        panel.allowsMultipleSelection = parameters.allowsMultipleSelection
        panel.allowedContentTypes = [UTType.pdf, UTType.image, UTType.plainText, UTType.text]
        panel.prompt = "选择文件"

        if let win = self.window {
            panel.beginSheetModal(for: win) { response in
                completionHandler(response == .OK ? panel.urls : nil)
            }
        } else {
            let res = panel.runModal()
            completionHandler(res == .OK ? panel.urls : nil)
        }
    }

    func webView(
        _ webView: WKWebView,
        runJavaScriptAlertPanelWithMessage message: String,
        initiatedByFrame frame: WKFrameInfo,
        completionHandler: @escaping () -> Void
    ) {
        let alert = NSAlert()
        alert.messageText = "FloeScholar"
        alert.informativeText = message
        alert.addButton(withTitle: "好")
        if let win = self.window {
            alert.beginSheetModal(for: win) { _ in completionHandler() }
        } else {
            alert.runModal()
            completionHandler()
        }
    }

    func webView(
        _ webView: WKWebView,
        runJavaScriptConfirmPanelWithMessage message: String,
        initiatedByFrame frame: WKFrameInfo,
        completionHandler: @escaping (Bool) -> Void
    ) {
        let alert = NSAlert()
        alert.messageText = "FloeScholar"
        alert.informativeText = message
        alert.addButton(withTitle: "确定")
        alert.addButton(withTitle: "取消")
        if let win = self.window {
            alert.beginSheetModal(for: win) { resp in completionHandler(resp == .alertFirstButtonReturn) }
        } else {
            completionHandler(alert.runModal() == .alertFirstButtonReturn)
        }
    }

    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        guard let body = message.body as? [String: Any],
              let action = body["action"] as? String else { return }

        switch action {
        case "openNewWindow":
            let paperId = body["paperId"] as? String ?? ""
            AppDelegate.shared?.createNewWindow(paperId: paperId)
        case "revealInFinder":
            if let path = body["path"] as? String, !path.isEmpty {
                let url = URL(fileURLWithPath: path)
                NSWorkspace.shared.activateFileViewerSelecting([url])
            }
        case "openExternal":
            if let urlStr = body["url"] as? String, let url = URL(string: urlStr) {
                NSWorkspace.shared.open(url)
            }
        case "startWindowDrag":
            if let ev = NSApp.currentEvent {
                self.window?.performDrag(with: ev)
            }
        case "setAppearance":
            let theme = (body["theme"] as? String ?? "dark").lowercased()
            DispatchQueue.main.async { [weak self] in
                let appearance = NSAppearance(named: theme == "light" ? .aqua : .darkAqua)
                self?.window?.appearance = appearance
                NSApp.appearance = appearance
                for win in NSApp.windows {
                    win.appearance = appearance
                }
            }
        default:
            break
        }
    }
}

final class AppDelegate: NSObject, NSApplicationDelegate {
    static weak var shared: AppDelegate?

    private var windowControllers: [PaperListWindowController] = []
    private var backendProcess: Process?
    private let serverPort = 18960
    private var pendingPDFURLs: [URL] = []
    private var serverReady = false

    func applicationDidFinishLaunching(_ notification: Notification) {
        AppDelegate.shared = self
        setupMenuBar()
        ensureBackendAndLaunchWindow()
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        return true
    }

    func applicationWillTerminate(_ notification: Notification) {
        if let proc = backendProcess, proc.isRunning {
            proc.terminate()
            proc.waitUntilExit()
        }
    }

    func application(_ application: NSApplication, open urls: [URL]) {
        let pdfs = urls.filter { $0.pathExtension.lowercased() == "pdf" }
        guard !pdfs.isEmpty else { return }
        if !serverReady {
            pendingPDFURLs.append(contentsOf: pdfs)
            return
        }
        importAndOpenPDFs(pdfs)
    }

    func removeWindowController(_ wc: PaperListWindowController) {
        windowControllers.removeAll { $0 === wc }
    }

    func createNewWindow(paperId: String = "") {
        var target = "http://127.0.0.1:\(serverPort)/"
        if !paperId.isEmpty,
           let encoded = paperId.addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed) {
            target += "?paper=\(encoded)"
        }
        let wc = PaperListWindowController(urlString: target)
        if let prev = windowControllers.last?.window {
            let offsetOrigin = NSPoint(x: prev.frame.origin.x + 28, y: prev.frame.origin.y - 28)
            wc.window?.setFrameOrigin(offsetOrigin)
        }
        windowControllers.append(wc)
        wc.showWindow(nil)
        wc.window?.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    private func ensureBackendAndLaunchWindow() {
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            if !self.checkHealth() {
                self.startBackendProcess()
                let deadline = Date().addingTimeInterval(25.0)
                while Date() < deadline {
                    if self.checkHealth() { break }
                    Thread.sleep(forTimeInterval: 0.05)
                }
            }
            DispatchQueue.main.async {
                self.serverReady = true
                if self.windowControllers.isEmpty {
                    self.createNewWindow()
                }
                if !self.pendingPDFURLs.isEmpty {
                    let list = self.pendingPDFURLs
                    self.pendingPDFURLs.removeAll()
                    self.importAndOpenPDFs(list)
                }
            }
        }
    }

    private func checkHealth() -> Bool {
        guard let url = URL(string: "http://127.0.0.1:\(serverPort)/api/health") else { return false }
        var req = URLRequest(url: url, timeoutInterval: 0.3)
        req.httpMethod = "GET"
        let sem = DispatchSemaphore(value: 0)
        var ok = false
        let task = URLSession.shared.dataTask(with: req) { _, resp, _ in
            if let http = resp as? HTTPURLResponse, http.statusCode == 200 {
                ok = true
            }
            sem.signal()
        }
        task.resume()
        _ = sem.wait(timeout: .now() + 0.4)
        return ok
    }

    private func resolveBundledBackendBinary() -> String? {
        guard let resPath = Bundle.main.resourcePath else { return nil }
        let runtimeDir = (resPath as NSString).appendingPathComponent("backend_runtime")
        let binPath = (runtimeDir as NSString).appendingPathComponent("floescholar-backend")
        if FileManager.default.isExecutableFile(atPath: binPath) {
            return binPath
        }
        return nil
    }

    private func resolveAppRoot() -> String {
        if let resPath = Bundle.main.resourcePath {
            let bundled = (resPath as NSString).appendingPathComponent("app_bundle")
            if FileManager.default.fileExists(atPath: (bundled as NSString).appendingPathComponent("backend/main.py")) {
                return bundled
            }
        }
        if let envRoot = ProcessInfo.processInfo.environment["FLOESCHOLAR_APP_ROOT"]
            ?? ProcessInfo.processInfo.environment["PAPERLIST_APP_ROOT"],
           !envRoot.isEmpty {
            return envRoot
        }
        return FileManager.default.currentDirectoryPath
    }

    private func resolvePythonExecutable(env: [String: String]) -> String {
        let candidates: [String] = [
            env["FLOESCHOLAR_PYTHON"] ?? "",
            env["PYTHON_BIN"] ?? "",
            "/opt/homebrew/bin/python3",
            "/usr/local/bin/python3",
            "/usr/bin/python3",
        ]
        for candidate in candidates where !candidate.isEmpty {
            if FileManager.default.isExecutableFile(atPath: candidate) {
                return candidate
            }
        }
        return "/usr/bin/python3"
    }

    private func startBackendProcess() {
        var env = ProcessInfo.processInfo.environment
        env["PYTHONUNBUFFERED"] = "1"

        // 分支 A：独立安装包模式（优先启动内置 PyInstaller 冻结后端，零外部 Python 依赖，纯净空库启动）
        if let bundledBin = resolveBundledBackendBinary() {
            let runtimeDir = (bundledBin as NSString).deletingLastPathComponent
            let internalDir = (runtimeDir as NSString).appendingPathComponent("_internal")
            let appRoot = FileManager.default.fileExists(atPath: internalDir) ? internalDir : runtimeDir

            env["FLOESCHOLAR_APP_ROOT"] = appRoot
            env["PAPERLIST_APP_ROOT"] = appRoot

            let proc = Process()
            proc.executableURL = URL(fileURLWithPath: bundledBin)
            proc.currentDirectoryURL = URL(fileURLWithPath: runtimeDir)
            proc.arguments = [
                "--host", "127.0.0.1",
                "--port", "\(serverPort)",
            ]
            proc.environment = env
            try? proc.run()
            self.backendProcess = proc
            return
        }

        // 分支 B：本地源码开发回退模式
        let appRoot = resolveAppRoot()
        let pythonPath = resolvePythonExecutable(env: env)

        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: pythonPath)
        proc.currentDirectoryURL = URL(fileURLWithPath: appRoot)
        proc.arguments = [
            "-m", "uvicorn", "backend.main:app",
            "--host", "127.0.0.1",
            "--port", "\(serverPort)",
        ]
        env["FLOESCHOLAR_APP_ROOT"] = appRoot
        env["PAPERLIST_APP_ROOT"] = appRoot
        proc.environment = env

        let appSupport = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first
        let dbPath = appSupport?.appendingPathComponent("FloeScholar/floescholar.db").path ?? ""
        let dbAttrs = (!dbPath.isEmpty && FileManager.default.fileExists(atPath: dbPath))
            ? (try? FileManager.default.attributesOfItem(atPath: dbPath))
            : nil
        let hasPopulatedDB = ((dbAttrs?[.size] as? NSNumber)?.intValue ?? 0) > 4096

        let seedScript = (appRoot as NSString).appendingPathComponent("scripts/seed_demo_paper.py")
        if !hasPopulatedDB && FileManager.default.fileExists(atPath: seedScript) {
            let seedProc = Process()
            seedProc.executableURL = URL(fileURLWithPath: pythonPath)
            seedProc.currentDirectoryURL = URL(fileURLWithPath: appRoot)
            seedProc.arguments = [seedScript]
            seedProc.environment = env
            try? seedProc.run()
            seedProc.waitUntilExit()
        }

        try? proc.run()
        self.backendProcess = proc
    }

    private func importAndOpenPDFs(_ urls: [URL]) {
        for fileUrl in urls {
            guard let endpoint = URL(string: "http://127.0.0.1:\(serverPort)/api/library/import-local-path") else { continue }
            var req = URLRequest(url: endpoint)
            req.httpMethod = "POST"
            req.setValue("application/json", forHTTPHeaderField: "Content-Type")
            let body = ["path": fileUrl.path]
            req.httpBody = try? JSONSerialization.data(withJSONObject: body)

            URLSession.shared.dataTask(with: req) { [weak self] data, _, _ in
                guard let self = self,
                      let data = data,
                      let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                      let paper = obj["paper"] as? [String: Any],
                      let pid = paper["id"] as? String else { return }
                DispatchQueue.main.async {
                    if let wc = self.windowControllers.first {
                        wc.openPaper(paperId: pid)
                        wc.window?.makeKeyAndOrderFront(nil)
                    } else {
                        self.createNewWindow(paperId: pid)
                    }
                }
            }.resume()
        }
    }

    @objc private func menuNewWindow(_ sender: Any?) {
        createNewWindow()
    }

    @objc private func menuOpenPDF(_ sender: Any?) {
        let panel = NSOpenPanel()
        panel.canChooseFiles = true
        panel.allowsMultipleSelection = true
        panel.allowedContentTypes = [UTType.pdf]
        if panel.runModal() == .OK {
            importAndOpenPDFs(panel.urls)
        }
    }

    @objc private func menuReload(_ sender: Any?) {
        windowControllers.first(where: { $0.window?.isKeyWindow == true })?.webView.reload()
    }

    private func setupMenuBar() {
        let mainMenu = NSMenu()

        let appMenuItem = NSMenuItem()
        mainMenu.addItem(appMenuItem)
        let appMenu = NSMenu()
        appMenu.addItem(withTitle: "关于 FloeScholar", action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent: "")
        appMenu.addItem(NSMenuItem.separator())
        appMenu.addItem(withTitle: "隐藏 FloeScholar", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        appMenu.addItem(NSMenuItem.separator())
        appMenu.addItem(withTitle: "退出 FloeScholar", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        appMenuItem.submenu = appMenu

        let fileMenuItem = NSMenuItem()
        mainMenu.addItem(fileMenuItem)
        let fileMenu = NSMenu(title: "文件")
        fileMenu.addItem(withTitle: "新建窗口", action: #selector(menuNewWindow(_:)), keyEquivalent: "n")
        fileMenu.addItem(withTitle: "打开 PDF 文献...", action: #selector(menuOpenPDF(_:)), keyEquivalent: "o")
        fileMenu.addItem(NSMenuItem.separator())
        fileMenu.addItem(withTitle: "关闭窗口", action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
        fileMenuItem.submenu = fileMenu

        let editMenuItem = NSMenuItem()
        mainMenu.addItem(editMenuItem)
        let editMenu = NSMenu(title: "编辑")
        editMenu.addItem(withTitle: "撤销", action: Selector(("undo:")), keyEquivalent: "z")
        editMenu.addItem(withTitle: "重做", action: Selector(("redo:")), keyEquivalent: "Z")
        editMenu.addItem(NSMenuItem.separator())
        editMenu.addItem(withTitle: "剪切", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        editMenu.addItem(withTitle: "拷贝", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        editMenu.addItem(withTitle: "粘贴", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        editMenu.addItem(withTitle: "全选", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        editMenuItem.submenu = editMenu

        let viewMenuItem = NSMenuItem()
        mainMenu.addItem(viewMenuItem)
        let viewMenu = NSMenu(title: "视图")
        viewMenu.addItem(withTitle: "重新加载界面", action: #selector(menuReload(_:)), keyEquivalent: "r")
        let fsItem = viewMenu.addItem(withTitle: "切换全屏", action: #selector(NSWindow.toggleFullScreen(_:)), keyEquivalent: "f")
        fsItem.keyEquivalentModifierMask = [.command, .control]
        viewMenuItem.submenu = viewMenu

        let winMenuItem = NSMenuItem()
        mainMenu.addItem(winMenuItem)
        let winMenu = NSMenu(title: "窗口")
        winMenu.addItem(withTitle: "最小化", action: #selector(NSWindow.miniaturize(_:)), keyEquivalent: "m")
        winMenuItem.submenu = winMenu

        NSApp.mainMenu = mainMenu
        NSApp.windowsMenu = winMenu
    }
}

let app = NSApplication.shared
app.setActivationPolicy(.regular)
let delegate = AppDelegate()
app.delegate = delegate
app.run()
