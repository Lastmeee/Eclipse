using System.Windows.Media;

namespace EclipseCommand.Models;

public enum PerformanceMode
{
    Silent = 2,
    Balanced = 0,
    Turbo = 1,
    Manual = 3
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
    Static = 0,
    Breathing = 1,
    ColorCycle = 2,
    Strobing = 10,
    ThermalReactive = 99
}

public enum AuraSpeed
{
    Slow = 0xE1,
    Medium = 0xEB,
    Fast = 0xF5
}

public enum ThemePresetId
{
    BloodMoon,
    SumiMist,
    CrimsonField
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

public sealed class ScenarioRule
{
    public string Id { get; set; } = Guid.NewGuid().ToString("N");
    public string Name { get; set; } = "Game Profile";
    public string ProcessName { get; set; } = "";
    public bool IsEnabled { get; set; } = true;
    public PerformanceMode PerformanceMode { get; set; } = PerformanceMode.Turbo;
    public ThemePresetId ThemePreset { get; set; } = ThemePresetId.BloodMoon;
    public int? TargetRefreshRate { get; set; }
}

public sealed class ThemePresetDefinition
{
    public ThemePresetId Id { get; set; }
    public string Title { get; set; } = "";
    public string Subtitle { get; set; } = "";
    public Color PrimaryAccent { get; set; }
    public Color SecondaryAccent { get; set; }
    public Color AuraColor { get; set; }
    public AuraEffectMode DefaultAuraMode { get; set; }
}

public sealed class AppConfiguration
{
    public PerformanceMode ActivePerformanceMode { get; set; } = PerformanceMode.Balanced;
    public GpuMode ActiveGpuMode { get; set; } = GpuMode.Standard;
    public ThemePresetId ActiveThemePreset { get; set; } = ThemePresetId.BloodMoon;

    public int SplWatts { get; set; } = 65;
    public int SpptWatts { get; set; } = 80;
    public int FpptWatts { get; set; } = 95;
    public bool ApplyCustomPowerLimits { get; set; } = false;

    public int BatteryChargeLimit { get; set; } = 80;
    public bool PanelOverdrive { get; set; } = true;
    public bool AutoRefreshSwitch { get; set; } = true;
    public bool AutoAcBatteryScenario { get; set; } = true;
    public bool StartWithWindows { get; set; } = false;
    public bool MinimizeToTrayOnClose { get; set; } = true;

    public AuraEffectMode AuraMode { get; set; } = AuraEffectMode.Static;
    public AuraSpeed AuraSpeed { get; set; } = AuraSpeed.Medium;
    public int AuraBrightness { get; set; } = 3; // 0..3
    public string AuraHexColor { get; set; } = "#E11D48";
    public bool AuraBootEffect { get; set; } = true;
    public bool AuraAwakeEffect { get; set; } = true;
    public bool AuraSleepEffect { get; set; } = false;

    public List<FanCurvePoint> CpuFanCurve { get; set; } = DefaultCpuCurve();
    public List<FanCurvePoint> GpuFanCurve { get; set; } = DefaultGpuCurve();
    public List<ScenarioRule> Scenarios { get; set; } = DefaultScenarios();

    public static List<FanCurvePoint> DefaultCpuCurve() =>
    [
        new() { TemperatureC = 30, SpeedPercent = 0 },
        new() { TemperatureC = 45, SpeedPercent = 22 },
        new() { TemperatureC = 55, SpeedPercent = 36 },
        new() { TemperatureC = 65, SpeedPercent = 52 },
        new() { TemperatureC = 75, SpeedPercent = 68 },
        new() { TemperatureC = 82, SpeedPercent = 82 },
        new() { TemperatureC = 90, SpeedPercent = 94 },
        new() { TemperatureC = 95, SpeedPercent = 100 }
    ];

    public static List<FanCurvePoint> DefaultGpuCurve() =>
    [
        new() { TemperatureC = 30, SpeedPercent = 0 },
        new() { TemperatureC = 45, SpeedPercent = 20 },
        new() { TemperatureC = 55, SpeedPercent = 35 },
        new() { TemperatureC = 65, SpeedPercent = 54 },
        new() { TemperatureC = 72, SpeedPercent = 70 },
        new() { TemperatureC = 78, SpeedPercent = 84 },
        new() { TemperatureC = 84, SpeedPercent = 95 },
        new() { TemperatureC = 88, SpeedPercent = 100 }
    ];

    public static List<ScenarioRule> DefaultScenarios() =>
    [
        new()
        {
            Name = "Cyberpunk 2077 — Blood Moon",
            ProcessName = "Cyberpunk2077",
            IsEnabled = true,
            PerformanceMode = PerformanceMode.Turbo,
            ThemePreset = ThemePresetId.BloodMoon
        },
        new()
        {
            Name = "Dota 2 — Crimson Field",
            ProcessName = "dota2",
            IsEnabled = true,
            PerformanceMode = PerformanceMode.Balanced,
            ThemePreset = ThemePresetId.CrimsonField
        }
    ];
}
