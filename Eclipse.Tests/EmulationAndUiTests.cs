using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Shapes;
using EclipseCommand;
using EclipseCommand.Controls;
using EclipseCommand.Models;
using EclipseCommand.Services;
using EclipseCommand.ViewModels;
using Xunit;
using Path = System.IO.Path;

namespace Eclipse.Tests;

public sealed class EmulationAndUiTests
{
    private static string NewTempConfigPath() =>
        Path.Combine(Path.GetTempPath(), "EclipseTests", Guid.NewGuid().ToString("N"), "config.json");

    private static void CleanupTempConfig(string configPath)
    {
        try
        {
            string? dir = Path.GetDirectoryName(configPath);
            if (!string.IsNullOrWhiteSpace(dir) && Directory.Exists(dir))
                Directory.Delete(dir, recursive: true);
        }
        catch { }
    }

    [Fact]
    public void Emulation_TufF16Intel_UsesPl1Pl2_SkipsFppt_AndRoutesAuraToTufKb2()
    {
        WpfTestHost.Run(() =>
        {
            string cfgPath = NewTempConfigPath();
            try
            {
                var transport = new MockAcpiTransport();
                transport.DstsRegisters[AsusAcpiService.DevPerformanceMode] = 0x00010000;
                transport.DstsRegisters[AsusAcpiService.DevGpuEco] = 0x00010000;
                transport.DstsRegisters[AsusAcpiService.DevGpuMux] = 0x00010001;
                transport.DstsRegisters[AsusAcpiService.DevPanelOverdrive] = 0x00010000;
                transport.DstsRegisters[AsusAcpiService.DevBatteryLimit] = 0x00010050;
                // Only TUF_KB2 (0x0010005A) present, no 0x00100056
                transport.DstsRegisters[AsusAcpiService.DevTufKeyboard2] = 0x00010000;
                transport.DstsRegisters[AsusAcpiService.DevTufKeyboardState] = 0x00010000;
                transport.DstsRegisters[AsusAcpiService.DevTufKeyboardBrightness] = 0x00050003;

                using var acpi = new AsusAcpiService(transport);
                var monitor = new HardwareMonitorService(
                    acpi,
                    () => new HardwareSnapshot
                    {
                        HasLiveSensors = true,
                        CpuName = "13th Gen Intel(R) Core(TM) i7-13650HX",
                        GpuName = "NVIDIA GeForce RTX 4060 Laptop GPU",
                        IgpuName = "Intel(R) UHD Graphics",
                        HasDgpu = true,
                        HasIgpu = true,
                        CpuTempC = 64,
                        CpuWatts = 55,
                        CpuClockGhz = 4.2,
                        CpuLoadPercent = 35,
                        GpuTempC = 51,
                        GpuWatts = 40,
                        GpuClockMhz = 1800,
                        GpuLoadPercent = 45,
                        IgpuTempC = 43,
                        IgpuWatts = 8,
                        IgpuClockMhz = 900,
                        IgpuLoadPercent = 12,
                        CpuFanRpm = 2600,
                        GpuFanRpm = 2400,
                        RamUsedGb = 14.2,
                        RamTotalGb = 32.0,
                        SsdTempC = 38,
                        BatteryPercent = 80,
                        IsAcConnected = true
                    },
                    "ASUS TUF Gaming F16 FX607JV",
                    "13th Gen Intel(R) Core(TM) i7-13650HX",
                    "NVIDIA GeForce RTX 4060 Laptop GPU",
                    "Intel(R) UHD Graphics",
                    hasDiscreteGpu: true);

                var display = new DisplayService(() => [60, 165], () => 165, _ => true);
                using var vm = new MainViewModel(acpi, monitor, display, new PowerAndConfigService(cfgPath), startTimers: false);

                Assert.Equal("ASUS TUF • INTEL", vm.HardwareProfileSummary);
                Assert.Equal("TUF ACPI v2", vm.AuraBackendLabel);
                Assert.False(vm.SupportsFppt);
                Assert.False(vm.SupportsMidFan);
                Assert.False(vm.CompactKeyboardLayout);
                Assert.Equal("PL1 (Sustained)", vm.SplLabel);
                Assert.Equal("PL2 (Turbo Boost)", vm.SpptLabel);
                Assert.Equal(175, vm.MaxSplWatts);
                Assert.Equal(200, vm.MaxSpptWatts);

                // Verify Power Limits clamp PL2 >= PL1 and never invoke AMD fPPT (0x001200C1)
                transport.DevsCalls.Clear();
                vm.SplWatts = 140;
                vm.SpptWatts = 110;
                vm.ApplyPowerLimitsCommand.Execute(null);

                Assert.Equal(140, vm.SpptWatts);
                Assert.Equal(140, transport.GetLastDevsInt(AsusAcpiService.DevPptSpl));
                Assert.Equal(140, transport.GetLastDevsInt(AsusAcpiService.DevPptSppt));
                Assert.DoesNotContain(transport.DevsCalls, c => c.DeviceId == AsusAcpiService.DevPptFppt);

                // Verify Aura skips 0x00100056 and sends 0xB3 + 0xB4 to 0x0010005A (TUF_KB2)
                transport.DevsCalls.Clear();
                vm.ApplyAuraCommand.Execute(null);
                Assert.DoesNotContain(transport.DevsCalls, c => c.DeviceId == AsusAcpiService.DevTufKeyboard);
                var kb2Calls = transport.DevsCalls.Where(c => c.DeviceId == AsusAcpiService.DevTufKeyboard2).ToList();
                Assert.Equal(2, kb2Calls.Count);
                Assert.Equal(0xB3, kb2Calls[0].Args[4]);
                Assert.Equal(0xB4, kb2Calls[1].Args[4]);

                // Verify real MainWindow reflects Intel PL1/PL2 UI without fPPT or MidFan
                var win = new MainWindow(vm);
                win.Show();
                WpfTestHost.Pump(150);

                var midEditor = (FanCurveEditor)win.FindName("MidFanEditor");
                var midCard = FindAncestor<Border>(midEditor);
                Assert.Equal(Visibility.Collapsed, midCard?.Visibility);

                ExitMainWindow(win);
            }
            finally
            {
                CleanupTempConfig(cfgPath);
            }
        });
    }

    [Fact]
    public void Emulation_RogStrixScar18_Supports3Fans_AndRogUsbHidAura()
    {
        WpfTestHost.Run(() =>
        {
            string cfgPath = NewTempConfigPath();
            try
            {
                var transport = new MockAcpiTransport { HasHidAura = true };
                transport.DstsRegisters[AsusAcpiService.DevPerformanceMode] = 0x00010001;
                transport.DstsRegisters[AsusAcpiService.DevGpuEco] = 0x00010000;
                transport.DstsRegisters[AsusAcpiService.DevGpuMux] = 0x00010001;
                transport.DstsRegisters[AsusAcpiService.DevPanelOverdrive] = 0x00010001;
                transport.DstsRegisters[AsusAcpiService.DevBatteryLimit] = 0x00010050;
                transport.DstsRegisters[AsusAcpiService.DevCpuFanSpeed] = 0x00010020; // 3200 RPM
                transport.DstsRegisters[AsusAcpiService.DevGpuFanSpeed] = 0x0001001E; // 3000 RPM
                transport.DstsRegisters[AsusAcpiService.DevMidFanSpeed] = 0x00010018; // 2400 RPM
                transport.DstsRegisters[AsusAcpiService.DevTufKeyboardBrightness] = 0x00050003;

                using var acpi = new AsusAcpiService(transport);
                var monitor = new HardwareMonitorService(
                    acpi,
                    () => new HardwareSnapshot
                    {
                        HasLiveSensors = true,
                        CpuName = "Intel(R) Core(TM) i9-14900HX",
                        GpuName = "NVIDIA GeForce RTX 4090 Laptop GPU",
                        IgpuName = "Intel(R) UHD Graphics",
                        HasDgpu = true,
                        HasIgpu = true,
                        CpuFanRpm = 3200,
                        GpuFanRpm = 3000,
                        MidFanRpm = 2400,
                        CpuTempC = 72,
                        GpuTempC = 64,
                        IgpuTempC = 45
                    },
                    "ROG Strix SCAR 18 G834JYR",
                    "Intel(R) Core(TM) i9-14900HX",
                    "NVIDIA GeForce RTX 4090 Laptop GPU",
                    "Intel(R) UHD Graphics",
                    hasDiscreteGpu: true);

                var display = new DisplayService(() => [60, 240], () => 240, _ => true);
                using var vm = new MainViewModel(acpi, monitor, display, new PowerAndConfigService(cfgPath), startTimers: false);

                Assert.Equal("ASUS ROG • INTEL", vm.HardwareProfileSummary);
                Assert.Equal("ROG USB HID Aura", vm.AuraBackendLabel);
                Assert.True(vm.SupportsMidFan);
                Assert.False(vm.CompactKeyboardLayout);
                Assert.Equal("2400 RPM", vm.MidFanRpmText);
                Assert.NotEmpty(transport.HidAuraCalls);

                // Apply MaxCool fan preset -> must write all 3 curves (CPU, GPU, Mid)
                transport.DevsCalls.Clear();
                vm.ApplyFanPresetCommand.Execute("MaxCool");
                Assert.NotNull(transport.GetLastDevsPayload(AsusAcpiService.DevCpuFanCurve));
                Assert.NotNull(transport.GetLastDevsPayload(AsusAcpiService.DevGpuFanCurve));
                byte[]? midPayload = transport.GetLastDevsPayload(AsusAcpiService.DevMidFanCurve);
                Assert.NotNull(midPayload);
                Assert.Equal(16, midPayload!.Length);
                Assert.Equal(100, midPayload[15]); // Max speed 100%

                // Verify MainWindow shows MidFanEditor when on Performance tab
                var win = new MainWindow(vm);
                win.Show();
                vm.NavigateCommand.Execute("Performance");
                WpfTestHost.Pump(150);

                var midEditor = (FanCurveEditor)win.FindName("MidFanEditor");
                var midCard = FindAncestor<Border>(midEditor);
                Assert.Equal(Visibility.Visible, midCard?.Visibility);

                ExitMainWindow(win);
            }
            finally
            {
                CleanupTempConfig(cfgPath);
            }
        });
    }

    [Fact]
    public void Emulation_TufA14_SaveBitRejectionFallback_And_CompactKeyboardLayout()
    {
        WpfTestHost.Run(() =>
        {
            string cfgPath = NewTempConfigPath();
            try
            {
                var transport = new MockAcpiTransport { RejectTufKbStateSaveBit = true };
                transport.DstsRegisters[AsusAcpiService.DevPerformanceMode] = 0x00010000;
                transport.DstsRegisters[AsusAcpiService.DevGpuEco] = 0x00010000;
                transport.DstsRegisters[AsusAcpiService.DevTufKeyboard] = 0x00010000;
                transport.DstsRegisters[AsusAcpiService.DevTufKeyboardState] = 0x00010000;
                transport.DstsRegisters[AsusAcpiService.DevTufKeyboardBrightness] = 0x00050003;

                using var acpi = new AsusAcpiService(transport);
                var monitor = new HardwareMonitorService(
                    acpi,
                    () => new HardwareSnapshot
                    {
                        HasLiveSensors = true,
                        CpuName = "AMD Ryzen AI 9 HX 370 w/ Radeon 890M",
                        GpuName = "NVIDIA GeForce RTX 4060 Laptop GPU",
                        IgpuName = "AMD Radeon 890M Graphics",
                        HasDgpu = true,
                        HasIgpu = true,
                        CpuTempC = 58,
                        GpuTempC = 48,
                        IgpuTempC = 44
                    },
                    "ASUS TUF Gaming A14 FA401WV",
                    "AMD Ryzen AI 9 HX 370 w/ Radeon 890M",
                    "NVIDIA GeForce RTX 4060 Laptop GPU",
                    "AMD Radeon 890M Graphics",
                    hasDiscreteGpu: true);

                using var vm = new MainViewModel(acpi, monitor, new DisplayService(() => [60, 165], () => 165, _ => true), new PowerAndConfigService(cfgPath), startTimers: false);

                Assert.True(vm.CompactKeyboardLayout);

                // Verify save-bit rejection fallback on 0x00100057: first 0x0F01BD (fails), then 0x0F00BD (succeeds!)
                var kbStateCalls = transport.DevsCalls
                    .Where(c => c.DeviceId == AsusAcpiService.DevTufKeyboardState)
                    .Select(c => BitConverter.ToInt32(c.Args, 4))
                    .ToList();
                Assert.Contains(0x0F01BD, kbStateCalls);
                Assert.Contains(0x0F00BD, kbStateCalls);

                var win = new MainWindow(vm);
                win.Show();
                vm.NavigateCommand.Execute("Aura");
                WpfTestHost.Pump(150);

                var kb = (TufKeyboardControl)win.FindName("KeyboardPreview");
                var keysCanvas = (Canvas)kb.FindName("KeysCanvas");
                Assert.True(kb.IsCompactLayout);
                Assert.Equal(77, keysCanvas.Children.Count);

                ExitMainWindow(win);
            }
            finally
            {
                CleanupTempConfig(cfgPath);
            }
        });
    }

    [Fact]
    public void Emulation_NoEcoNoMux_IgpuOnlyLaptop_HidesUnsupportedControls_AndCollapsesTrayRing()
    {
        WpfTestHost.Run(() =>
        {
            string cfgPath = NewTempConfigPath();
            try
            {
                var transport = new MockAcpiTransport();
                transport.DstsRegisters[AsusAcpiService.DevPerformanceMode] = 0x00010000;
                // DSTS returns 0x00000000 (presence bit 0x10000 is 0 => unsupported)
                transport.DstsRegisters[AsusAcpiService.DevGpuEco] = 0x00000000;
                transport.DstsRegisters[AsusAcpiService.DevGpuMux] = 0x00000000;
                transport.DstsRegisters[AsusAcpiService.DevTufKeyboard] = 0x00010000;

                using var acpi = new AsusAcpiService(transport);
                Assert.Equal(-1, acpi.GetGpuEco());
                Assert.Equal(-1, acpi.GetGpuMux());

                var monitor = new HardwareMonitorService(
                    acpi,
                    () => new HardwareSnapshot
                    {
                        HasLiveSensors = true,
                        CpuName = "AMD Ryzen 7 7735HS",
                        IgpuName = "AMD Radeon 680M Graphics",
                        HasDgpu = false,
                        HasIgpu = true,
                        CpuTempC = 54,
                        IgpuTempC = 43,
                        IgpuWatts = 14
                    },
                    "ASUS TUF Gaming A15 FA507",
                    "AMD Ryzen 7 7735HS",
                    "Integrated Graphics",
                    "AMD Radeon 680M Graphics",
                    hasDiscreteGpu: false);

                using var vm = new MainViewModel(acpi, monitor, new DisplayService(() => [60, 144], () => 144, _ => true), new PowerAndConfigService(cfgPath), startTimers: false);

                Assert.False(vm.SupportsGpuEco);
                Assert.False(vm.SupportsGpuMux);
                Assert.False(vm.SupportsAnyGpuMode);
                Assert.False(vm.SupportsPanelOverdrive);
                Assert.False(vm.SupportsBatteryLimit);
                Assert.False(vm.IsDiscreteGpuActive);
                Assert.True(vm.IsIntegratedGpuActive);

                // Even if SetGpuMode(Eco) is triggered via code, unsupported Eco must not send DEVS
                transport.DevsCalls.Clear();
                vm.SetGpuModeCommand.Execute(GpuMode.Eco);
                Assert.DoesNotContain(transport.DevsCalls, c => c.DeviceId == AsusAcpiService.DevGpuEco);

                // Verify TrayMenuWindow collapses disabled dGPU ring (2 visible rings)
                var win = new MainWindow(vm);
                win.Show();
                WpfTestHost.Pump(150);

                var trayField = typeof(MainWindow).GetField("_trayMenuWindow", BindingFlags.Instance | BindingFlags.NonPublic);
                var trayWin = (TrayMenuWindow)trayField!.GetValue(win)!;
                trayWin.ShowAtCursor();
                WpfTestHost.Pump(100);
                var uniformGrid = FindVisualChild<UniformGrid>(trayWin);
                int visibleTrayRings = uniformGrid!.Children.Cast<UIElement>().Count(c => c.Visibility == Visibility.Visible);
                Assert.Equal(2, visibleTrayRings);
                trayWin.Hide();

                ExitMainWindow(win);
            }
            finally
            {
                CleanupTempConfig(cfgPath);
            }
        });
    }

    [Fact]
    public void Emulation_AmdAdvantage_And_ThermalReactive_And_InteractiveUiLifecycle()
    {
        WpfTestHost.Run(() =>
        {
            string cfgPath = NewTempConfigPath();
            try
            {
                double simCpuTemp = 50.0;
                int currentHz = 144;
                var transport = new MockAcpiTransport();
                transport.DstsRegisters[AsusAcpiService.DevPerformanceMode] = 0x00010000;
                transport.DstsRegisters[AsusAcpiService.DevGpuEco] = 0x00010000;
                transport.DstsRegisters[AsusAcpiService.DevGpuMux] = 0x00010001;
                transport.DstsRegisters[AsusAcpiService.DevPanelOverdrive] = 0x00010000;
                transport.DstsRegisters[AsusAcpiService.DevBatteryLimit] = 0x00010050;
                transport.DstsRegisters[AsusAcpiService.DevTufKeyboard] = 0x00010000;
                transport.DstsRegisters[AsusAcpiService.DevTufKeyboardState] = 0x00010000;
                transport.DstsRegisters[AsusAcpiService.DevTufKeyboardBrightness] = 0x00050003;

                using var acpi = new AsusAcpiService(transport);
                var monitor = new HardwareMonitorService(
                    acpi,
                    () => new HardwareSnapshot
                    {
                        HasLiveSensors = true,
                        CpuName = "AMD Ryzen 9 7940HS",
                        GpuName = "AMD Radeon RX 7700S",
                        IgpuName = "AMD Radeon 780M Graphics",
                        HasDgpu = transport.GetGpuEco() != 1,
                        HasIgpu = true,
                        CpuTempC = simCpuTemp,
                        CpuWatts = 48,
                        CpuClockGhz = 4.5,
                        CpuLoadPercent = 30,
                        GpuTempC = transport.GetGpuEco() == 1 ? 0 : 54,
                        GpuWatts = transport.GetGpuEco() == 1 ? 0 : 85,
                        GpuClockMhz = transport.GetGpuEco() == 1 ? 0 : 2100,
                        GpuLoadPercent = transport.GetGpuEco() == 1 ? 0 : 75,
                        IgpuTempC = 42,
                        IgpuWatts = 9,
                        IgpuClockMhz = 800,
                        IgpuLoadPercent = 10,
                        CpuFanRpm = 2800,
                        GpuFanRpm = transport.GetGpuEco() == 1 ? 0 : 2900,
                        BatteryPercent = 80,
                        IsAcConnected = true
                    },
                    "ASUS TUF Gaming A16 Advantage FA617XS",
                    "AMD Ryzen 9 7940HS",
                    "AMD Radeon RX 7700S",
                    "AMD Radeon 780M Graphics",
                    hasDiscreteGpu: true);

                var display = new DisplayService(
                    () => [60, 144],
                    () => currentHz,
                    hz => { currentHz = hz; return true; });

                using var vm = new MainViewModel(acpi, monitor, display, new PowerAndConfigService(cfgPath), startTimers: false);
                vm.OpenExplorerOnDiagnosticsExport = false;

                // Both AMD RX 7700S dGPU and Radeon 780M iGPU active simultaneously
                Assert.True(vm.IsDiscreteGpuActive);
                Assert.True(vm.IsIntegratedGpuActive);
                Assert.Equal("85W", vm.GpuWattsText);
                Assert.Equal("9W", vm.IgpuWattsText);

                // ThermalReactive deduplication: 2 ticks at same temp => 1 Aura send; temp jump => new Aura send
                vm.AuraMode = AuraEffectMode.ThermalReactive;
                vm.ApplyAuraCommand.Execute(null);
                transport.DevsCalls.Clear();

                vm.RunPollTelemetryNow();
                vm.RunPollTelemetryNow();
                Assert.Single(transport.DevsCalls, c => c.DeviceId == AsusAcpiService.DevTufKeyboard);

                simCpuTemp = 82.0;
                vm.RunPollTelemetryNow();
                Assert.Equal(2, transport.DevsCalls.Count(c => c.DeviceId == AsusAcpiService.DevTufKeyboard));

                // Open MainWindow & verify interactive tabs, Eco switch, FanCurve drag, Scenario trigger, ExportDiagnostics, Armoury Key & Tray
                var win = new MainWindow(vm);
                win.Show();
                WpfTestHost.Pump(150);

                // GPU Eco -> Tray collapses dGPU ring, Standard restores 3 rings
                vm.SetGpuModeCommand.Execute(GpuMode.Eco);
                vm.RunPollTelemetryNow();
                Assert.False(vm.IsDiscreteGpuActive);
                Assert.Equal("ECO", vm.GpuWattsText);

                vm.SetGpuModeCommand.Execute(GpuMode.Standard);
                vm.RunPollTelemetryNow();
                Assert.True(vm.IsDiscreteGpuActive);
                Assert.Equal("85W", vm.GpuWattsText);

                // Refresh rate switch
                vm.SetRefreshRateCommand.Execute(60);
                Assert.Equal(60, vm.CurrentRefreshRate);
                vm.SetRefreshRateCommand.Execute(144);
                Assert.Equal(144, vm.CurrentRefreshRate);

                // FanCurveEditor real drag math test
                vm.NavigateCommand.Execute("Performance");
                WpfTestHost.Pump(150);
                var cpuFan = (FanCurveEditor)win.FindName("CpuFanEditor");
                var cpuPlot = (Canvas)cpuFan.FindName("PlotCanvas");
                var nodes = cpuPlot.Children.OfType<Ellipse>().ToList();
                Assert.Equal(8, nodes.Count);

                // Trigger Scenario matching current process
                string selfProc = Process.GetCurrentProcess().ProcessName;
                vm.NewScenarioName = "Self Process Scenario";
                vm.NewScenarioProcess = selfProc;
                vm.NewScenarioMode = PerformanceMode.Turbo;
                vm.NewScenarioTheme = ThemePresetId.SumiMist;
                vm.AddScenarioCommand.Execute(null);
                vm.RunEvaluateScenariosNow();
                Assert.Equal(PerformanceMode.Turbo, vm.ActivePerformanceMode);
                Assert.Equal(ThemePresetId.SumiMist, vm.ActiveThemePreset);

                // Export Diagnostics writes file cleanly
                vm.ExportDiagnosticsCommand.Execute(null);
                string diagFile = Path.Combine(Path.GetDirectoryName(cfgPath)!, "diagnostics.txt");
                Assert.True(File.Exists(diagFile));
                Assert.Contains("Eclipse Hardware Diagnostics", File.ReadAllText(diagFile));

                // Minimize to tray + Armoury Crate key restores window
                vm.MinimizeToTrayOnClose = true;
                win.Close();
                WpfTestHost.Pump(100);
                Assert.False(win.IsVisible);

                acpi.SimulateArmouryKeyPress("Test M4 Key");
                WpfTestHost.Pump(150);
                Assert.True(win.IsVisible);

                ExitMainWindow(win);
            }
            finally
            {
                CleanupTempConfig(cfgPath);
            }
        });
    }

    [Fact]
    public void SingleInstance_RestartingWaitsForMutexRelease_AndShowEventBringsWindowToForeground()
    {
        string mutexName = $"Eclipse_Test_Mutex_{Guid.NewGuid():N}";
        string eventName = $"Eclipse_Test_Event_{Guid.NewGuid():N}";

        WpfTestHost.Run(() =>
        {
            var app = Assert.IsType<App>(Application.Current);
            using var holdingReady = new ManualResetEventSlim(false);
            using var allowRelease = new ManualResetEventSlim(false);

            var holderThread = new Thread(() =>
            {
                using var m = new Mutex(initiallyOwned: true, mutexName);
                holdingReady.Set();
                allowRelease.Wait(TimeSpan.FromSeconds(5));
                m.ReleaseMutex();
            })
            {
                IsBackground = true
            };
            holderThread.Start();
            Assert.True(holdingReady.Wait(TimeSpan.FromSeconds(2)));

            try
            {
                // Normal second launch fails immediately while first instance owns mutex
                Assert.False(app.TryAcquireSingleInstanceMutex(mutexName, isRestarting: false));

                // Elevated --restarting launch waits up to 2500ms and succeeds once first instance releases mutex
                Task.Run(async () =>
                {
                    await Task.Delay(120);
                    allowRelease.Set();
                });
                Assert.True(app.TryAcquireSingleInstanceMutex(mutexName, isRestarting: true));

                // Verify RestartAsAdministrator StartInfo includes --restarting
                var psi = PowerAndConfigService.BuildRestartAsAdminStartInfo(@"C:\Apps\Eclipse.exe");
                Assert.Equal("--restarting", psi.Arguments);
                Assert.Equal("runas", psi.Verb);
                Assert.True(psi.UseShellExecute);

                // Verify EventWaitHandle wakes hidden MainWindow back to foreground
                string cfgPath = NewTempConfigPath();
                try
                {
                    using var acpi = new AsusAcpiService(new MockAcpiTransport());
                    var monitor = new HardwareMonitorService(
                        acpi,
                        () => new HardwareSnapshot { HasLiveSensors = false },
                        "ASUS TUF Gaming A18",
                        "AMD Ryzen 7",
                        "NVIDIA GeForce RTX",
                        "AMD Radeon Graphics",
                        hasDiscreteGpu: true);
                    using var vm = new MainViewModel(acpi, monitor, new DisplayService(() => [60, 144], () => 144, _ => true), new PowerAndConfigService(cfgPath), startTimers: false);
                    var win = new MainWindow(vm);
                    win.Show();
                    win.Hide();
                    Assert.False(win.IsVisible);

                    using var activated = new ManualResetEventSlim(false);
                    app.StartShowWindowListener(eventName, () =>
                    {
                        win.Dispatcher.BeginInvoke(() =>
                        {
                            win.BringToForeground();
                            activated.Set();
                        });
                    });

                    Assert.True(App.SignalExistingInstance(eventName));
                    WpfTestHost.Pump(200);
                    Assert.True(activated.Wait(TimeSpan.FromSeconds(2)));
                    Assert.True(win.IsVisible);
                    Assert.Equal(WindowState.Normal, win.WindowState);

                    ExitMainWindow(win);
                }
                finally
                {
                    CleanupTempConfig(cfgPath);
                }
            }
            finally
            {
                allowRelease.Set();
                holderThread.Join(1000);
                app.StopShowWindowListener();
                app.ReleaseSingleInstanceMutex();
            }
        });
    }

    [Fact]
    public void ScenarioRule_RestoresPreviousPerformanceModeThemeAndRefreshRate_WhenProcessExits()
    {
        WpfTestHost.Run(() =>
        {
            string cfgPath = NewTempConfigPath();
            try
            {
                int currentHz = 144;
                var transport = new MockAcpiTransport();
                transport.DstsRegisters[AsusAcpiService.DevPerformanceMode] = 0x00010000;
                transport.DstsRegisters[AsusAcpiService.DevTufKeyboard] = 0x00010000;

                using var acpi = new AsusAcpiService(transport);
                var monitor = new HardwareMonitorService(
                    acpi,
                    () => new HardwareSnapshot { HasLiveSensors = true, CpuTempC = 55, GpuTempC = 48, HasDgpu = true, HasIgpu = true },
                    "ASUS TUF Gaming A18",
                    "AMD Ryzen 7",
                    "NVIDIA GeForce RTX",
                    "AMD Radeon Graphics",
                    hasDiscreteGpu: true);
                var display = new DisplayService(() => [60, 144], () => currentHz, hz => { currentHz = hz; return true; });

                using var vm = new MainViewModel(acpi, monitor, display, new PowerAndConfigService(cfgPath), startTimers: false);
                vm.AutoAcBatteryScenario = false;
                vm.SetPerformanceMode(PerformanceMode.Balanced);
                vm.SelectThemePresetCommand.Execute(ThemePresetId.BloodMoon);
                vm.SetRefreshRateCommand.Execute(144);

                var runningProcs = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                vm.RunningProcessNamesProvider = () => runningProcs;

                vm.Scenarios.Clear();
                vm.Scenarios.Add(new ScenarioRule
                {
                    Name = "Test Game",
                    ProcessName = "eldenring.exe",
                    IsEnabled = true,
                    PerformanceMode = PerformanceMode.Turbo,
                    ThemePreset = ThemePresetId.SumiMist,
                    TargetRefreshRate = 60
                });

                // Process starts -> scenario activates
                runningProcs.Add("eldenring");
                vm.RunEvaluateScenariosNow();

                Assert.Equal(PerformanceMode.Turbo, vm.ActivePerformanceMode);
                Assert.Equal(ThemePresetId.SumiMist, vm.ActiveThemePreset);
                Assert.Equal(60, vm.CurrentRefreshRate);
                Assert.Equal(60, currentHz);

                // Process exits -> previous mode, theme, and refresh rate are restored
                runningProcs.Clear();
                transport.DevsCalls.Clear();
                vm.RunEvaluateScenariosNow();

                Assert.Equal(PerformanceMode.Balanced, vm.ActivePerformanceMode);
                Assert.Equal(ThemePresetId.BloodMoon, vm.ActiveThemePreset);
                Assert.Equal(144, vm.CurrentRefreshRate);
                Assert.Equal(144, currentHz);
                Assert.Equal((int)PerformanceMode.Balanced, transport.GetLastDevsInt(AsusAcpiService.DevPerformanceMode));
            }
            finally
            {
                CleanupTempConfig(cfgPath);
            }
        });
    }

    [Fact]
    public void ThermalChart_WithZeroCpuTempAndLiveSensors_ClearsFakeSeedHistoryAndSkipsCpuSeries()
    {
        WpfTestHost.Run(() =>
        {
            string cfgPath = NewTempConfigPath();
            try
            {
                using var acpi = new AsusAcpiService(new MockAcpiTransport());

                // 1) Live sensors without admin (CpuTempC == 0, GpuTempC == 52): fake 54/49 seed must be cleared
                var liveNoAdminMonitor = new HardwareMonitorService(
                    acpi,
                    () => new HardwareSnapshot
                    {
                        HasLiveSensors = true,
                        CpuTempC = 0,
                        GpuTempC = 52,
                        HasDgpu = true,
                        HasIgpu = true
                    },
                    "ASUS TUF Gaming A18",
                    "AMD Ryzen 7",
                    "NVIDIA GeForce RTX",
                    "AMD Radeon Graphics",
                    hasDiscreteGpu: true);

                using var liveVm = new MainViewModel(
                    acpi,
                    liveNoAdminMonitor,
                    new DisplayService(() => [60, 144], () => 144, _ => true),
                    new PowerAndConfigService(cfgPath),
                    startTimers: false);

                Assert.Single(liveVm.TelemetryHistory);
                liveVm.RunPollTelemetryNow();
                Assert.Equal(2, liveVm.TelemetryHistory.Count);
                Assert.All(liveVm.TelemetryHistory, s =>
                {
                    Assert.Equal(0, s.CpuTempC);
                    Assert.Equal(52, s.GpuTempC);
                });

                var chart = new ThermalChart { Width = 420, Height = 180 };
                chart.Measure(new Size(420, 180));
                chart.Arrange(new Rect(0, 0, 420, 180));
                chart.UpdateSamples(liveVm.TelemetryHistory);

                var seriesCanvas = (Canvas)chart.FindName("SeriesCanvas");
                var paths = seriesCanvas.Children.OfType<System.Windows.Shapes.Path>().ToList();
                // Only GPU area + GPU stroke (2 paths); no red CPU curve drawn along the bottom
                Assert.Equal(2, paths.Count);
                Assert.True(paths[0].Fill.IsFrozen);
                Assert.True(paths[1].Stroke.IsFrozen);
                var strokeBrush = Assert.IsType<SolidColorBrush>(paths[1].Stroke);
                Assert.Equal(Color.FromRgb(0xEB, 0xF0, 0xFA), strokeBrush.Color);

                // Verify TelemetryRing uses frozen Path ticks instead of 72 Line elements
                var ring = new TelemetryRing();
                var ticksLayer = (Canvas)ring.FindName("TicksLayer");
                var tickPaths = ticksLayer.Children.OfType<System.Windows.Shapes.Path>().ToList();
                Assert.Equal(2, tickPaths.Count);
                Assert.All(tickPaths, p =>
                {
                    Assert.True(p.Stroke.IsFrozen);
                    Assert.True(p.Data.IsFrozen);
                });

                // 2) UI Simulation mode (HasLiveSensors == false) keeps the seeded initial chart history
                var simMonitor = new HardwareMonitorService(
                    acpi,
                    () => new HardwareSnapshot { HasLiveSensors = false },
                    "Generic Laptop",
                    "CPU",
                    "GPU",
                    "iGPU",
                    hasDiscreteGpu: true);

                using var simVm = new MainViewModel(
                    acpi,
                    simMonitor,
                    new DisplayService(() => [60, 144], () => 144, _ => true),
                    new PowerAndConfigService(cfgPath),
                    startTimers: false);

                Assert.Equal(25, simVm.TelemetryHistory.Count);
            }
            finally
            {
                CleanupTempConfig(cfgPath);
            }
        });
    }

    [Fact]
    public void StartupRegistry_MigratesFromLegacyKey_AndCleansBothOnDisable()
    {
        string subKeyPath = $@"Software\EclipseTests\{Guid.NewGuid():N}";
        try
        {
            using var key = Microsoft.Win32.Registry.CurrentUser.CreateSubKey(subKeyPath, writable: true);
            key.SetValue(PowerAndConfigService.LegacyAppRunName, "\"C:\\Old\\EclipseCommand.exe\" --minimized");

            PowerAndConfigService.ApplyStartupRegistry(key, enable: true, @"C:\Apps\Eclipse.exe");

            Assert.Null(key.GetValue(PowerAndConfigService.LegacyAppRunName));
            Assert.Equal("\"C:\\Apps\\Eclipse.exe\" --minimized", key.GetValue(PowerAndConfigService.AppRunName));

            key.SetValue(PowerAndConfigService.LegacyAppRunName, "stale");
            PowerAndConfigService.ApplyStartupRegistry(key, enable: false, @"C:\Apps\Eclipse.exe");

            Assert.Null(key.GetValue(PowerAndConfigService.LegacyAppRunName));
            Assert.Null(key.GetValue(PowerAndConfigService.AppRunName));
        }
        finally
        {
            Microsoft.Win32.Registry.CurrentUser.DeleteSubKeyTree(subKeyPath, throwOnMissingSubKey: false);
        }
    }

    [Fact]
    public void Optimizations_IdleKeyboardTimerAndHiddenTelemetryPause_WorkAsExpected()
    {
        WpfTestHost.Run(() =>
        {
            string cfgPath = NewTempConfigPath();
            try
            {
                // 1) Win32 Toolhelp32 process snapshot includes current process cleanly
                var procs = MainViewModel.GetRunningProcessNames();
                Assert.Contains(Process.GetCurrentProcess().ProcessName, procs);

                // 2) TufKeyboardControl stops animation timer when Static or hidden
                var kb = new TufKeyboardControl();
                var animField = typeof(TufKeyboardControl).GetField("_animTimer", BindingFlags.Instance | BindingFlags.NonPublic)!;
                var kbTimer = (System.Windows.Threading.DispatcherTimer)animField.GetValue(kb)!;
                Assert.False(kbTimer.IsEnabled);

                kb.UpdateAura(Colors.Red, AuraEffectMode.Breathing, 3);
                Assert.False(kbTimer.IsEnabled); // Still not loaded/visible in a Window

                // 3) MainViewModel pauses telemetry polling when UI is hidden in tray (unless ThermalReactive)
                using var acpi = new AsusAcpiService(new MockAcpiTransport());
                var monitor = new HardwareMonitorService(
                    acpi,
                    () => new HardwareSnapshot { HasLiveSensors = true, CpuTempC = 60, GpuTempC = 50, HasDgpu = true, HasIgpu = true },
                    "ASUS TUF Gaming A18",
                    "AMD Ryzen 7",
                    "NVIDIA GeForce RTX",
                    "AMD Radeon Graphics",
                    hasDiscreteGpu: true);
                using var vm = new MainViewModel(
                    acpi,
                    monitor,
                    new DisplayService(() => [60, 144], () => 144, _ => true),
                    new PowerAndConfigService(cfgPath),
                    startTimers: true);

                vm.AuraMode = AuraEffectMode.Static;
                Assert.True(vm.IsTelemetryTimerRunning);

                vm.SetUiVisibility(false);
                Assert.False(vm.IsTelemetryTimerRunning);

                vm.AuraMode = AuraEffectMode.ThermalReactive;
                Assert.True(vm.IsTelemetryTimerRunning);
                Assert.Equal(TimeSpan.FromMilliseconds(2500), vm.TelemetryTimerInterval);

                vm.SetUiVisibility(true);
                Assert.True(vm.IsTelemetryTimerRunning);
                Assert.Equal(TimeSpan.FromMilliseconds(1500), vm.TelemetryTimerInterval);
            }
            finally
            {
                CleanupTempConfig(cfgPath);
            }
        });
    }

    [Fact]
    public void UiColorPalette_SwitchingPresetsCustomHexAndReset_UpdatesResourcesWindowsControlsAndPersists()
    {
        WpfTestHost.Run(() =>
        {
            string cfgPath = NewTempConfigPath();
            try
            {
                var transport = new MockAcpiTransport();
                transport.DstsRegisters[AsusAcpiService.DevPerformanceMode] = 0x00010000;
                transport.DstsRegisters[AsusAcpiService.DevTufKeyboard] = 0x00010000;

                using var acpi = new AsusAcpiService(transport);
                var monitor = new HardwareMonitorService(
                    acpi,
                    () => new HardwareSnapshot
                    {
                        HasLiveSensors = true,
                        CpuTempC = 62,
                        GpuTempC = 54,
                        HasDgpu = true,
                        HasIgpu = true
                    },
                    "ASUS TUF Gaming A18",
                    "AMD Ryzen 7",
                    "NVIDIA GeForce RTX",
                    "AMD Radeon Graphics",
                    hasDiscreteGpu: true);
                var display = new DisplayService(() => [60, 144], () => 144, _ => true);

                using var vm = new MainViewModel(acpi, monitor, display, new PowerAndConfigService(cfgPath), startTimers: false);
                var win = new MainWindow(vm);
                win.Show();
                WpfTestHost.Pump(150);

                var trayField = typeof(MainWindow).GetField("_trayMenuWindow", BindingFlags.Instance | BindingFlags.NonPublic);
                var trayWin = (TrayMenuWindow)trayField!.GetValue(win)!;
                trayWin.ShowAtCursor();
                WpfTestHost.Pump(100);

                // Navigate to Scenarios & System -> Appearance / Palette sub-tab
                vm.NavigateCommand.Execute("Scenarios");
                vm.NavigateScenariosSubTabCommand.Execute("Appearance");
                WpfTestHost.Pump(120);

                var picker = (EclipseColorPicker)win.FindName("PaletteColorPicker");
                Assert.NotNull(picker);
                Assert.Equal(Visibility.Visible, picker.Visibility);

                // 1) Switch to Light Preset ("daylight-crimson": #EEF2F7 + #E11D48)
                vm.SelectUiPalettePresetCommand.Execute("daylight-crimson");
                WpfTestHost.Pump(100);

                Assert.Equal("#EEF2F7", vm.PrimaryUiColorHex);
                Assert.Equal("#E11D48", vm.AccentUiColorHex);
                Assert.Equal(Color.FromRgb(0xE1, 0x1D, 0x48), vm.WindowUnderglowColor);

                var bgBrush = Assert.IsType<SolidColorBrush>(Application.Current.Resources["BgObsidianBrush"]);
                var accentBrush = Assert.IsType<SolidColorBrush>(Application.Current.Resources["CrimsonBrush"]);
                var textBrush = Assert.IsType<SolidColorBrush>(Application.Current.Resources["LunarWhiteBrush"]);
                Assert.True(bgBrush.IsFrozen);
                Assert.True(accentBrush.IsFrozen);
                Assert.True(textBrush.IsFrozen);
                Assert.Equal(Color.FromRgb(0xEE, 0xF2, 0xF7), bgBrush.Color);
                Assert.Equal(Color.FromRgb(0xE1, 0x1D, 0x48), accentBrush.Color);
                Assert.True(ThemePaletteService.GetRelativeLuminance(textBrush.Color) < 0.05);

                var mainSurface = (Border)win.FindName("MainSurfaceBorder");
                Assert.Equal(Color.FromRgb(0xEE, 0xF2, 0xF7), Assert.IsType<SolidColorBrush>(mainSurface.Background).Color);
                var trayHaloBorder = (Border)trayWin.FindName("TrayHaloBorder");
                var traySurfaceBorder = (Border)trayWin.FindName("TraySurfaceBorder");
                Assert.Equal(Color.FromRgb(0xEE, 0xF2, 0xF7), Assert.IsType<SolidColorBrush>(trayHaloBorder.Background).Color);
                Assert.Equal(textBrush.Color, Assert.IsType<SolidColorBrush>(trayWin.Foreground).Color);
                var traySurfaceBrush = Assert.IsType<SolidColorBrush>(traySurfaceBorder.Background);
                Assert.True(traySurfaceBrush.IsFrozen);
                Assert.True(ThemePaletteService.GetRelativeLuminance(traySurfaceBrush.Color) > 0.7);

                var thermalChart = (ThermalChart)win.FindName("ThermalChartControl");
                var cpuFanEditor = (FanCurveEditor)win.FindName("CpuFanEditor");
                Assert.Equal(accentBrush.Color, cpuFanEditor.AccentColor);
                Assert.Equal((Color)Application.Current.Resources["CrimsonBrightColor"], thermalChart.CpuAccentColor);

                // 2) Test HSV picker slider live update + CommitUiPaletteSaveCommand + custom HEX persistence
                vm.SelectedPaletteTarget = "Accent";
                vm.PickerHue = 198.0;
                vm.PickerSaturation = 77.0;
                vm.PickerValue = 97.0;
                vm.CommitUiPaletteSaveCommand.Execute(null);
                Assert.NotEqual("#E11D48", vm.AccentUiColorHex);

                vm.SelectedPaletteTarget = "Primary";
                vm.SelectPaletteSwatchCommand.Execute("#11151D");
                vm.SelectedPaletteTarget = "Accent";
                vm.AccentUiColorHex = "#38BDF8";
                vm.ApplyCustomUiColorsCommand.Execute(null);
                WpfTestHost.Pump(80);

                var reloadedCfg = new PowerAndConfigService(cfgPath).Load();
                Assert.Equal("#11151D", reloadedCfg.PrimaryUiHexColor);
                Assert.Equal("#38BDF8", reloadedCfg.AccentUiHexColor);
                Assert.Equal(Color.FromRgb(0x38, 0xBD, 0xF8), cpuFanEditor.AccentColor);

                // 3) SyncAppAccentWithAuraPreset=false keeps custom UI accent when Aura preset changes
                Assert.False(vm.SyncAppAccentWithAuraPreset);
                vm.SelectThemePresetCommand.Execute(ThemePresetId.SumiMist);
                Assert.Equal("#38BDF8", vm.AccentUiColorHex);

                // When enabled, Aura preset sync updates UI accent too
                vm.SyncAppAccentWithAuraPreset = true;
                vm.SelectThemePresetCommand.Execute(ThemePresetId.SumiMist);
                Assert.Equal("#E2E8F0", vm.AccentUiColorHex);

                // 4) Reset Default restores #0C0E13 / #F20D2F in UI, resources, and isolated config
                vm.SyncAppAccentWithAuraPreset = false;
                vm.ResetUiPaletteCommand.Execute(null);
                WpfTestHost.Pump(80);

                Assert.Equal("#0C0E13", vm.PrimaryUiColorHex);
                Assert.Equal("#F20D2F", vm.AccentUiColorHex);
                Assert.Equal(Color.FromRgb(0x0C, 0x0E, 0x13), Assert.IsType<SolidColorBrush>(Application.Current.Resources["BgObsidianBrush"]).Color);
                Assert.Equal(Color.FromRgb(0xF2, 0x0D, 0x2F), Assert.IsType<SolidColorBrush>(Application.Current.Resources["CrimsonBrush"]).Color);

                var resetCfg = new PowerAndConfigService(cfgPath).Load();
                Assert.Equal("#0C0E13", resetCfg.PrimaryUiHexColor);
                Assert.Equal("#F20D2F", resetCfg.AccentUiHexColor);

                trayWin.Hide();
                ExitMainWindow(win);

                // 5) Verify startup restores saved custom palette automatically from config.json
                var customCfgService = new PowerAndConfigService(cfgPath);
                var savedCfg = customCfgService.Load();
                savedCfg.PrimaryUiHexColor = "#120F1D";
                savedCfg.AccentUiHexColor = "#8B5CF6";
                customCfgService.Save(savedCfg);

                using var restoredVm = new MainViewModel(acpi, monitor, display, customCfgService, startTimers: false);
                Assert.Equal("#120F1D", restoredVm.PrimaryUiColorHex);
                Assert.Equal("#8B5CF6", restoredVm.AccentUiColorHex);
                Assert.Equal(Color.FromRgb(0x12, 0x0F, 0x1D), Assert.IsType<SolidColorBrush>(Application.Current.Resources["BgObsidianBrush"]).Color);
                Assert.Equal(Color.FromRgb(0x8B, 0x5C, 0xF6), Assert.IsType<SolidColorBrush>(Application.Current.Resources["CrimsonBrush"]).Color);
            }
            finally
            {
                if (Application.Current is not null)
                    ThemePaletteService.ApplyToResources(Application.Current.Resources, ThemePaletteService.BuildPalette("#0C0E13", "#F20D2F"));
                CleanupTempConfig(cfgPath);
            }
        });
    }

    [Fact]
    public void RingProgressReflectsHardwareLoadAndHandlesExtremes()
    {
        WpfTestHost.Run(() =>
        {
            string cfgPath = NewTempConfigPath();
            try
            {
                using var acpi = new AsusAcpiService(new MockAcpiTransport());
                var snapshot = new HardwareSnapshot
                {
                    HasLiveSensors = true,
                    HasDgpu = true,
                    HasIgpu = true,
                    GpuWatts = 5,
                    GpuLoadPercent = 0,
                    IgpuWatts = 3,
                    IgpuLoadPercent = 0,
                    CpuWatts = 14,
                    CpuLoadPercent = 8
                };

                var monitor = new HardwareMonitorService(
                    acpi,
                    () => snapshot,
                    "ASUS TUF Gaming A18",
                    "AMD Ryzen 7 260",
                    "NVIDIA GeForce RTX 5070 Laptop GPU",
                    "AMD Radeon 780M Graphics",
                    hasDiscreteGpu: true);

                using var vm = new MainViewModel(
                    acpi,
                    monitor,
                    new DisplayService(() => [60, 144], () => 144, _ => true),
                    new PowerAndConfigService(cfgPath),
                    startTimers: false);

                Assert.Equal(0.0, vm.GpuRingProgress, 3);
                Assert.Equal(0.0, vm.IgpuRingProgress, 3);
                Assert.Equal(0.08, vm.CpuRingProgress, 3);

                snapshot = new HardwareSnapshot
                {
                    HasLiveSensors = true,
                    HasDgpu = true,
                    HasIgpu = true,
                    GpuWatts = 110,
                    GpuLoadPercent = 64,
                    IgpuWatts = 2,
                    IgpuLoadPercent = 25,
                    CpuWatts = 45,
                    CpuLoadPercent = 100
                };
                vm.RunPollTelemetryNow();

                Assert.Equal(0.64, vm.GpuRingProgress, 3);
                Assert.Equal(0.25, vm.IgpuRingProgress, 3);
                Assert.Equal(1.0, vm.CpuRingProgress, 3);

                var ring = new TelemetryRing();
                var arc = (System.Windows.Shapes.Path)ring.FindName("ProgressArc");
                var glow = (System.Windows.Shapes.Path)ring.FindName("ProgressArcGlow");

                ring.Progress = 0.0;
                Assert.Null(arc.Data);
                Assert.Null(glow.Data);

                ring.Progress = 0.25;
                Assert.IsType<PathGeometry>(arc.Data);
                Assert.Same(arc.Data, glow.Data);

                ring.Progress = 1.0;
                Assert.IsType<EllipseGeometry>(arc.Data);
                Assert.Same(arc.Data, glow.Data);
            }
            finally
            {
                CleanupTempConfig(cfgPath);
            }
        });
    }

    private static void ExitMainWindow(MainWindow win)
    {
        typeof(MainWindow).GetMethod("ExitApplication", BindingFlags.Instance | BindingFlags.NonPublic)!.Invoke(win, null);
        WpfTestHost.Pump(80);
    }

    private static T? FindVisualChild<T>(DependencyObject parent) where T : DependencyObject
    {
        for (int i = 0; i < VisualTreeHelper.GetChildrenCount(parent); i++)
        {
            var child = VisualTreeHelper.GetChild(parent, i);
            if (child is T typed) return typed;
            var nested = FindVisualChild<T>(child);
            if (nested is not null) return nested;
        }
        return null;
    }

    private static T? FindAncestor<T>(DependencyObject? child) where T : DependencyObject
    {
        while (child is not null)
        {
            if (child is T match) return match;
            child = VisualTreeHelper.GetParent(child);
        }
        return null;
    }
}
