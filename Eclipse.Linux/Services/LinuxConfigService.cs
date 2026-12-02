using System.IO;
using System.Text;
using System.Text.Json;
using EclipseLinux.Models;

namespace EclipseLinux.Services;

public sealed class LinuxConfigService
{
    private static readonly JsonSerializerOptions JsonOptions = new() { WriteIndented = true };

    public string ConfigPath { get; }
    private readonly string _autostartDesktopPath;

    public LinuxConfigService()
    {
        string configRoot = Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData);
        if (string.IsNullOrWhiteSpace(configRoot))
            configRoot = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), ".config");

        string dir = Path.Combine(configRoot, "EclipseCommand");
        Directory.CreateDirectory(dir);
        ConfigPath = Path.Combine(dir, "config.json");
        _autostartDesktopPath = Path.Combine(configRoot, "autostart", "eclipse.desktop");
    }

    public AppConfiguration Load()
    {
        try
        {
            if (File.Exists(ConfigPath))
            {
                string json = File.ReadAllText(ConfigPath);
                var cfg = JsonSerializer.Deserialize<AppConfiguration>(json, JsonOptions);
                if (cfg is not null)
                {
                    if (cfg.CpuFanCurve.Count != 8) cfg.CpuFanCurve = AppConfiguration.DefaultCpuCurve();
                    if (cfg.GpuFanCurve.Count != 8) cfg.GpuFanCurve = AppConfiguration.DefaultGpuCurve();
                    cfg.Scenarios ??= AppConfiguration.DefaultScenarios();
                    return cfg;
                }
            }
        }
        catch { }

        return new AppConfiguration();
    }

    public void Save(AppConfiguration config)
    {
        try
        {
            string json = JsonSerializer.Serialize(config, JsonOptions);
            File.WriteAllText(ConfigPath, json);
        }
        catch { }
    }

    public bool IsAutostartEnabled() => File.Exists(_autostartDesktopPath);

    public bool SetAutostart(bool enable, string launcherPath)
    {
        try
        {
            if (enable)
            {
                string? dir = Path.GetDirectoryName(_autostartDesktopPath);
                if (!string.IsNullOrWhiteSpace(dir))
                    Directory.CreateDirectory(dir);

                string content = $"""
                    [Desktop Entry]
                    Type=Application
                    Name=Eclipse
                    Comment=ASUS TUF & ROG Hardware Control
                    Exec="{launcherPath}" --minimized
                    Icon=eclipse-linux
                    Terminal=false
                    Categories=System;Settings;HardwareSettings;
                    StartupWMClass=Eclipse
                    """;
                File.WriteAllText(_autostartDesktopPath, content);
            }
            else if (File.Exists(_autostartDesktopPath))
            {
                File.Delete(_autostartDesktopPath);
            }
            return true;
        }
        catch
        {
            return false;
        }
    }

    public static string ResolveLauncherPath()
    {
        string? proc = Environment.ProcessPath;
        if (!string.IsNullOrWhiteSpace(proc))
        {
            string dir = Path.GetDirectoryName(proc) ?? "";
            // Try locating run-linux.sh at repo root (Eclipse.Linux/bin/Release/net9.0 -> ../../..)
            string candidate = Path.GetFullPath(Path.Combine(dir, "..", "..", "..", "..", "run-linux.sh"));
            if (File.Exists(candidate))
                return candidate;
            return proc;
        }
        return "/usr/bin/env";
    }

    public static async Task<string> ExportDiagnosticsAsync(
        string targetPath,
        LinuxAsusState state,
        HardwareSnapshot snap,
        DisplayInfo disp,
        IEnumerable<string> logs)
    {
        var sb = new StringBuilder();
        sb.AppendLine("=== Eclipse Linux Diagnostics Report ===");
        sb.AppendLine($"Generated: {DateTime.Now:yyyy-MM-dd HH:mm:ss}");
        sb.AppendLine($"Model: {state.ModelName} ({state.BoardName})");
        sb.AppendLine($"asusd: connected={state.IsConnected}, summary={state.Summary}");
        sb.AppendLine($"Profiles: active={state.ActiveProfile}, AC={state.AcProfile}, Battery={state.BatteryProfile}");
        sb.AppendLine($"Battery Limit: {state.BatteryLimit}% | Keyboard Brightness: {state.KeyboardBrightness}/3");
        sb.AppendLine($"Capabilities: Eco={state.SupportsEco} (disabled={state.IsDgpuDisabled}), Mux={state.SupportsMux} (ultimate={state.IsMuxUltimate}), Overdrive={state.SupportsPanelOverdrive} (on={state.PanelOverdriveEnabled})");
        sb.AppendLine($"CPU: {snap.CpuName} | {snap.CpuTempC:F1}°C | {snap.CpuLoadPercent:F1}% | {snap.CpuClockGhz:F2} GHz | {snap.CpuWatts:F1} W");
        sb.AppendLine($"dGPU: {snap.GpuName} | active={snap.HasDgpu} | {snap.GpuTempC:F1}°C | {snap.GpuWatts:F1} W | {snap.GpuClockMhz:F0} MHz | VRAM {snap.VramUsedGb:F2}/{snap.VramTotalGb:F2} GB");
        sb.AppendLine($"iGPU: active={snap.HasIgpu} | {snap.IgpuTempC:F1}°C | {snap.IgpuWatts:F1} W | {snap.IgpuClockMhz:F0} MHz | {snap.IgpuLoadPercent:F0}%");
        sb.AppendLine($"Fans: CPU={snap.CpuFanRpm} RPM, GPU={snap.GpuFanRpm} RPM");
        sb.AppendLine($"RAM: {snap.RamUsedGb:F1}/{snap.RamTotalGb:F1} GB | SSD: {snap.SsdTempC:F1}°C | Battery: {snap.BatteryPercent}% (AC={snap.IsAcConnected})");
        sb.AppendLine($"Display: {disp.OutputName} {disp.Width}x{disp.Height} @ {disp.CurrentHz}Hz (available: {string.Join(", ", disp.AvailableRates)})");
        sb.AppendLine();
        sb.AppendLine("--- Recent Logs ---");
        foreach (string line in logs.Take(50))
            sb.AppendLine(line);

        await File.WriteAllTextAsync(targetPath, sb.ToString()).ConfigureAwait(false);
        return targetPath;
    }
}
