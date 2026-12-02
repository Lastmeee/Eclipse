using Avalonia;
using Avalonia.Controls;
using Avalonia.Platform;
using EclipseLinux.Models;
using EclipseLinux.ViewModels;

namespace EclipseLinux;

public partial class MainWindow : Window
{
    private readonly MainViewModel _viewModel;
    private readonly Action _onQuit;
    private bool _isRealExit;

    public MainWindow() : this(() => { }, _ => { })
    {
    }

    public MainWindow(Action onQuit, Action<string> onTrayStatusUpdated)
    {
        InitializeComponent();
        _onQuit = onQuit;

        try
        {
            using var stream = AssetLoader.Open(new Uri("avares://Eclipse/Assets/eclipse.png"));
            Icon = new WindowIcon(stream);
        }
        catch { }

        _viewModel = new MainViewModel();
        DataContext = _viewModel;

        _viewModel.TelemetryHistoryUpdated += samples => ThermalChartControl.UpdateSamples(samples);
        _viewModel.LiveFanTempsUpdated += (cpuTemp, gpuTemp) =>
        {
            CpuFanEditor.SetLiveTemperature(cpuTemp);
            GpuFanEditor.SetLiveTemperature(gpuTemp);
        };
        _viewModel.FanCurvesReloaded += SyncFanCurvesToEditors;
        _viewModel.ThemePaletteUpdated += (primary, accent) =>
        {
            if (Application.Current is App app)
                app.UpdatePalette(primary, accent);
        };
        _viewModel.AuraVisualUpdated += (color, mode, brightness) =>
        {
            TufKeyboardPreview.UpdateAura(color, mode, brightness);
        };
        _viewModel.TrayStatusUpdated += onTrayStatusUpdated;
        _viewModel.RequestQuit += () => _onQuit();

        CpuFanEditor.CurveChanged += () => _viewModel.NotifyFanCurvesEdited();
        GpuFanEditor.CurveChanged += () => _viewModel.NotifyFanCurvesEdited();

        if (Application.Current is App initialApp)
            initialApp.UpdatePalette(_viewModel.PrimarySurfaceColor, _viewModel.AccentColor);

        SyncFanCurvesToEditors();
        _viewModel.RaiseAuraVisualUpdated();

        Closing += OnWindowClosing;
    }

    private void OnWindowClosing(object? sender, WindowClosingEventArgs e)
    {
        if (!_isRealExit && _viewModel.MinimizeToTrayOnClose)
        {
            e.Cancel = true;
            Hide();
            return;
        }

        _viewModel.Dispose();
    }

    public void PrepareRealExit()
    {
        _isRealExit = true;
        _viewModel.Dispose();
        Close();
    }

    public void SetProfileFromTray(PerformanceMode mode)
    {
        _ = _viewModel.SetPerformanceModeCommand.ExecuteAsync(mode);
    }

    private void SyncFanCurvesToEditors()
    {
        CpuFanEditor.SetPoints(_viewModel.CpuFanCurve);
        GpuFanEditor.SetPoints(_viewModel.GpuFanCurve);
    }
}
