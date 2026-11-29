using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Effects;
using System.Windows.Shapes;
using EclipseCommand.Models;

namespace EclipseCommand.Controls;

public partial class ThermalChart : UserControl
{
    private static readonly SolidColorBrush HorizontalGridBrush = CreateFrozenBrush(Color.FromArgb(24, 210, 220, 240));
    private static readonly SolidColorBrush VerticalGridBrush = CreateFrozenBrush(Color.FromArgb(16, 210, 220, 240));

    private static readonly Color GpuStrokeColor = Color.FromRgb(0xEB, 0xF0, 0xFA);
    private static readonly Color CpuStrokeColor = Color.FromRgb(0xFF, 0x1A, 0x3C);

    private static readonly SolidColorBrush GpuStrokeBrush = CreateFrozenBrush(GpuStrokeColor);
    private static readonly SolidColorBrush CpuStrokeBrush = CreateFrozenBrush(CpuStrokeColor);

    private static readonly LinearGradientBrush GpuFillBrush = CreateFrozenGradient(Color.FromArgb(46, 226, 232, 240), GpuStrokeColor);
    private static readonly LinearGradientBrush CpuFillBrush = CreateFrozenGradient(Color.FromArgb(95, 242, 13, 47), CpuStrokeColor);

    private static readonly DropShadowEffect GpuGlowEffect = CreateFrozenGlow(GpuStrokeColor);
    private static readonly DropShadowEffect CpuGlowEffect = CreateFrozenGlow(CpuStrokeColor);

    private IReadOnlyList<TelemetrySample> _samples = Array.Empty<TelemetrySample>();
    private double _lastGridW = -1;
    private double _lastGridH = -1;

    public ThermalChart()
    {
        InitializeComponent();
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

        if (Math.Abs(w - _lastGridW) > 0.5 || Math.Abs(h - _lastGridH) > 0.5)
        {
            _lastGridW = w;
            _lastGridH = h;
            GridCanvas.Children.Clear();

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
                    Stroke = HorizontalGridBrush,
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
                    Stroke = VerticalGridBrush,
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
            DrawSmoothSeries(BuildSeriesPoints(_samples, s => s.GpuTempC, w, h), h, GpuStrokeBrush, GpuFillBrush, GpuGlowEffect);

        if (hasCpuData)
            DrawSmoothSeries(BuildSeriesPoints(_samples, s => s.CpuTempC, w, h), h, CpuStrokeBrush, CpuFillBrush, CpuGlowEffect);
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
