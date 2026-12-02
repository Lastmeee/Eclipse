using Avalonia;
using Avalonia.Controls;
using Avalonia.Controls.ApplicationLifetimes;
using Avalonia.Markup.Xaml;
using Avalonia.Media;
using Avalonia.Platform;
using Avalonia.Threading;
using EclipseLinux.Models;

namespace EclipseLinux;

public partial class App : Application
{
    private TrayIcon? _trayIcon;
    private NativeMenuItem? _trayStatusItem;
    private MainWindow? _mainWindow;

    public override void Initialize()
    {
        AvaloniaXamlLoader.Load(this);
    }

    public override void OnFrameworkInitializationCompleted()
    {
        if (ApplicationLifetime is IClassicDesktopStyleApplicationLifetime desktop)
        {
            desktop.ShutdownMode = ShutdownMode.OnExplicitShutdown;

            bool startMinimized = desktop.Args?.Any(a =>
                string.Equals(a, "--minimized", StringComparison.OrdinalIgnoreCase)) ?? false;

            _mainWindow = new MainWindow(OnRequestQuit, status =>
            {
                if (_trayStatusItem is not null)
                    _trayStatusItem.Header = status;
                if (_trayIcon is not null)
                    _trayIcon.ToolTipText = $"Eclipse — {status}";
            });

            desktop.MainWindow = _mainWindow;
            SetupTrayIcon();

            if (!startMinimized)
                _mainWindow.Show();
        }

        base.OnFrameworkInitializationCompleted();
    }

    public static void RaiseMainWindowFromExternal()
    {
        Dispatcher.UIThread.Post(() =>
        {
            if (Current is App app)
                app.ShowMainWindow();
        });
    }

    private void ShowMainWindow()
    {
        if (_mainWindow is null) return;
        if (!_mainWindow.IsVisible)
            _mainWindow.Show();
        if (_mainWindow.WindowState == WindowState.Minimized)
            _mainWindow.WindowState = WindowState.Normal;
        _mainWindow.Activate();
    }

    private void ToggleMainWindow()
    {
        if (_mainWindow is null) return;
        if (_mainWindow.IsVisible && _mainWindow.WindowState != WindowState.Minimized)
        {
            _mainWindow.Hide();
        }
        else
        {
            ShowMainWindow();
        }
    }

    private void SetupTrayIcon()
    {
        try
        {
            using var stream = AssetLoader.Open(new Uri("avares://Eclipse/Assets/eclipse.png"));
            var icon = new WindowIcon(stream);

            _trayStatusItem = new NativeMenuItem("Eclipse • Initializing...") { IsEnabled = false };

            var showItem = new NativeMenuItem("Show / Hide Eclipse");
            showItem.Click += (_, _) => ToggleMainWindow();

            var silentItem = new NativeMenuItem("Profile: Silent");
            silentItem.Click += (_, _) => _mainWindow?.SetProfileFromTray(PerformanceMode.Silent);

            var balancedItem = new NativeMenuItem("Profile: Balanced");
            balancedItem.Click += (_, _) => _mainWindow?.SetProfileFromTray(PerformanceMode.Balanced);

            var turboItem = new NativeMenuItem("Profile: Turbo");
            turboItem.Click += (_, _) => _mainWindow?.SetProfileFromTray(PerformanceMode.Turbo);

            var quitItem = new NativeMenuItem("Quit Eclipse");
            quitItem.Click += (_, _) => OnRequestQuit();

            var menu = new NativeMenu();
            menu.Items.Add(_trayStatusItem);
            menu.Items.Add(showItem);
            menu.Items.Add(new NativeMenuItemSeparator());
            menu.Items.Add(silentItem);
            menu.Items.Add(balancedItem);
            menu.Items.Add(turboItem);
            menu.Items.Add(new NativeMenuItemSeparator());
            menu.Items.Add(quitItem);

            _trayIcon = new TrayIcon
            {
                Icon = icon,
                ToolTipText = "Eclipse — ASUS Hardware Control",
                Menu = menu,
                IsVisible = true
            };
            _trayIcon.Clicked += (_, _) => ToggleMainWindow();

            TrayIcon.SetIcons(this, [_trayIcon]);
        }
        catch
        {
            // Continue gracefully if tray host is unavailable
        }
    }

    private void OnRequestQuit()
    {
        if (_trayIcon is not null)
        {
            _trayIcon.IsVisible = false;
            _trayIcon.Dispose();
            _trayIcon = null;
        }

        _mainWindow?.PrepareRealExit();
        if (ApplicationLifetime is IClassicDesktopStyleApplicationLifetime desktop)
            desktop.Shutdown();
    }

    public void UpdatePalette(Color primarySurface, Color accent)
    {
        Color card = ShiftBrightness(primarySurface, 6);
        Color elevated = ShiftBrightness(primarySurface, 12);
        Color inset = ShiftBrightness(primarySurface, 4);
        Color control = ShiftBrightness(primarySurface, 14);
        Color controlHover = ShiftBrightness(primarySurface, 24);
        Color border = ShiftBrightness(primarySurface, 28);

        Resources["BgObsidianBrush"] = new SolidColorBrush(primarySurface);
        Resources["BgCardBrush"] = new SolidColorBrush(card);
        Resources["BgCardElevatedBrush"] = new SolidColorBrush(elevated);
        Resources["BgInsetBrush"] = new SolidColorBrush(inset);
        Resources["BgControlBrush"] = new SolidColorBrush(control);
        Resources["BgControlHoverBrush"] = new SolidColorBrush(controlHover);
        Resources["BorderSubtleBrush"] = new SolidColorBrush(border);

        Resources["AccentBrush"] = new SolidColorBrush(accent);
        Resources["AccentSoftBrush"] = new SolidColorBrush(Color.FromArgb(0x4A, accent.R, accent.G, accent.B));
        Resources["AccentBorderBrush"] = new SolidColorBrush(accent);
    }

    private static Color ShiftBrightness(Color c, int delta) => Color.FromRgb(
        (byte)Math.Clamp(c.R + delta, 0, 255),
        (byte)Math.Clamp(c.G + delta, 0, 255),
        (byte)Math.Clamp(c.B + delta, 0, 255));
}
