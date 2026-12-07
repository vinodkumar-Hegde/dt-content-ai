import SwiftUI

/// The address of the computer running The Brain. Stored on the device; changed in Settings when the computer's network address changes.
enum ServerAddress {
    static let key = "brain.server"
    static let fallback = "http://Vinods-MacBook-Pro.local:7700"

    static var current: String {
        get { UserDefaults.standard.string(forKey: key) ?? fallback }
        set { UserDefaults.standard.set(newValue, forKey: key) }
    }

    /// Accepts "192.168.0.134", "192.168.0.134:7700" or a full address; returns a full http address.
    static func normalise(_ raw: String) -> String? {
        var s = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !s.isEmpty else { return nil }
        if !s.hasPrefix("http://") && !s.hasPrefix("https://") { s = "http://" + s }
        guard let u = URL(string: s), u.host != nil else { return nil }
        if u.port == nil { return s + ":7700" }
        return s
    }
}

struct RootView: View {
    @State private var address = ServerAddress.current
    @State private var showSettings = false
    @State private var reloadToken = 0

    var body: some View {
        NavigationStack {
            BrainWebView(url: URL(string: address) ?? URL(string: ServerAddress.fallback)!, token: reloadToken)
                .ignoresSafeArea(.container, edges: .bottom)
                .navigationTitle("The Brain")
                .navigationBarTitleDisplayMode(.inline)
                .toolbar {
                    ToolbarItem(placement: .topBarTrailing) {
                        Button { reloadToken += 1 } label: { Image(systemName: "arrow.clockwise") }
                            .accessibilityLabel("Reload")
                    }
                    ToolbarItem(placement: .topBarTrailing) {
                        Button { showSettings = true } label: { Image(systemName: "gearshape") }
                            .accessibilityLabel("Settings")
                    }
                }
                .sheet(isPresented: $showSettings) {
                    SettingsView(address: $address) { reloadToken += 1 }
                }
        }
    }
}

struct SettingsView: View {
    @Binding var address: String
    var onSaved: () -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var draft = ServerAddress.current
    @State private var error = ""

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    TextField("192.168.0.134:7700", text: $draft)
                        .keyboardType(.URL)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                } header: {
                    Text("Address of the computer running The Brain")
                } footer: {
                    Text("Use the address shown on that computer. The computer and this device must be on the same Wi-Fi. The administrator pages are only available on that computer.")
                }
                if !error.isEmpty {
                    Text(error).foregroundStyle(.red)
                }
            }
            .navigationTitle("Settings")
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Save") {
                        guard let full = ServerAddress.normalise(draft) else { error = "That address does not look right."; return }
                        ServerAddress.current = full
                        address = full
                        onSaved()
                        dismiss()
                    }
                }
            }
        }
    }
}
