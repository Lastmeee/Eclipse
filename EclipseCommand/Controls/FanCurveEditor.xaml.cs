using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Effects;
using System.Windows.Shapes;
using EclipseCommand.Models;

namespace EclipseCommand.Controls;

public partial class FanCurveEditor : UserControl
{
    private static readonly SolidColorBrush DefaultHorizontalGridBrush = CreateFrozenBrush(Color.FromArgb(24, 210, 220, 240));
    private static readonly SolidColorBrush DefaultVerticalGridBrush = CreateFrozenBrush(Color.FromArgb(18, 210, 220, 240));
    private static readonly SolidColorBrush DefaultAxisLabelBrush = CreateFrozenBrush(Color.FromRgb(0x76, 0x80, 0x94));
    private static readonly SolidColorBrush DefaultLiveTempBrush = CreateFrozenBrush(Color.FromArgb(130, 240, 244, 252));
    private static readonly SolidColorBrush DefaultNodeFillBrush = CreateFrozenBrush(Color.FromRgb(0xF1, 0xF5, 0xF9));
    private static readonly DoubleCollection LiveDashArray = CreateFrozenDashArray();

    public static readonly DependencyProperty AccentColorProperty =
        DependencyProperty.Register(nameof(AccentColor), typeof(Color), typeof(FanCurveEditor),
            new PropertyMetadata(Color.FromRgb(0xF2, 0x0D, 0x2F), (d, _) => ((FanCurveEditor)d).OnThemePropertyChanged()));

    public static readonly DependencyProperty GridHorizontalBrushProperty =
        DependencyProperty.Register(nameof(GridHorizontalBrush), typeof(Brush), typeof(FanCurveEditor),
            new PropertyMetadata(DefaultHorizontalGridBrush, (d, _) => ((FanCurveEditor)d).OnThemePropertyChanged()));

    public static readonly DependencyProperty GridVerticalBrushProperty =
        DependencyProperty.Register(nameof(GridVerticalBrush), typeof(Brush), typeof(FanCurveEditor),
            new PropertyMetadata(DefaultVerticalGridBrush, (d, _) => ((FanCurveEditor)d).OnThemePropertyChanged()));

    public static readonly DependencyProperty AxisLabelBrushProperty =
        DependencyProperty.Register(nameof(AxisLabelBrush), typeof(Brush), typeof(FanCurveEditor),
            new PropertyMetadata(DefaultAxisLabelBrush, (d, _) => ((FanCurveEditor)d).OnThemePropertyChanged()));

    public static readonly DependencyProperty LiveTempBrushProperty =
        DependencyProperty.Register(nameof(LiveTempBrush), typeof(Brush), typeof(FanCurveEditor),
            new PropertyMetadata(DefaultLiveTempBrush, (d, _) => ((FanCurveEditor)d).OnThemePropertyChanged()));

    public static readonly DependencyProperty NodeFillBrushProperty =
        DependencyProperty.Register(nameof(NodeFillBrush), typeof(Brush), typeof(FanCurveEditor),
            new PropertyMetadata(DefaultNodeFillBrush, (d, _) => ((FanCurveEditor)d).OnThemePropertyChanged()));

    public Color AccentColor
    {
        get => (Color)GetValue(AccentColorProperty);
        set => SetValue(AccentColorProperty, value);
    }

    public Brush GridHorizontalBrush
    {
        get => (Brush)GetValue(GridHorizontalBrushProperty);
        set => SetValue(GridHorizontalBrushProperty, value);
    }

    public Brush GridVerticalBrush
    {
        get => (Brush)GetValue(GridVerticalBrushProperty);
        set => SetValue(GridVerticalBrushProperty, value);
    }

    public Brush AxisLabelBrush
    {
        get => (Brush)GetValue(AxisLabelBrushProperty);
        set => SetValue(AxisLabelBrushProperty, value);
    }

    public Brush LiveTempBrush
    {
        get => (Brush)GetValue(LiveTempBrushProperty);
        set => SetValue(LiveTempBrushProperty, value);
    }

    public Brush NodeFillBrush
    {
        get => (Brush)GetValue(NodeFillBrushProperty);
        set => SetValue(NodeFillBrushProperty, value);
    }

    private Color _cachedAccentColor;
    private SolidColorBrush? _cachedAccentBrush;
    private LinearGradientBrush? _cachedAreaBrush;
    private DropShadowEffect? _cachedGlowEffect;

    private List<FanCurvePoint> _points = AppConfiguration.DefaultCpuCurve();
    private double _liveTempC = 55;
    private int _dragIndex = -1;
    private Line? _liveTempLine;

    private const double PadLeft = 34;
    private const double PadRight = 14;
    private const double PadTop = 14;
    private const double PadBottom = 26;
    private const double MinTemp = 25;
    private const double MaxTemp = 100;

    public event Action? CurveChanged;

    public FanCurveEditor()
    {
        InitializeComponent();
        PlotCanvas.MouseLeftButtonUp += (_, _) =>
        {
            if (_dragIndex >= 0)
            {
                _dragIndex = -1;
                PlotCanvas.ReleaseMouseCapture();
                HoverBadge.Visibility = Visibility.Collapsed;
                CurveChanged?.Invoke();
            }
        };
        PlotCanvas.MouseMove += OnCanvasMouseMove;
        IsVisibleChanged += (_, _) =>
        {
            if (IsVisible) Redraw();
        };
    }

    public void SetPoints(List<FanCurvePoint> points)
    {
        _points = points;
        if (ShouldRender())
            Redraw();
    }

    public void SetLiveTemperature(double tempC)
    {
        if (Math.Abs(_liveTempC - tempC) < 0.2)
            return;

        _liveTempC = tempC;
        if (!ShouldRender())
            return;

        if (_liveTempLine is not null)
        {
            UpdateLiveTempLinePosition();
        }
        else
        {
            Redraw();
        }
    }

    private void OnThemePropertyChanged()
    {
        EnsureAccentResources();
        if (ShouldRender())
            Redraw();
    }

    private void EnsureAccentResources()
    {
        Color accent = AccentColor;
        if (_cachedAccentBrush is not null && _cachedAccentColor == accent)
            return;

        _cachedAccentColor = accent;
        _cachedAccentBrush = CreateFrozenBrush(accent);

        var areaBrush = new LinearGradientBrush(
            Color.FromArgb(92, accent.R, accent.G, accent.B),
            Color.FromArgb(0, accent.R, accent.G, accent.B),
            90);
        areaBrush.Freeze();
        _cachedAreaBrush = areaBrush;

        var glowEffect = new DropShadowEffect
        {
            Color = accent,
            BlurRadius = 10,
            ShadowDepth = 0,
            Opacity = 0.85
        };
        glowEffect.Freeze();
        _cachedGlowEffect = glowEffect;
    }

    private void OnSizeChanged(object sender, SizeChangedEventArgs e)
    {
        Redraw();
    }

    private bool ShouldRender() => Visibility == Visibility.Visible && (PresentationSource.FromVisual(this) is null || IsVisible);

    private void UpdateLiveTempLinePosition()
    {
        if (_liveTempLine is null) return;
        double w = ActualWidth;
        double h = ActualHeight;
        if (w < 80 || h < 80) return;

        if (_liveTempC is >= MinTemp and <= MaxTemp)
        {
            double plotW = w - PadLeft - PadRight;
            double plotH = h - PadTop - PadBottom;
            double lx = PadLeft + plotW * ((_liveTempC - MinTemp) / (MaxTemp - MinTemp));
            _liveTempLine.X1 = lx;
            _liveTempLine.X2 = lx;
            _liveTempLine.Y1 = PadTop;
            _liveTempLine.Y2 = PadTop + plotH;
            _liveTempLine.Visibility = Visibility.Visible;
        }
        else
        {
            _liveTempLine.Visibility = Visibility.Collapsed;
        }
    }

    private void OnCanvasMouseMove(object sender, MouseEventArgs e)
    {
        if (_dragIndex < 0 || _dragIndex >= _points.Count) return;

        double plotW = Math.Max(40, ActualWidth - PadLeft - PadRight);
        double plotH = Math.Max(40, ActualHeight - PadTop - PadBottom);
        Point pos = e.GetPosition(PlotCanvas);

        double normX = Math.Clamp((pos.X - PadLeft) / plotW, 0, 1);
        double normY = Math.Clamp(1.0 - (pos.Y - PadTop) / plotH, 0, 1);

        int minT = _dragIndex == 0 ? 25 : _points[_dragIndex - 1].TemperatureC + 2;
        int maxT = _dragIndex == _points.Count - 1 ? 100 : _points[_dragIndex + 1].TemperatureC - 2;

        int temp = Math.Clamp((int)Math.Round(MinTemp + normX * (MaxTemp - MinTemp)), minT, maxT);
        int speed = Math.Clamp((int)Math.Round(normY * 100), 0, 100);

        // Enforce monotonic non-decreasing curve
        if (_dragIndex > 0) speed = Math.Max(speed, _points[_dragIndex - 1].SpeedPercent);
        if (_dragIndex < _points.Count - 1) speed = Math.Min(speed, _points[_dragIndex + 1].SpeedPercent);

        _points[_dragIndex].TemperatureC = temp;
        _points[_dragIndex].SpeedPercent = speed;

        HoverBadge.Visibility = Visibility.Visible;
        HoverText.Text = $"{temp}°C  •  {speed}%";
        Redraw();
    }

    private void Redraw()
    {
        double w = ActualWidth;
        double h = ActualHeight;
        if (w < 80 || h < 80 || _points.Count == 0 || Visibility != Visibility.Visible) return;

        EnsureAccentResources();
        PlotCanvas.Children.Clear();
        double plotW = w - PadLeft - PadRight;
        double plotH = h - PadTop - PadBottom;

        Brush hGridBrush = EnsureFrozenBrush(GridHorizontalBrush, DefaultHorizontalGridBrush);
        Brush vGridBrush = EnsureFrozenBrush(GridVerticalBrush, DefaultVerticalGridBrush);
        Brush axisBrush = EnsureFrozenBrush(AxisLabelBrush, DefaultAxisLabelBrush);
        Brush liveBrush = EnsureFrozenBrush(LiveTempBrush, DefaultLiveTempBrush);
        Brush nodeFillBrush = EnsureFrozenBrush(NodeFillBrush, DefaultNodeFillBrush);

        // Grid + Labels
        for (int p = 0; p <= 100; p += 25)
        {
            double y = PadTop + plotH * (1.0 - p / 100.0);
            PlotCanvas.Children.Add(new Line
            {
                X1 = PadLeft,
                X2 = PadLeft + plotW,
                Y1 = y,
                Y2 = y,
                Stroke = hGridBrush,
                StrokeThickness = 1
            });

            var lbl = new TextBlock
            {
                Text = $"{p}%",
                Foreground = axisBrush,
                FontSize = 10
            };
            Canvas.SetLeft(lbl, 2);
            Canvas.SetTop(lbl, y - 7);
            PlotCanvas.Children.Add(lbl);
        }

        for (int t = 30; t <= 100; t += 10)
        {
            double x = PadLeft + plotW * ((t - MinTemp) / (MaxTemp - MinTemp));
            PlotCanvas.Children.Add(new Line
            {
                X1 = x,
                X2 = x,
                Y1 = PadTop,
                Y2 = PadTop + plotH,
                Stroke = vGridBrush,
                StrokeThickness = 1
            });

            var lbl = new TextBlock
            {
                Text = $"{t}°",
                Foreground = axisBrush,
                FontSize = 10
            };
            Canvas.SetLeft(lbl, x - 9);
            Canvas.SetTop(lbl, PadTop + plotH + 5);
            PlotCanvas.Children.Add(lbl);
        }

        // Live Temperature vertical indicator (updated in-place on telemetry ticks)
        _liveTempLine = new Line
        {
            Stroke = liveBrush,
            StrokeThickness = 1.2,
            StrokeDashArray = LiveDashArray
        };
        UpdateLiveTempLinePosition();
        PlotCanvas.Children.Add(_liveTempLine);

        var coords = _points.Select(pt => new Point(
            PadLeft + plotW * Math.Clamp((pt.TemperatureC - MinTemp) / (MaxTemp - MinTemp), 0, 1),
            PadTop + plotH * (1.0 - Math.Clamp(pt.SpeedPercent / 100.0, 0, 1))
        )).ToList();

        // Area under curve
        var areaFig = new PathFigure { StartPoint = new Point(coords[0].X, PadTop + plotH), IsClosed = true };
        foreach (var c in coords) areaFig.Segments.Add(new LineSegment(c, false));
        areaFig.Segments.Add(new LineSegment(new Point(coords[^1].X, PadTop + plotH), false));

        var areaGeo = new PathGeometry();
        areaGeo.Figures.Add(areaFig);
        areaGeo.Freeze();

        PlotCanvas.Children.Add(new Path
        {
            Data = areaGeo,
            Fill = _cachedAreaBrush
        });

        // Glowing line
        var lineFig = new PathFigure { StartPoint = coords[0], IsClosed = false };
        for (int i = 1; i < coords.Count; i++) lineFig.Segments.Add(new LineSegment(coords[i], true));
        var lineGeo = new PathGeometry();
        lineGeo.Figures.Add(lineFig);
        lineGeo.Freeze();

        PlotCanvas.Children.Add(new Path
        {
            Data = lineGeo,
            Stroke = _cachedAccentBrush,
            StrokeThickness = 2.6,
            Effect = _cachedGlowEffect
        });

        // Draggable control nodes
        for (int i = 0; i < coords.Count; i++)
        {
            int idx = i;
            var node = new Ellipse
            {
                Width = 12,
                Height = 12,
                Fill = nodeFillBrush,
                Stroke = _cachedAccentBrush,
                StrokeThickness = 2.4,
                Cursor = Cursors.Hand
            };
            node.MouseLeftButtonDown += (_, e) =>
            {
                _dragIndex = idx;
                PlotCanvas.CaptureMouse();
                HoverBadge.Visibility = Visibility.Visible;
                HoverText.Text = $"{_points[idx].TemperatureC}°C  •  {_points[idx].SpeedPercent}%";
                e.Handled = true;
            };

            Canvas.SetLeft(node, coords[i].X - 6);
            Canvas.SetTop(node, coords[i].Y - 6);
            PlotCanvas.Children.Add(node);
        }
    }

    private static Brush EnsureFrozenBrush(Brush? brush, Brush fallback)
    {
        if (brush is null)
            return fallback;

        if (brush.IsFrozen)
            return brush;

        if (brush.CanFreeze)
        {
            var clone = brush.Clone();
            clone.Freeze();
            return clone;
        }

        return brush;
    }

    private static SolidColorBrush CreateFrozenBrush(Color color)
    {
        var brush = new SolidColorBrush(color);
        brush.Freeze();
        return brush;
    }

    private static DoubleCollection CreateFrozenDashArray()
    {
        var dashes = new DoubleCollection([4, 3]);
        dashes.Freeze();
        return dashes;
    }
}
