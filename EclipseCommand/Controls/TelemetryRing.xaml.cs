using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Shapes;

namespace EclipseCommand.Controls;

public partial class TelemetryRing : UserControl
{
    public static readonly DependencyProperty TitleProperty =
        DependencyProperty.Register(nameof(Title), typeof(string), typeof(TelemetryRing),
            new PropertyMetadata("GPU", (d, e) => ((TelemetryRing)d).TitleText.Text = (string)e.NewValue));

    public static readonly DependencyProperty PrimaryValueProperty =
        DependencyProperty.Register(nameof(PrimaryValue), typeof(string), typeof(TelemetryRing),
            new PropertyMetadata("0W", (d, e) => ((TelemetryRing)d).PrimaryText.Text = (string)e.NewValue));

    public static readonly DependencyProperty SecondaryValueProperty =
        DependencyProperty.Register(nameof(SecondaryValue), typeof(string), typeof(TelemetryRing),
            new PropertyMetadata("0°C", (d, e) => ((TelemetryRing)d).SecondaryText.Text = (string)e.NewValue));

    public static readonly DependencyProperty DetailValueProperty =
        DependencyProperty.Register(nameof(DetailValue), typeof(string), typeof(TelemetryRing),
            new PropertyMetadata("", (d, e) => ((TelemetryRing)d).DetailText.Text = (string)e.NewValue));

    public static readonly DependencyProperty ProgressProperty =
        DependencyProperty.Register(nameof(Progress), typeof(double), typeof(TelemetryRing),
            new PropertyMetadata(0.55, (d, _) => ((TelemetryRing)d).RedrawArc()));

    public static readonly DependencyProperty AccentColorProperty =
        DependencyProperty.Register(nameof(AccentColor), typeof(Color), typeof(TelemetryRing),
            new PropertyMetadata(Color.FromRgb(0xEE, 0xF2, 0xF9), (d, _) => ((TelemetryRing)d).RedrawAccent()));

    public static readonly DependencyProperty IsCompactProperty =
        DependencyProperty.Register(nameof(IsCompact), typeof(bool), typeof(TelemetryRing),
            new PropertyMetadata(false, (d, _) => ((TelemetryRing)d).ApplyCompactMode()));

    public string Title { get => (string)GetValue(TitleProperty); set => SetValue(TitleProperty, value); }
    public string PrimaryValue { get => (string)GetValue(PrimaryValueProperty); set => SetValue(PrimaryValueProperty, value); }
    public string SecondaryValue { get => (string)GetValue(SecondaryValueProperty); set => SetValue(SecondaryValueProperty, value); }
    public string DetailValue { get => (string)GetValue(DetailValueProperty); set => SetValue(DetailValueProperty, value); }
    public double Progress { get => (double)GetValue(ProgressProperty); set => SetValue(ProgressProperty, value); }
    public Color AccentColor { get => (Color)GetValue(AccentColorProperty); set => SetValue(AccentColorProperty, value); }
    public bool IsCompact { get => (bool)GetValue(IsCompactProperty); set => SetValue(IsCompactProperty, value); }

    private Path? _majorTicksPath;
    private Path? _minorTicksPath;
    private Color? _lastAccentColor;
    private double _lastClampedProgress = -1;

    public TelemetryRing()
    {
        InitializeComponent();
        BuildTicks();
        RedrawAccent();
        RedrawArc();
        ApplyCompactMode();
    }

    private void ApplyCompactMode()
    {
        if (IsCompact)
        {
            DetailText.Visibility = Visibility.Collapsed;
            TitleText.FontSize = 20;
            PrimaryText.FontSize = 44;
            SecondaryText.FontSize = 24;
            ProgressArc.StrokeThickness = 12;
            ProgressArcGlow.StrokeThickness = 15;
        }
        else
        {
            DetailText.Visibility = Visibility.Visible;
            TitleText.FontSize = 13;
            PrimaryText.FontSize = 30;
            SecondaryText.FontSize = 16;
            ProgressArc.StrokeThickness = 8;
            ProgressArcGlow.StrokeThickness = 11;
        }
    }

    private void BuildTicks()
    {
        TicksLayer.Children.Clear();
        const double cx = 108;
        const double cy = 108;
        const int count = 72;

        var majorGeo = new StreamGeometry();
        var minorGeo = new StreamGeometry();

        using (var majorCtx = majorGeo.Open())
        using (var minorCtx = minorGeo.Open())
        {
            for (int i = 0; i < count; i++)
            {
                double angle = i * (360.0 / count) * Math.PI / 180.0;
                bool major = i % 6 == 0;
                double r1 = major ? 91 : 94;
                double r2 = 101;

                double cos = Math.Cos(angle);
                double sin = Math.Sin(angle);
                var p1 = new Point(cx + r1 * cos, cy + r1 * sin);
                var p2 = new Point(cx + r2 * cos, cy + r2 * sin);

                var ctx = major ? majorCtx : minorCtx;
                ctx.BeginFigure(p1, isFilled: false, isClosed: false);
                ctx.LineTo(p2, isStroked: true, isSmoothJoin: false);
            }
        }

        majorGeo.Freeze();
        minorGeo.Freeze();

        _majorTicksPath = new Path
        {
            Data = majorGeo,
            StrokeThickness = 1.5,
            Stroke = CreateFrozenBrush(Color.FromArgb(145, 220, 228, 242))
        };
        _minorTicksPath = new Path
        {
            Data = minorGeo,
            StrokeThickness = 0.9,
            Stroke = CreateFrozenBrush(Color.FromArgb(75, 165, 175, 195))
        };

        TicksLayer.Children.Add(_minorTicksPath);
        TicksLayer.Children.Add(_majorTicksPath);
    }

    private void RedrawAccent()
    {
        if (_lastAccentColor == AccentColor)
            return;

        _lastAccentColor = AccentColor;
        var brush = CreateFrozenBrush(AccentColor);
        var majorTickBrush = CreateFrozenBrush(Color.FromArgb(185, AccentColor.R, AccentColor.G, AccentColor.B));
        var minorTickBrush = CreateFrozenBrush(Color.FromArgb(85, AccentColor.R, AccentColor.G, AccentColor.B));

        ProgressArc.Stroke = brush;
        ProgressArcGlow.Stroke = brush;
        AmbientAura.Stroke = brush;
        AmbientAura.StrokeThickness = 8;

        if (_majorTicksPath is not null) _majorTicksPath.Stroke = majorTickBrush;
        if (_minorTicksPath is not null) _minorTicksPath.Stroke = minorTickBrush;
    }

    private static SolidColorBrush CreateFrozenBrush(Color color)
    {
        var brush = new SolidColorBrush(color);
        brush.Freeze();
        return brush;
    }

    private void RedrawArc()
    {
        double clamped = Math.Clamp(Progress, 0.0, 1.0);
        if (Math.Abs(clamped - _lastClampedProgress) < 0.003)
            return;

        _lastClampedProgress = clamped;
        const double cx = 108;
        const double cy = 108;
        const double radius = 78;

        if (clamped <= 0.003)
        {
            ProgressArc.Data = null;
            ProgressArcGlow.Data = null;
            return;
        }

        if (clamped >= 0.997)
        {
            var fullGeo = new EllipseGeometry(new Point(cx, cy), radius, radius);
            fullGeo.Freeze();
            ProgressArc.Data = fullGeo;
            ProgressArcGlow.Data = fullGeo;
            return;
        }

        double startDeg = -90;
        double sweepDeg = clamped * 360.0;
        double startRad = startDeg * Math.PI / 180.0;
        double endRad = (startDeg + sweepDeg) * Math.PI / 180.0;

        Point startPt = new(cx + radius * Math.Cos(startRad), cy + radius * Math.Sin(startRad));
        Point endPt = new(cx + radius * Math.Cos(endRad), cy + radius * Math.Sin(endRad));

        var fig = new PathFigure { StartPoint = startPt, IsClosed = false };
        fig.Segments.Add(new ArcSegment
        {
            Point = endPt,
            Size = new Size(radius, radius),
            IsLargeArc = sweepDeg > 180.0,
            SweepDirection = SweepDirection.Clockwise
        });

        var geo = new PathGeometry();
        geo.Figures.Add(fig);
        geo.Freeze();
        ProgressArc.Data = geo;
        ProgressArcGlow.Data = geo;
    }
}
