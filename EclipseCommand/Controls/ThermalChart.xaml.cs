using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Effects;
using System.Windows.Shapes;
using EclipseCommand.Models;

namespace EclipseCommand.Controls;

public partial class ThermalChart : UserControl
{
    private IReadOnlyList<TelemetrySample> _samples = Array.Empty<TelemetrySample>();

    public ThermalChart()
    {
        InitializeComponent();
    }

    public void UpdateSamples(IReadOnlyList<TelemetrySample> samples)
    {
        _samples = samples;
        Redraw();
    }

    private void OnSizeChanged(object sender, SizeChangedEventArgs e) => Redraw();

    private void Redraw()
    {
        double w = ActualWidth;
        double h = ActualHeight;
        if (w < 20 || h < 20) return;

        GridCanvas.Children.Clear();
        SeriesCanvas.Children.Clear();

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
                Stroke = new SolidColorBrush(Color.FromArgb(24, 210, 220, 240)),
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
                Stroke = new SolidColorBrush(Color.FromArgb(16, 210, 220, 240)),
                StrokeThickness = 1
            });
        }

        if (_samples.Count < 2) return;

        var gpuPts = new List<Point>(_samples.Count);
        var cpuPts = new List<Point>(_samples.Count);

        const double minTemp = 25.0;
        const double maxTemp = 100.0;

        for (int i = 0; i < _samples.Count; i++)
        {
            double x = (double)i / (_samples.Count - 1) * w;
            double gpuY = h - Math.Clamp((_samples[i].GpuTempC - minTemp) / (maxTemp - minTemp), 0.04, 0.96) * h;
            double cpuY = h - Math.Clamp((_samples[i].CpuTempC - minTemp) / (maxTemp - minTemp), 0.04, 0.96) * h;
            gpuPts.Add(new Point(x, gpuY));
            cpuPts.Add(new Point(x, cpuY));
        }

        DrawSmoothSeries(gpuPts, h, Color.FromRgb(0xEB, 0xF0, 0xFA), Color.FromArgb(46, 226, 232, 240));
        DrawSmoothSeries(cpuPts, h, Color.FromRgb(0xFF, 0x1A, 0x3C), Color.FromArgb(95, 242, 13, 47));
    }

    private void DrawSmoothSeries(List<Point> pts, double height, Color strokeColor, Color fillTop)
    {
        var lineGeo = BuildSmoothGeometry(pts, closeToHeight: null);
        var areaGeo = BuildSmoothGeometry(pts, closeToHeight: height);

        var areaPath = new Path
        {
            Data = areaGeo,
            Fill = new LinearGradientBrush(fillTop, Color.FromArgb(0, strokeColor.R, strokeColor.G, strokeColor.B), 90)
        };
        SeriesCanvas.Children.Add(areaPath);

        var strokePath = new Path
        {
            Data = lineGeo,
            Stroke = new SolidColorBrush(strokeColor),
            StrokeThickness = 2.5,
            Effect = new DropShadowEffect
            {
                Color = strokeColor,
                BlurRadius = 10,
                ShadowDepth = 0,
                Opacity = 0.82
            }
        };
        SeriesCanvas.Children.Add(strokePath);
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
        return geo;
    }
}
