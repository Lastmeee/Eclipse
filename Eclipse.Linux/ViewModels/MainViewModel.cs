using System.Collections.ObjectModel;
using System.IO;
using Avalonia.Media;
using Avalonia.Threading;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using EclipseLinux.Models;
using EclipseLinux.Services;

namespace EclipseLinux.ViewModels;

public sealed partial class MainViewModel : ObservableObject, IDisposable
{
    private readonly LinuxAsusService _asus;
    private readonly LinuxHardwareMonitorService _monitor;
    private readonly LinuxDisplayService _display;
    private readonly LinuxConfigService _configService;
    private readonly AppConfiguration _config;
    private readonly DispatcherTimer _telemetryTimer;
    private readonly DispatcherTimer _scenarioTimer;
    private readonly List<TelemetrySample> _history = new(64);

    private DisplayInfo _displayInfo = new("eDP-1", 1920, 1200, 144, [60, 144]);
    private HardwareSnapshot _lastSnapshot = new();
    private bool _isSampling;
    private bool _isScanningScenarios;
    private bool? _lastAcConnected;
    private Color? _lastThermalColor;

    private string? _activeScenarioId;
    private PerformanceMode? _savedScenarioPerfMode;
    private ThemePresetId? _savedScenarioThemePreset;
    private int? _savedScenarioRefreshRate;

    public static IReadOnlyList<ThemePresetDefinition> ThemePresets { get; } =
    [
        new ThemePresetDefinition
        {
            Id = ThemePresetId.BloodMoon,
            Title = "Blood Moon",
            Subtitle = "Crimson Eclipse",
            PrimaryAccent = Color.FromRgb(0xF2, 0x0D, 0x2F),
            SecondaryAccent = Color.FromRgb(0xFF, 0x47, 0x57),
            AuraColor = Color.FromRgb(0xF2, 0x0D, 0x2F),
            DefaultAuraMode = AuraEffectMode.Static
        },
        new ThemePresetDefinition
        {
            Id = ThemePresetId.SumiMist,
            Title = "Sumi-e Mist",
            Subtitle = "Silver Lunar Ink",
            PrimaryAccent = Color.FromRgb(0xE2, 0xE8, 0xF0),
            SecondaryAccent = Color.FromRgb(0x94, 0xA3, 0xB8),
            AuraColor = Color.FromRgb(0xDC, 0xE6, 0xF5),
            DefaultAuraMode = AuraEffectMode.Breathing
        },
        new ThemePresetDefinition
        {
            Id = ThemePresetId.CrimsonField,
            Title = "Crimson Field",
            Subtitle = "Scarlet Horizon",
            PrimaryAccent = Color.FromRgb(0xE6, 0x00, 0x23),
            SecondaryAccent = Color.FromRgb(0xFF, 0x2E, 0x4C),
            AuraColor = Color.FromRgb(0xFF, 0x14, 0x34),
            DefaultAuraMode = AuraEffectMode.Breathing
        }
    ];

    public static IReadOnlyList<UiPalettePreset> PalettePresets { get; } =
    [
        new("blood-moon", "Blood Moon", "Obsidian + Crimson", "#0C0E13", "#F20D2F"),
        new("sumi-mist", "Sumi-e Mist", "Obsidian + Silver", "#0C0E13", "#E2E8F0"),
        new("obsidian-ice", "Obsidian Ice", "Deep Slate + Cyan", "#0B1018", "#38BDF8"),
        new("emerald-shadow", "Emerald Shadow", "Dark Pine + Emerald", "#0A120F", "#10B981"),
        new("sakura-dusk", "Sakura Dusk", "Twilight + Rose", "#120C14", "#F472B6"),
        new("crimson-field", "Crimson Field", "Midnight + Scarlet", "#0E0A0D", "#E60023")
    ];

    public static IReadOnlyList<PerformanceMode> AllPerformanceModes { get; } =
        [PerformanceMode.Silent, PerformanceMode.Balanced, PerformanceMode.Turbo];

    public static IReadOnlyList<ThemePresetId> AllThemePresetIds { get; } =
        [ThemePresetId.BloodMoon, ThemePresetId.SumiMist, ThemePresetId.CrimsonField];

    public event Action<IReadOnlyList<TelemetrySample>>? TelemetryHistoryUpdated;
    public event Action<double, double>? LiveFanTempsUpdated;
    public event Action? FanCurvesReloaded;
    public event Action<Color, Color>? ThemePaletteUpdated;
    public event Action<Color, AuraEffectMode, int>? AuraVisualUpdated;
    public event Action<string>? TrayStatusUpdated;
    public event Action? RequestQuit;

    [ObservableProperty] private string _activeTab = "Overview";
    public bool IsOverviewTab => ActiveTab == "Overview";
    public bool IsFansTab => ActiveTab == "Fans";
    public bool IsAuraTab => ActiveTab == "Aura";
    public bool IsScenariosTab => ActiveTab == "Scenarios";
    public bool IsSystemTab => ActiveTab == "System";

    [ObservableProperty] private string _systemModelName = "ASUS TUF Gaming A18";
    [ObservableProperty] private string _cpuName = "AMD Ryzen Processor";
    [ObservableProperty] private string _gpuName = "NVIDIA GeForce RTX";
    [ObservableProperty] private string _igpuName = "AMD Radeon Graphics";
    [ObservableProperty] private string _asusStatusText = "Probing asusd...";
    [ObservableProperty] private bool _isAsusdConnected;
    [ObservableProperty] private string _trayStatusText = "CPU --°C • GPU --°C";

    // Telemetry rings
    [ObservableProperty] private string _cpuTempText = "--°C";
    [ObservableProperty] private string _cpuWattsText = "-- W";
    [ObservableProperty] private string _cpuDetailText = "0% • 0.0 GHz";
    [ObservableProperty] private double _cpuRingProgress = 0.35;

    [ObservableProperty] private string _gpuTempText = "--°C";
    [ObservableProperty] private string _gpuWattsText = "-- W";
    [ObservableProperty] private string _gpuDetailText = "Standby";
    [ObservableProperty] private double _gpuRingProgress = 0.25;

    [ObservableProperty] private string _igpuTempText = "--°C";
    [ObservableProperty] private string _igpuWattsText = "-- W";
    [ObservableProperty] private string _igpuDetailText = "iGPU Active";
    [ObservableProperty] private double _igpuRingProgress = 0.25;

    [ObservableProperty] private string _cpuFanRpmText = "0 RPM";
    [ObservableProperty] private string _gpuFanRpmText = "0 RPM";
    [ObservableProperty] private string _ramUsageText = "0 / 0 GB";
    [ObservableProperty] private string _ssdTempText = "-- °C";
    [ObservableProperty] private string _batteryStatusText = "--%";

    // Controls state
    [ObservableProperty] private PerformanceMode _currentPerformanceMode = PerformanceMode.Balanced;
    public bool IsSilentMode => CurrentPerformanceMode == PerformanceMode.Silent;
    public bool IsBalancedMode => CurrentPerformanceMode == PerformanceMode.Balanced;
    public bool IsTurboMode => CurrentPerformanceMode == PerformanceMode.Turbo;

    [ObservableProperty] private GpuMode _currentGpuMode = GpuMode.Standard;
    public bool IsEcoGpuMode => CurrentGpuMode == GpuMode.Eco;
    public bool IsStandardGpuMode => CurrentGpuMode == GpuMode.Standard;
    public bool IsOptimizedGpuMode => CurrentGpuMode == GpuMode.Optimized;
    public bool IsUltimateGpuMode => CurrentGpuMode == GpuMode.Ultimate;

    [ObservableProperty] private bool _supportsEco = true;
    [ObservableProperty] private bool _supportsMux = true;
    [ObservableProperty] private bool _supportsPanelOverdrive = true;
    [ObservableProperty] private int _batteryChargeLimit = 80;
    [ObservableProperty] private bool _panelOverdriveEnabled;
    [ObservableProperty] private int _selectedRefreshRate = 144;
    [ObservableProperty] private string _displayLabel = "eDP-1 • 1920×1200";
    [ObservableProperty] private bool _autoRefreshSwitch;
    [ObservableProperty] private bool _autoAcBatteryScenario;
    [ObservableProperty] private bool _minimizeToTrayOnClose = true;

    public ObservableCollection<RefreshRateOption> RefreshRateOptions { get; } =
    [
        new RefreshRateOption(60, false),
        new RefreshRateOption(144, true)
    ];

    // Fan curves
    public List<FanCurvePoint> CpuFanCurve { get; private set; }
    public List<FanCurvePoint> GpuFanCurve { get; private set; }
    [ObservableProperty] private bool _cpuCurveEnabled;
    [ObservableProperty] private bool _gpuCurveEnabled;
    [ObservableProperty] private string _cpuCurveSummaryText = "";
    [ObservableProperty] private string _gpuCurveSummaryText = "";
    [ObservableProperty] private string _activeCurveStatusText = "Firmware curve";

    // Aura & Themes
    [ObservableProperty] private Color _accentColor = Color.FromRgb(0xF2, 0x0D, 0x2F);
    [ObservableProperty] private Color _primarySurfaceColor = Color.FromRgb(0x0C, 0x0E, 0x13);
    [ObservableProperty] private Color _chartGpuColor = Color.FromRgb(0xEB, 0xF0, 0xFA);
    [ObservableProperty] private byte _auraRed = 0xF2;
    [ObservableProperty] private byte _auraGreen = 0x0D;
    [ObservableProperty] private byte _auraBlue = 0x2F;
    [ObservableProperty] private string _auraHexInput = "#F20D2F";
    [ObservableProperty] private AuraEffectMode _selectedAuraMode = AuraEffectMode.Static;
    [ObservableProperty] private AuraSpeed _selectedAuraSpeed = AuraSpeed.Medium;
    [ObservableProperty] private int _auraBrightness = 3;
    [ObservableProperty] private bool _auraBootEffect = true;
    [ObservableProperty] private bool _auraAwakeEffect = true;
    [ObservableProperty] private bool _auraSleepEffect;
    [ObservableProperty] private ThemePresetId _activeThemePreset = ThemePresetId.BloodMoon;
    [ObservableProperty] private string _customPrimaryHex = "#0C0E13";
    [ObservableProperty] private string _customAccentHex = "#F20D2F";

    public bool IsAuraStatic => SelectedAuraMode == AuraEffectMode.Static;
    public bool IsAuraBreathing => SelectedAuraMode == AuraEffectMode.Breathing;
    public bool IsAuraCycle => SelectedAuraMode == AuraEffectMode.ColorCycle;
    public bool IsAuraPulse => SelectedAuraMode == AuraEffectMode.Pulse;
    public bool IsAuraThermal => SelectedAuraMode == AuraEffectMode.ThermalReactive;

    public bool IsSpeedSlow => SelectedAuraSpeed == AuraSpeed.Slow;
    public bool IsSpeedMedium => SelectedAuraSpeed == AuraSpeed.Medium;
    public bool IsSpeedFast => SelectedAuraSpeed == AuraSpeed.Fast;

    public bool IsBloodMoonTheme => ActiveThemePreset == ThemePresetId.BloodMoon;
    public bool IsSumiMistTheme => ActiveThemePreset == ThemePresetId.SumiMist;
    public bool IsCrimsonFieldTheme => ActiveThemePreset == ThemePresetId.CrimsonField;

    public Color AuraPreviewColor => Color.FromRgb(AuraRed, AuraGreen, AuraBlue);
    public string AuraHexText => $"#{AuraRed:X2}{AuraGreen:X2}{AuraBlue:X2}";

    // Scenarios
    public ObservableCollection<ScenarioRule> Scenarios { get; } = [];
    [ObservableProperty] private string _activeScenarioBanner = "No active process scenario";
    [ObservableProperty] private string _newScenarioName = "";
    [ObservableProperty] private string _newScenarioProcess = "";
    [ObservableProperty] private PerformanceMode _newScenarioMode = PerformanceMode.Turbo;
    [ObservableProperty] private ThemePresetId _newScenarioTheme = ThemePresetId.BloodMoon;
    [ObservableProperty] private string _newScenarioRefreshRateText = "";

    // System / Logs
    [ObservableProperty] private bool _autostartEnabled;
    [ObservableProperty] private string _configPathText = "";
    public ObservableCollection<string> Logs { get; } = [];

    public MainViewModel()
    {
        _asus = new LinuxAsusService();
        _monitor = new LinuxHardwareMonitorService();
        _display = new LinuxDisplayService();
        _configService = new LinuxConfigService();

        _config = _configService.Load();
        ConfigPathText = _configService.ConfigPath;
        AutostartEnabled = _configService.IsAutostartEnabled();

        CpuFanCurve = _config.CpuFanCurve;
        GpuFanCurve = _config.GpuFanCurve;
        BatteryChargeLimit = _config.BatteryChargeLimit;
        SelectedAuraMode = _config.AuraMode;
        SelectedAuraSpeed = _config.AuraSpeed;
        AuraBrightness = _config.AuraBrightness;
        AuraRed = _config.AuraR;
        AuraGreen = _config.AuraG;
        AuraBlue = _config.AuraB;
        AuraHexInput = AuraHexText;
        AuraBootEffect = _config.AuraBootEffect;
        AuraAwakeEffect = _config.AuraAwakeEffect;
        AuraSleepEffect = _config.AuraSleepEffect;
        AutoRefreshSwitch = _config.AutoRefreshSwitch;
        AutoAcBatteryScenario = _config.AutoAcBatteryScenario;
        MinimizeToTrayOnClose = _config.MinimizeToTrayOnClose;
        ActiveThemePreset = _config.ThemePreset;
        CustomPrimaryHex = _config.PrimaryUiHex;
        CustomAccentHex = _config.AccentUiHex;

        if (Color.TryParse(_config.PrimaryUiHex, out var pColor))
            PrimarySurfaceColor = pColor;
        if (Color.TryParse(_config.AccentUiHex, out var aColor))
            AccentColor = aColor;

        foreach (var rule in _config.Scenarios)
            Scenarios.Add(rule);

        UpdateCurveSummaries();

        _asus.LogMessage += AppendLog;
        AppendLog("Eclipse Linux initialized.");

        _telemetryTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(1500) };
        _telemetryTimer.Tick += async (_, _) => await PollTelemetryAsync();
        _telemetryTimer.Start();

        _scenarioTimer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(3) };
        _scenarioTimer.Tick += async (_, _) => await PollScenariosAsync();
        _scenarioTimer.Start();

        _ = InitializeHardwareAsync();
    }

    partial void OnActiveTabChanged(string value)
    {
        OnPropertyChanged(nameof(IsOverviewTab));
        OnPropertyChanged(nameof(IsFansTab));
        OnPropertyChanged(nameof(IsAuraTab));
        OnPropertyChanged(nameof(IsScenariosTab));
        OnPropertyChanged(nameof(IsSystemTab));
    }

    partial void OnCurrentPerformanceModeChanged(PerformanceMode value)
    {
        OnPropertyChanged(nameof(IsSilentMode));
        OnPropertyChanged(nameof(IsBalancedMode));
        OnPropertyChanged(nameof(IsTurboMode));
    }

    partial void OnCurrentGpuModeChanged(GpuMode value)
    {
        OnPropertyChanged(nameof(IsEcoGpuMode));
        OnPropertyChanged(nameof(IsStandardGpuMode));
        OnPropertyChanged(nameof(IsOptimizedGpuMode));
        OnPropertyChanged(nameof(IsUltimateGpuMode));
    }

    partial void OnSelectedAuraModeChanged(AuraEffectMode value)
    {
        OnPropertyChanged(nameof(IsAuraStatic));
        OnPropertyChanged(nameof(IsAuraBreathing));
        OnPropertyChanged(nameof(IsAuraCycle));
        OnPropertyChanged(nameof(IsAuraPulse));
        OnPropertyChanged(nameof(IsAuraThermal));
        RaiseAuraVisualUpdated();
    }

    partial void OnSelectedAuraSpeedChanged(AuraSpeed value)
    {
        OnPropertyChanged(nameof(IsSpeedSlow));
        OnPropertyChanged(nameof(IsSpeedMedium));
        OnPropertyChanged(nameof(IsSpeedFast));
    }

    partial void OnAuraBrightnessChanged(int value) => RaiseAuraVisualUpdated();

    partial void OnActiveThemePresetChanged(ThemePresetId value)
    {
        OnPropertyChanged(nameof(IsBloodMoonTheme));
        OnPropertyChanged(nameof(IsSumiMistTheme));
        OnPropertyChanged(nameof(IsCrimsonFieldTheme));
    }

    partial void OnAuraRedChanged(byte value) => OnAuraRgbUpdated();
    partial void OnAuraGreenChanged(byte value) => OnAuraRgbUpdated();
    partial void OnAuraBlueChanged(byte value) => OnAuraRgbUpdated();

    private void OnAuraRgbUpdated()
    {
        OnPropertyChanged(nameof(AuraPreviewColor));
        OnPropertyChanged(nameof(AuraHexText));
        AuraHexInput = AuraHexText;
        RaiseAuraVisualUpdated();
    }

    public void RaiseAuraVisualUpdated() =>
        AuraVisualUpdated?.Invoke(AuraPreviewColor, SelectedAuraMode, AuraBrightness);

    public void NotifyFanCurvesEdited() => UpdateCurveSummaries();

    private void UpdateCurveSummaries()
    {
        CpuCurveSummaryText = string.Join("  •  ", CpuFanCurve.Select(p => $"{p.TemperatureC}°:{p.SpeedPercent}%"));
        GpuCurveSummaryText = string.Join("  •  ", GpuFanCurve.Select(p => $"{p.TemperatureC}°:{p.SpeedPercent}%"));
    }

    private async Task InitializeHardwareAsync()
    {
        var state = await _asus.ProbeCapabilitiesAsync();
        var disp = await _display.ProbeAsync();

        await Dispatcher.UIThread.InvokeAsync(() =>
        {
            SystemModelName = $"{state.ModelName} ({state.BoardName})";
            IsAsusdConnected = state.IsConnected;
            AsusStatusText = state.Summary;
            CurrentPerformanceMode = state.ActiveProfile;
            BatteryChargeLimit = state.BatteryLimit;
            AuraBrightness = state.KeyboardBrightness;
            SupportsEco = state.SupportsEco;
            SupportsMux = state.SupportsMux;
            SupportsPanelOverdrive = state.SupportsPanelOverdrive;
            PanelOverdriveEnabled = state.PanelOverdriveEnabled;
            CpuCurveEnabled = state.CpuCurveEnabled;
            GpuCurveEnabled = state.GpuCurveEnabled;

            if (_config.GpuMode == GpuMode.Optimized && !state.IsMuxUltimate)
            {
                CurrentGpuMode = GpuMode.Optimized;
            }
            else
            {
                CurrentGpuMode = state.IsMuxUltimate
                    ? GpuMode.Ultimate
                    : state.IsDgpuDisabled ? GpuMode.Eco : GpuMode.Standard;
            }

            if (state.CpuCurve.Count == 8) CpuFanCurve = state.CpuCurve;
            if (state.GpuCurve.Count == 8) GpuFanCurve = state.GpuCurve;
            UpdateCurveSummaries();
            ActiveCurveStatusText = $"CPU custom: {(state.CpuCurveEnabled ? "ON" : "OFF")} • GPU custom: {(state.GpuCurveEnabled ? "ON" : "OFF")}";
            FanCurvesReloaded?.Invoke();

            _displayInfo = disp;
            DisplayLabel = $"{disp.OutputName} • {disp.Width}×{disp.Height}";
            SelectedRefreshRate = disp.CurrentHz;
            RebuildRefreshRateOptions(disp.AvailableRates, disp.CurrentHz);
            RaiseAuraVisualUpdated();
        });

        await PollTelemetryAsync();
    }

    private async Task PollTelemetryAsync()
    {
        if (_isSampling) return;
        _isSampling = true;
        try
        {
            bool skipDgpu = _asus.State.IsDgpuDisabled || CurrentGpuMode == GpuMode.Eco;
            var snap = await Task.Run(() => _monitor.SampleAsync(skipDgpu));
            _lastSnapshot = snap;

            if (_lastAcConnected != snap.IsAcConnected)
            {
                bool initial = _lastAcConnected is null;
                _lastAcConnected = snap.IsAcConnected;
                if (!initial)
                    await HandlePowerSourceChangedAsync(snap.IsAcConnected);
            }

            await Dispatcher.UIThread.InvokeAsync(() =>
            {
                CpuName = snap.CpuName;
                if (snap.HasDgpu) GpuName = snap.GpuName;

                CpuTempText = snap.CpuTempC > 0 ? $"{snap.CpuTempC:F0}°C" : "--°C";
                CpuWattsText = snap.CpuWatts > 0 ? $"{snap.CpuWatts:F1} W" : $"{snap.CpuLoadPercent:F0}% Load";
                CpuDetailText = $"{snap.CpuLoadPercent:F0}% • {snap.CpuClockGhz:F2} GHz";
                CpuRingProgress = Math.Clamp(snap.CpuTempC / 100.0, 0.05, 0.99);

                if (skipDgpu || !snap.HasDgpu)
                {
                    GpuTempText = skipDgpu ? "ECO" : "--°C";
                    GpuWattsText = skipDgpu ? "Off" : "-- W";
                    GpuDetailText = skipDgpu ? "dGPU disabled" : "Sleeping";
                    GpuRingProgress = 0.05;
                }
                else
                {
                    GpuTempText = $"{snap.GpuTempC:F0}°C";
                    GpuWattsText = $"{snap.GpuWatts:F1} W";
                    GpuDetailText = $"{snap.GpuLoadPercent:F0}% • {snap.GpuClockMhz:F0} MHz • {snap.VramUsedGb:F1}/{snap.VramTotalGb:F1} GB";
                    GpuRingProgress = Math.Clamp(snap.GpuTempC / 95.0, 0.05, 0.99);
                }

                IgpuTempText = snap.HasIgpu && snap.IgpuTempC > 0 ? $"{snap.IgpuTempC:F0}°C" : "--°C";
                IgpuWattsText = snap.HasIgpu && snap.IgpuWatts > 0 ? $"{snap.IgpuWatts:F1} W" : "Active";
                IgpuDetailText = snap.HasIgpu
                    ? (snap.IgpuClockMhz > 0 ? $"{snap.IgpuLoadPercent:F0}% • {snap.IgpuClockMhz:F0} MHz" : $"{snap.IgpuLoadPercent:F0}% • Radeon")
                    : "Integrated";
                IgpuRingProgress = Math.Clamp((snap.HasIgpu ? snap.IgpuTempC : 40) / 95.0, 0.05, 0.99);

                CpuFanRpmText = $"{snap.CpuFanRpm} RPM";
                GpuFanRpmText = $"{snap.GpuFanRpm} RPM";
                RamUsageText = snap.RamTotalGb > 0 ? $"{snap.RamUsedGb:F1} / {snap.RamTotalGb:F0} GB" : "--";
                SsdTempText = snap.SsdTempC > 0 ? $"{snap.SsdTempC:F0} °C" : "-- °C";
                string acStr = snap.IsAcConnected ? "AC" : $"{snap.BatteryRateWatts:F1}W Bat";
                BatteryStatusText = $"{snap.BatteryPercent}% {acStr}";

                TrayStatusText = $"CPU {CpuTempText} • dGPU {GpuTempText} • {CurrentPerformanceMode}";
                TrayStatusUpdated?.Invoke(TrayStatusText);

                _history.Add(new TelemetrySample
                {
                    Timestamp = DateTime.Now,
                    CpuTempC = snap.CpuTempC,
                    GpuTempC = snap.HasDgpu ? snap.GpuTempC : snap.IgpuTempC,
                    CpuWatts = snap.CpuWatts,
                    GpuWatts = snap.GpuWatts
                });
                if (_history.Count > 60) _history.RemoveAt(0);

                TelemetryHistoryUpdated?.Invoke(_history);
                LiveFanTempsUpdated?.Invoke(snap.CpuTempC, snap.HasDgpu ? snap.GpuTempC : snap.IgpuTempC);
            });

            if (SelectedAuraMode == AuraEffectMode.ThermalReactive && snap.CpuTempC > 0)
            {
                Color thermal = ComputeThermalColor(snap.CpuTempC);
                if (_lastThermalColor is null ||
                    Math.Abs(_lastThermalColor.Value.R - thermal.R) +
                    Math.Abs(_lastThermalColor.Value.G - thermal.G) +
                    Math.Abs(_lastThermalColor.Value.B - thermal.B) >= 18)
                {
                    _lastThermalColor = thermal;
                    await _asus.ApplyAuraAsync(AuraEffectMode.Static, thermal, SelectedAuraSpeed, AuraBrightness);
                    await Dispatcher.UIThread.InvokeAsync(() => AuraVisualUpdated?.Invoke(thermal, AuraEffectMode.Static, AuraBrightness));
                }
            }
        }
        finally
        {
            _isSampling = false;
        }
    }

    private async Task HandlePowerSourceChangedAsync(bool isAc)
    {
        AppendLog(isAc ? "Power switched to AC." : "Power switched to Battery.");

        if (CurrentGpuMode == GpuMode.Optimized && SupportsEco)
        {
            var target = isAc ? GpuMode.Standard : GpuMode.Eco;
            await _asus.SetGpuModeAsync(target);
        }

        if (AutoRefreshSwitch)
        {
            int targetHz = isAc
                ? _displayInfo.AvailableRates.Max()
                : _displayInfo.AvailableRates.Min();
            if (targetHz != SelectedRefreshRate)
                await SetRefreshRateAsync(targetHz);
        }

        if (AutoAcBatteryScenario && _activeScenarioId is null)
        {
            var targetMode = isAc ? PerformanceMode.Balanced : PerformanceMode.Silent;
            if (targetMode != CurrentPerformanceMode)
                await SetPerformanceModeAsync(targetMode);
        }
    }

    private async Task PollScenariosAsync()
    {
        if (_isScanningScenarios || Scenarios.Count == 0) return;
        _isScanningScenarios = true;
        try
        {
            var rules = Scenarios.ToList();
            var matched = await Task.Run(() => LinuxProcessScanner.FindFirstMatchingScenario(rules));

            if (matched is not null)
            {
                if (_activeScenarioId == matched.Id) return;

                if (_activeScenarioId is null)
                {
                    _savedScenarioPerfMode = CurrentPerformanceMode;
                    _savedScenarioThemePreset = ActiveThemePreset;
                    _savedScenarioRefreshRate = SelectedRefreshRate;
                }

                _activeScenarioId = matched.Id;
                await Dispatcher.UIThread.InvokeAsync(() => ActiveScenarioBanner = $"Active: {matched.Name}");
                AppendLog($"Scenario triggered: {matched.Name} ({matched.ProcessName}).");

                await SetPerformanceModeAsync(matched.PerformanceMode);
                await SelectThemePresetAsync(matched.ThemePreset);
                if (matched.TargetRefreshRate.HasValue &&
                    _displayInfo.AvailableRates.Contains(matched.TargetRefreshRate.Value))
                {
                    await SetRefreshRateAsync(matched.TargetRefreshRate.Value);
                }
            }
            else if (_activeScenarioId is not null)
            {
                _activeScenarioId = null;
                await Dispatcher.UIThread.InvokeAsync(() => ActiveScenarioBanner = "No active process scenario");
                AppendLog("Scenario process exited — restoring previous profile/theme.");

                if (_savedScenarioPerfMode.HasValue)
                    await SetPerformanceModeAsync(_savedScenarioPerfMode.Value);
                if (_savedScenarioThemePreset.HasValue)
                    await SelectThemePresetAsync(_savedScenarioThemePreset.Value);
                if (_savedScenarioRefreshRate.HasValue)
                    await SetRefreshRateAsync(_savedScenarioRefreshRate.Value);

                _savedScenarioPerfMode = null;
                _savedScenarioThemePreset = null;
                _savedScenarioRefreshRate = null;
            }
        }
        finally
        {
            _isScanningScenarios = false;
        }
    }

    private static Color ComputeThermalColor(double tempC)
    {
        double t = Math.Clamp((tempC - 45.0) / 45.0, 0.0, 1.0);
        byte r = (byte)Math.Round(40 + t * 210);
        byte g = (byte)Math.Round((1.0 - t) * 190);
        byte b = (byte)Math.Round((1.0 - t) * 235);
        return Color.FromRgb(r, g, b);
    }

    [RelayCommand]
    private void SelectTab(string tab) => ActiveTab = tab;

    [RelayCommand]
    private async Task SetPerformanceModeAsync(PerformanceMode mode)
    {
        if (await _asus.SetPerformanceModeAsync(mode))
        {
            CurrentPerformanceMode = mode;
            _config.PerformanceMode = mode;
            _configService.Save(_config);
            var refreshed = await _asus.ProbeCapabilitiesAsync();
            await Dispatcher.UIThread.InvokeAsync(() =>
            {
                if (refreshed.CpuCurve.Count == 8) CpuFanCurve = refreshed.CpuCurve;
                if (refreshed.GpuCurve.Count == 8) GpuFanCurve = refreshed.GpuCurve;
                CpuCurveEnabled = refreshed.CpuCurveEnabled;
                GpuCurveEnabled = refreshed.GpuCurveEnabled;
                UpdateCurveSummaries();
                ActiveCurveStatusText = $"CPU custom: {(refreshed.CpuCurveEnabled ? "ON" : "OFF")} • GPU custom: {(refreshed.GpuCurveEnabled ? "ON" : "OFF")}";
                FanCurvesReloaded?.Invoke();
            });
        }
    }

    [RelayCommand]
    private async Task SetGpuModeAsync(GpuMode mode)
    {
        if (mode == GpuMode.Optimized)
        {
            var effective = _lastSnapshot.IsAcConnected ? GpuMode.Standard : GpuMode.Eco;
            await _asus.SetGpuModeAsync(effective);
            CurrentGpuMode = GpuMode.Optimized;
            _config.GpuMode = GpuMode.Optimized;
            _configService.Save(_config);
            AppendLog($"GPU Mode set to Optimized (currently {effective}).");
            return;
        }

        if (await _asus.SetGpuModeAsync(mode))
        {
            CurrentGpuMode = mode;
            _config.GpuMode = mode;
            _configService.Save(_config);
        }
    }

    [RelayCommand]
    private async Task ApplyBatteryLimitAsync()
    {
        if (await _asus.SetBatteryLimitAsync(BatteryChargeLimit))
        {
            _config.BatteryChargeLimit = BatteryChargeLimit;
            _configService.Save(_config);
        }
    }

    [RelayCommand]
    private async Task SetRefreshRateAsync(int hz)
    {
        if (await _display.SetRefreshRateAsync(_displayInfo, hz))
        {
            _displayInfo = _displayInfo with { CurrentHz = hz };
            await Dispatcher.UIThread.InvokeAsync(() =>
            {
                SelectedRefreshRate = hz;
                RebuildRefreshRateOptions(_displayInfo.AvailableRates, hz);
            });
            AppendLog($"Display refresh rate set to {hz} Hz.");
        }
        else
        {
            AppendLog($"Failed to set refresh rate {hz} Hz via kscreen-doctor.");
        }
    }

    private void RebuildRefreshRateOptions(IReadOnlyList<int> rates, int currentHz)
    {
        RefreshRateOptions.Clear();
        foreach (int r in rates)
            RefreshRateOptions.Add(new RefreshRateOption(r, r == currentHz));
    }

    [RelayCommand]
    private async Task TogglePanelOverdriveAsync()
    {
        bool target = !PanelOverdriveEnabled;
        if (await _asus.SetPanelOverdriveAsync(target))
        {
            PanelOverdriveEnabled = target;
            _config.PanelOverdrive = target;
            _configService.Save(_config);
        }
    }

    [RelayCommand]
    private void ApplyFanPreset(string preset)
    {
        CpuFanCurve = preset switch
        {
            "Quiet" => AppConfiguration.QuietCurve(),
            "MaxCool" => AppConfiguration.MaxCoolCurve(),
            _ => AppConfiguration.DefaultCpuCurve()
        };
        GpuFanCurve = preset switch
        {
            "Quiet" => AppConfiguration.QuietCurve(),
            "MaxCool" => AppConfiguration.MaxCoolCurve(),
            _ => AppConfiguration.DefaultGpuCurve()
        };
        UpdateCurveSummaries();
        FanCurvesReloaded?.Invoke();
        AppendLog($"Loaded {preset} fan curve preset (click Apply Curves to write to asusd).");
    }

    [RelayCommand]
    private async Task ApplyFanCurvesAsync()
    {
        bool okCpu = await _asus.ApplyFanCurveAsync(CurrentPerformanceMode, "cpu", CpuFanCurve);
        bool okGpu = await _asus.ApplyFanCurveAsync(CurrentPerformanceMode, "gpu", GpuFanCurve);
        if (okCpu || okGpu)
        {
            CpuCurveEnabled = okCpu || CpuCurveEnabled;
            GpuCurveEnabled = okGpu || GpuCurveEnabled;
            _config.CpuFanCurve = CpuFanCurve;
            _config.GpuFanCurve = GpuFanCurve;
            _configService.Save(_config);
            ActiveCurveStatusText = $"CPU custom: {(CpuCurveEnabled ? "ON" : "OFF")} • GPU custom: {(GpuCurveEnabled ? "ON" : "OFF")}";
        }
    }

    [RelayCommand]
    private async Task ToggleCpuCurveAsync()
    {
        bool next = !CpuCurveEnabled;
        if (await _asus.SetFanCurveEnabledAsync(CurrentPerformanceMode, "cpu", next))
        {
            CpuCurveEnabled = next;
            ActiveCurveStatusText = $"CPU custom: {(CpuCurveEnabled ? "ON" : "OFF")} • GPU custom: {(GpuCurveEnabled ? "ON" : "OFF")}";
        }
    }

    [RelayCommand]
    private async Task ToggleGpuCurveAsync()
    {
        bool next = !GpuCurveEnabled;
        if (await _asus.SetFanCurveEnabledAsync(CurrentPerformanceMode, "gpu", next))
        {
            GpuCurveEnabled = next;
            ActiveCurveStatusText = $"CPU custom: {(CpuCurveEnabled ? "ON" : "OFF")} • GPU custom: {(GpuCurveEnabled ? "ON" : "OFF")}";
        }
    }

    [RelayCommand]
    private async Task ResetFanCurvesAsync()
    {
        if (await _asus.ResetFanCurvesAsync())
        {
            var state = await _asus.ProbeCapabilitiesAsync();
            if (state.CpuCurve.Count == 8) CpuFanCurve = state.CpuCurve;
            if (state.GpuCurve.Count == 8) GpuFanCurve = state.GpuCurve;
            CpuCurveEnabled = state.CpuCurveEnabled;
            GpuCurveEnabled = state.GpuCurveEnabled;
            UpdateCurveSummaries();
            ActiveCurveStatusText = "Firmware default curves active";
            FanCurvesReloaded?.Invoke();
        }
    }

    [RelayCommand]
    private void SelectAuraMode(AuraEffectMode mode) => SelectedAuraMode = mode;

    [RelayCommand]
    private void SelectAuraSpeed(AuraSpeed speed) => SelectedAuraSpeed = speed;

    [RelayCommand]
    private void SetAuraColorPreset(string hex)
    {
        if (Color.TryParse(hex, out Color c))
        {
            AuraRed = c.R;
            AuraGreen = c.G;
            AuraBlue = c.B;
        }
    }

    [RelayCommand]
    private void ApplyAuraHex()
    {
        string raw = AuraHexInput.Trim();
        if (!raw.StartsWith('#')) raw = "#" + raw;
        if (Color.TryParse(raw, out Color c))
        {
            AuraRed = c.R;
            AuraGreen = c.G;
            AuraBlue = c.B;
        }
        else
        {
            AppendLog($"Invalid Aura HEX color: {AuraHexInput}");
        }
    }

    [RelayCommand]
    private async Task ApplyAuraAsync()
    {
        _lastThermalColor = null;
        var color = AuraPreviewColor;
        if (await _asus.ApplyAuraAsync(SelectedAuraMode, color, SelectedAuraSpeed, AuraBrightness))
        {
            _config.AuraMode = SelectedAuraMode;
            _config.AuraSpeed = SelectedAuraSpeed;
            _config.AuraBrightness = AuraBrightness;
            _config.AuraR = AuraRed;
            _config.AuraG = AuraGreen;
            _config.AuraB = AuraBlue;
            _configService.Save(_config);
        }
    }

    [RelayCommand]
    private async Task ApplyAuraPowerAsync()
    {
        if (await _asus.SetAuraPowerTufAsync(AuraBootEffect, AuraAwakeEffect, AuraSleepEffect))
        {
            _config.AuraBootEffect = AuraBootEffect;
            _config.AuraAwakeEffect = AuraAwakeEffect;
            _config.AuraSleepEffect = AuraSleepEffect;
            _configService.Save(_config);
        }
    }

    [RelayCommand]
    private async Task SelectThemePresetAsync(ThemePresetId presetId)
    {
        var preset = ThemePresets.FirstOrDefault(p => p.Id == presetId);
        if (preset is null) return;

        ActiveThemePreset = presetId;
        AccentColor = preset.PrimaryAccent;
        CustomAccentHex = $"#{preset.PrimaryAccent.R:X2}{preset.PrimaryAccent.G:X2}{preset.PrimaryAccent.B:X2}";
        AuraRed = preset.AuraColor.R;
        AuraGreen = preset.AuraColor.G;
        AuraBlue = preset.AuraColor.B;
        SelectedAuraMode = preset.DefaultAuraMode;

        _config.ThemePreset = presetId;
        _config.AccentUiHex = CustomAccentHex;
        _config.AuraR = AuraRed;
        _config.AuraG = AuraGreen;
        _config.AuraB = AuraBlue;
        _config.AuraMode = SelectedAuraMode;
        _configService.Save(_config);

        ThemePaletteUpdated?.Invoke(PrimarySurfaceColor, preset.PrimaryAccent);
        AppendLog($"Theme switched to {preset.Title}.");
        await _asus.ApplyAuraAsync(SelectedAuraMode, AuraPreviewColor, SelectedAuraSpeed, AuraBrightness);
    }

    [RelayCommand]
    private void ApplyPalettePreset(UiPalettePreset? preset)
    {
        if (preset is null) return;
        PrimarySurfaceColor = preset.PrimaryColor;
        AccentColor = preset.AccentColor;
        CustomPrimaryHex = preset.PrimaryHex;
        CustomAccentHex = preset.AccentHex;

        _config.PrimaryUiHex = preset.PrimaryHex;
        _config.AccentUiHex = preset.AccentHex;
        _configService.Save(_config);

        ThemePaletteUpdated?.Invoke(PrimarySurfaceColor, AccentColor);
        AppendLog($"UI Palette set to {preset.Title} ({preset.PrimaryHex} / {preset.AccentHex}).");
    }

    [RelayCommand]
    private void ApplyCustomPalette()
    {
        string pRaw = CustomPrimaryHex.Trim();
        string aRaw = CustomAccentHex.Trim();
        if (!pRaw.StartsWith('#')) pRaw = "#" + pRaw;
        if (!aRaw.StartsWith('#')) aRaw = "#" + aRaw;

        if (!Color.TryParse(pRaw, out Color pCol) || !Color.TryParse(aRaw, out Color aCol))
        {
            AppendLog("Invalid custom palette HEX (expected #RRGGBB).");
            return;
        }

        PrimarySurfaceColor = pCol;
        AccentColor = aCol;
        CustomPrimaryHex = $"#{pCol.R:X2}{pCol.G:X2}{pCol.B:X2}";
        CustomAccentHex = $"#{aCol.R:X2}{aCol.G:X2}{aCol.B:X2}";
        _config.PrimaryUiHex = CustomPrimaryHex;
        _config.AccentUiHex = CustomAccentHex;
        _configService.Save(_config);

        ThemePaletteUpdated?.Invoke(PrimarySurfaceColor, AccentColor);
        AppendLog($"Custom UI Palette applied ({CustomPrimaryHex} / {CustomAccentHex}).");
    }

    [RelayCommand]
    private void AddScenario()
    {
        if (string.IsNullOrWhiteSpace(NewScenarioProcess))
        {
            AppendLog("Enter a process name (e.g. dota2 or Cyberpunk2077) to add a scenario.");
            return;
        }

        int? hz = int.TryParse(NewScenarioRefreshRateText.Trim(), out int parsedHz) && parsedHz is >= 48 and <= 360
            ? parsedHz
            : null;

        var rule = new ScenarioRule
        {
            Name = string.IsNullOrWhiteSpace(NewScenarioName) ? $"{NewScenarioProcess.Trim()} Profile" : NewScenarioName.Trim(),
            ProcessName = NewScenarioProcess.Trim(),
            IsEnabled = true,
            PerformanceMode = NewScenarioMode,
            ThemePreset = NewScenarioTheme,
            TargetRefreshRate = hz
        };

        Scenarios.Add(rule);
        SaveScenarios();
        NewScenarioName = "";
        NewScenarioProcess = "";
        NewScenarioRefreshRateText = "";
        AppendLog($"Added scenario: {rule.Summary}");
    }

    [RelayCommand]
    private void RemoveScenario(ScenarioRule? rule)
    {
        if (rule is null) return;
        Scenarios.Remove(rule);
        SaveScenarios();
        AppendLog($"Removed scenario: {rule.Name}");
    }

    [RelayCommand]
    private void ToggleScenario(ScenarioRule? rule)
    {
        if (rule is null) return;
        SaveScenarios();
    }

    private void SaveScenarios()
    {
        _config.Scenarios = Scenarios.ToList();
        _configService.Save(_config);
    }

    [RelayCommand]
    private void ToggleAutoRefreshSwitch()
    {
        AutoRefreshSwitch = !AutoRefreshSwitch;
        _config.AutoRefreshSwitch = AutoRefreshSwitch;
        _configService.Save(_config);
        AppendLog($"Auto 60/144Hz on AC/Battery: {(AutoRefreshSwitch ? "ON" : "OFF")}.");
    }

    [RelayCommand]
    private void ToggleAutoAcBatteryScenario()
    {
        AutoAcBatteryScenario = !AutoAcBatteryScenario;
        _config.AutoAcBatteryScenario = AutoAcBatteryScenario;
        _configService.Save(_config);
        if (AutoAcBatteryScenario)
            _ = _asus.SetAcBatteryProfilesAsync(PerformanceMode.Balanced, PerformanceMode.Silent);
        AppendLog($"Auto AC/Battery profile sync: {(AutoAcBatteryScenario ? "ON" : "OFF")}.");
    }

    [RelayCommand]
    private void ToggleMinimizeToTray()
    {
        MinimizeToTrayOnClose = !MinimizeToTrayOnClose;
        _config.MinimizeToTrayOnClose = MinimizeToTrayOnClose;
        _configService.Save(_config);
        AppendLog($"Minimize to tray on close: {(MinimizeToTrayOnClose ? "ON" : "OFF")}.");
    }

    [RelayCommand]
    private void ToggleAutostart()
    {
        string launcher = LinuxConfigService.ResolveLauncherPath();
        bool next = !AutostartEnabled;
        if (_configService.SetAutostart(next, launcher))
        {
            AutostartEnabled = next;
            AppendLog(next
                ? $"XDG autostart enabled ({launcher} --minimized)."
                : "XDG autostart removed.");
        }
    }

    [RelayCommand]
    private async Task ExportDiagnosticsAsync()
    {
        string dir = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.UserProfile),
            "Рабочий стол", "Eclipse");
        if (!Directory.Exists(dir))
            dir = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);

        string path = Path.Combine(dir, "diagnostics.txt");
        await LinuxConfigService.ExportDiagnosticsAsync(path, _asus.State, _lastSnapshot, _displayInfo, Logs);
        AppendLog($"Diagnostics exported to {path}");
    }

    [RelayCommand]
    private async Task RefreshHardwareAsync() => await InitializeHardwareAsync();

    [RelayCommand]
    private void ClearLogs() => Logs.Clear();

    [RelayCommand]
    private void QuitApp() => RequestQuit?.Invoke();

    public void AppendLog(string message)
    {
        string line = $"[{DateTime.Now:HH:mm:ss}] {message}";
        if (Dispatcher.UIThread.CheckAccess())
            AddLogLine(line);
        else
            Dispatcher.UIThread.Post(() => AddLogLine(line));
    }

    private void AddLogLine(string line)
    {
        Logs.Insert(0, line);
        while (Logs.Count > 120)
            Logs.RemoveAt(Logs.Count - 1);
    }

    public void Dispose()
    {
        _telemetryTimer.Stop();
        _scenarioTimer.Stop();
    }
}
