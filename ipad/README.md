# DocTutorials on iPad

The tutor's models (Ollama) run on the Mac, so the iPad app is the same screens talking to that Mac over Wi-Fi.

## 1. Office LAN access
1. On the Mac, run `./run-ipad.sh --setup` once. The generated username/password
   are saved privately in `.lan/login.txt`.
2. Transfer only `.lan/ca.crt` to the iPad, install its certificate profile, then
   enable it under **Settings > General > About > Certificate Trust Settings**.
   Never transfer `.key` files or `credentials.json`.
3. Keep the existing app running with `./run.sh`; in another terminal run
   `./run-ipad.sh`. On the iPad connected to `DT_Tech`, open the printed HTTPS
   address in Safari and enter the username/password when prompted.
4. Share button, then **Add to Home Screen** for a full-screen shortcut.

The admin portal (`/admin`) only opens on the Mac itself; students on the iPad cannot reach it.

## 2. Microphone and camera on the iPad
Safari requires a trusted HTTPS address for the microphone, camera and service
worker. Trust the generated public certificate as described above; do not bypass
certificate warnings. This setup is limited to the office LAN. Device permissions
and the complete voice/camera flow must still be tested on the physical iPad.
See [LAN.md](../LAN.md) and [Apple's certificate trust instructions](https://support.apple.com/en-us/102390).

## 3. A real App Store / TestFlight app
Needs an Apple Developer account. It would be a thin Xcode app (a full-screen web view of the same address, with microphone permission) and is a short job once you have the account and decide where the server lives (this Mac, or a hosted computer with the models). Not built yet.
