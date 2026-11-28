# Eclipse

Lightweight open-source control center for **ASUS TUF & ROG** gaming laptops on Windows — built with **.NET 9** and **WPF** for direct `\\.\ATKACPI` firmware & USB HID Aura control without bloated background services.

---

## Features

### Overview & Live Telemetry
- **Triple Telemetry Rings (`dGPU`, `iGPU`, `CPU`)** + live thermal history graph (`ThermalChart`), RAM usage, SSD temperature, fan RPMs, and AC/battery status via **LibreHardwareMonitorLib** and ASUS **ATKACPI** (`DSTS`).
- **Performance Modes**: `Silent`, `Balanced`, `Turbo`, and `Manual` — synchronized with Windows power mode overlays.
- **GPU Modes** *(when supported by hardware)*:
  - `Eco` — powers off the discrete GPU after safely releasing NVML / hardware monitoring handles to prevent driver crashes.
  - `Standard` — MSHybrid / Advanced Optimus.
  - `Optimized` — automatically toggles Eco on battery and Standard on AC.
  - `Ultimate` — MUX switch direct dGPU output (`DevGpuMux`).
- **Display & Battery Controls**: one-click refresh rate switching (`ChangeDisplaySettingsEx`), Panel Overdrive toggle, and battery charge limit (`40%–100%`).

### Performance & Custom Fan Curves
- **CPU Power Limits**:
  - **AMD Ryzen**: `SPL` (Sustained), `sPPT` (2-min Boost), and `fPPT` (Peak Boost).
  - **Intel Core**: automatically switches labels and limits to `PL1 (Sustained)` / `PL2 (Turbo Boost)` and skips unsupported AMD `fPPT` calls.
- **Interactive 8-Point Fan Curves**: drag-and-drop curves for **CPU**, **GPU**, and **Mid Fan** (auto-enabled on 3-fan ROG chassis), plus `Quiet`, `Default`, and `MaxCool` presets.

### Aura Sync & UI Themes
- **Theme Presets**: **Blood Moon** (*Crimson Eclipse*), **Sumi-e Mist** (*Silver Lunar Ink*), and **Crimson Field** (*Scarlet Horizon*) with dynamic window underglow.
- **Lighting Effects**: `Static`, `Breathing`, `ColorCycle`, `Strobing`, and **`ThermalReactive`** (dynamically shifts keyboard color from CPU temperature with deduplicated EC updates).
- **Hardware Aura Backends**:
  - **TUF ACPI** (`0x00100056` and `0x0010005A` fallback) + brightness (`0x00050021`) + boot/awake/sleep state (`0x00100057` with automatic fallback for newer EC revisions that reject the save bit).
  - **ROG USB HID** (64-byte `0x5D` feature reports over ASUS VID `0x0B05`).
- **Interactive Keyboard Preview**: automatically selects **100-key Full ANSI + NumPad** or **77-key Compact** layout (`TUF A14`, `Zephyrus G14/G16/M16`, `Flow X13/X16/Z13`).

### Scenarios, Hotkeys & System Tray
- **Process Scenarios**: bind running executables (e.g., games) to automatically switch Performance Mode, Theme Preset, and optional refresh rate.
- **Armoury Crate / M4 Key Listener**: listens via WMI + HID vendor reports to open/restore Eclipse cleanly.
- **Custom Dark Tray Menu & Diagnostics**: minimize to tray, custom compact popup widget (`TrayMenuWindow`) collapsing inactive GPUs, Windows startup toggle (`--minimized`), and one-click `diagnostics.txt` hardware dump.

---

## Hardware Compatibility (`ASUS TUF` & `ROG`)

On startup, Eclipse probes WMI/SMBIOS model metadata, `\\.\ATKACPI` `DSTS` device bits, and USB HID (`0x0B05`) endpoints, adapting controls and safety limits automatically:

| Series / Platform | Auto-Detected Capabilities |
|---|---|
| **ASUS TUF Gaming** (`A14`, `A15`, `A16 Advantage`, `A18`, `F15`, `F16`, `Dash`) | TUF ACPI RGB v1/v2, EC state save-bit fallback, AMD dGPU (`RX` series) + iGPU handling, Compact 77-key layout on `A14` |
| **ASUS ROG** (`Strix`, `SCAR`, `Zephyrus`, `Flow`) | Higher AMD/Intel power limits, USB HID Aura (`0x5D`), 3rd / Mid fan curve (`DevMidFanCurve`) when supported, Compact 77-key layout on `G14`/`G16`/`M16`/`Flow` |
| **Non-ASUS / Disconnected ACPI** | Safe fallback to **UI Simulation** mode without crashing |

> Configuration is stored locally at `%LocalAppData%\EclipseCommand\config.json`.

---

## Project Structure

```text
├── EclipseCommand.sln
├── EclipseCommand/
│   ├── EclipseCommand.csproj      # .NET 9 WPF x64 app (AssemblyName: Eclipse)
│   ├── app.manifest               # PerMonitorV2 DPI & asInvoker manifest
│   ├── Models/HardwareModels.cs   # Modes, curves, themes, capabilities & config
│   ├── Services/
│   │   ├── AsusAcpiService.cs     # ATKACPI DeviceIoControl, HID Aura & hotkeys
│   │   ├── HardwareMonitorService.cs
│   │   ├── PowerAndConfigService.cs
│   │   └── DisplayService.cs
│   ├── Controls/                  # TelemetryRing, ThermalChart, FanCurveEditor, TufKeyboardControl, LunarBannerArt
│   ├── ViewModels/MainViewModel.cs
│   ├── MainWindow.xaml(.cs)
│   └── TrayMenuWindow.xaml(.cs)
└── Eclipse.Tests/
    ├── Eclipse.Tests.csproj       # xUnit compatibility & emulation suite
    ├── CompatibilityTests.cs      # Model classification, ACPI decoders, live host UI
    ├── EmulationAndUiTests.cs     # End-to-end TUF/ROG hardware emulations + WPF UI lifecycle
    ├── MockAcpiTransport.cs       # In-memory ATKACPI / HID Aura emulator
    └── WpfTestHost.cs             # Shared single-STA WPF Dispatcher test host
```

---

## Requirements

- **Windows 10 / Windows 11** (64-bit)
- **.NET 9 SDK** (for building) or **.NET 9 Desktop Runtime (x64)**
- **ASUS System Control Interface** driver (for live `\\.\ATKACPI` hardware control)

---

## Build, Test & Publish

Clone the repository and switch to the development branch if needed:

```powershell
git clone https://github.com/Lastmeee/Eclipse.git
cd Eclipse
```

### Run Unit, Hardware Compatibility & Emulation Tests

```powershell
dotnet test EclipseCommand.sln -c Debug
```

### Publish Release Binary (`Eclipse.exe`)

```powershell
dotnet publish EclipseCommand\EclipseCommand.csproj -c Release -r win-x64 --no-self-contained
```

The compiled executable will be placed in:
`EclipseCommand\bin\Release\net9.0-windows\win-x64\publish\Eclipse.exe`

---

## Disclaimer

Direct ACPI (`DEVS`/`DSTS`) hardware writes, power limits (`SPL`/`sPPT`/`fPPT`, `PL1`/`PL2`), GPU Eco/MUX switching, and custom fan curves modify laptop firmware parameters. Use sensible limits and test settings gradually on your specific model.
