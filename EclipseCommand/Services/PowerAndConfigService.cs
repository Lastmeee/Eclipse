using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Security.Principal;
using System.Text.Json;
using EclipseCommand.Models;
using Microsoft.Win32;

namespace EclipseCommand.Services;

/// <summary>
/// Manages persistent JSON config, Windows power mode overlays, startup registration,
/// and elevation status.
/// </summary>
public sealed class PowerAndConfigService
{
    private static readonly Guid OverlayPowerSaver = new("961CC777-2547-4F9D-8174-7D86181b8A7A");
    private static readonly Guid OverlayBalanced = Guid.Empty;
    private static readonly Guid OverlayBestPerf = new("DED574B5-45A0-4F42-8737-46345C09C238");

    private const string RunKeyPath = @"Software\Microsoft\Windows\CurrentVersion\Run";
    internal const string AppRunName = "Eclipse";
    internal const string LegacyAppRunName = "EclipseCommand";

    private static readonly JsonSerializerOptions JsonOptions = new()
    {
        WriteIndented = true
    };

    public string ConfigPath { get; }

    public PowerAndConfigService()
    {
        string dir = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "EclipseCommand");
        Directory.CreateDirectory(dir);
        ConfigPath = Path.Combine(dir, "config.json");
    }

    internal PowerAndConfigService(string customConfigPath)
    {
        string? dir = Path.GetDirectoryName(customConfigPath);
        if (!string.IsNullOrWhiteSpace(dir))
            Directory.CreateDirectory(dir);
        ConfigPath = customConfigPath;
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
                    if (cfg.MidFanCurve.Count != 8) cfg.MidFanCurve = AppConfiguration.DefaultMidCurve();
                    return cfg;
                }
            }
        }
        catch
        {
            // Fall back to defaults
        }

        return new AppConfiguration();
    }

    public void Save(AppConfiguration config)
    {
        try
        {
            string json = JsonSerializer.Serialize(config, JsonOptions);
            File.WriteAllText(ConfigPath, json);
        }
        catch
        {
            // Ignore write races
        }
    }

    public void SyncWindowsPowerMode(PerformanceMode mode)
    {
        try
        {
            Guid overlay = mode switch
            {
                PerformanceMode.Silent => OverlayPowerSaver,
                PerformanceMode.Turbo or PerformanceMode.Manual => OverlayBestPerf,
                _ => OverlayBalanced
            };
            PowerSetActiveOverlayScheme(ref overlay);
        }
        catch
        {
            // Older Windows builds may not expose overlay API
        }
    }

    public void SetStartupWithWindows(bool enable)
    {
        try
        {
            using var key = Registry.CurrentUser.OpenSubKey(RunKeyPath, writable: true);
            if (key is null) return;

            ApplyStartupRegistry(key, enable, Process.GetCurrentProcess().MainModule?.FileName);
        }
        catch
        {
            // Ignore registry failure
        }
    }

    internal static void ApplyStartupRegistry(RegistryKey key, bool enable, string? exePath)
    {
        key.DeleteValue(LegacyAppRunName, throwOnMissingValue: false);

        if (enable)
        {
            if (!string.IsNullOrWhiteSpace(exePath))
                key.SetValue(AppRunName, $"\"{exePath}\" --minimized");
        }
        else
        {
            key.DeleteValue(AppRunName, throwOnMissingValue: false);
        }
    }

    public static bool IsAdministrator()
    {
        using var identity = WindowsIdentity.GetCurrent();
        var principal = new WindowsPrincipal(identity);
        return principal.IsInRole(WindowsBuiltInRole.Administrator);
    }

    internal static ProcessStartInfo BuildRestartAsAdminStartInfo(string exePath) => new()
    {
        FileName = exePath,
        Arguments = "--restarting",
        UseShellExecute = true,
        Verb = "runas"
    };

    public static void RestartAsAdministrator()
    {
        string? exe = Process.GetCurrentProcess().MainModule?.FileName;
        if (string.IsNullOrWhiteSpace(exe)) return;

        Process.Start(BuildRestartAsAdminStartInfo(exe));
    }

    [DllImport("powrprof.dll")]
    private static extern uint PowerSetActiveOverlayScheme(ref Guid OverlaySchemeGuid);
}
