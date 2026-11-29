using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Effects;
using System.Windows.Shapes;
using EclipseCommand.Models;

namespace EclipseCommand.Controls;

public partial class ThermalChart : UserControl
{
    private static readonly Color DefaultCpuStrokeColor = Color.FromRgb(0xFF, 0x1A, 0x3C);
    private static readonly Color DefaultGpuStrokeColor = Color.FromRgb(0xEB, 0xF0, 0xFA);

    private static readonly SolidColorBrush DefaultHorizontalGridBrush = CreateFrozenBrush(Color.FromArgb(24, 210, 220, 240));
    private static readonly SolidColorBrush DefaultVerticalGridBrush = CreateFrozenBrush(Color.FromArgb(16, 210, 220, 240));

    public static readonly DependencyProperty CpuAccentColorProperty =
        DependencyProperty.Register(nameof(CpuAccentColor), typeof(Color), typeof(ThermalChart),
            new PropertyMetadata(DefaultCpuStrokeColor, (d, _) => ((ThermalChart)d).OnSeriesColorChanged()));

    public static readonly DependencyProperty GpuAccentColorProperty =
        DependencyProperty.Register(nameof(GpuAccentColor), typeof(Color), typeof(ThermalChart),
            new PropertyMetadata(DefaultGpuStrokeColor, (d, _) => ((ThermalChart)d).OnSeriesColorChanged()));

    public static readonly DependencyProperty HorizontalGridBrushProperty =
        DependencyProperty.Register(nameof(HorizontalGridBrush), typeof(Brush), typeof(ThermalChart),
            new PropertyMetadata(DefaultHorizontalGridBrush, (d, _) => ((ThermalChart)d).OnGridBrushChanged()));

    public static readonly DependencyProperty VerticalGridBrushProperty =
        DependencyProperty.Register(nameof(VerticalGridBrush), typeof(Brush), typeof(ThermalChart),
            new PropertyMetadata(DefaultVerticalGridBrush, (d, _) => ((ThermalChart)d).OnGridBrushChanged()));

    public Color CpuAccentColor
    {
        get => (Color)GetValue(CpuAccentColorProperty);
        set => SetValue(CpuAccentColorProperty, value);
    }

    public Color GpuAccentColor
    {
        get => (Color)GetValue(GpuAccentColorProperty);
        set => SetValue(GpuAccentColorProperty, value);
    }

    public Brush HorizontalGridBrush
    {
        get => (Brush)GetValue(HorizontalGridBrushProperty);
        set => SetValue(HorizontalGridBrushProperty, value);
    }

    public Brush VerticalGridBrush
    {
        get => (Brush)GetValue(VerticalGridBrushProperty);
        set => SetValue(VerticalGridBrushProperty, value);
    }

    private Color _cachedCpuColor;
    private SolidColorBrush _cpuStrokeBrush = null!;
    private LinearGradientBrush _cpuFillBrush = null!;
    private DropShadowEffect _cpuGlowEffect = null!;

    private Color _cachedGpuColor;
    private SolidColorBrush _gpuStrokeBrush = null!;
    private LinearGradientBrush _gpuFillBrush = null!;
    private DropShadowEffect _gpuGlowEffect = null!;

    private IReadOnlyList<TelemetrySample> _samples = Array.Empty<TelemetrySample>();
    private double _lastGridW = -1;
    private double _lastGridH = -1;

    public ThermalChart()
    {
        InitializeComponent();
        RebuildSeriesResourcesIfNeeded();
        IsVisibleChanged += (_, _) =>
        {
            if (IsVisible) Redraw();
        };
    }

    public void UpdateSamples(IReadOnlyList<TelemetrySample> samples)
    {
        _samples = samples;
        if (ShouldRender())
            Redraw();
    }

    public void UpdateAccentColors(Color cpuAccent, Color? gpuAccent = null)
    {
        CpuAccentColor = cpuAccent;
        if (gpuAccent.HasValue)
            GpuAccentColor = gpuAccent.Value;
    }

    private void OnSeriesColorChanged()
    {
        RebuildSeriesResourcesIfNeeded();
        if (ShouldRender())
            Redraw();
    }

    private void OnGridBrushChanged()
    {
        _lastGridW = -1;
        _lastGridH = -1;
        if (ShouldRender())
            Redraw();
    }

    private void RebuildSeriesResourcesIfNeeded()
    {
        Color cpuColor = CpuAccentColor;
        if (_cpuStrokeBrush is null || _cachedCpuColor != cpuColor)
        {
            _cachedCpuColor = cpuColor;
            _cpuStrokeBrush = CreateFrozenBrush(cpuColor);
            _cpuFillBrush = CreateFrozenGradient(Color.FromArgb(95, cpuColor.R, cpuColor.G, cpuColor.B), cpuColor);
            _cpuGlowEffect = CreateFrozenGlow(cpuColor);
        }

        Color gpuColor = GpuAccentColor;
        if (_gpuStrokeBrush is null || _cachedGpuColor != gpuColor)
        {
            _cachedGpuColor = gpuColor;
            _gpuStrokeBrush = CreateFrozenBrush(gpuColor);
            _gpuFillBrush = CreateFrozenGradient(Color.FromArgb(46, gpuColor.R, gpuColor.G, gpuColor.B), gpuColor);
            _gpuGlowEffect = CreateFrozenGlow(gpuColor);
        }
    }

    private void OnSizeChanged(object sender, SizeChangedEventArgs e)
    {
        Redraw();
    }

    private bool ShouldRender() => Visibility == Visibility.Visible && (PresentationSource.FromVisual(this) is null || IsVisible);

    private void Redraw()
    {
        double w = ActualWidth;
        double h = ActualHeight;
        if (w < 20 || h < 20 || Visibility != Visibility.Visible) return;

        RebuildSeriesResourcesIfNeeded();

        if (Math.Abs(w - _lastGridW) > 0.5 || Math.Abs(h - _lastGridH) > 0.5)
        {
            _lastGridW = w;
            _lastGridH = h;
            GridCanvas.Children.Clear();

            Brush hGridBrush = EnsureFrozenBrush(HorizontalGridBrush, DefaultHorizontalGridBrush);
            Brush vGridBrush = EnsureFrozenBrush(VerticalGridBrush, DefaultVerticalGridBrush);

            // Subtle horizontal & vertical tactical gridlines
            int rows = 4;
            for (int r = 0; r <= rows; r++)
            {
                double y = r * (h / rows);
                GridCanvas.Children.Add(new Line
                {
                    X1 = 0,
                    X2 = w,
                    Y1 = y,
                    Y2 = y,
                    Stroke = hGridBrush,
                    StrokeThickness = 1
                });
            }

            int cols = 10;
            for (int c = 1; c < cols; c++)
            {
                double x = c * (w / cols);
                GridCanvas.Children.Add(new Line
                {
                    X1 = x,
                    X2 = x,
                    Y1 = 0,
                    Y2 = h,
                    Stroke = vGridBrush,
                    StrokeThickness = 1
                });
            }
        }

        SeriesCanvas.Children.Clear();
        if (_samples.Count < 2) return;

        bool hasGpuData = _samples.Any(s => s.GpuTempC > 0);
        bool hasCpuData = _samples.Any(s => s.CpuTempC > 0);
        if (!hasGpuData && !hasCpuData) return;

        if (hasGpuData)
            DrawSmoothSeries(BuildSeriesPoints(_samples, s => s.GpuTempC, w, h), h, _gpuStrokeBrush, _gpuFillBrush, _gpuGlowEffect);

        if (hasCpuData)
            DrawSmoothSeries(BuildSeriesPoints(_samples, s => s.CpuTempC, w, h), h, _cpuStrokeBrush, _cpuFillBrush, _cpuGlowEffect);
    }

    private static List<Point> BuildSeriesPoints(
        IReadOnlyList<TelemetrySample> samples,
        Func<TelemetrySample, double> selector,
        double width,
        double height)
    {
        const double minTemp = 25.0;
        const double maxTemp = 100.0;

        var pts = new List<Point>(samples.Count);
        for (int i = 0; i < samples.Count; i++)
        {
            double x = (double)i / (samples.Count - 1) * width;
            double y = height - Math.Clamp((selector(samples[i]) - minTemp) / (maxTemp - minTemp), 0.04, 0.96) * height;
            pts.Add(new Point(x, y));
        }
        return pts;
    }

    private void DrawSmoothSeries(
        List<Point> pts,
        double height,
        SolidColorBrush strokeBrush,
        LinearGradientBrush fillBrush,
        DropShadowEffect glowEffect)
    {
        var lineGeo = BuildSmoothGeometry(pts, closeToHeight: null);
        var areaGeo = BuildSmoothGeometry(pts, closeToHeight: height);

        SeriesCanvas.Children.Add(new Path
        {
            Data = areaGeo,
            Fill = fillBrush
        });

        SeriesCanvas.Children.Add(new Path
        {
            Data = lineGeo,
            Stroke = strokeBrush,
            StrokeThickness = 2.5,
            Effect = glowEffect
        });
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

    private static LinearGradientBrush CreateFrozenGradient(Color fillTop, Color strokeColor)
    {
        var brush = new LinearGradientBrush(fillTop, Color.FromArgb(0, strokeColor.R, strokeColor.G, strokeColor.B), 90);
        brush.Freeze();
        return brush;
    }

    private static DropShadowEffect CreateFrozenGlow(Color color)
    {
        var effect = new DropShadowEffect
        {
            Color = color,
            BlurRadius = 10,
            ShadowDepth = 0,
            Opacity = 0.82
        };
        effect.Freeze();
        return effect;
    }

    private static PathGeometry BuildSmoothGeometry(List<Point> pts, double? closeToHeight)
    {
        var fig = new PathFigure
        {
            StartPoint = closeToHeight.HasValue ? new Point(pts[0].X, closeToHeight.Value) : pts[0],
            IsClosed = closeToHeight.HasValue
        };

        if (closeToHeight.HasValue)
            fig.Segments.Add(new LineSegment(pts[0], false));

        for (int i = 0; i < pts.Count - 1; i++)
        {
            Point p0 = i > 0 ? pts[i - 1] : pts[i];
            Point p1 = pts[i];
            Point p2 = pts[i + 1];
            Point p3 = i + 2 < pts.Count ? pts[i + 2] : p2;

            Point cp1 = new(p1.X + (p2.X - p0.X) / 6.0, p1.Y + (p2.Y - p0.Y) / 6.0);
            Point cp2 = new(p2.X - (p3.X - p1.X) / 6.0, p2.Y - (p3.Y - p1.Y) / 6.0);

            fig.Segments.Add(new BezierSegment(cp1, cp2, p2, true));
        }

        if (closeToHeight.HasValue)
            fig.Segments.Add(new LineSegment(new Point(pts[^1].X, closeToHeight.Value), false));

        var geo = new PathGeometry();
        geo.Figures.Add(fig);
        geo.Freeze();
        return geo;
    }
}
