using System.Globalization;
using Avalonia;
using Avalonia.Controls;
using Avalonia.Media;

namespace EclipseLinux.Controls;

public sealed class TelemetryRing : Control
{
    public static readonly StyledProperty<string> TitleProperty =
        AvaloniaProperty.Register<TelemetryRing, string>(nameof(Title), "CPU");

    public static readonly StyledProperty<string> PrimaryValueProperty =
        AvaloniaProperty.Register<TelemetryRing, string>(nameof(PrimaryValue), "0°C");

    public static readonly StyledProperty<string> SecondaryValueProperty =
        AvaloniaProperty.Register<TelemetryRing, string>(nameof(SecondaryValue), "0W");

    public static readonly StyledProperty<string> DetailValueProperty =
        AvaloniaProperty.Register<TelemetryRing, string>(nameof(DetailValue), "");

    public static readonly StyledProperty<double> ProgressProperty =
        AvaloniaProperty.Register<TelemetryRing, double>(nameof(Progress), 0.35);

    public static readonly StyledProperty<Color> AccentColorProperty =
        AvaloniaProperty.Register<TelemetryRing, Color>(nameof(AccentColor), Color.FromRgb(0xF2, 0x0D, 0x2F));

    static TelemetryRing()
    {
        AffectsRender<TelemetryRing>(
            TitleProperty,
            PrimaryValueProperty,
            SecondaryValueProperty,
            DetailValueProperty,
            ProgressProperty,
            AccentColorProperty);
    }

    public TelemetryRing()
    {
        Width = 216;
        Height = 216;
    }

    public string Title { get => GetValue(TitleProperty); set => SetValue(TitleProperty, value); }
    public string PrimaryValue { get => GetValue(PrimaryValueProperty); set => SetValue(PrimaryValueProperty, value); }
    public string SecondaryValue { get => GetValue(SecondaryValueProperty); set => SetValue(SecondaryValueProperty, value); }
    public string DetailValue { get => GetValue(DetailValueProperty); set => SetValue(DetailValueProperty, value); }
    public double Progress { get => GetValue(ProgressProperty); set => SetValue(ProgressProperty, value); }
    public Color AccentColor { get => GetValue(AccentColorProperty); set => SetValue(AccentColorProperty, value); }

    public override void Render(DrawingContext context)
    {
        double w = Bounds.Width > 0 ? Bounds.Width : 216;
        double h = Bounds.Height > 0 ? Bounds.Height : 216;
        double size = Math.Min(w, h);
        double cx = w / 2.0;
        double cy = h / 2.0;
        double scale = size / 216.0;

        // Outer subtle ticks (72)
        var majorPen = new Pen(new SolidColorBrush(Color.FromArgb(145, 220, 228, 242)), 1.5);
        var minorPen = new Pen(new SolidColorBrush(Color.FromArgb(56, 200, 210, 230)), 1.0);
        for (int i = 0; i < 72; i++)
        {
            double angle = i * (2.0 * Math.PI / 72.0);
            bool major = i % 6 == 0;
            double r1 = (major ? 91 : 94) * scale;
            double r2 = 101 * scale;
            double cos = Math.Cos(angle);
            double sin = Math.Sin(angle);
            context.DrawLine(major ? majorPen : minorPen,
                new Point(cx + r1 * cos, cy + r1 * sin),
                new Point(cx + r2 * cos, cy + r2 * sin));
        }

        // Inner obsidian disc + border
        double innerR = 72 * scale;
        context.DrawEllipse(
            new SolidColorBrush(Color.FromRgb(0x0F, 0x12, 0x19)),
            new Pen(new SolidColorBrush(Color.FromRgb(0x1D, 0x22, 0x2E)), 1.0),
            new Point(cx, cy), innerR, innerR);

        // Track ring
        double arcR = 82 * scale;
        context.DrawEllipse(
            null,
            new Pen(new SolidColorBrush(Color.FromRgb(0x28, 0x30, 0x40)), 8 * scale),
            new Point(cx, cy), arcR, arcR);

        // Progress arc + glow
        double p = Math.Clamp(Progress, 0.02, 0.999);
        double startDeg = -90;
        double sweepDeg = p * 360.0;
        var arcGeo = BuildArcGeometry(cx, cy, arcR, startDeg, sweepDeg);

        Color accent = AccentColor;
        var glowBrush = new SolidColorBrush(Color.FromArgb(75, accent.R, accent.G, accent.B));
        var arcBrush = new SolidColorBrush(accent);
        context.DrawGeometry(null, new Pen(glowBrush, 13 * scale, lineCap: PenLineCap.Round), arcGeo);
        context.DrawGeometry(null, new Pen(arcBrush, 8 * scale, lineCap: PenLineCap.Round), arcGeo);

        // Text labels
        DrawCenteredText(context, Title.ToUpperInvariant(), 11.5 * scale, FontWeight.SemiBold,
            Color.FromRgb(0x94, 0x9C, 0xAD), cx, cy - 36 * scale);

        DrawCenteredText(context, PrimaryValue, 28 * scale, FontWeight.Bold,
            Color.FromRgb(0xEE, 0xF2, 0xF9), cx, cy - 4 * scale);

        DrawCenteredText(context, SecondaryValue, 14.5 * scale, FontWeight.SemiBold,
            accent, cx, cy + 25 * scale);

        if (!string.IsNullOrWhiteSpace(DetailValue))
        {
            DrawCenteredText(context, DetailValue, 10.5 * scale, FontWeight.Normal,
                Color.FromRgb(0x7E, 0x88, 0x9D), cx, cy + 44 * scale);
        }
    }

    private static StreamGeometry BuildArcGeometry(double cx, double cy, double r, double startDeg, double sweepDeg)
    {
        double startRad = startDeg * Math.PI / 180.0;
        double endRad = (startDeg + sweepDeg) * Math.PI / 180.0;
        var startPt = new Point(cx + r * Math.Cos(startRad), cy + r * Math.Sin(startRad));
        var endPt = new Point(cx + r * Math.Cos(endRad), cy + r * Math.Sin(endRad));

        var geo = new StreamGeometry();
        using var ctx = geo.Open();
        ctx.BeginFigure(startPt, isFilled: false);
        ctx.ArcTo(endPt, new Size(r, r), 0, sweepDeg > 180.0, SweepDirection.Clockwise);
        ctx.EndFigure(isClosed: false);
        return geo;
    }

    private static void DrawCenteredText(
        DrawingContext ctx, string text, double fontSize, FontWeight weight, Color color, double cx, double cy)
    {
        var ft = new FormattedText(
            text,
            CultureInfo.InvariantCulture,
            FlowDirection.LeftToRight,
            new Typeface(FontFamily.Default, FontStyle.Normal, weight),
            fontSize,
            new SolidColorBrush(color));
        ctx.DrawText(ft, new Point(cx - ft.Width / 2.0, cy - ft.Height / 2.0));
    }
}
