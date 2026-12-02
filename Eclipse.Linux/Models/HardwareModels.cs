using Avalonia.Media;

namespace EclipseLinux.Models;

public enum PerformanceMode
{
    Silent = 2,
    Balanced = 0,
    Turbo = 1
}

public enum GpuMode
{
    Eco,
    Standard,
    Optimized,
    Ultimate
}

public enum AuraEffectMode
{
    Static,
    Breathing,
    ColorCycle,
    Pulse,
    ThermalReactive
}

public enum AuraSpeed
{
    Slow,
    Medium,
    Fast
}

public enum ThemePresetId
{
    BloodMoon,
    SumiMist,
    CrimsonField
}

public sealed record RefreshRateOption(int Hz, bool IsActive)
{
    public string Label => $"{Hz} Hz";
}

public sealed record UiPalettePreset(
    string Id,
    string Title,
    string Subtitle,
    string PrimaryHex,
    string AccentHex)
{
    public Color PrimaryColor => Color.TryParse(PrimaryHex, out var c) ? c : Color.FromRgb(0x0C, 0x0E, 0x13);
    public Color AccentColor => Color.TryParse(AccentHex, out var c) ? c : Color.FromRgb(0xF2, 0x0D, 0x2F);
}

public sealed class ScenarioRule
{
    public string Id { get; set; } = Guid.NewGuid().ToString("N");
    public string Name { get; set; } = "Game Profile";
    public string ProcessName { get; set; } = "";
    public bool IsEnabled { get; set; } = true;
    public PerformanceMode PerformanceMode { get; set; } = PerformanceMode.Turbo;
    public ThemePresetId ThemePreset { get; set; } = ThemePresetId.BloodMoon;
    public int? TargetRefreshRate { get; set; }
    public string Summary => TargetRefreshRate.HasValue
        ? $"{ProcessName} -> {PerformanceMode} • {ThemePreset} • {TargetRefreshRate} Hz"
        : $"{ProcessName} -> {PerformanceMode} • {ThemePreset}";
}

public sealed class FanCurvePoint
{
    public int TemperatureC { get; set; }
    public int SpeedPercent { get; set; }
}

public sealed class TelemetrySample
{
    public DateTime Timestamp { get; set; }
    public double CpuTempC { get; set; }
    public double GpuTempC { get; set; }
    public double CpuWatts { get; set; }
    public double GpuWatts { get; set; }
}

public sealed class HardwareSnapshot
{
    public double CpuTempC { get; set; }
    public double CpuWatts { get; set; }
    public double CpuClockGhz { get; set; }
    public double CpuLoadPercent { get; set; }

    public double GpuTempC { get; set; }
    public double GpuWatts { get; set; }
    public double GpuClockMhz { get; set; }
    public double GpuLoadPercent { get; set; }
    public double VramUsedGb { get; set; }
    public double VramTotalGb { get; set; }
    public bool HasDgpu { get; set; }

    public double IgpuTempC { get; set; }
    public double IgpuWatts { get; set; }
    public double IgpuClockMhz { get; set; }
    public double IgpuLoadPercent { get; set; }
    public bool HasIgpu { get; set; }

    public int CpuFanRpm { get; set; }
    public int GpuFanRpm { get; set; }

    public double SsdTempC { get; set; }
    public double RamUsedGb { get; set; }
    public double RamTotalGb { get; set; }

    public int BatteryPercent { get; set; }
    public bool IsAcConnected { get; set; }
    public double BatteryRateWatts { get; set; }

    public bool HasLiveSensors { get; set; }
    public string CpuName { get; set; } = "AMD Ryzen Processor";
    public string GpuName { get; set; } = "NVIDIA GeForce RTX";
    public string IgpuName { get; set; } = "AMD Radeon Graphics";
}

public sealed class ThemePresetDefinition
{
    public ThemePresetId Id { get; init; }
    public string Title { get; init; } = "";
    public string Subtitle { get; init; } = "";
    public Color PrimaryAccent { get; init; }
    public Color SecondaryAccent { get; init; }
    public Color AuraColor { get; init; }
    public AuraEffectMode DefaultAuraMode { get; init; }
}

public sealed class LinuxAsusState
{
    public bool IsConnected { get; set; }
    public string Summary { get; set; } = "Probing asusd...";
    public string ModelName { get; set; } = "ASUS TUF Gaming A18";
    public string BoardName { get; set; } = "FA808UP";
    public string AsusctlVersion { get; set; } = "";
    public PerformanceMode ActiveProfile { get; set; } = PerformanceMode.Balanced;
    public PerformanceMode AcProfile { get; set; } = PerformanceMode.Turbo;
    public PerformanceMode BatteryProfile { get; set; } = PerformanceMode.Silent;
    public int BatteryLimit { get; set; } = 80;
    public int KeyboardBrightness { get; set; } = 3;
    public bool SupportsEco { get; set; }
    public bool IsDgpuDisabled { get; set; }
    public bool SupportsMux { get; set; }
    public bool IsMuxUltimate { get; set; }
    public bool SupportsPanelOverdrive { get; set; }
    public bool PanelOverdriveEnabled { get; set; }
    public bool CpuCurveEnabled { get; set; }
    public bool GpuCurveEnabled { get; set; }
    public List<FanCurvePoint> CpuCurve { get; set; } = AppConfiguration.DefaultCpuCurve();
    public List<FanCurvePoint> GpuCurve { get; set; } = AppConfiguration.DefaultGpuCurve();
}

public sealed class AppConfiguration
{
    public PerformanceMode PerformanceMode { get; set; } = PerformanceMode.Balanced;
    public GpuMode GpuMode { get; set; } = GpuMode.Standard;
    public int BatteryChargeLimit { get; set; } = 80;
    public bool PanelOverdrive { get; set; }
    public bool AutoRefreshSwitch { get; set; } = false;
    public bool AutoAcBatteryScenario { get; set; } = false;
    public bool MinimizeToTrayOnClose { get; set; } = true;

    public AuraEffectMode AuraMode { get; set; } = AuraEffectMode.Static;
    public AuraSpeed AuraSpeed { get; set; } = AuraSpeed.Medium;
    public int AuraBrightness { get; set; } = 3;
    public byte AuraR { get; set; } = 0xF2;
    public byte AuraG { get; set; } = 0x0D;
    public byte AuraB { get; set; } = 0x2F;
    public bool AuraBootEffect { get; set; } = true;
    public bool AuraAwakeEffect { get; set; } = true;
    public bool AuraSleepEffect { get; set; } = false;

    public ThemePresetId ThemePreset { get; set; } = ThemePresetId.BloodMoon;
    public string PrimaryUiHex { get; set; } = "#0C0E13";
    public string AccentUiHex { get; set; } = "#F20D2F";

    public List<FanCurvePoint> CpuFanCurve { get; set; } = DefaultCpuCurve();
    public List<FanCurvePoint> GpuFanCurve { get; set; } = DefaultGpuCurve();
    public List<ScenarioRule> Scenarios { get; set; } = DefaultScenarios();

    public static List<ScenarioRule> DefaultScenarios() =>
    [
        new()
        {
            Name = "Cyberpunk 2077 — Blood Moon",
            ProcessName = "Cyberpunk2077",
            IsEnabled = true,
            PerformanceMode = PerformanceMode.Turbo,
            ThemePreset = ThemePresetId.BloodMoon,
            TargetRefreshRate = 144
        },
        new()
        {
            Name = "Dota 2 — Crimson Field",
            ProcessName = "dota2",
            IsEnabled = true,
            PerformanceMode = PerformanceMode.Balanced,
            ThemePreset = ThemePresetId.CrimsonField
        },
        new()
        {
            Name = "Counter-Strike 2 — Max Hz",
            ProcessName = "cs2",
            IsEnabled = true,
            PerformanceMode = PerformanceMode.Turbo,
            ThemePreset = ThemePresetId.BloodMoon,
            TargetRefreshRate = 144
        }
    ];

    public static List<FanCurvePoint> DefaultCpuCurve() =>
    [
        new() { TemperatureC = 46, SpeedPercent = 0 },
        new() { TemperatureC = 50, SpeedPercent = 4 },
        new() { TemperatureC = 60, SpeedPercent = 12 },
        new() { TemperatureC = 70, SpeedPercent = 25 },
        new() { TemperatureC = 76, SpeedPercent = 42 },
        new() { TemperatureC = 82, SpeedPercent = 62 },
        new() { TemperatureC = 88, SpeedPercent = 82 },
        new() { TemperatureC = 95, SpeedPercent = 100 }
    ];

    public static List<FanCurvePoint> DefaultGpuCurve() =>
    [
        new() { TemperatureC = 38, SpeedPercent = 0 },
        new() { TemperatureC = 44, SpeedPercent = 6 },
        new() { TemperatureC = 52, SpeedPercent = 16 },
        new() { TemperatureC = 60, SpeedPercent = 30 },
        new() { TemperatureC = 68, SpeedPercent = 48 },
        new() { TemperatureC = 74, SpeedPercent = 66 },
        new() { TemperatureC = 80, SpeedPercent = 84 },
        new() { TemperatureC = 86, SpeedPercent = 100 }
    ];

    public static List<FanCurvePoint> QuietCurve() =>
    [
        new() { TemperatureC = 48, SpeedPercent = 0 },
        new() { TemperatureC = 56, SpeedPercent = 5 },
        new() { TemperatureC = 64, SpeedPercent = 12 },
        new() { TemperatureC = 72, SpeedPercent = 22 },
        new() { TemperatureC = 78, SpeedPercent = 34 },
        new() { TemperatureC = 84, SpeedPercent = 50 },
        new() { TemperatureC = 90, SpeedPercent = 70 },
        new() { TemperatureC = 96, SpeedPercent = 90 }
    ];

    public static List<FanCurvePoint> MaxCoolCurve() =>
    [
        new() { TemperatureC = 35, SpeedPercent = 20 },
        new() { TemperatureC = 45, SpeedPercent = 35 },
        new() { TemperatureC = 55, SpeedPercent = 50 },
        new() { TemperatureC = 62, SpeedPercent = 65 },
        new() { TemperatureC = 68, SpeedPercent = 80 },
        new() { TemperatureC = 74, SpeedPercent = 90 },
        new() { TemperatureC = 80, SpeedPercent = 100 },
        new() { TemperatureC = 88, SpeedPercent = 100 }
    ];
}
