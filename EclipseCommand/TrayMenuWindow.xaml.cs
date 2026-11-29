using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Input;
using System.Windows.Interop;
using EclipseCommand.ViewModels;
using Forms = System.Windows.Forms;

namespace EclipseCommand;

public partial class TrayMenuWindow : Window
{
    private readonly Action _openAction;
    private readonly Action _exitAction;

    [DllImport("user32.dll")]
    private static extern bool SetForegroundWindow(IntPtr hWnd);

    public TrayMenuWindow(MainViewModel viewModel, Action openAction, Action exitAction, Action<bool>? visibilityChanged = null)
    {
        InitializeComponent();
        DataContext = viewModel;
        _openAction = openAction;
        _exitAction = exitAction;

        if (visibilityChanged is not null)
            IsVisibleChanged += (_, _) => visibilityChanged(IsVisible);

        Deactivated += (_, _) => Hide();
        PreviewKeyDown += (_, e) =>
        {
            if (e.Key == Key.Escape)
            {
                Hide();
                e.Handled = true;
            }
        };
    }

    public void ShowAtCursor()
    {
        // Force initial measurement so ActualWidth/ActualHeight are accurate on first show
        if (!IsLoaded)
        {
            Opacity = 0;
            Show();
            UpdateLayout();
            Hide();
            Opacity = 1;
        }

        var cursorPx = Forms.Cursor.Position;
        var workAreaPx = Forms.Screen.FromPoint(cursorPx).WorkingArea;

        var source = PresentationSource.FromVisual(this);
        var transform = source?.CompositionTarget?.TransformFromDevice ?? System.Windows.Media.Matrix.Identity;

        var cursorDip = transform.Transform(new System.Windows.Point(cursorPx.X, cursorPx.Y));
        var areaTopLeft = transform.Transform(new System.Windows.Point(workAreaPx.Left, workAreaPx.Top));
        var areaBottomRight = transform.Transform(new System.Windows.Point(workAreaPx.Right, workAreaPx.Bottom));

        double w = ActualWidth > 0 ? ActualWidth : 310;
        double h = ActualHeight > 0 ? ActualHeight : 330;

        double left = cursorDip.X - w + 24;
        double top = cursorDip.Y - h - 6;

        if (left + w > areaBottomRight.X - 6) left = areaBottomRight.X - w - 6;
        if (left < areaTopLeft.X + 6) left = areaTopLeft.X + 6;
        if (top < areaTopLeft.Y + 6) top = cursorDip.Y + 12;
        if (top + h > areaBottomRight.Y - 6) top = areaBottomRight.Y - h - 6;

        Left = left;
        Top = top;

        Show();
        Activate();

        var hwnd = new WindowInteropHelper(this).Handle;
        if (hwnd != IntPtr.Zero)
            SetForegroundWindow(hwnd);
    }

    private void OnOpenClick(object sender, RoutedEventArgs e)
    {
        Hide();
        _openAction();
    }

    private void OnExitClick(object sender, RoutedEventArgs e)
    {
        Hide();
        _exitAction();
    }
}
