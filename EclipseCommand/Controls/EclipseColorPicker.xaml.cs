using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using EclipseCommand.Services;

namespace EclipseCommand.Controls;

public partial class EclipseColorPicker : UserControl
{
    public static readonly DependencyProperty HueProperty =
        DependencyProperty.Register(nameof(Hue), typeof(double), typeof(EclipseColorPicker),
            new FrameworkPropertyMetadata(0.0, FrameworkPropertyMetadataOptions.BindsTwoWayByDefault,
                (d, _) => ((EclipseColorPicker)d).OnHsvChanged()));

    public static readonly DependencyProperty SaturationProperty =
        DependencyProperty.Register(nameof(Saturation), typeof(double), typeof(EclipseColorPicker),
            new FrameworkPropertyMetadata(100.0, FrameworkPropertyMetadataOptions.BindsTwoWayByDefault,
                (d, _) => ((EclipseColorPicker)d).OnHsvChanged()));

    public static readonly DependencyProperty ValueProperty =
        DependencyProperty.Register(nameof(Value), typeof(double), typeof(EclipseColorPicker),
            new FrameworkPropertyMetadata(100.0, FrameworkPropertyMetadataOptions.BindsTwoWayByDefault,
                (d, _) => ((EclipseColorPicker)d).OnHsvChanged()));

    public static readonly DependencyProperty DragCompletedCommandProperty =
        DependencyProperty.Register(nameof(DragCompletedCommand), typeof(ICommand), typeof(EclipseColorPicker),
            new PropertyMetadata(null));

    public double Hue
    {
        get => (double)GetValue(HueProperty);
        set => SetValue(HueProperty, value);
    }

    public double Saturation
    {
        get => (double)GetValue(SaturationProperty);
        set => SetValue(SaturationProperty, value);
    }

    public double Value
    {
        get => (double)GetValue(ValueProperty);
        set => SetValue(ValueProperty, value);
    }

    public ICommand? DragCompletedCommand
    {
        get => (ICommand?)GetValue(DragCompletedCommandProperty);
        set => SetValue(DragCompletedCommandProperty, value);
    }

    private bool _isDraggingSv;
    private bool _isDraggingHue;

    public EclipseColorPicker()
    {
        InitializeComponent();
        Loaded += (_, _) => UpdateVisualPositions();
    }

    private void OnHsvChanged()
    {
        SvHueBrush.Color = ThemePaletteService.HsvToColor(Hue, 1.0, 1.0);
        UpdateVisualPositions();
    }

    private void OnSvSizeChanged(object sender, SizeChangedEventArgs e) => UpdateVisualPositions();
    private void OnHueSizeChanged(object sender, SizeChangedEventArgs e) => UpdateVisualPositions();

    private void UpdateVisualPositions()
    {
        double svW = SvSurfaceBorder.ActualWidth;
        double svH = SvSurfaceBorder.ActualHeight;
        if (svW > 2 && svH > 2)
        {
            double x = Math.Clamp(Saturation / 100.0, 0.0, 1.0) * svW - (SvReticle.Width / 2.0);
            double y = (1.0 - Math.Clamp(Value / 100.0, 0.0, 1.0)) * svH - (SvReticle.Height / 2.0);
            Canvas.SetLeft(SvReticle, x);
            Canvas.SetTop(SvReticle, y);
        }

        double hueW = HueBarBorder.ActualWidth;
        if (hueW > 2)
        {
            double hx = Math.Clamp(Hue / 360.0, 0.0, 1.0) * (hueW - HueThumb.Width);
            Canvas.SetLeft(HueThumb, hx);
            Canvas.SetTop(HueThumb, 0);
        }
    }

    private void OnSvMouseLeftButtonDown(object sender, MouseButtonEventArgs e)
    {
        _isDraggingSv = true;
        SvSurfaceBorder.CaptureMouse();
        UpdateSvFromPoint(e.GetPosition(SvSurfaceBorder));
        e.Handled = true;
    }

    private void OnSvMouseMove(object sender, MouseEventArgs e)
    {
        if (!_isDraggingSv) return;
        UpdateSvFromPoint(e.GetPosition(SvSurfaceBorder));
    }

    private void OnSvMouseLeftButtonUp(object sender, MouseButtonEventArgs e)
    {
        if (!_isDraggingSv) return;
        _isDraggingSv = false;
        SvSurfaceBorder.ReleaseMouseCapture();
        UpdateSvFromPoint(e.GetPosition(SvSurfaceBorder));
        NotifyDragCompleted();
        e.Handled = true;
    }

    private void OnHueMouseLeftButtonDown(object sender, MouseButtonEventArgs e)
    {
        _isDraggingHue = true;
        HueBarBorder.CaptureMouse();
        UpdateHueFromPoint(e.GetPosition(HueBarBorder));
        e.Handled = true;
    }

    private void OnHueMouseMove(object sender, MouseEventArgs e)
    {
        if (!_isDraggingHue) return;
        UpdateHueFromPoint(e.GetPosition(HueBarBorder));
    }

    private void OnHueMouseLeftButtonUp(object sender, MouseButtonEventArgs e)
    {
        if (!_isDraggingHue) return;
        _isDraggingHue = false;
        HueBarBorder.ReleaseMouseCapture();
        UpdateHueFromPoint(e.GetPosition(HueBarBorder));
        NotifyDragCompleted();
        e.Handled = true;
    }

    private void UpdateSvFromPoint(Point point)
    {
        double w = Math.Max(1.0, SvSurfaceBorder.ActualWidth);
        double h = Math.Max(1.0, SvSurfaceBorder.ActualHeight);
        double sat = Math.Clamp(point.X / w, 0.0, 1.0) * 100.0;
        double val = Math.Clamp(1.0 - (point.Y / h), 0.0, 1.0) * 100.0;

        SetCurrentValue(SaturationProperty, Math.Round(sat, 1));
        SetCurrentValue(ValueProperty, Math.Round(val, 1));
    }

    private void UpdateHueFromPoint(Point point)
    {
        double w = Math.Max(1.0, HueBarBorder.ActualWidth);
        double hue = Math.Clamp(point.X / w, 0.0, 1.0) * 360.0;
        if (hue >= 360.0) hue = 359.9;
        SetCurrentValue(HueProperty, Math.Round(hue, 1));
    }

    private void NotifyDragCompleted()
    {
        if (DragCompletedCommand?.CanExecute(null) == true)
            DragCompletedCommand.Execute(null);
    }
}
