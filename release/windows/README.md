# LUNA Story Studio — Windows Client Release 0.25.0

This build profile creates a portable Windows x64 **one-dir Client Release**. Python and all Python dependencies are frozen into the package. Client startup never runs `pip install`, `npm install`, Node, an IDE, or a local HTTP server.

The build machine must provide an unpacked **Microsoft Edge WebView2 Fixed Version Runtime** and pass it to `build_client_release.ps1 -WebView2RuntimeDir ...`. The builder refuses to create a release without it; the runtime is copied into `runtime/webview2` inside the frozen application resources so a clean client does not depend on a separately installed browser runtime.

User data is never stored beside the EXE. Runtime state remains under `%LOCALAPPDATA%\LUNA Story Studio`; production workspaces remain user-selected (default under Documents). Updating PROGRAM FILES must preserve those locations and database migration keeps the existing pre-migration backup policy.

The source/build requirements are build-machine concerns only. The output Client Release is the folder/ZIP under `dist` and can be started by `LUNA Story Studio.exe` as a standard user.
