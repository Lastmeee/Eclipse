using Avalonia;
using EclipseLinux.Services;

namespace EclipseLinux;

internal static class Program
{
    [STAThread]
    public static int Main(string[] args)
    {
        if (args.Contains("--diagnostics", StringComparer.OrdinalIgnoreCase))
        {
            return RunDiagnosticsAsync().GetAwaiter().GetResult();
        }

        using var singleInstance = new SingleInstanceService();
        if (!singleInstance.TryStartServer(() => App.RaiseMainWindowFromExternal()))
        {
            return 0;
        }

        BuildAvaloniaApp().StartWithClassicDesktopLifetime(args);
        return 0;
    }

    public static AppBuilder BuildAvaloniaApp() =>
        AppBuilder.Configure<App>()
            .UsePlatformDetect()
            .WithInterFont()
            .LogToTrace();

    private static async Task<int> RunDiagnosticsAsync()
    {
        var asus = new LinuxAsusService();
        var monitor = new LinuxHardwareMonitorService();
        var display = new LinuxDisplayService();

        var state = await asus.ProbeCapabilitiesAsync();
        var disp = await display.ProbeAsync();
        _ = await monitor.SampleAsync(skipDgpu: state.IsDgpuDisabled);
        await Task.Delay(300);
        var snap = await monitor.SampleAsync(skipDgpu: state.IsDgpuDisabled);

        Console.WriteLine("=== Eclipse Linux Diagnostics ===");
        Console.WriteLine($"Model: {state.ModelName} ({state.BoardName})");
        Console.WriteLine($"asusd: connected={state.IsConnected}, summary={state.Summary}");
        Console.WriteLine($"Profile: active={state.ActiveProfile}, AC={state.AcProfile}, Battery={state.BatteryProfile}");
        Console.WriteLine($"BatteryLimit: {state.BatteryLimit}% | KeyboardBrightness: {state.KeyboardBrightness}/3");
        Console.WriteLine($"Capabilities: Eco={state.SupportsEco} (disabled={state.IsDgpuDisabled}), Mux={state.SupportsMux} (ultimate={state.IsMuxUltimate}), Overdrive={state.SupportsPanelOverdrive} (on={state.PanelOverdriveEnabled})");
        Console.WriteLine($"FanCurves: CPU={state.CpuCurve.Count}pts (enabled={state.CpuCurveEnabled}), GPU={state.GpuCurve.Count}pts (enabled={state.GpuCurveEnabled})");
        Console.WriteLine($"CPU: {snap.CpuName} | {snap.CpuTempC:F1}°C | {snap.CpuLoadPercent:F1}% | {snap.CpuClockGhz:F2} GHz");
        Console.WriteLine($"dGPU: {snap.GpuName} | hasDgpu={snap.HasDgpu} | {snap.GpuTempC:F1}°C | {snap.GpuWatts:F1} W | {snap.VramUsedGb:F2}/{snap.VramTotalGb:F2} GB");
        Console.WriteLine($"iGPU: hasIgpu={snap.HasIgpu} | {snap.IgpuTempC:F1}°C | {snap.IgpuWatts:F1} W | {snap.IgpuClockMhz:F0} MHz");
        Console.WriteLine($"Fans: CPU={snap.CpuFanRpm} RPM, GPU={snap.GpuFanRpm} RPM");
        Console.WriteLine($"RAM: {snap.RamUsedGb:F1}/{snap.RamTotalGb:F1} GB | SSD: {snap.SsdTempC:F1}°C | Battery: {snap.BatteryPercent}% (AC={snap.IsAcConnected})");
        Console.WriteLine($"Display: {disp.OutputName} {disp.Width}x{disp.Height} @ {disp.CurrentHz}Hz (available: {string.Join(",", disp.AvailableRates)})");
        return 0;
    }
}
