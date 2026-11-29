using System.Windows;

namespace EclipseCommand;

public partial class App : System.Windows.Application
{
    internal const string SingleInstanceMutexName = "Eclipse_SingleInstance_Mutex";
    internal const string ShowWindowEventName = "Eclipse_ShowWindow_Event";
    internal const int RestartMutexWaitMs = 2500;

    private Mutex? _singleInstanceMutex;
    private bool _ownsMutex;
    private EventWaitHandle? _showWindowEvent;
    private ManualResetEventSlim? _listenerStopSignal;
    private Thread? _showWindowListenerThread;

    protected override void OnStartup(StartupEventArgs e)
    {
        bool isRestarting = e.Args.Any(arg =>
            string.Equals(arg, "--restarting", StringComparison.OrdinalIgnoreCase));

        if (!TryAcquireSingleInstanceMutex(SingleInstanceMutexName, isRestarting))
        {
            SignalExistingInstance(ShowWindowEventName);
            Shutdown();
            return;
        }

        StartShowWindowListener(ShowWindowEventName);

        base.OnStartup(e);

        bool startMinimized = e.Args.Any(arg =>
            string.Equals(arg, "--minimized", StringComparison.OrdinalIgnoreCase));

        var mainWindow = new MainWindow(startMinimized);
        MainWindow = mainWindow;
        if (!startMinimized)
        {
            mainWindow.Show();
        }
    }

    internal bool TryAcquireSingleInstanceMutex(string mutexName, bool isRestarting)
    {
        ReleaseSingleInstanceMutex();

        try
        {
            var mutex = new Mutex(initiallyOwned: false, name: mutexName);
            bool acquired;
            try
            {
                acquired = mutex.WaitOne(isRestarting ? RestartMutexWaitMs : 0, exitContext: false);
            }
            catch (AbandonedMutexException)
            {
                acquired = true;
            }

            if (!acquired)
            {
                mutex.Dispose();
                return false;
            }

            _singleInstanceMutex = mutex;
            _ownsMutex = true;
            return true;
        }
        catch (UnauthorizedAccessException)
        {
            return false;
        }
    }

    internal void TryReacquireSingleInstanceMutex()
    {
        TryAcquireSingleInstanceMutex(SingleInstanceMutexName, isRestarting: false);
    }

    internal void ReleaseSingleInstanceMutex()
    {
        if (_ownsMutex && _singleInstanceMutex is not null)
        {
            try
            {
                _singleInstanceMutex.ReleaseMutex();
            }
            catch (ApplicationException)
            {
                // Ignore if already released or called off owning thread during shutdown
            }

            _ownsMutex = false;
        }

        _singleInstanceMutex?.Dispose();
        _singleInstanceMutex = null;
    }

    internal static bool SignalExistingInstance(string eventName)
    {
        try
        {
            using var showEvent = EventWaitHandle.OpenExisting(eventName);
            return showEvent.Set();
        }
        catch
        {
            return false;
        }
    }

    internal void StartShowWindowListener(string eventName, Action? onSignal = null)
    {
        StopShowWindowListener();

        try
        {
            _showWindowEvent = new EventWaitHandle(false, EventResetMode.AutoReset, eventName);
            _listenerStopSignal = new ManualResetEventSlim(false);
            var handles = new WaitHandle[] { _showWindowEvent, _listenerStopSignal.WaitHandle };

            _showWindowListenerThread = new Thread(() =>
            {
                while (true)
                {
                    int index;
                    try
                    {
                        index = WaitHandle.WaitAny(handles);
                    }
                    catch (ObjectDisposedException)
                    {
                        break;
                    }

                    if (index != 0)
                        break;

                    if (onSignal is not null)
                    {
                        onSignal();
                    }
                    else
                    {
                        Dispatcher.BeginInvoke(() => (MainWindow as MainWindow)?.BringToForeground());
                    }
                }
            })
            {
                IsBackground = true,
                Name = "Eclipse.SingleInstanceSignalListener"
            };
            _showWindowListenerThread.Start();
        }
        catch
        {
            StopShowWindowListener();
        }
    }

    internal void StopShowWindowListener()
    {
        _listenerStopSignal?.Set();
        if (_showWindowListenerThread is { IsAlive: true } thread && thread != Thread.CurrentThread)
        {
            thread.Join(500);
        }

        _showWindowListenerThread = null;

        _showWindowEvent?.Dispose();
        _showWindowEvent = null;

        _listenerStopSignal?.Dispose();
        _listenerStopSignal = null;
    }

    protected override void OnExit(ExitEventArgs e)
    {
        StopShowWindowListener();
        ReleaseSingleInstanceMutex();
        base.OnExit(e);
    }
}
