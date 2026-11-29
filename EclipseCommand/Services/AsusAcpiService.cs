using System.IO;
using System.Management;
using System.Runtime.InteropServices;
using System.Windows.Media;
using EclipseCommand.Models;
using HidSharp;
using Microsoft.Win32.SafeHandles;

namespace EclipseCommand.Services;

internal interface IAcpiTransport : IDisposable
{
    bool IsConnected { get; }
    bool HasHidAura { get; }
    string ConnectionSummary { get; }
    int DeviceGet(uint deviceId);
    int DeviceSet(uint deviceId, byte[] args);
    void SendHidAura(byte mode, Color color, AuraSpeed speed, int brightness, bool boot, bool awake, bool sleep);
}

/// <summary>
/// Direct ASUS ATKACPI (\\.\ATKACPI) and USB HID Aura hardware interface
/// tailored for ASUS TUF Gaming A18 (FA808) and compatible ASUS laptops.
/// </summary>
public sealed class AsusAcpiService : IDisposable
{
    private const string AcpiDevicePath = @"\\.\ATKACPI";
    private const uint IoctlAsusAcpi = 0x0022240C;

    private const uint MethodDsts = 0x53545344; // "DSTS" - Device Status
    private const uint MethodDevs = 0x53564544; // "DEVS" - Device Set

    // ASUS WMI / ACPI Device IDs
    public const uint DevPerformanceMode = 0x00120075;
    public const uint DevBatteryLimit = 0x00120057;
    public const uint DevGpuEco = 0x00090020;
    public const uint DevGpuMux = 0x00090016;
    public const uint DevPanelOverdrive = 0x00050019;

    public const uint DevCpuFanSpeed = 0x00110013;
    public const uint DevGpuFanSpeed = 0x00110014;
    public const uint DevMidFanSpeed = 0x00110031;
    public const uint DevCpuFanCurve = 0x00110024;
    public const uint DevGpuFanCurve = 0x00110025;
    public const uint DevMidFanCurve = 0x00110032;

    public const uint DevPptSppt = 0x001200A0;
    public const uint DevPptSpl = 0x001200A3;
    public const uint DevPptFppt = 0x001200C1;

    public const uint DevTufKeyboard = 0x00100056;
    public const uint DevTufKeyboard2 = 0x0010005A;
    public const uint DevTufKeyboardState = 0x00100057;
    public const uint DevTufKeyboardBrightness = 0x00050021;

    private const int AsusUsbVendorId = 0x0B05;

    private readonly object _sync = new();
    private readonly IAcpiTransport? _transport;
    private SafeFileHandle? _acpiHandle;
    private ManagementEventWatcher? _wmiEventWatcher;
    private CancellationTokenSource? _hotkeyCts;
    private long _lastArmouryKeyTick;

    public bool IsAcpiConnected => _transport?.IsConnected ?? (_acpiHandle is { IsInvalid: false, IsClosed: false });
    public bool HasHidAuraDevice { get; private set; }
    public string ConnectionSummary { get; private set; } = "Initializing...";
    public AsusHardwareCapabilities Capabilities { get; private set; } = new();

    public event Action<string>? LogMessage;
    public event Action? ArmouryKeyPressed;

    public AsusAcpiService()
    {
        TryConnect();
        StartHotkeyListeners();
    }

    internal AsusAcpiService(IAcpiTransport transport)
    {
        _transport = transport;
        TryConnect();
    }

    public void TryConnect()
    {
        lock (_sync)
        {
            if (_transport is not null)
            {
                HasHidAuraDevice = _transport.HasHidAura;
                ConnectionSummary = _transport.ConnectionSummary;
                return;
            }

            try
            {
                _acpiHandle?.Dispose();
                _acpiHandle = CreateFile(
                    AcpiDevicePath,
                    FileAccess.ReadWrite,
                    FileShare.ReadWrite,
                    IntPtr.Zero,
                    FileMode.Open,
                    0,
                    IntPtr.Zero);

                HasHidAuraDevice = _transport?.HasHidAura ?? DetectAuraHidDevices();

                if (IsAcpiConnected)
                {
                    ConnectionSummary = HasHidAuraDevice
                        ? "ATKACPI + USB Aura HID Connected"
                        : "ASUS ATKACPI Connected";
                    Log("Connected to \\\\.\\ATKACPI firmware interface.");
                }
                else
                {
                    int err = Marshal.GetLastWin32Error();
                    ConnectionSummary = $"ATKACPI Unavailable (Win32={err}) — UI Simulation";
                    Log($"ATKACPI handle unavailable (Win32 error {err}). Ensure ASUS System Control Interface is installed or run as Administrator.");
                }
            }
            catch (Exception ex)
            {
                ConnectionSummary = "ACPI Error — UI Simulation";
                Log($"ACPI init error: {ex.Message}");
            }
        }
    }

    public int DeviceGet(uint deviceId)
    {
        if (!IsAcpiConnected) return -1;
        if (_transport is not null) return _transport.DeviceGet(deviceId);

        try
        {
            byte[] args = BitConverter.GetBytes(deviceId);
            byte[] output = CallMethod(MethodDsts, args);
            int val = BitConverter.ToInt32(output, 0);
            return val;
        }
        catch (Exception ex)
        {
            Log($"DSTS 0x{deviceId:X8} failed: {ex.Message}");
            return -1;
        }
    }

    public int DeviceSet(uint deviceId, int status, string label)
    {
        byte[] args = new byte[8];
        BitConverter.GetBytes(deviceId).CopyTo(args, 0);
        BitConverter.GetBytes(status).CopyTo(args, 4);
        return InvokeDevs(deviceId, args, $"{label} = {status}");
    }

    public int DeviceSet(uint deviceId, byte[] parameters, string label)
    {
        byte[] args = new byte[4 + parameters.Length];
        BitConverter.GetBytes(deviceId).CopyTo(args, 0);
        parameters.CopyTo(args, 4);
        return InvokeDevs(deviceId, args, label);
    }

    private int InvokeDevs(uint deviceId, byte[] args, string label)
    {
        if (!IsAcpiConnected)
        {
            Log($"[Sim] {label} (0x{deviceId:X8})");
            return 0;
        }

        try
        {
            int res = _transport is not null
                ? _transport.DeviceSet(deviceId, args)
                : BitConverter.ToInt32(CallMethod(MethodDevs, args), 0);
            Log($"DEVS 0x{deviceId:X8} [{label}] -> {res}");
            return res;
        }
        catch (Exception ex)
        {
            Log($"DEVS 0x{deviceId:X8} [{label}] error: {ex.Message}");
            return -1;
        }
    }

    private byte[] CallMethod(uint methodId, byte[] args)
    {
        lock (_sync)
        {
            if (_acpiHandle is null || _acpiHandle.IsInvalid)
                return new byte[16];

            byte[] inBuffer = new byte[8 + args.Length];
            byte[] outBuffer = new byte[16];

            BitConverter.GetBytes(methodId).CopyTo(inBuffer, 0);
            BitConverter.GetBytes((uint)args.Length).CopyTo(inBuffer, 4);
            Array.Copy(args, 0, inBuffer, 8, args.Length);

            uint bytesReturned = 0;
            bool ok = DeviceIoControl(
                _acpiHandle.DangerousGetHandle(),
                IoctlAsusAcpi,
                inBuffer,
                (uint)inBuffer.Length,
                outBuffer,
                (uint)outBuffer.Length,
                ref bytesReturned,
                IntPtr.Zero);

            if (!ok)
            {
                int err = Marshal.GetLastWin32Error();
                throw new IOException($"DeviceIoControl failed (err={err})");
            }

            return outBuffer;
        }
    }

    public bool IsDeviceSupported(uint deviceId)
    {
        if (!IsAcpiConnected) return false;
        int val = DeviceGet(deviceId);
        return val >= 0 && (val & 0x10000) != 0;
    }

    public AsusHardwareCapabilities ProbeCapabilities(string systemModel, string cpuName, bool hasDiscreteGpu)
    {
        var caps = new AsusHardwareCapabilities();

        string modelUpper = (systemModel ?? string.Empty).ToUpperInvariant();
        string cpuUpper = (cpuName ?? string.Empty).ToUpperInvariant();

        if (modelUpper.Contains("ROG") || modelUpper.Contains("ZEPHYRUS") ||
            modelUpper.Contains("STRIX") || modelUpper.Contains("SCAR") ||
            modelUpper.Contains("FLOW") || modelUpper.StartsWith("GA") ||
            modelUpper.StartsWith("GU") || modelUpper.StartsWith("GX") ||
            modelUpper.StartsWith("GZ") || modelUpper.StartsWith("G5") ||
            modelUpper.StartsWith("G6") || modelUpper.StartsWith("G7") ||
            modelUpper.StartsWith("G8"))
        {
            caps.Series = AsusSeries.Rog;
        }
        else if (modelUpper.Contains("TUF") || modelUpper.StartsWith("FA") || modelUpper.StartsWith("FX"))
        {
            caps.Series = AsusSeries.Tuf;
        }
        else
        {
            caps.Series = AsusSeries.Generic;
        }

        caps.CpuVendor = cpuUpper.Contains("INTEL") ? CpuVendor.Intel : CpuVendor.Amd;
        caps.SupportsFppt = caps.CpuVendor == CpuVendor.Amd;

        if (caps.CpuVendor == CpuVendor.Intel)
        {
            caps.MaxSplWatts = 175;
            caps.MaxSpptWatts = 200;
            caps.MaxFpptWatts = 200;
        }
        else if (caps.Series == AsusSeries.Rog)
        {
            caps.MaxSplWatts = 140;
            caps.MaxSpptWatts = 165;
            caps.MaxFpptWatts = 185;
        }

        // Compact 13"/14"/16" gaming chassis without physical NumPad (e.g. TUF A14, Zephyrus, Flow)
        caps.CompactKeyboardLayout =
            modelUpper.Contains("A14") || modelUpper.Contains("FA401") ||
            modelUpper.Contains("G14") || modelUpper.Contains("GA40") ||
            modelUpper.Contains("ZEPHYRUS") || modelUpper.Contains("M16") ||
            modelUpper.Contains("GU60") || modelUpper.Contains("GA605") ||
            modelUpper.Contains("FLOW") || modelUpper.Contains("X13") ||
            modelUpper.Contains("X16") || modelUpper.Contains("Z13");

        HasHidAuraDevice = _transport?.HasHidAura ?? DetectAuraHidDevices();
        caps.SupportsRogHidAura = HasHidAuraDevice;

        if (IsAcpiConnected)
        {
            caps.SupportsPerformanceMode = IsDeviceSupported(DevPerformanceMode);
            caps.SupportsGpuEco = hasDiscreteGpu && IsDeviceSupported(DevGpuEco);
            caps.SupportsGpuMux = hasDiscreteGpu && IsDeviceSupported(DevGpuMux);
            caps.SupportsPanelOverdrive = IsDeviceSupported(DevPanelOverdrive);
            caps.SupportsBatteryLimit = IsDeviceSupported(DevBatteryLimit);
            caps.SupportsMidFan = IsDeviceSupported(DevMidFanSpeed);

            bool tuf1 = IsDeviceSupported(DevTufKeyboard);
            bool tuf2 = IsDeviceSupported(DevTufKeyboard2);
            caps.SupportsTufRgb = tuf1 || tuf2;
            caps.SupportsTufRgbV2 = !tuf1 && tuf2;
            caps.SupportsTufKbState = IsDeviceSupported(DevTufKeyboardState);
            caps.SupportsAcpiBrightness = IsDeviceSupported(DevTufKeyboardBrightness);

            if (caps.SupportsTufRgb)
                caps.AuraBackend = AuraBackendKind.TufAcpi;
            else if (caps.SupportsRogHidAura)
                caps.AuraBackend = AuraBackendKind.RogUsbHid;
            else if (caps.SupportsAcpiBrightness)
                caps.AuraBackend = AuraBackendKind.AcpiBrightnessOnly;
            else
                caps.AuraBackend = AuraBackendKind.Simulation;
        }
        else
        {
            caps.AuraBackend = AuraBackendKind.Simulation;
        }

        Capabilities = caps;
        Log($"Profile: {caps.Series} | CPU={caps.CpuVendor} | Aura={caps.AuraBackend} | MidFan={caps.SupportsMidFan} | Eco={caps.SupportsGpuEco} | MUX={caps.SupportsGpuMux}");
        return caps;
    }

    public int GetFanRpm(bool isGpu)
    {
        int raw = DeviceGet(isGpu ? DevGpuFanSpeed : DevCpuFanSpeed);
        return DecodeFanRpm(raw);
    }

    public int GetMidFanRpm()
    {
        return DecodeFanRpm(DeviceGet(DevMidFanSpeed));
    }

    private static int DecodeFanRpm(int raw)
    {
        if (raw <= 0) return -1;
        int masked = raw & 0xFFFF;
        if (masked is <= 0 or > 150) return -1;
        return masked * 100;
    }

    public bool SetPerformanceMode(PerformanceMode mode)
    {
        int acpiMode = mode == PerformanceMode.Manual ? (int)PerformanceMode.Turbo : (int)mode;
        return DeviceSet(DevPerformanceMode, acpiMode, $"PerformanceMode({mode})") == 1;
    }

    public bool SetPowerLimits(int splWatts, int spptWatts, int fpptWatts)
    {
        int r1 = DeviceSet(DevPptSpl, Math.Clamp(splWatts, 15, Capabilities.MaxSplWatts), $"SPL/PL1={splWatts}W");
        int r2 = DeviceSet(DevPptSppt, Math.Clamp(spptWatts, 15, Capabilities.MaxSpptWatts), $"sPPT/PL2={spptWatts}W");
        int r3 = Capabilities.SupportsFppt
            ? DeviceSet(DevPptFppt, Math.Clamp(fpptWatts, 15, Capabilities.MaxFpptWatts), $"fPPT={fpptWatts}W")
            : 0;
        return r1 == 1 || r2 == 1 || r3 == 1;
    }

    public bool SetMidFanCurve(IReadOnlyList<FanCurvePoint> points)
    {
        if (!Capabilities.SupportsMidFan) return false;
        return SetFanCurveByDevice(DevMidFanCurve, points, "Mid FanCurve");
    }

    public bool SetFanCurve(bool isGpu, IReadOnlyList<FanCurvePoint> points)
    {
        uint devId = isGpu ? DevGpuFanCurve : DevCpuFanCurve;
        return SetFanCurveByDevice(devId, points, isGpu ? "GPU FanCurve" : "CPU FanCurve");
    }

    private bool SetFanCurveByDevice(uint devId, IReadOnlyList<FanCurvePoint> points, string label)
    {
        if (points.Count != 8) return false;

        byte[] payload = new byte[16];
        for (int i = 0; i < 8; i++)
        {
            payload[i] = (byte)Math.Clamp(points[i].TemperatureC, 20, 105);
            payload[8 + i] = (byte)Math.Clamp(points[i].SpeedPercent, 0, 100);
        }

        return DeviceSet(devId, payload, label) == 1;
    }

    public bool SetBatteryLimit(int limitPercent)
    {
        int clamped = Math.Clamp(limitPercent, 40, 100);
        return DeviceSet(DevBatteryLimit, clamped, $"BatteryLimit={clamped}%") == 1;
    }

    public bool SetGpuEco(bool ecoEnabled)
    {
        return DeviceSet(DevGpuEco, ecoEnabled ? 1 : 0, $"GpuEco={ecoEnabled}") == 1;
    }

    public int GetGpuEco()
    {
        int val = DeviceGet(DevGpuEco);
        return (val < 0 || (val & 0x10000) == 0) ? -1 : (val & 0x1);
    }

    public bool SetGpuMux(bool standardMode)
    {
        // 0 = Ultimate (dGPU direct), 1 = Standard (Hybrid)
        return DeviceSet(DevGpuMux, standardMode ? 1 : 0, $"GpuMux={(standardMode ? "Standard" : "Ultimate")}") == 1;
    }

    public int GetGpuMux()
    {
        int val = DeviceGet(DevGpuMux);
        return (val < 0 || (val & 0x10000) == 0) ? -1 : (val & 0x1);
    }

    public bool SetPanelOverdrive(bool enabled)
    {
        return DeviceSet(DevPanelOverdrive, enabled ? 1 : 0, $"PanelOverdrive={enabled}") == 1;
    }

    public void ApplyAura(
        AuraEffectMode mode,
        Color color,
        AuraSpeed speed,
        int brightness,
        bool boot,
        bool awake,
        bool sleep)
    {
        byte hwMode = mode == AuraEffectMode.ThermalReactive ? (byte)AuraEffectMode.Static : (byte)mode;
        int clampedBrightness = Math.Clamp(brightness, 0, 3);

        // Apply ACPI TUF Keyboard state (boot/awake/sleep) only if supported
        if (Capabilities.SupportsTufKbState)
            ApplyTufKeyboardPowerState(boot, awake, sleep);

        bool hasAcpiBrightness = Capabilities.SupportsAcpiBrightness || (IsAcpiConnected && DeviceGet(DevTufKeyboardBrightness) >= 0);

        // Scale RGB channels only if ACPI brightness endpoint is unavailable or brightness == 0
        double scale = hasAcpiBrightness && clampedBrightness > 0 ? 1.0 : clampedBrightness / 3.0;
        byte r = (byte)Math.Round(color.R * scale);
        byte g = (byte)Math.Round(color.G * scale);
        byte b = (byte)Math.Round(color.B * scale);

        // 1) TUF ACPI RGB endpoint (0x00100056 / 0x0010005A)
        if (Capabilities.SupportsTufRgb || !IsAcpiConnected)
        {
            byte[] tufPacket =
            [
                0xB4,
                hwMode,
                r,
                g,
                b,
                (byte)speed
            ];

            int res = -1;
            if (!Capabilities.SupportsTufRgbV2)
                res = DeviceSet(DevTufKeyboard, tufPacket, $"TUF Aura {mode} #{r:X2}{g:X2}{b:X2}");

            if (res != 1 && IsAcpiConnected)
            {
                tufPacket[0] = 0xB3;
                DeviceSet(DevTufKeyboard2, tufPacket, $"TUF Aura2 Set #{r:X2}{g:X2}{b:X2}");
                tufPacket[0] = 0xB4;
                DeviceSet(DevTufKeyboard2, tufPacket, "TUF Aura2 Apply");
            }
        }

        // Apply ACPI keyboard brightness after color/mode packet so firmware keeps the requested level
        if (hasAcpiBrightness)
        {
            DeviceSet(DevTufKeyboardBrightness, 0x80 | clampedBrightness, $"TufKbBrightness={clampedBrightness}");
        }

        // 2) ROG USB HID (0x5D report) if a compatible ASUS Aura HID endpoint exists
        if (HasHidAuraDevice)
        {
            TryApplyUsbHidAura(hwMode, color, speed, clampedBrightness, boot, awake, sleep);
        }
    }

    private void ApplyTufKeyboardPowerState(bool boot, bool awake, bool sleep)
    {
        if (!IsAcpiConnected) return;

        // ASUS TUF 0x00100057 layout:
        // Byte 0: 0xBD command byte
        // Byte 1: 0x01 save flag (some 2025/2026 EC revisions reject save bit and accept 0x00)
        // Byte 2: power-state flags — boot (0x03), awake (0x0C), sleep (0x30)
        int state = 0xBD;
        if (boot) state |= 0x03 << 16;
        if (awake) state |= 0x0C << 16;
        if (sleep) state |= 0x30 << 16;

        int saveState = state | (0x01 << 8);
        int res = DeviceSet(DevTufKeyboardState, saveState, $"TufKbState=0x{saveState:X6}");
        if (res != 1)
            DeviceSet(DevTufKeyboardState, state, $"TufKbState=0x{state:X6}");
    }

    private static bool DetectAuraHidDevices()
    {
        try
        {
            return DeviceList.Local.GetHidDevices(AsusUsbVendorId)
                .Any(d => d.GetMaxFeatureReportLength() >= 64 || d.GetMaxOutputReportLength() >= 64);
        }
        catch
        {
            return false;
        }
    }

    private void TryApplyUsbHidAura(byte mode, Color color, AuraSpeed speed, int brightness, bool boot, bool awake, bool sleep)
    {
        if (_transport is not null)
        {
            _transport.SendHidAura(mode, color, speed, brightness, boot, awake, sleep);
            return;
        }
        try
        {
            var devices = DeviceList.Local.GetHidDevices(AsusUsbVendorId)
                .Where(d => d.GetMaxFeatureReportLength() >= 64)
                .ToList();

            foreach (var dev in devices)
            {
                if (!dev.TryOpen(out var stream)) continue;
                using (stream)
                {
                    // ROG HID power state flags: 0x5D 0xBD 0x01 <boot> <awake> <sleep>
                    byte[] powerReport = new byte[64];
                    powerReport[0] = 0x5D;
                    powerReport[1] = 0xBD;
                    powerReport[2] = 0x01;
                    powerReport[3] = (byte)(boot ? 0x03 : 0x00);
                    powerReport[4] = (byte)(awake ? 0x0C : 0x00);
                    powerReport[5] = (byte)(sleep ? 0x30 : 0x00);
                    TrySetFeature(stream, powerReport);

                    // Brightness packet: 0x5D 0xBA 0xC5 0xC4 <level 0..3>
                    byte[] brightReport = new byte[64];
                    brightReport[0] = 0x5D;
                    brightReport[1] = 0xBA;
                    brightReport[2] = 0xC5;
                    brightReport[3] = 0xC4;
                    brightReport[4] = (byte)Math.Clamp(brightness, 0, 3);
                    TrySetFeature(stream, brightReport);

                    // Color & Mode packet: 0x5D 0xB3 0x00 <mode> <R> <G> <B> <speed>
                    byte[] modeReport = new byte[64];
                    modeReport[0] = 0x5D;
                    modeReport[1] = 0xB3;
                    modeReport[2] = 0x00;
                    modeReport[3] = mode;
                    modeReport[4] = color.R;
                    modeReport[5] = color.G;
                    modeReport[6] = color.B;
                    modeReport[7] = (byte)speed;
                    TrySetFeature(stream, modeReport);

                    // Commit packet: 0x5D 0xB4
                    byte[] applyReport = new byte[64];
                    applyReport[0] = 0x5D;
                    applyReport[1] = 0xB4;
                    TrySetFeature(stream, applyReport);
                }
            }
        }
        catch
        {
            // HID device optional on ACPI-only TUF models
        }
    }

    public string BuildDiagnosticsReport(string systemModel, string cpuName, string dgpuName, string igpuName, IEnumerable<string> recentLogs)
    {
        var sb = new System.Text.StringBuilder();
        sb.AppendLine("=== Eclipse Hardware Diagnostics ===");
        sb.AppendLine($"Timestamp: {DateTime.Now:yyyy-MM-dd HH:mm:ss}");
        sb.AppendLine($"Model: {systemModel}");
        sb.AppendLine($"CPU: {cpuName} ({Capabilities.CpuVendor})");
        sb.AppendLine($"dGPU: {dgpuName}");
        sb.AppendLine($"iGPU: {igpuName}");
        sb.AppendLine($"Series: {Capabilities.Series}, CompactKB={Capabilities.CompactKeyboardLayout}, AuraBackend={Capabilities.AuraBackend}");
        sb.AppendLine($"ATKACPI: {ConnectionSummary} (Connected={IsAcpiConnected})");
        sb.AppendLine();
        sb.AppendLine("--- DSTS Capabilities ---");

        (string Name, uint Id)[] checks =
        [
            ("PerformanceMode", DevPerformanceMode),
            ("GpuEco", DevGpuEco),
            ("GpuMux", DevGpuMux),
            ("PanelOverdrive", DevPanelOverdrive),
            ("BatteryLimit", DevBatteryLimit),
            ("CpuFanRpm", DevCpuFanSpeed),
            ("GpuFanRpm", DevGpuFanSpeed),
            ("MidFanRpm", DevMidFanSpeed),
            ("TufKb", DevTufKeyboard),
            ("TufKb2", DevTufKeyboard2),
            ("TufKbState", DevTufKeyboardState),
            ("KbBrightness", DevTufKeyboardBrightness)
        ];

        foreach (var (name, id) in checks)
        {
            int v = DeviceGet(id);
            sb.AppendLine($"  {name,-16} (0x{id:X8}): 0x{v:X8} | Supported={v >= 0 && (v & 0x10000) != 0}");
        }

        sb.AppendLine();
        sb.AppendLine("--- ASUS USB/HID Devices (VID 0x0B05) ---");
        try
        {
            foreach (var d in DeviceList.Local.GetHidDevices(AsusUsbVendorId))
            {
                sb.AppendLine($"  PID=0x{d.ProductID:X4} In={d.GetMaxInputReportLength()} Out={d.GetMaxOutputReportLength()} Feat={d.GetMaxFeatureReportLength()} Path={d.DevicePath}");
            }
        }
        catch (Exception ex)
        {
            sb.AppendLine($"  HID enum failed: {ex.Message}");
        }

        sb.AppendLine();
        sb.AppendLine("--- Recent Logs ---");
        foreach (string line in recentLogs)
            sb.AppendLine("  " + line);

        return sb.ToString();
    }

    private static void TrySetFeature(HidStream stream, byte[] data)
    {
        try
        {
            stream.SetFeature(data);
        }
        catch
        {
            // Ignore unsupported sub-endpoints
        }
    }

    private void StartHotkeyListeners()
    {
        _hotkeyCts = new CancellationTokenSource();

        // 1) WMI AsusAtkWmiEvent listener (ASUS hotkey EventID 0x38 = Armoury Crate / M4)
        // Note: 0x93 is KEY_SWITCHVIDEOMODE (display/Optimus switch) and fires automatically on GPU/display changes.
        try
        {
            _wmiEventWatcher = new ManagementEventWatcher("root\\wmi", "SELECT * FROM AsusAtkWmiEvent");
            _wmiEventWatcher.EventArrived += (_, args) =>
            {
                try
                {
                    if (args.NewEvent?["EventID"] is uint eventId || uint.TryParse(args.NewEvent?["EventID"]?.ToString(), out eventId))
                    {
                        if (IsArmouryCrateWmiEvent(eventId))
                            NotifyArmouryKeyPressed($"WMI EventID=0x{eventId:X2}");
                    }
                }
                catch
                {
                    // Ignore malformed WMI events
                }
            };
            _wmiEventWatcher.Start();
        }
        catch
        {
            // WMI event subscription unavailable in unprivileged/non-ASUS environments
        }

        // 2) HID input listener strictly on ASUS vendor hotkey collections (UsagePage >= 0xFF00, e.g. ITE51368 col02 0xFF30)
        // Excludes non-vendor endpoints like col01 (Wireless Radio Controls, 2-byte) or Dynamic Lighting (0x0059).
        try
        {
            var token = _hotkeyCts.Token;
            var inputDevices = DeviceList.Local.GetHidDevices(AsusUsbVendorId)
                .Where(IsVendorHotkeyHidDevice)
                .ToList();

            foreach (var dev in inputDevices)
            {
                _ = Task.Run(() => ListenHidInputLoop(dev, token), token);
            }
        }
        catch
        {
            // Ignore HID enumeration failures
        }
    }

    internal static bool IsArmouryCrateWmiEvent(uint eventId) => eventId == 0x38;

    private static bool IsVendorHotkeyHidDevice(HidDevice dev)
    {
        try
        {
            if (dev.GetMaxInputReportLength() < 4)
                return false;

            var descriptor = dev.GetReportDescriptor();
            foreach (var item in descriptor.DeviceItems)
            {
                foreach (uint usage in item.Usages.GetAllValues())
                {
                    uint usagePage = (usage >> 16) & 0xFFFF;
                    // Vendor-defined hotkey collections (e.g. 0xFF30, 0xFF31); skip vendor lighting (0xFF59)
                    if (usagePage >= 0xFF00 && usagePage != 0xFF59)
                        return true;
                }
            }
        }
        catch
        {
            // Ignore unreadable HID descriptors
        }

        return false;
    }

    private void ListenHidInputLoop(HidDevice dev, CancellationToken token)
    {
        try
        {
            if (!dev.TryOpen(out var stream)) return;
            using (stream)
            {
                stream.ReadTimeout = 4000;
                byte[] buffer = new byte[Math.Max(64, dev.GetMaxInputReportLength())];

                while (!token.IsCancellationRequested)
                {
                    try
                    {
                        int read = stream.Read(buffer, 0, buffer.Length);
                        if (read >= 2 && IsArmouryCrateHidReport(buffer, read))
                        {
                            NotifyArmouryKeyPressed($"HID 0x{dev.ProductID:X4} [{buffer[0]:X2} {buffer[1]:X2}]");
                        }
                    }
                    catch (TimeoutException)
                    {
                        // Poll interval timeout
                    }
                }
            }
        }
        catch
        {
            // Device disconnected or access denied
        }
    }

    private static bool IsArmouryCrateHidReport(byte[] buffer, int length)
    {
        // Only match explicit ASUS vendor Armoury Crate / M4 report [0x5A, 0x38, ...].
        // Reject 0x93 (display/video switch) and arbitrary 2-byte reports on generic/radio HID collections.
        return length >= 2 && buffer[0] == 0x5A && buffer[1] == 0x38;
    }

    internal void SimulateArmouryKeyPress(string source = "Simulated Test") => NotifyArmouryKeyPressed(source);

    private void NotifyArmouryKeyPressed(string source)
    {
        long now = Environment.TickCount64;
        long prev = Interlocked.Read(ref _lastArmouryKeyTick);
        if (now - prev < 350) return;
        Interlocked.Exchange(ref _lastArmouryKeyTick, now);

        Log($"Armoury Crate key intercepted ({source}) — bringing Eclipse to front.");
        ArmouryKeyPressed?.Invoke();
    }

    private void Log(string message)
    {
        LogMessage?.Invoke($"[{DateTime.Now:HH:mm:ss}] {message}");
    }

    public void Dispose()
    {
        try
        {
            _hotkeyCts?.Cancel();
            _hotkeyCts?.Dispose();
            _hotkeyCts = null;
        }
        catch { }

        try
        {
            _wmiEventWatcher?.Stop();
            _wmiEventWatcher?.Dispose();
            _wmiEventWatcher = null;
        }
        catch { }

        lock (_sync)
        {
            _acpiHandle?.Dispose();
            _acpiHandle = null;
        }

        _transport?.Dispose();
    }

    [DllImport("kernel32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    private static extern SafeFileHandle CreateFile(
        string lpFileName,
        [MarshalAs(UnmanagedType.U4)] FileAccess dwDesiredAccess,
        [MarshalAs(UnmanagedType.U4)] FileShare dwShareMode,
        IntPtr lpSecurityAttributes,
        [MarshalAs(UnmanagedType.U4)] FileMode dwCreationDisposition,
        uint dwFlagsAndAttributes,
        IntPtr hTemplateFile);

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool DeviceIoControl(
        IntPtr hDevice,
        uint dwIoControlCode,
        byte[] lpInBuffer,
        uint nInBufferSize,
        byte[] lpOutBuffer,
        uint nOutBufferSize,
        ref uint lpBytesReturned,
        IntPtr lpOverlapped);
}
