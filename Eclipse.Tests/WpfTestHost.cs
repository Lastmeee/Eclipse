using System.Windows;
using System.Windows.Threading;
using EclipseCommand;

namespace Eclipse.Tests;

internal static class WpfTestHost
{
    private static readonly Dispatcher Dispatcher;

    static WpfTestHost()
    {
        using var ready = new ManualResetEventSlim(false);
        Dispatcher? createdDispatcher = null;

        var uiThread = new Thread(() =>
        {
            var app = Application.Current as App ?? new App();
            if (Application.Current is null || app.Resources.MergedDictionaries.Count == 0)
            {
                app.InitializeComponent();
            }
            app.ShutdownMode = ShutdownMode.OnExplicitShutdown;
            createdDispatcher = Dispatcher.CurrentDispatcher;
            ready.Set();
            Dispatcher.Run();
        });

        uiThread.SetApartmentState(ApartmentState.STA);
        uiThread.IsBackground = true;
        uiThread.Start();
        ready.Wait();

        Dispatcher = createdDispatcher ?? throw new InvalidOperationException("Failed to start WPF test dispatcher.");
    }

    public static void Run(Action action)
    {
        Exception? caught = null;
        Dispatcher.Invoke(() =>
        {
            try
            {
                action();
            }
            catch (Exception ex)
            {
                caught = ex;
            }
        });

        if (caught is not null)
            System.Runtime.ExceptionServices.ExceptionDispatchInfo.Capture(caught).Throw();
    }

    public static void Pump(int ms = 120)
    {
        var frame = new DispatcherFrame();
        var timer = new DispatcherTimer(DispatcherPriority.Background, Dispatcher)
        {
            Interval = TimeSpan.FromMilliseconds(ms)
        };
        timer.Tick += (_, _) =>
        {
            timer.Stop();
            frame.Continue = false;
        };
        timer.Start();
        Dispatcher.PushFrame(frame);
    }
}
