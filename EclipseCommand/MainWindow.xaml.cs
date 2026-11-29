using System.ComponentModel;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Input;
using System.Windows.Media;
using EclipseCommand.Models;
using EclipseCommand.ViewModels;
using Forms = System.Windows.Forms;
using MediaColor = System.Windows.Media.Color;

namespace EclipseCommand;

public partial class MainWindow : Window
{
    private readonly MainViewModel _viewModel;
    private Forms.NotifyIcon? _trayIcon;
    private TrayMenuWindow? _trayMenuWindow;
    private Icon? _trayBitmapIcon;
    private bool _isRealExit;

    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool DestroyIcon(IntPtr hIcon);

    [DllImport("kernel32.dll")]
    private static extern IntPtr GetCurrentProcess();

    [DllImport("kernel32.dll", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool SetProcessWorkingSetSize(IntPtr hProcess, IntPtr dwMinimumWorkingSetSize, IntPtr dwMaximumWorkingSetSize);

    public MainWindow() : this(startMinimized: false)
    {
    }

    public MainWindow(bool startMinimized) : this(new MainViewModel(), startMinimized)
    {
    }

    internal MainWindow(MainViewModel viewModel, bool startMinimized = false)
    {
        InitializeComponent();

        _viewModel = viewModel;
        DataContext = _viewModel;

        _viewModel.TelemetryHistoryUpdated += OnTelemetryHistoryUpdated;
        _viewModel.AuraVisualUpdated += OnAuraVisualUpdated;
        _viewModel.LiveFanTempsUpdated += OnLiveFanTempsUpdated;
        _viewModel.FanCurvesReloaded += OnFanCurvesReloaded;
        _viewModel.ArmouryKeyTriggered += OnArmouryKeyTriggered;

        CpuFanEditor.CurveChanged += OnFanCurveEdited;
        GpuFanEditor.CurveChanged += OnFanCurveEdited;
        MidFanEditor.CurveChanged += OnFanCurveEdited;

        Loaded += OnWindowLoaded;
        StateChanged += OnWindowStateChanged;
        IsVisibleChanged += (_, _) => SyncUiVisibility();

        if (System.Windows.Application.Current is not null)
            System.Windows.Application.Current.SessionEnding += OnSessionEnding;

        InitializeTrayIcon();
        SyncInitialVisuals();

        if (startMinimized)
        {
            ShowActivated = false;
            _viewModel.SetUiVisibility(false);
        }
    }

    private void OnWindowLoaded(object sender, RoutedEventArgs e)
    {
        SyncInitialVisuals();
    }

    private void SyncInitialVisuals()
    {
        CpuFanEditor.SetPoints(_viewModel.CpuFanCurve);
        GpuFanEditor.SetPoints(_viewModel.GpuFanCurve);
        MidFanEditor.SetPoints(_viewModel.MidFanCurve);
        ThermalChartControl.UpdateSamples(_viewModel.TelemetryHistory);

        MediaColor initialColor = ParseColor(_viewModel.AuraColorHex, MediaColor.FromRgb(0xF2, 0x0D, 0x2F));
        AuraEffectMode initialMode = _viewModel.AuraMode == AuraEffectMode.ThermalReactive
            ? AuraEffectMode.Static
            : _viewModel.AuraMode;
        KeyboardPreview.UpdateAura(initialColor, initialMode, _viewModel.AuraBrightness);
    }

    private void OnTelemetryHistoryUpdated(IReadOnlyList<TelemetrySample> samples)
    {
        ThermalChartControl.UpdateSamples(samples);
    }

    private void OnAuraVisualUpdated(MediaColor color, AuraEffectMode mode, int brightness)
    {
        KeyboardPreview.UpdateAura(color, mode, brightness);
    }

    private void OnLiveFanTempsUpdated(double cpuTemp, double gpuTemp)
    {
        CpuFanEditor.SetLiveTemperature(cpuTemp);
        GpuFanEditor.SetLiveTemperature(gpuTemp);
        MidFanEditor.SetLiveTemperature(cpuTemp);
    }

    private void OnFanCurvesReloaded()
    {
        CpuFanEditor.SetPoints(_viewModel.CpuFanCurve);
        GpuFanEditor.SetPoints(_viewModel.GpuFanCurve);
        MidFanEditor.SetPoints(_viewModel.MidFanCurve);
    }

    private void OnFanCurveEdited()
    {
        _viewModel.SaveConfig();
    }

    private void OnArmouryKeyTriggered()
    {
        Dispatcher.BeginInvoke(BringToForeground);
    }

    internal void BringToForeground()
    {
        if (!IsVisible || WindowState == WindowState.Minimized)
        {
            RestoreFromTray();
        }

        if (!Topmost)
        {
            Topmost = true;
            Topmost = false;
        }

        Activate();
    }

    private void OnTitleBarMouseLeftButtonDown(object sender, MouseButtonEventArgs e)
    {
        if (e.ClickCount == 2)
        {
            ToggleMaximizeRestore();
            return;
        }

        if (e.ButtonState == MouseButtonState.Pressed)
        {
            DragMove();
        }
    }

    private void OnMinimizeClick(object sender, RoutedEventArgs e)
    {
        WindowState = WindowState.Minimized;
    }

    private void OnMaximizeRestoreClick(object sender, RoutedEventArgs e)
    {
        ToggleMaximizeRestore();
    }

    private void OnCloseClick(object sender, RoutedEventArgs e)
    {
        Close();
    }

    private void OnBatterySliderMouseUp(object sender, MouseButtonEventArgs e)
    {
        Dispatcher.BeginInvoke(() => _viewModel.ApplyBatteryLimitCommand.Execute(null));
    }

    private void OnPaletteSliderMouseUp(object sender, MouseButtonEventArgs e)
    {
        Dispatcher.BeginInvoke(() => _viewModel.CommitUiPaletteSaveCommand.Execute(null));
    }

    private void OnPaletteHexKeyDown(object sender, System.Windows.Input.KeyEventArgs e)
    {
        if (e.Key == Key.Enter)
        {
            _viewModel.ApplyCustomUiColorsCommand.Execute(null);
            e.Handled = true;
        }
    }

    private void OnRestartAsAdminClick(object sender, RoutedEventArgs e)
    {
        // Allow Application.Current.Shutdown() inside RestartAsAdminCommand to exit even if MinimizeToTrayOnClose is enabled.
        _isRealExit = true;
        Dispatcher.BeginInvoke(() =>
        {
            if (!Dispatcher.HasShutdownStarted)
                _isRealExit = false;
        });
    }

    private void ToggleMaximizeRestore()
    {
        WindowState = WindowState == WindowState.Maximized ? WindowState.Normal : WindowState.Maximized;
    }

    private void OnWindowStateChanged(object? sender, EventArgs e)
    {
        if (WindowState == WindowState.Maximized)
        {
            RootShellGrid.Margin = new Thickness(6);
            MainSurfaceBorder.CornerRadius = new CornerRadius(0);
        }
        else
        {
            RootShellGrid.Margin = new Thickness(14);
            MainSurfaceBorder.CornerRadius = new CornerRadius(16);
        }

        SyncUiVisibility();
    }

    private void OnSessionEnding(object? sender, SessionEndingCancelEventArgs e)
    {
        _isRealExit = true;
    }

    protected override void OnClosing(CancelEventArgs e)
    {
        if (!_isRealExit && _viewModel.MinimizeToTrayOnClose)
        {
            e.Cancel = true;
            Hide();
            TrimWorkingSetWhenHidden();
            return;
        }

        base.OnClosing(e);
    }

    private void SyncUiVisibility()
    {
        bool anyVisible = (IsVisible && WindowState != WindowState.Minimized) || (_trayMenuWindow?.IsVisible == true);
        _viewModel.SetUiVisibility(anyVisible);
    }

    private static void TrimWorkingSetWhenHidden()
    {
        try
        {
            GC.Collect(1, GCCollectionMode.Optimized, blocking: false);
            SetProcessWorkingSetSize(GetCurrentProcess(), new IntPtr(-1), new IntPtr(-1));
        }
        catch
        {
            // Ignore working set trim restrictions
        }
    }

    protected override void OnClosed(EventArgs e)
    {
        if (System.Windows.Application.Current is not null)
            System.Windows.Application.Current.SessionEnding -= OnSessionEnding;

        _viewModel.TelemetryHistoryUpdated -= OnTelemetryHistoryUpdated;
        _viewModel.AuraVisualUpdated -= OnAuraVisualUpdated;
        _viewModel.LiveFanTempsUpdated -= OnLiveFanTempsUpdated;
        _viewModel.FanCurvesReloaded -= OnFanCurvesReloaded;
        _viewModel.ArmouryKeyTriggered -= OnArmouryKeyTriggered;

        CpuFanEditor.CurveChanged -= OnFanCurveEdited;
        GpuFanEditor.CurveChanged -= OnFanCurveEdited;
        MidFanEditor.CurveChanged -= OnFanCurveEdited;

        DisposeTrayIcon();
        _viewModel.Dispose();

        base.OnClosed(e);
    }

    private void InitializeTrayIcon()
    {
        _trayBitmapIcon = LoadEclipseIcon() ?? CreateEclipseTrayIcon();
        Icon = LoadWindowImageSource() ?? System.Windows.Interop.Imaging.CreateBitmapSourceFromHIcon(
            _trayBitmapIcon.Handle,
            Int32Rect.Empty,
            System.Windows.Media.Imaging.BitmapSizeOptions.FromEmptyOptions());

        _trayMenuWindow = new TrayMenuWindow(_viewModel, RestoreFromTray, ExitApplication, _ => SyncUiVisibility());

        _trayIcon = new Forms.NotifyIcon
        {
            Text = "Eclipse",
            Icon = _trayBitmapIcon,
            Visible = true
        };
        _trayIcon.MouseUp += (_, e) =>
        {
            if (e.Button == Forms.MouseButtons.Right)
                _trayMenuWindow?.ShowAtCursor();
            else if (e.Button == Forms.MouseButtons.Left)
                RestoreFromTray();
        };
    }

    private void RestoreFromTray()
    {
        ShowActivated = true;
        Show();
        if (WindowState == WindowState.Minimized)
            WindowState = WindowState.Normal;
        Activate();
    }

    private void ExitApplication()
    {
        _isRealExit = true;
        Close();
    }

    private void DisposeTrayIcon()
    {
        if (_trayMenuWindow is not null)
        {
            _trayMenuWindow.Close();
            _trayMenuWindow = null;
        }

        if (_trayIcon is not null)
        {
            _trayIcon.Visible = false;
            _trayIcon.Dispose();
            _trayIcon = null;
        }

        _trayBitmapIcon?.Dispose();
        _trayBitmapIcon = null;
    }

    private static Icon? LoadEclipseIcon()
    {
        try
        {
            var info = System.Windows.Application.GetResourceStream(new Uri("pack://application:,,,/app.ico"));
            if (info is null) return null;
            using var stream = info.Stream;
            return new Icon(stream, new System.Drawing.Size(32, 32));
        }
        catch
        {
            return null;
        }
    }

    private static ImageSource? LoadWindowImageSource()
    {
        try
        {
            var info = System.Windows.Application.GetResourceStream(new Uri("pack://application:,,,/app.ico"));
            if (info is null) return null;
            using var stream = info.Stream;
            var decoder = new System.Windows.Media.Imaging.IconBitmapDecoder(
                stream,
                System.Windows.Media.Imaging.BitmapCreateOptions.PreservePixelFormat,
                System.Windows.Media.Imaging.BitmapCacheOption.OnLoad);
            return decoder.Frames.OrderByDescending(f => f.PixelWidth).FirstOrDefault();
        }
        catch
        {
            return null;
        }
    }

    private static Icon CreateEclipseTrayIcon()
    {
        using var bmp = new Bitmap(32, 32);
        using var g = Graphics.FromImage(bmp);
        g.SmoothingMode = SmoothingMode.AntiAlias;
        g.Clear(System.Drawing.Color.Transparent);

        using var bgBrush = new SolidBrush(System.Drawing.Color.FromArgb(14, 17, 24));
        g.FillEllipse(bgBrush, 1, 1, 30, 30);

        using var ringPen = new System.Drawing.Pen(System.Drawing.Color.FromArgb(242, 13, 47), 2.8f);
        g.DrawEllipse(ringPen, 3, 3, 26, 26);

        using var moonBrush = new SolidBrush(System.Drawing.Color.FromArgb(238, 242, 249));
        g.FillEllipse(moonBrush, 8, 8, 16, 16);

        using var eclipseShadow = new SolidBrush(System.Drawing.Color.FromArgb(14, 17, 24));
        g.FillEllipse(eclipseShadow, 12, 7, 13, 13);

        IntPtr hIcon = bmp.GetHicon();
        try
        {
            using var temp = System.Drawing.Icon.FromHandle(hIcon);
            return (Icon)temp.Clone();
        }
        finally
        {
            DestroyIcon(hIcon);
        }
    }

    private static MediaColor ParseColor(string hex, MediaColor fallback)
    {
        try
        {
            if (System.Windows.Media.ColorConverter.ConvertFromString(hex) is MediaColor c)
                return c;
        }
        catch
        {
            // Fall back to default accent
        }

        return fallback;
    }
}
