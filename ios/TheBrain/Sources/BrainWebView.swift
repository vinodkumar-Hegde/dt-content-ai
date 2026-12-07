import SwiftUI
import WebKit

/// The student app, shown full-screen. The web app does the work; this only gives it a window, the microphone and a reload.
struct BrainWebView: UIViewRepresentable {
    let url: URL
    let token: Int

    func makeCoordinator() -> Coordinator { Coordinator() }

    func makeUIView(context: Context) -> WKWebView {
        let config = WKWebViewConfiguration()
        config.allowsInlineMediaPlayback = true
        config.mediaTypesRequiringUserActionForPlayback = []
        let web = WKWebView(frame: .zero, configuration: config)
        web.navigationDelegate = context.coordinator
        web.uiDelegate = context.coordinator
        web.allowsBackForwardNavigationGestures = false
        web.scrollView.contentInsetAdjustmentBehavior = .automatic
        context.coordinator.lastToken = token
        web.load(URLRequest(url: url))
        return web
    }

    func updateUIView(_ web: WKWebView, context: Context) {
        if web.url?.host != url.host || web.url?.port != url.port || context.coordinator.lastToken != token {
            context.coordinator.lastToken = token
            web.load(URLRequest(url: url))
        }
    }

    final class Coordinator: NSObject, WKNavigationDelegate, WKUIDelegate {
        var lastToken = 0

        /// Lets the page use the microphone for the voice tutor. Only the Brain's own address is allowed.
        @available(iOS 15.0, *)
        func webView(_ webView: WKWebView, requestMediaCapturePermissionFor origin: WKSecurityOrigin, initiatedByFrame frame: WKFrameInfo, type: WKMediaCaptureType, decisionHandler: @escaping (WKPermissionDecision) -> Void) {
            decisionHandler(origin.host == webView.url?.host ? .grant : .deny)
        }
    }
}
