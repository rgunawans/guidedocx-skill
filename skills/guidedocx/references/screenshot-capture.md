# Screenshot Capture by Application Type

Read this after the approval in `SKILL.md` step 4.1. `safety-policy.md` section 2 decides whether a launch command may run; the hints below never do. What makes an image usable is in `screenshot-verification.md`.

## Launch hints

| Signal in repo | App type | Launch hint |
|---|---|---|
| `*.razor`, `Program.cs` with `AddRazorComponents`/`MapBlazorHub`, `wwwroot/` | Blazor Server / WebAssembly / Web App | `dotnet run` → URL from `Properties/launchSettings.json` |
| `*.cshtml`, MVC/Razor Pages, `package.json` with a `dev`/`start` script, Django/Flask/Laravel/Rails | Web | project dev command → local URL |
| `net*-windows*`, `.xaml` + `WPF`/`WinUI`/`UseWindowsForms` | Windows desktop (WPF, WinForms, WinUI) | `dotnet run` or built `.exe` |
| MAUI (`UseMaui`, `Platforms/`) | MAUI | Prefer the `-windows` target; `-android`/`-ios`/`-maccatalyst` per mobile rules |
| MAUI + `BlazorWebView` / `MauiProgram` with `AddMauiBlazorWebView` | Blazor Hybrid | Same as MAUI (Windows target first) |
| `electron` / `tauri.conf.json` | Electron / Tauri | `npm run start` / `npm run tauri dev` |
| `Avalonia`, Qt, JavaFX, Tkinter, PyQt | Other desktop | project run command |
| `pubspec.yaml` | Flutter | `flutter run -d chrome` / `-d windows` (cheaper) before `-d <emulator>` |
| `AndroidManifest.xml`, `android/` | Android | emulator rules below |

## Capture

The viewport is `screenshots.viewport` of the project configuration, by default `1280x800`.

Use a fixed, repeatable window/viewport, take one screenshot per documented screen (Login, Dashboard, every Core Feature step), and name files in order (`01-login.png`, `02-dashboard.png`, ...). Save them in `<workdir>/screenshots`, never inside the repository.

- **Web, Blazor Server/WebAssembly/Web App, MVC/Razor Pages, SPA**:
  - Launch the approved command in the isolated copy, wait until the URL responds, then capture with the available browser tools or Playwright (if it is missing, installing it needs approval).
  - Fixed desktop viewport **`1280x800`** (or `1366x768`), **viewport-only** (`full_page=False`) by default. Use `full_page=True` only if total page height is under `1200px` (Login, compact forms).
  - For Blazor, wait for interactivity (`wait_for_selector` on a post-render element or `networkidle`) so the "Reconnecting"/loading overlay is not captured.
  - For modals, dialogs, or specific cards, crop to the container so labels stay legible.
  - Embed at a maximum width of **`6.3` inches**, preserving aspect ratio, with a `1 pt` `#CBD5E1` border.

- **Windows Desktop (WPF, WinForms, WinUI, MAUI Windows, Blazor Hybrid on Windows, Avalonia, Qt, JavaFX)**:
  - Prefer the **Windows target** for MAUI/Flutter apps because it needs no emulator.
  - Build and launch the approved command in the isolated copy (`dotnet run -f net*-windows10.0.19041.0`, built `.exe`, etc.), then capture **only the app window**, not the whole desktop:
    1. **Preferred (scripted, repeatable)**: Python with `pywinauto` (find window by title/process, `set_focus`, `capture_as_image()`), or `pygetwindow` + `PIL.ImageGrab.grab(bbox=...)`. If they are missing, installing them needs approval. Use UI Automation (`pywinauto` `backend="uia"`) to click menus/buttons and fill fields by their exact labels.
    2. **Alternative**: the computer-use tools (`request_access` for the app, then `screenshot`, `left_click`, `type`) when scripting cannot reach the controls.
  - Set a consistent window size (e.g., `1280x800`), 100% display scaling if possible, and wait for the first render before capturing.
  - Embed at a maximum width of **`6.3` inches** with a `1 pt` `#CBD5E1` border.
  - If the app talks to physical hardware (printers, scanners, serial ports), name it in the approval message. If it depends on an external production service that cannot be replaced, use placeholders.

- **Electron / Tauri**: Launch the approved dev command in the isolated copy. For Electron, Playwright's `_electron.launch()` can screenshot the window directly; otherwise use the Windows Desktop method above.

- **macOS / Linux Desktop**: Use `screencapture -l <windowid>` (macOS) or `import -window <id>` / `gnome-screenshot -w` (Linux) when the host OS matches; otherwise use placeholders.

- **Mobile / Android Applications (Mandatory Emulator Confirmation)**:
  - When the codebase is a mobile project (`.NET MAUI` / `net*-android`, `AndroidManifest.xml`, `pubspec.yaml`, `android/`), first check for an active device or emulator (`adb devices`).
  - If none is running, **DO NOT launch an Android Emulator automatically** (heavy RAM/CPU, may need an active backend API or physical peripherals). **STOP and ask the user**:
    "This project is detected as a mobile/Android application. Would you like me to start an Android Emulator to capture live screenshots (requires additional RAM/CPU and an active backend API), capture the Windows/desktop/Web target instead if the project has one, or proceed using `[SCREENSHOT: ...]` placeholders?"
  - If approved, capture portrait screenshots (`adb exec-out screencap -p`) and drive the UI with `adb shell input tap/text` or `uiautomator dump` to find elements by their labels. Embed at **`2.5` to `2.8` inches** wide (optionally side-by-side in a borderless 2-column table) with a `1 pt` `#CBD5E1` border.
  - **iOS Simulator** (macOS only): `xcrun simctl io booted screenshot <file>`; same confirmation rule as the Android emulator.

- **Mandatory Placeholder Callout Boxes (When Live Capture Is Not Possible)**:
  - Whenever capture fails or is not possible (no approval, no safe data source, build errors, missing runtime secrets or backend, external SSO, physical hardware, no capture tool, or the user chose placeholders), **you MUST still insert a styled left-bordered `[SCREENSHOT: ...]` callout box** at every major screen step (Login, Dashboard, and each Core Feature workflow) describing the exact screen to capture manually. Never silently skip screenshot blocks.
  - Mixing is allowed: embed real captures where they succeeded and use placeholders for the rest.
