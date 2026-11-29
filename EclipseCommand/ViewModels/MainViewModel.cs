using System.Collections.ObjectModel;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Windows.Media;
using System.Windows.Threading;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using EclipseCommand.Models;
using EclipseCommand.Services;

namespace EclipseCommand.ViewModels;

public sealed partial class MainViewModel : ObservableObject, IDisposable
{
    private readonly AsusAcpiService _acpi;
    private readonly HardwareMonitorService _monitor;
    private readonly DisplayService _display;
    private readonly PowerAndConfigService _configService;
    private readonly AppConfiguration _config;

    private readonly DispatcherTimer _telemetryTimer;
    private readonly DispatcherTimer _scenarioTimer;
    private readonly DispatcherTimer _paletteSaveTimer;
    private readonly bool _timersEnabled;
    private readonly List<TelemetrySample> _history = new(64);

    private bool _isUiVisible = true;
    private bool _isSyncingPaletteFields;
    private bool _hasPendingPaletteSave;
    private bool? _lastAcState;
    private string? _activeMatchedScenarioId;
    private PerformanceMode? _scenarioSavedPerformanceMode;
    private ThemePresetId? _scenarioSavedThemePreset;
    private int? _scenarioSavedRefreshRate;
    private bool _hasClearedSeededHistory;
    private double _simTick;
    private Color? _lastThermalColor;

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

    public event Action<IReadOnlyList<TelemetrySample>>? TelemetryHistoryUpdated;
    public event Action<Color, AuraEffectMode, int>? AuraVisualUpdated;
    public event Action<double, double>? LiveFanTempsUpdated;
    public event Action? FanCurvesReloaded;
    public event Action? ArmouryKeyTriggered;

    [ObservableProperty] private string _activeTab = "Overview";
    [ObservableProperty] private string _systemModelName = "ASUS TUF Gaming A18";
    [ObservableProperty] private string _cpuName = "AMD Ryzen Processor";
    [ObservableProperty] private string _gpuName = "NVIDIA GeForce RTX";
    [ObservableProperty] private string _igpuName = "AMD Radeon Graphics";
    [ObservableProperty] private string _acpiStatusText = "Connecting...";
    [ObservableProperty] private bool _isAcpiConnected;
    [ObservableProperty] private bool _isAdmin;
    [ObservableProperty] private bool _hasLiveSensors;
    [ObservableProperty] private bool _isDiscreteGpuActive = true;
    [ObservableProperty] private bool _isIntegratedGpuActive = true;

    // Telemetry Ring Properties (dGPU, iGPU, CPU)
    [ObservableProperty] private string _gpuWattsText = "0W";
    [ObservableProperty] private string _gpuTempText = "0°C";
    [ObservableProperty] private string _gpuDetailText = "Standby";
    [ObservableProperty] private double _gpuRingProgress = 0.45;

    [ObservableProperty] private string _igpuWattsText = "0W";
    [ObservableProperty] private string _igpuTempText = "0°C";
    [ObservableProperty] private string _igpuDetailText = "Standby";
    [ObservableProperty] private double _igpuRingProgress = 0.25;

    [ObservableProperty] private string _cpuWattsText = "0W";
    [ObservableProperty] private string _cpuTempText = "0°C";
    [ObservableProperty] private string _cpuDetailText = "0% • 0.0 GHz";
    [ObservableProperty] private double _cpuRingProgress = 0.35;

    [ObservableProperty] private string _cpuFanRpmText = "0 RPM";
    [ObservableProperty] private string _gpuFanRpmText = "0 RPM";
    [ObservableProperty] private string _midFanRpmText = "0 RPM";
    [ObservableProperty] private string _ramUsageText = "0 / 0 GB";
    [ObservableProperty] private string _ssdTempText = "-- °C";
    [ObservableProperty] private string _batteryStatusText = "100% AC";

    // Hardware Capabilities (TUF & ROG auto-detection)
    [ObservableProperty] private bool _supportsGpuEco = true;
    [ObservableProperty] private bool _supportsGpuMux = true;
    [ObservableProperty] private bool _supportsAnyGpuMode = true;
    [ObservableProperty] private bool _supportsPanelOverdrive = true;
    [ObservableProperty] private bool _supportsBatteryLimit = true;
    [ObservableProperty] private bool _supportsMidFan;
    [ObservableProperty] private bool _supportsFppt = true;
    [ObservableProperty] private string _splLabel = "SPL (Sustained)";
    [ObservableProperty] private string _spptLabel = "sPPT (2 min Boost)";
    [ObservableProperty] private string _fpptLabel = "fPPT (Peak Boost)";
    [ObservableProperty] private int _maxSplWatts = 130;
    [ObservableProperty] private int _maxSpptWatts = 145;
    [ObservableProperty] private int _maxFpptWatts = 160;
    [ObservableProperty] private bool _compactKeyboardLayout;
    [ObservableProperty] private string _auraBackendLabel = "TUF ACPI";
    [ObservableProperty] private string _hardwareProfileSummary = "ASUS TUF • AMD";

    // Controls & Modes
    [ObservableProperty] private PerformanceMode _activePerformanceMode;
    [ObservableProperty] private GpuMode _activeGpuMode;
    [ObservableProperty] private ThemePresetId _activeThemePreset;

    [ObservableProperty] private int _splWatts;
    [ObservableProperty] private int _spptWatts;
    [ObservableProperty] private int _fpptWatts;

    [ObservableProperty] private int _batteryChargeLimit;
    [ObservableProperty] private bool _panelOverdrive;
    [ObservableProperty] private int _currentRefreshRate;
    [ObservableProperty] private bool _autoRefreshSwitch;
    [ObservableProperty] private bool _autoAcBatteryScenario;
    [ObservableProperty] private bool _startWithWindows;
    [ObservableProperty] private bool _minimizeToTrayOnClose;

    // Aura Controls
    [ObservableProperty] private AuraEffectMode _auraMode;
    [ObservableProperty] private AuraSpeed _auraSpeed;
    [ObservableProperty] private int _auraBrightness;
    [ObservableProperty] private string _auraColorHex = "#F20D2F";
    [ObservableProperty] private bool _auraBootEffect;
    [ObservableProperty] private bool _auraAwakeEffect;
    [ObservableProperty] private bool _auraSleepEffect;

    // Scenario Creation Inputs
    [ObservableProperty] private string _newScenarioName = "";
    [ObservableProperty] private string _newScenarioProcess = "";
    [ObservableProperty] private PerformanceMode _newScenarioMode = PerformanceMode.Turbo;
    [ObservableProperty] private ThemePresetId _newScenarioTheme = ThemePresetId.BloodMoon;

    // Theme Accent Colors & Customizable UI Palette
    [ObservableProperty] private Color _windowUnderglowColor = Color.FromRgb(0xF2, 0x0D, 0x2F);
    [ObservableProperty] private string _statusBannerMessage = "Synchronized with ASUS Hardware";
    [ObservableProperty] private string _scenariosSubTab = "Scenarios";
    [ObservableProperty] private string _selectedPaletteTarget = "Accent";
    [ObservableProperty] private string _primaryUiColorHex = ThemePaletteService.DefaultPrimaryHex;
    [ObservableProperty] private string _accentUiColorHex = ThemePaletteService.DefaultAccentHex;
    [ObservableProperty] private SolidColorBrush _primaryPreviewBrush = CreateFrozenSolidBrush(ThemePaletteService.DefaultPrimaryColor);
    [ObservableProperty] private SolidColorBrush _accentPreviewBrush = CreateFrozenSolidBrush(ThemePaletteService.DefaultAccentColor);
    [ObservableProperty] private bool _syncAppAccentWithAuraPreset;
    [ObservableProperty] private double _pickerHue = 351;
    [ObservableProperty] private double _pickerSaturation = 95;
    [ObservableProperty] private double _pickerValue = 95;
    [ObservableProperty] private int _pickerRed = 0xF2;
    [ObservableProperty] private int _pickerGreen = 0x0D;
    [ObservableProperty] private int _pickerBlue = 0x2F;
    [ObservableProperty] private string? _activePalettePresetId = "obsidian-crimson";
    [ObservableProperty] private IReadOnlyList<PaletteSwatch> _activeTargetSwatches = ThemePaletteService.AccentSwatches;

    public IReadOnlyList<UiPalettePreset> UiPalettePresets => ThemePaletteService.Presets;
    public bool IsEditingPrimaryTarget => string.Equals(SelectedPaletteTarget, "Primary", StringComparison.OrdinalIgnoreCase);
    public string ActiveTargetTitle => IsEditingPrimaryTarget ? "Primary (Background & Surfaces)" : "Accent (Controls, Rings & Glows)";

    public ObservableCollection<int> AvailableRefreshRates { get; } = new();
    public ObservableCollection<ScenarioRule> Scenarios { get; } = new();
    public ObservableCollection<string> DiagnosticLogs { get; } = new();

    public IReadOnlyList<TelemetrySample> TelemetryHistory => _history;
    public List<FanCurvePoint> CpuFanCurve => _config.CpuFanCurve;
    public List<FanCurvePoint> GpuFanCurve => _config.GpuFanCurve;
    public List<FanCurvePoint> MidFanCurve => _config.MidFanCurve;

    internal bool OpenExplorerOnDiagnosticsExport { get; set; } = true;
    internal Func<IReadOnlySet<string>>? RunningProcessNamesProvider { get; set; }

    public MainViewModel()
        : this(acpi: null, monitor: null, display: null, configService: null, startTimers: true)
    {
    }

    internal MainViewModel(
        AsusAcpiService? acpi,
        HardwareMonitorService? monitor,
        DisplayService? display = null,
        PowerAndConfigService? configService = null,
        bool startTimers = true)
    {
        _configService = configService ?? new PowerAndConfigService();
        _config = _configService.Load();

        _acpi = acpi ?? new AsusAcpiService();
        _acpi.LogMessage += AppendLog;
        _acpi.ArmouryKeyPressed += () => ArmouryKeyTriggered?.Invoke();

        _monitor = monitor ?? new HardwareMonitorService(_acpi);
        _display = display ?? new DisplayService();

        IsAdmin = PowerAndConfigService.IsAdministrator();
        IsAcpiConnected = _acpi.IsAcpiConnected;
        AcpiStatusText = _acpi.ConnectionSummary;
        SystemModelName = _monitor.SystemModelName;
        CpuName = _monitor.CpuDisplayName;
        GpuName = _monitor.GpuDisplayName;
        IgpuName = _monitor.IgpuDisplayName;

        ApplyDetectedCapabilities();
        LoadConfigurationToProperties();
        RefreshDisplayRates();
        SeedInitialTelemetryHistory();

        _timersEnabled = startTimers;
        _telemetryTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(1500) };
        _telemetryTimer.Tick += (_, _) => PollTelemetry();

        _scenarioTimer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(3) };
        _scenarioTimer.Tick += (_, _) => EvaluateScenarios();

        _paletteSaveTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(350) };
        _paletteSaveTimer.Tick += (_, _) => CommitPaletteSave();

        if (startTimers)
        {
            UpdateTelemetryTimerState();
            _scenarioTimer.Start();
        }

        PollTelemetry();
        SyncAllOnStartup();
    }

    internal bool IsTelemetryTimerRunning => _telemetryTimer.IsEnabled;
    internal TimeSpan TelemetryTimerInterval => _telemetryTimer.Interval;

    internal void SetUiVisibility(bool isVisible)
    {
        bool becameVisible = isVisible && !_isUiVisible;
        _isUiVisible = isVisible;
        UpdateTelemetryTimerState();

        if (becameVisible && _timersEnabled)
            PollTelemetry();
    }

    private void UpdateTelemetryTimerState()
    {
        if (!_timersEnabled)
        {
            if (_telemetryTimer.IsEnabled)
                _telemetryTimer.Stop();
            return;
        }

        if (_isUiVisible)
        {
            _telemetryTimer.Interval = TimeSpan.FromMilliseconds(1500);
            if (!_telemetryTimer.IsEnabled)
                _telemetryTimer.Start();
        }
        else if (AuraMode == AuraEffectMode.ThermalReactive)
        {
            _telemetryTimer.Interval = TimeSpan.FromMilliseconds(2500);
            if (!_telemetryTimer.IsEnabled)
                _telemetryTimer.Start();
        }
        else if (_telemetryTimer.IsEnabled)
        {
            _telemetryTimer.Stop();
        }
    }

    internal void RunPollTelemetryNow() => PollTelemetry();
    internal void RunEvaluateScenariosNow() => EvaluateScenarios();

    private void LoadConfigurationToProperties()
    {
        // Assign backing fields directly during startup load so On*Changed handlers
        // do not re-save config or rewrite the Windows startup registry entry.
#pragma warning disable MVVMTK0034
        _activePerformanceMode = _config.ActivePerformanceMode;
        _activeGpuMode = _config.ActiveGpuMode;
        _activeThemePreset = _config.ActiveThemePreset;

        _splWatts = Math.Clamp(_config.SplWatts, 15, MaxSplWatts);
        _spptWatts = Math.Clamp(_config.SpptWatts, 15, MaxSpptWatts);
        _fpptWatts = Math.Clamp(_config.FpptWatts, 15, MaxFpptWatts);

        _batteryChargeLimit = _config.BatteryChargeLimit;
        _panelOverdrive = _config.PanelOverdrive;
        _autoRefreshSwitch = _config.AutoRefreshSwitch;
        _autoAcBatteryScenario = _config.AutoAcBatteryScenario;
        _startWithWindows = _config.StartWithWindows;
        _minimizeToTrayOnClose = _config.MinimizeToTrayOnClose;

        _auraMode = _config.AuraMode;
        _auraSpeed = _config.AuraSpeed;
        _auraBrightness = _config.AuraBrightness;
        _auraColorHex = _config.AuraHexColor;
        _auraBootEffect = _config.AuraBootEffect;
        _auraAwakeEffect = _config.AuraAwakeEffect;
        _auraSleepEffect = _config.AuraSleepEffect;

        Scenarios.Clear();
        foreach (var rule in _config.Scenarios)
            Scenarios.Add(rule);

        var initialPalette = ThemePaletteService.BuildPalette(_config.PrimaryUiHexColor, _config.AccentUiHexColor);
        _config.PrimaryUiHexColor = initialPalette.PrimaryHex;
        _config.AccentUiHexColor = initialPalette.AccentHex;
        _primaryUiColorHex = initialPalette.PrimaryHex;
        _accentUiColorHex = initialPalette.AccentHex;
        _primaryPreviewBrush = CreateFrozenSolidBrush(initialPalette.PrimaryColor);
        _accentPreviewBrush = CreateFrozenSolidBrush(initialPalette.AccentColor);
        _syncAppAccentWithAuraPreset = _config.SyncAppAccentWithAuraPreset;
        _windowUnderglowColor = initialPalette.AccentColor;
        _activePalettePresetId = FindMatchingPresetId(initialPalette.PrimaryHex, initialPalette.AccentHex);
        _isSyncingPaletteFields = true;
        try
        {
            SyncPickerFieldsFromCurrentTarget(initialPalette);
        }
        finally
        {
            _isSyncingPaletteFields = false;
        }
        ApplyResourcesIfAvailable(initialPalette);
#pragma warning restore MVVMTK0034
    }

    private void RefreshDisplayRates()
    {
        AvailableRefreshRates.Clear();
        foreach (int hz in _display.GetAvailableRefreshRates())
            AvailableRefreshRates.Add(hz);
        CurrentRefreshRate = _display.GetCurrentRefreshRate();
    }

    private void SeedInitialTelemetryHistory()
    {
        _hasClearedSeededHistory = false;
        for (int i = 0; i < 24; i++)
        {
            _history.Add(new TelemetrySample
            {
                Timestamp = DateTime.Now.AddSeconds(-(24 - i)),
                CpuTempC = 54,
                GpuTempC = 49,
                CpuWatts = 32,
                GpuWatts = 45
            });
        }
    }

    private void SyncAllOnStartup()
    {
        if (_acpi.IsAcpiConnected)
        {
            if (SupportsBatteryLimit)
                _acpi.SetBatteryLimit(BatteryChargeLimit);
            _acpi.SetPerformanceMode(ActivePerformanceMode);
            if (_config.ApplyCustomPowerLimits)
                _acpi.SetPowerLimits(SplWatts, SpptWatts, FpptWatts);
        }

        PushAuraToHardware();
    }

    private void PollTelemetry()
    {
        var snap = _monitor.Sample();
        HasLiveSensors = snap.HasLiveSensors;
        CpuName = snap.CpuName;
        GpuName = snap.GpuName;
        IgpuName = snap.IgpuName;

        double cpuTemp = snap.CpuTempC;
        double gpuTemp = snap.GpuTempC;
        double cpuW = snap.CpuWatts;
        double gpuW = snap.GpuWatts;
        double cpuClock = snap.CpuClockGhz;
        double cpuLoad = snap.CpuLoadPercent;
        double gpuLoad = snap.GpuLoadPercent;
        double gpuClock = snap.GpuClockMhz;

        double igpuTemp = snap.IgpuTempC;
        double igpuW = snap.IgpuWatts;
        double igpuClock = snap.IgpuClockMhz;
        double igpuLoad = snap.IgpuLoadPercent;

        // If running inside sandbox or unprivileged without WinRing0 sensor access,
        // keep smooth realistic visual preview telemetry while marking live sensor status clearly.
        if (!snap.HasLiveSensors)
        {
            _simTick += 0.35;
            double baseCpu = ActivePerformanceMode switch
            {
                PerformanceMode.Silent => 49,
                PerformanceMode.Balanced => 61,
                PerformanceMode.Turbo => 71,
                _ => 68
            };
            double baseGpu = ActivePerformanceMode switch
            {
                PerformanceMode.Silent => 42,
                PerformanceMode.Balanced => 55,
                PerformanceMode.Turbo => 64,
                _ => 62
            };
            cpuTemp = Math.Round(baseCpu + 3.2 * Math.Sin(_simTick), 1);
            gpuTemp = Math.Round(baseGpu + 2.8 * Math.Cos(_simTick * 0.8), 1);
            cpuW = Math.Round(ActivePerformanceMode == PerformanceMode.Silent ? 22 : Math.Min(SplWatts, 45 + 6 * Math.Sin(_simTick)), 0);
            gpuW = Math.Round(ActiveGpuMode == GpuMode.Eco ? 0 : (ActivePerformanceMode == PerformanceMode.Silent ? 38 : 112 + 10 * Math.Cos(_simTick)), 0);
            cpuClock = ActivePerformanceMode == PerformanceMode.Silent ? 2.9 : 4.6;
            cpuLoad = Math.Round(28 + 10 * Math.Abs(Math.Sin(_simTick)), 0);
            gpuLoad = ActiveGpuMode == GpuMode.Eco ? 0 : Math.Round(68 + 14 * Math.Abs(Math.Cos(_simTick)), 0);
            gpuClock = ActiveGpuMode == GpuMode.Eco ? 0 : 2190;

            igpuTemp = Math.Round(41 + 2.1 * Math.Sin(_simTick * 0.6), 1);
            igpuW = Math.Round(8 + 4 * Math.Abs(Math.Sin(_simTick)), 0);
            igpuLoad = Math.Round(16 + 8 * Math.Abs(Math.Cos(_simTick)), 0);
            igpuClock = 800;
        }

        if (!_isUiVisible)
        {
            if (AuraMode == AuraEffectMode.ThermalReactive)
            {
                Color thermalColor = ComputeThermalColor(Math.Max(cpuTemp, gpuTemp));
                if (_lastThermalColor is not { } prev ||
                    prev.R != thermalColor.R ||
                    prev.G != thermalColor.G ||
                    prev.B != thermalColor.B)
                {
                    _lastThermalColor = thermalColor;
                    _acpi.ApplyAura(AuraEffectMode.Static, thermalColor, AuraSpeed, AuraBrightness, AuraBootEffect, AuraAwakeEffect, AuraSleepEffect);
                }
            }
            return;
        }

        bool dgpuOff = ActiveGpuMode == GpuMode.Eco
            || (snap.HasLiveSensors && !snap.HasDgpu && (!SupportsGpuEco || (_acpi.IsAcpiConnected && _acpi.GetGpuEco() == 1)));
        bool igpuOff = snap.HasLiveSensors && !snap.HasIgpu;

        IsDiscreteGpuActive = !dgpuOff;
        IsIntegratedGpuActive = !igpuOff;

        GpuWattsText = dgpuOff && gpuW <= 1 ? "ECO" : $"{gpuW:0}W";
        GpuTempText = dgpuOff && gpuTemp <= 1 ? "OFF" : $"{gpuTemp:0}°C";
        GpuDetailText = dgpuOff && gpuW <= 1
            ? "dGPU Powered Off"
            : $"{gpuLoad:0}% • {gpuClock:0} MHz";
        GpuRingProgress = dgpuOff && gpuW <= 1 ? 0.08 : Math.Clamp(gpuW / 140.0, 0.12, 0.98);

        IgpuWattsText = igpuOff ? "MUX" : $"{igpuW:0}W";
        IgpuTempText = igpuOff ? "OFF" : $"{igpuTemp:0}°C";
        IgpuDetailText = igpuOff
            ? "iGPU Bypassed"
            : $"{igpuLoad:0}% • {igpuClock:0} MHz";
        IgpuRingProgress = igpuOff ? 0.08 : Math.Clamp(Math.Max(igpuLoad / 100.0, igpuW / 45.0), 0.10, 0.98);

        CpuWattsText = cpuW > 0 || !snap.HasLiveSensors ? $"{cpuW:0}W" : "-- W";
        CpuTempText = cpuTemp > 0 || !snap.HasLiveSensors ? $"{cpuTemp:0}°C" : "-- °C";
        CpuDetailText = cpuClock > 0 || !snap.HasLiveSensors
            ? $"{cpuLoad:0}% • {cpuClock:0.0} GHz"
            : $"{cpuLoad:0}% • Admin for Clock";
        CpuRingProgress = Math.Clamp(cpuW / Math.Max(65.0, FpptWatts), 0.12, 0.98);

        CpuFanRpmText = snap.CpuFanRpm > 0 ? $"{snap.CpuFanRpm} RPM" : (ActivePerformanceMode == PerformanceMode.Silent ? "1800 RPM" : "2900 RPM");
        GpuFanRpmText = snap.GpuFanRpm > 0 ? $"{snap.GpuFanRpm} RPM" : (dgpuOff ? "0 RPM" : "3100 RPM");
        MidFanRpmText = snap.MidFanRpm > 0 ? $"{snap.MidFanRpm} RPM" : (ActivePerformanceMode == PerformanceMode.Silent ? "1400 RPM" : "2400 RPM");
        RamUsageText = snap.RamTotalGb > 0 ? $"{snap.RamUsedGb:0.0} / {snap.RamTotalGb:0.0} GB" : "Monitoring Active";
        SsdTempText = snap.SsdTempC > 0 ? $"{snap.SsdTempC:0}°C" : "39°C";
        BatteryStatusText = $"{snap.BatteryPercent}% • {(snap.IsAcConnected ? "AC Power" : "On Battery")}";

        double chartGpuTemp = dgpuOff && !igpuOff ? igpuTemp : gpuTemp;
        if (snap.HasLiveSensors && !_hasClearedSeededHistory)
        {
            _history.Clear();
            _hasClearedSeededHistory = true;
        }

        _history.Add(new TelemetrySample
        {
            Timestamp = DateTime.Now,
            CpuTempC = cpuTemp,
            GpuTempC = chartGpuTemp,
            CpuWatts = cpuW,
            GpuWatts = dgpuOff ? igpuW : gpuW
        });
        if (_history.Count > 45) _history.RemoveAt(0);

        TelemetryHistoryUpdated?.Invoke(_history);
        LiveFanTempsUpdated?.Invoke(cpuTemp, chartGpuTemp);

        if (AuraMode == AuraEffectMode.ThermalReactive)
        {
            Color thermalColor = ComputeThermalColor(Math.Max(cpuTemp, gpuTemp));
            if (_lastThermalColor is not { } prev ||
                prev.R != thermalColor.R ||
                prev.G != thermalColor.G ||
                prev.B != thermalColor.B)
            {
                _lastThermalColor = thermalColor;
                AuraVisualUpdated?.Invoke(thermalColor, AuraEffectMode.Static, AuraBrightness);
                _acpi.ApplyAura(AuraEffectMode.Static, thermalColor, AuraSpeed, AuraBrightness, AuraBootEffect, AuraAwakeEffect, AuraSleepEffect);
            }
        }
        else
        {
            _lastThermalColor = null;
        }
    }

    private static Color ComputeThermalColor(double tempC)
    {
        double t = Math.Clamp((tempC - 45.0) / 42.0, 0, 1);
        // Lunar White (#DCE6F5) -> Crimson (#F20D2F) -> Bright Scarlet (#FF0A2A)
        byte r = (byte)Math.Round(0xDC + (0xFF - 0xDC) * t);
        byte g = (byte)Math.Round(0xE6 * (1 - t) + 0x0C * t);
        byte b = (byte)Math.Round(0xF5 * (1 - t) + 0x2A * t);
        return Color.FromRgb(r, g, b);
    }

    private void EvaluateScenarios()
    {
        bool acNow = System.Windows.Forms.SystemInformation.PowerStatus.PowerLineStatus == System.Windows.Forms.PowerLineStatus.Online;
        if (AutoAcBatteryScenario && _lastAcState != acNow)
        {
            bool firstSample = _lastAcState is null;
            _lastAcState = acNow;

            if (!firstSample)
            {
                if (acNow)
                {
                    SetPerformanceMode(PerformanceMode.Turbo);
                    if (AutoRefreshSwitch && AvailableRefreshRates.Count > 0)
                        SetRefreshRate(AvailableRefreshRates.Max());
                    StatusBannerMessage = "AC Connected — Switched to Turbo & Max Hz";
                }
                else
                {
                    SetPerformanceMode(PerformanceMode.Silent);
                    if (AutoRefreshSwitch && AvailableRefreshRates.Contains(60))
                        SetRefreshRate(60);
                    StatusBannerMessage = "On Battery — Switched to Silent & 60Hz";
                }
            }
        }

        // Game / Process watcher
        if (_activeMatchedScenarioId is null && RunningProcessNamesProvider is null && !Scenarios.Any(r => r.IsEnabled))
            return;

        try
        {
            IReadOnlySet<string> runningNames = RunningProcessNamesProvider?.Invoke() ?? GetRunningProcessNames();

            ScenarioRule? matched = Scenarios.FirstOrDefault(r =>
                r.IsEnabled &&
                !string.IsNullOrWhiteSpace(r.ProcessName) &&
                runningNames.Contains(r.ProcessName.Replace(".exe", "", StringComparison.OrdinalIgnoreCase)));

            if (matched is not null && _activeMatchedScenarioId != matched.Id)
            {
                if (_activeMatchedScenarioId is null)
                {
                    _scenarioSavedPerformanceMode = ActivePerformanceMode;
                    _scenarioSavedThemePreset = ActiveThemePreset;
                    _scenarioSavedRefreshRate = CurrentRefreshRate;
                }

                _activeMatchedScenarioId = matched.Id;
                SetPerformanceMode(matched.PerformanceMode);
                SelectThemePreset(matched.ThemePreset);
                if (matched.TargetRefreshRate is int hz)
                    SetRefreshRate(hz);
                StatusBannerMessage = $"Scenario Active: {matched.Name}";
            }
            else if (matched is null && _activeMatchedScenarioId is not null)
            {
                _activeMatchedScenarioId = null;

                if (_scenarioSavedPerformanceMode is { } savedMode && savedMode != ActivePerformanceMode)
                    SetPerformanceMode(savedMode);
                if (_scenarioSavedThemePreset is { } savedTheme && savedTheme != ActiveThemePreset)
                    SelectThemePreset(savedTheme);
                if (_scenarioSavedRefreshRate is { } savedHz && savedHz > 0 && savedHz != CurrentRefreshRate)
                    SetRefreshRate(savedHz);

                _scenarioSavedPerformanceMode = null;
                _scenarioSavedThemePreset = null;
                _scenarioSavedRefreshRate = null;

                StatusBannerMessage = "Game closed — Restored previous profile";
            }
        }
        catch
        {
            // Ignore process enumeration permission errors
        }
    }

    internal static HashSet<string> GetRunningProcessNames()
    {
        var runningNames = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        IntPtr snapshot = CreateToolhelp32Snapshot(0x00000002 /* TH32CS_SNAPPROCESS */, 0);
        if (snapshot == IntPtr.Zero || snapshot == new IntPtr(-1))
            return runningNames;

        try
        {
            var entry = new PROCESSENTRY32W { dwSize = (uint)Marshal.SizeOf<PROCESSENTRY32W>() };
            if (Process32FirstW(snapshot, ref entry))
            {
                do
                {
                    if (!string.IsNullOrWhiteSpace(entry.szExeFile))
                    {
                        string name = entry.szExeFile.EndsWith(".exe", StringComparison.OrdinalIgnoreCase)
                            ? entry.szExeFile[..^4]
                            : Path.GetFileNameWithoutExtension(entry.szExeFile);
                        if (!string.IsNullOrEmpty(name))
                            runningNames.Add(name);
                    }
                }
                while (Process32NextW(snapshot, ref entry));
            }
        }
        finally
        {
            CloseHandle(snapshot);
        }

        return runningNames;
    }

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern IntPtr CreateToolhelp32Snapshot(uint dwFlags, uint th32ProcessID);

    [DllImport("kernel32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool Process32FirstW(IntPtr hSnapshot, ref PROCESSENTRY32W lppe);

    [DllImport("kernel32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool Process32NextW(IntPtr hSnapshot, ref PROCESSENTRY32W lppe);

    [DllImport("kernel32.dll", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool CloseHandle(IntPtr hObject);

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    private struct PROCESSENTRY32W
    {
        public uint dwSize;
        public uint cntUsage;
        public uint th32ProcessID;
        public UIntPtr th32DefaultHeapID;
        public uint th32ModuleID;
        public uint cntThreads;
        public uint th32ParentProcessID;
        public int pcPriClassBase;
        public uint dwFlags;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 260)]
        public string szExeFile;
    }

    [RelayCommand]
    private void Navigate(string tab) => ActiveTab = tab;

    [RelayCommand]
    private void NavigateScenariosSubTab(string subTab) => ScenariosSubTab = subTab;

    [RelayCommand]
    private void SelectUiPalettePreset(string presetId)
    {
        var preset = ThemePaletteService.Presets.FirstOrDefault(p => string.Equals(p.Id, presetId, StringComparison.OrdinalIgnoreCase));
        if (preset is null)
            return;

        ApplyAndPersistPalette(preset.PrimaryHex, preset.AccentHex, $"UI Palette: {preset.Title}");
    }

    [RelayCommand]
    private void SelectPaletteSwatch(string hex)
    {
        if (!ThemePaletteService.TryParseHexColor(hex, out Color color))
            return;

        string normalized = ThemePaletteService.FormatHex(color);
        if (IsEditingPrimaryTarget)
            ApplyAndPersistPalette(normalized, _config.AccentUiHexColor, $"Primary Color: {normalized}");
        else
            ApplyAndPersistPalette(_config.PrimaryUiHexColor, normalized, $"Accent Color: {normalized}");
    }

    [RelayCommand]
    private void ApplyCustomUiColors()
    {
        string primary = ThemePaletteService.TryParseHexColor(PrimaryUiColorHex, out Color pColor)
            ? ThemePaletteService.FormatHex(pColor)
            : _config.PrimaryUiHexColor;
        string accent = ThemePaletteService.TryParseHexColor(AccentUiColorHex, out Color aColor)
            ? ThemePaletteService.FormatHex(aColor)
            : _config.AccentUiHexColor;

        ApplyAndPersistPalette(primary, accent, $"UI Palette Applied ({primary} / {accent})");
    }

    [RelayCommand]
    private void ResetUiPalette()
    {
        ApplyAndPersistPalette(
            ThemePaletteService.DefaultPrimaryHex,
            ThemePaletteService.DefaultAccentHex,
            "UI Palette reset to Eclipse default (#0C0E13 / #F20D2F)");
    }

    [RelayCommand]
    public void CommitUiPaletteSave() => CommitPaletteSave();

    [RelayCommand]
    public void SetPerformanceMode(PerformanceMode mode)
    {
        ActivePerformanceMode = mode;
        _config.ActivePerformanceMode = mode;
        _config.ApplyCustomPowerLimits = mode == PerformanceMode.Manual;

        _acpi.SetPerformanceMode(mode);
        _configService.SyncWindowsPowerMode(mode);

        if (mode == PerformanceMode.Manual)
        {
            _acpi.SetPowerLimits(SplWatts, SpptWatts, FpptWatts);
            _acpi.SetFanCurve(isGpu: false, _config.CpuFanCurve);
            _acpi.SetFanCurve(isGpu: true, _config.GpuFanCurve);
            if (SupportsMidFan) _acpi.SetMidFanCurve(_config.MidFanCurve);
        }

        StatusBannerMessage = $"Performance Mode: {mode}";
        SaveConfig();
    }

    [RelayCommand]
    private void ApplyPowerLimits()
    {
        // Enforce SPL/PL1 <= sPPT/PL2 <= fPPT
        if (SpptWatts < SplWatts) SpptWatts = SplWatts;
        if (SupportsFppt && FpptWatts < SpptWatts) FpptWatts = SpptWatts;

        _config.SplWatts = SplWatts;
        _config.SpptWatts = SpptWatts;
        _config.FpptWatts = FpptWatts;
        _config.ApplyCustomPowerLimits = true;

        _acpi.SetPowerLimits(SplWatts, SpptWatts, FpptWatts);
        StatusBannerMessage = SupportsFppt
            ? $"Power Limits Applied: SPL {SplWatts}W / sPPT {SpptWatts}W / fPPT {FpptWatts}W"
            : $"Power Limits Applied: PL1 {SplWatts}W / PL2 {SpptWatts}W";
        SaveConfig();
    }

    [RelayCommand]
    private void SetGpuMode(GpuMode mode)
    {
        ActiveGpuMode = mode;
        _config.ActiveGpuMode = mode;

        switch (mode)
        {
            case GpuMode.Eco:
                if (SupportsGpuEco)
                {
                    ApplyGpuEcoSafe(ecoEnabled: true);
                    StatusBannerMessage = "GPU Mode: Eco (iGPU Only — dGPU Off)";
                }
                break;
            case GpuMode.Standard:
                if (SupportsGpuEco) ApplyGpuEcoSafe(ecoEnabled: false);
                if (SupportsGpuMux) _acpi.SetGpuMux(standardMode: true);
                StatusBannerMessage = "GPU Mode: Standard (MSHybrid / Advanced Optimus)";
                break;
            case GpuMode.Optimized:
                if (SupportsGpuEco)
                {
                    bool onBattery = System.Windows.Forms.SystemInformation.PowerStatus.PowerLineStatus != System.Windows.Forms.PowerLineStatus.Online;
                    ApplyGpuEcoSafe(ecoEnabled: onBattery);
                    StatusBannerMessage = onBattery ? "GPU Mode: Optimized (Eco on Battery)" : "GPU Mode: Optimized (Standard on AC)";
                }
                break;
            case GpuMode.Ultimate:
                if (SupportsGpuEco) ApplyGpuEcoSafe(ecoEnabled: false);
                if (SupportsGpuMux) _acpi.SetGpuMux(standardMode: false);
                StatusBannerMessage = "GPU Mode: Ultimate MUX (Direct dGPU — Reboot may be required)";
                break;
        }

        SaveConfig();
    }

    private void ApplyGpuEcoSafe(bool ecoEnabled)
    {
        if (ecoEnabled)
        {
            // Close NVML handles before powering off RTX dGPU to avoid native access violations
            _monitor.SuspendDiscreteGpu();
            _acpi.SetGpuEco(true);
            _monitor.ReopenMonitoring(ecoActive: true);
            GpuName = _monitor.GpuDisplayName;
        }
        else
        {
            _acpi.SetGpuEco(false);
            _monitor.ReopenMonitoring(ecoActive: false);
            GpuName = _monitor.GpuDisplayName;
            _ = RefreshGpuAfterWakeAsync();
        }
    }

    private async Task RefreshGpuAfterWakeAsync()
    {
        try
        {
            await Task.Delay(2000);
            System.Windows.Application.Current?.Dispatcher.Invoke(() =>
            {
                if (ActiveGpuMode != GpuMode.Eco)
                {
                    _monitor.ReopenMonitoring(ecoActive: false);
                    GpuName = _monitor.GpuDisplayName;
                    PollTelemetry();
                }
            });
        }
        catch
        {
            // Ignore shutdown races
        }
    }

    [RelayCommand]
    private void SetRefreshRate(int hz)
    {
        if (_display.SetRefreshRate(hz))
        {
            CurrentRefreshRate = hz;
            StatusBannerMessage = $"Display Refresh Rate: {hz} Hz";
        }
        else
        {
            StatusBannerMessage = $"Could not switch display to {hz} Hz";
        }
    }

    [RelayCommand]
    private void ApplyBatteryLimit()
    {
        _config.BatteryChargeLimit = BatteryChargeLimit;
        _acpi.SetBatteryLimit(BatteryChargeLimit);
        StatusBannerMessage = $"Battery Charge Limit set to {BatteryChargeLimit}%";
        SaveConfig();
    }

    [RelayCommand]
    private void TogglePanelOverdrive()
    {
        _config.PanelOverdrive = PanelOverdrive;
        _acpi.SetPanelOverdrive(PanelOverdrive);
        StatusBannerMessage = $"Panel Overdrive: {(PanelOverdrive ? "Enabled (3ms)" : "Disabled")}";
        SaveConfig();
    }

    [RelayCommand]
    private void SelectThemePreset(ThemePresetId presetId)
    {
        ActiveThemePreset = presetId;
        _config.ActiveThemePreset = presetId;

        var def = ThemePresets.First(p => p.Id == presetId);
        AuraColorHex = $"#{def.AuraColor.R:X2}{def.AuraColor.G:X2}{def.AuraColor.B:X2}";
        AuraMode = def.DefaultAuraMode;

        UpdateThemeUnderglow(presetId);
        PushAuraToHardware();
        StatusBannerMessage = $"Theme & Aura Synced: {def.Title}";
        SaveConfig();
    }

    [RelayCommand]
    private void SelectCustomColor(string hex)
    {
        AuraColorHex = hex;
        PushAuraToHardware();
        SaveConfig();
    }

    [RelayCommand]
    private void ApplyAura()
    {
        PushAuraToHardware();
        StatusBannerMessage = $"Aura Sync Updated ({AuraMode} • {AuraColorHex})";
        SaveConfig();
    }

    [RelayCommand]
    private void ApplyFanCurves()
    {
        _acpi.SetFanCurve(isGpu: false, _config.CpuFanCurve);
        _acpi.SetFanCurve(isGpu: true, _config.GpuFanCurve);
        if (SupportsMidFan) _acpi.SetMidFanCurve(_config.MidFanCurve);
        StatusBannerMessage = SupportsMidFan
            ? "Custom CPU, GPU & Mid Fan Curves written to ASUS EC"
            : "Custom CPU & GPU Fan Curves written to ASUS EC";
        SaveConfig();
    }

    [RelayCommand]
    private void ResetFanCurves()
    {
        _config.CpuFanCurve = AppConfiguration.DefaultCpuCurve();
        _config.GpuFanCurve = AppConfiguration.DefaultGpuCurve();
        _config.MidFanCurve = AppConfiguration.DefaultMidCurve();
        _acpi.SetPerformanceMode(ActivePerformanceMode);
        FanCurvesReloaded?.Invoke();
        StatusBannerMessage = "Fan Curves reset to ASUS factory defaults";
        SaveConfig();
    }

    [RelayCommand]
    private void ApplyFanPreset(string preset)
    {
        if (preset == "Quiet")
        {
            SetCurveValues(_config.CpuFanCurve, [0, 12, 24, 38, 52, 66, 80, 92]);
            SetCurveValues(_config.GpuFanCurve, [0, 10, 22, 36, 50, 64, 78, 90]);
            SetCurveValues(_config.MidFanCurve, [0, 10, 20, 34, 48, 62, 76, 88]);
        }
        else if (preset == "MaxCool")
        {
            SetCurveValues(_config.CpuFanCurve, [20, 40, 58, 72, 85, 95, 100, 100]);
            SetCurveValues(_config.GpuFanCurve, [20, 42, 60, 75, 88, 96, 100, 100]);
            SetCurveValues(_config.MidFanCurve, [15, 36, 54, 70, 82, 92, 100, 100]);
        }
        else
        {
            _config.CpuFanCurve = AppConfiguration.DefaultCpuCurve();
            _config.GpuFanCurve = AppConfiguration.DefaultGpuCurve();
            _config.MidFanCurve = AppConfiguration.DefaultMidCurve();
        }

        FanCurvesReloaded?.Invoke();
        ApplyFanCurves();
    }

    [RelayCommand]
    private void AddScenario()
    {
        if (string.IsNullOrWhiteSpace(NewScenarioProcess)) return;

        var rule = new ScenarioRule
        {
            Name = string.IsNullOrWhiteSpace(NewScenarioName) ? NewScenarioProcess : NewScenarioName.Trim(),
            ProcessName = NewScenarioProcess.Trim().Replace(".exe", "", StringComparison.OrdinalIgnoreCase),
            IsEnabled = true,
            PerformanceMode = NewScenarioMode,
            ThemePreset = NewScenarioTheme
        };

        Scenarios.Add(rule);
        _config.Scenarios.Add(rule);
        NewScenarioName = "";
        NewScenarioProcess = "";
        SaveConfig();
    }

    [RelayCommand]
    private void RemoveScenario(ScenarioRule rule)
    {
        Scenarios.Remove(rule);
        _config.Scenarios.Remove(rule);
        SaveConfig();
    }

    [RelayCommand]
    private void ReconnectAcpi()
    {
        _acpi.TryConnect();
        IsAcpiConnected = _acpi.IsAcpiConnected;
        AcpiStatusText = _acpi.ConnectionSummary;
        ApplyDetectedCapabilities();
    }

    [RelayCommand]
    private void ExportDiagnostics()
    {
        try
        {
            string report = _acpi.BuildDiagnosticsReport(SystemModelName, CpuName, GpuName, IgpuName, DiagnosticLogs);
            string dir = System.IO.Path.GetDirectoryName(_configService.ConfigPath) ?? Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            string outPath = System.IO.Path.Combine(dir, "diagnostics.txt");
            System.IO.File.WriteAllText(outPath, report);
            AppendLog($"Diagnostics exported to {outPath}");
            StatusBannerMessage = $"Diagnostics saved: {outPath}";
            if (OpenExplorerOnDiagnosticsExport)
                Process.Start(new ProcessStartInfo("explorer.exe", $"/select,\"{outPath}\"") { UseShellExecute = true });
        }
        catch (Exception ex)
        {
            AppendLog($"Diagnostics export failed: {ex.Message}");
        }
    }

    private void ApplyDetectedCapabilities()
    {
        bool hasDgpu = _monitor.HasDiscreteGpu || !_acpi.IsAcpiConnected || _acpi.GetGpuEco() >= 0;
        var caps = _acpi.ProbeCapabilities(SystemModelName, CpuName, hasDgpu);

        if (_acpi.IsAcpiConnected)
        {
            SupportsGpuEco = caps.SupportsGpuEco;
            SupportsGpuMux = caps.SupportsGpuMux;
            SupportsPanelOverdrive = caps.SupportsPanelOverdrive;
            SupportsBatteryLimit = caps.SupportsBatteryLimit;
            SupportsMidFan = caps.SupportsMidFan;
        }
        else
        {
            SupportsGpuEco = true;
            SupportsGpuMux = true;
            SupportsPanelOverdrive = true;
            SupportsBatteryLimit = true;
            SupportsMidFan = false;
        }

        SupportsAnyGpuMode = SupportsGpuEco || SupportsGpuMux;
        SupportsFppt = caps.SupportsFppt;
        MaxSplWatts = caps.MaxSplWatts;
        MaxSpptWatts = caps.MaxSpptWatts;
        MaxFpptWatts = caps.MaxFpptWatts;

        SplWatts = Math.Clamp(SplWatts, 15, MaxSplWatts);
        SpptWatts = Math.Clamp(SpptWatts, 15, MaxSpptWatts);
        FpptWatts = Math.Clamp(FpptWatts, 15, MaxFpptWatts);

        if (caps.CpuVendor == CpuVendor.Intel)
        {
            SplLabel = "PL1 (Sustained)";
            SpptLabel = "PL2 (Turbo Boost)";
            FpptLabel = "Peak Limit";
        }
        else
        {
            SplLabel = "SPL (Sustained)";
            SpptLabel = "sPPT (2 min Boost)";
            FpptLabel = "fPPT (Peak Boost)";
        }

        CompactKeyboardLayout = caps.CompactKeyboardLayout;
        AuraBackendLabel = caps.AuraBackend switch
        {
            AuraBackendKind.TufAcpi => caps.SupportsTufRgbV2 ? "TUF ACPI v2" : "TUF ACPI RGB",
            AuraBackendKind.RogUsbHid => "ROG USB HID Aura",
            AuraBackendKind.AcpiBrightnessOnly => "ACPI Backlight",
            _ => "UI Simulation"
        };
        HardwareProfileSummary = $"ASUS {caps.Series.ToString().ToUpperInvariant()} • {caps.CpuVendor.ToString().ToUpperInvariant()}";
    }

    [RelayCommand]
    private void RestartAsAdmin()
    {
        try
        {
            (System.Windows.Application.Current as App)?.ReleaseSingleInstanceMutex();
            PowerAndConfigService.RestartAsAdministrator();
            System.Windows.Application.Current?.Shutdown();
        }
        catch (Exception ex)
        {
            (System.Windows.Application.Current as App)?.TryReacquireSingleInstanceMutex();
            AppendLog($"Elevation cancelled: {ex.Message}");
        }
    }

    partial void OnStartWithWindowsChanged(bool value)
    {
        _config.StartWithWindows = value;
        _configService.SetStartupWithWindows(value);
        SaveConfig();
    }

    partial void OnMinimizeToTrayOnCloseChanged(bool value)
    {
        _config.MinimizeToTrayOnClose = value;
        SaveConfig();
    }

    partial void OnAutoRefreshSwitchChanged(bool value)
    {
        _config.AutoRefreshSwitch = value;
        SaveConfig();
    }

    partial void OnAutoAcBatteryScenarioChanged(bool value)
    {
        _config.AutoAcBatteryScenario = value;
        SaveConfig();
    }

    partial void OnAuraModeChanged(AuraEffectMode value)
    {
        UpdateTelemetryTimerState();
    }

    partial void OnSelectedPaletteTargetChanged(string value)
    {
        OnPropertyChanged(nameof(IsEditingPrimaryTarget));
        OnPropertyChanged(nameof(ActiveTargetTitle));
        ActiveTargetSwatches = IsEditingPrimaryTarget
            ? ThemePaletteService.PrimarySwatches
            : ThemePaletteService.AccentSwatches;

        var palette = ThemePaletteService.BuildPalette(_config.PrimaryUiHexColor, _config.AccentUiHexColor);
        _isSyncingPaletteFields = true;
        try
        {
            SyncPickerFieldsFromCurrentTarget(palette);
        }
        finally
        {
            _isSyncingPaletteFields = false;
        }
    }

    partial void OnSyncAppAccentWithAuraPresetChanged(bool value)
    {
        _config.SyncAppAccentWithAuraPreset = value;
        SaveConfig();
    }

    partial void OnPrimaryUiColorHexChanged(string value)
    {
        if (_isSyncingPaletteFields)
            return;

        if (TryParseCompleteHex(value, out Color parsed))
        {
            string normalized = ThemePaletteService.FormatHex(parsed);
            ApplyAndPersistPalette(normalized, _config.AccentUiHexColor, statusMessage: null, preservePrimaryText: true);
        }
    }

    partial void OnAccentUiColorHexChanged(string value)
    {
        if (_isSyncingPaletteFields)
            return;

        if (TryParseCompleteHex(value, out Color parsed))
        {
            string normalized = ThemePaletteService.FormatHex(parsed);
            ApplyAndPersistPalette(_config.PrimaryUiHexColor, normalized, statusMessage: null, preserveAccentText: true);
        }
    }

    partial void OnPickerHueChanged(double value) => UpdatePaletteFromHsvChange();
    partial void OnPickerSaturationChanged(double value) => UpdatePaletteFromHsvChange();
    partial void OnPickerValueChanged(double value) => UpdatePaletteFromHsvChange();

    partial void OnPickerRedChanged(int value) => UpdatePaletteFromRgbChange();
    partial void OnPickerGreenChanged(int value) => UpdatePaletteFromRgbChange();
    partial void OnPickerBlueChanged(int value) => UpdatePaletteFromRgbChange();

    private void UpdatePaletteFromHsvChange()
    {
        if (_isSyncingPaletteFields)
            return;

        Color color = ThemePaletteService.HsvToColor(PickerHue, PickerSaturation / 100.0, PickerValue / 100.0);
        ApplyLivePickerColor(color, syncHsv: false, syncRgb: true);
    }

    private void UpdatePaletteFromRgbChange()
    {
        if (_isSyncingPaletteFields)
            return;

        Color color = Color.FromRgb(
            (byte)Math.Clamp(PickerRed, 0, 255),
            (byte)Math.Clamp(PickerGreen, 0, 255),
            (byte)Math.Clamp(PickerBlue, 0, 255));
        ApplyLivePickerColor(color, syncHsv: true, syncRgb: false);
    }

    private void ApplyLivePickerColor(Color color, bool syncHsv, bool syncRgb)
    {
        string hex = ThemePaletteService.FormatHex(color);
        string primaryHex = IsEditingPrimaryTarget ? hex : _config.PrimaryUiHexColor;
        string accentHex = IsEditingPrimaryTarget ? _config.AccentUiHexColor : hex;

        _config.PrimaryUiHexColor = primaryHex;
        _config.AccentUiHexColor = accentHex;

        var palette = ThemePaletteService.BuildPalette(primaryHex, accentHex);

        _isSyncingPaletteFields = true;
        try
        {
            PrimaryUiColorHex = palette.PrimaryHex;
            AccentUiColorHex = palette.AccentHex;
            PrimaryPreviewBrush = CreateFrozenSolidBrush(palette.PrimaryColor);
            AccentPreviewBrush = CreateFrozenSolidBrush(palette.AccentColor);
            ActivePalettePresetId = FindMatchingPresetId(palette.PrimaryHex, palette.AccentHex);

            if (syncHsv)
            {
                ThemePaletteService.ColorToHsv(color, out double h, out double s, out double v);
                PickerHue = Math.Round(h, 1);
                PickerSaturation = Math.Round(s * 100.0, 1);
                PickerValue = Math.Round(v * 100.0, 1);
            }

            if (syncRgb)
            {
                PickerRed = color.R;
                PickerGreen = color.G;
                PickerBlue = color.B;
            }
        }
        finally
        {
            _isSyncingPaletteFields = false;
        }

        WindowUnderglowColor = palette.AccentColor;
        ApplyResourcesIfAvailable(palette);
        SchedulePaletteSave();
    }

    private void ApplyAndPersistPalette(
        string? primaryHex,
        string? accentHex,
        string? statusMessage,
        bool preservePrimaryText = false,
        bool preserveAccentText = false)
    {
        var palette = ThemePaletteService.BuildPalette(primaryHex, accentHex);
        _config.PrimaryUiHexColor = palette.PrimaryHex;
        _config.AccentUiHexColor = palette.AccentHex;

        _isSyncingPaletteFields = true;
        try
        {
            if (!preservePrimaryText)
                PrimaryUiColorHex = palette.PrimaryHex;
            if (!preserveAccentText)
                AccentUiColorHex = palette.AccentHex;

            PrimaryPreviewBrush = CreateFrozenSolidBrush(palette.PrimaryColor);
            AccentPreviewBrush = CreateFrozenSolidBrush(palette.AccentColor);
            ActivePalettePresetId = FindMatchingPresetId(palette.PrimaryHex, palette.AccentHex);
            SyncPickerFieldsFromCurrentTarget(palette);
        }
        finally
        {
            _isSyncingPaletteFields = false;
        }

        WindowUnderglowColor = palette.AccentColor;
        ApplyResourcesIfAvailable(palette);

        if (!string.IsNullOrWhiteSpace(statusMessage))
            StatusBannerMessage = statusMessage;

        _paletteSaveTimer.Stop();
        _hasPendingPaletteSave = false;
        SaveConfig();
    }

    private void SyncPickerFieldsFromCurrentTarget(ThemePalette palette)
    {
        Color target = IsEditingPrimaryTarget ? palette.PrimaryColor : palette.AccentColor;
        ThemePaletteService.ColorToHsv(target, out double h, out double s, out double v);

        PickerHue = Math.Round(h, 1);
        PickerSaturation = Math.Round(s * 100.0, 1);
        PickerValue = Math.Round(v * 100.0, 1);
        PickerRed = target.R;
        PickerGreen = target.G;
        PickerBlue = target.B;
    }

    private void SchedulePaletteSave()
    {
        _hasPendingPaletteSave = true;
        _paletteSaveTimer.Stop();
        _paletteSaveTimer.Start();
    }

    internal void CommitPaletteSave()
    {
        _paletteSaveTimer.Stop();
        if (!_hasPendingPaletteSave)
            return;

        _hasPendingPaletteSave = false;
        SaveConfig();
    }

    private void UpdateThemeUnderglow(ThemePresetId id)
    {
        if (!_config.SyncAppAccentWithAuraPreset)
            return;

        var def = ThemePresets.First(p => p.Id == id);
        string accentHex = ThemePaletteService.FormatHex(def.PrimaryAccent);
        ApplyAndPersistPalette(_config.PrimaryUiHexColor, accentHex, statusMessage: null);
    }

    internal void ApplyUiPalette(string? primaryHex, string? accentHex)
    {
        var palette = ThemePaletteService.BuildPalette(primaryHex, accentHex);
        WindowUnderglowColor = palette.AccentColor;
        ApplyResourcesIfAvailable(palette);
    }

    private static void ApplyResourcesIfAvailable(ThemePalette palette)
    {
        var resources = System.Windows.Application.Current?.Resources;
        if (resources is not null)
            ThemePaletteService.ApplyToResources(resources, palette);
    }

    private static string? FindMatchingPresetId(string primaryHex, string accentHex) =>
        ThemePaletteService.Presets.FirstOrDefault(p =>
            string.Equals(p.PrimaryHex, primaryHex, StringComparison.OrdinalIgnoreCase) &&
            string.Equals(p.AccentHex, accentHex, StringComparison.OrdinalIgnoreCase))?.Id;

    private static bool TryParseCompleteHex(string? hex, out Color color)
    {
        color = default;
        if (string.IsNullOrWhiteSpace(hex))
            return false;

        string trimmed = hex.Trim();
        if (trimmed.StartsWith('#'))
            trimmed = trimmed[1..];

        return trimmed.Length == 6 && ThemePaletteService.TryParseHexColor(trimmed, out color);
    }

    private static SolidColorBrush CreateFrozenSolidBrush(Color color)
    {
        var brush = new SolidColorBrush(color);
        brush.Freeze();
        return brush;
    }

    private void PushAuraToHardware()
    {
        _lastThermalColor = null;
        Color color = ParseColor(AuraColorHex, Color.FromRgb(0xF2, 0x0D, 0x2F));
        _config.AuraMode = AuraMode;
        _config.AuraSpeed = AuraSpeed;
        _config.AuraBrightness = AuraBrightness;
        _config.AuraHexColor = AuraColorHex;
        _config.AuraBootEffect = AuraBootEffect;
        _config.AuraAwakeEffect = AuraAwakeEffect;
        _config.AuraSleepEffect = AuraSleepEffect;

        AuraVisualUpdated?.Invoke(color, AuraMode, AuraBrightness);
        _acpi.ApplyAura(AuraMode, color, AuraSpeed, AuraBrightness, AuraBootEffect, AuraAwakeEffect, AuraSleepEffect);
    }

    private static Color ParseColor(string hex, Color fallback)
    {
        try
        {
            if (ColorConverter.ConvertFromString(hex) is Color c) return c;
        }
        catch { }
        return fallback;
    }

    private static void SetCurveValues(List<FanCurvePoint> curve, int[] speeds)
    {
        for (int i = 0; i < Math.Min(curve.Count, speeds.Length); i++)
            curve[i].SpeedPercent = speeds[i];
    }

    public void SaveConfig() => _configService.Save(_config);

    private void AppendLog(string entry)
    {
        System.Windows.Application.Current?.Dispatcher.BeginInvoke(() =>
        {
            DiagnosticLogs.Insert(0, entry);
            while (DiagnosticLogs.Count > 80)
                DiagnosticLogs.RemoveAt(DiagnosticLogs.Count - 1);
        });
    }

    public void Dispose()
    {
        _telemetryTimer.Stop();
        _scenarioTimer.Stop();
        CommitPaletteSave();
        _monitor.Dispose();
        _acpi.Dispose();
    }
}
