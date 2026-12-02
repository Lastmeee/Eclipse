using System.Globalization;
using Avalonia;
using Avalonia.Controls;
using Avalonia.Media;
using EclipseLinux.Models;

namespace EclipseLinux.Controls;

public sealed class ThermalChart : Control
{
    public static readonly StyledProperty<Color> CpuAccentColorProperty =
        AvaloniaProperty.Register<ThermalChart, Color>(nameof(CpuAccentColor), Color.FromRgb(0xF2, 0x0D, 0x2F));

    public static readonly StyledProperty<Color> GpuAccentColorProperty =
        AvaloniaProperty.Register<ThermalChart, Color>(nameof(GpuAccentColor), Color.FromRgb(0xEB, 0xF0, 0xFA));

    private IReadOnlyList<TelemetrySample> _samples = Array.Empty<TelemetrySample>();

    static ThermalChart()
    {
        AffectsRender<ThermalChart>(CpuAccentColorProperty, GpuAccentColorProperty);
    }

    public Color CpuAccentColor { get => GetValue(CpuAccentColorProperty); set => SetValue(CpuAccentColorProperty, value); }
    public Color GpuAccentColor { get => GetValue(GpuAccentColorProperty); set => SetValue(GpuAccentColorProperty, value); }

    public void UpdateSamples(IReadOnlyList<TelemetrySample> samples)
    {
        _samples = samples;
        InvalidateVisual();
    }

    public override void Render(DrawingContext context)
    {
        double w = Bounds.Width;
        double h = Bounds.Height;
        if (w < 60 || h < 40) return;

        const double padL = 36;
        const double padR = 12;
        const double padT = 10;
        const double padB = 18;
        double plotW = w - padL - padR;
        double plotH = h - padT - padB;
        if (plotW <= 10 || plotH <= 10) return;

        const double minT = 25;
        const double maxT = 105;

        var hGridPen = new Pen(new SolidColorBrush(Color.FromArgb(26, 210, 220, 240)), 1.0);
        var vGridPen = new Pen(new SolidColorBrush(Color.FromArgb(16, 210, 220, 240)), 1.0);
        var labelBrush = new SolidColorBrush(Color.FromRgb(0x7E, 0x88, 0x9D));

        foreach (int temp in new[] { 30, 50, 70, 90 })
        {
            double y = padT + plotH * (1.0 - (temp - minT) / (maxT - minT));
            context.DrawLine(hGridPen, new Point(padL, y), new Point(padL + plotW, y));

            var ft = new FormattedText(
                $"{temp}°",
                CultureInfo.InvariantCulture,
                FlowDirection.LeftToRight,
                new Typeface(FontFamily.Default),
                10.5,
                labelBrush);
            context.DrawText(ft, new Point(4, y - ft.Height / 2.0));
        }

        for (int i = 0; i <= 5; i++)
        {
            double x = padL + plotW * (i / 5.0);
            context.DrawLine(vGridPen, new Point(x, padT), new Point(x, padT + plotH));
        }

        if (_samples.Count < 2) return;

        DrawSeries(context, _samples, s => s.GpuTempC, GpuAccentColor, 40, padL, padT, plotW, plotH, minT, maxT);
        DrawSeries(context, _samples, s => s.CpuTempC, CpuAccentColor, 85, padL, padT, plotW, plotH, minT, maxT);
    }

    private static void DrawSeries(
        DrawingContext ctx,
        IReadOnlyList<TelemetrySample> samples,
        Func<TelemetrySample, double> selector,
        Color color,
        byte fillAlpha,
        double padL,
        double padT,
        double plotW,
        double plotH,
        double minT,
        double maxT)
    {
        var pts = new Point[samples.Count];
        for (int i = 0; i < samples.Count; i++)
        {
            double x = padL + plotW * ((double)i / (samples.Count - 1));
            double t = Math.Clamp(selector(samples[i]), minT, maxT);
            double y = padT + plotH * (1.0 - (t - minT) / (maxT - minT));
            pts[i] = new Point(x, y);
        }

        var areaGeo = new StreamGeometry();
        using (var g = areaGeo.Open())
        {
            g.BeginFigure(new Point(pts[0].X, padT + plotH), isFilled: true);
            foreach (var p in pts) g.LineTo(p);
            g.LineTo(new Point(pts[^1].X, padT + plotH));
            g.EndFigure(isClosed: true);
        }

        var areaBrush = new LinearGradientBrush
        {
            StartPoint = new RelativePoint(0, 0, RelativeUnit.Relative),
            EndPoint = new RelativePoint(0, 1, RelativeUnit.Relative),
            GradientStops =
            [
                new GradientStop(Color.FromArgb(fillAlpha, color.R, color.G, color.B), 0),
                new GradientStop(Color.FromArgb(0, color.R, color.G, color.B), 1)
            ]
        };
        ctx.DrawGeometry(areaBrush, null, areaGeo);

        var lineGeo = new StreamGeometry();
        using (var g = lineGeo.Open())
        {
            g.BeginFigure(pts[0], isFilled: false);
            for (int i = 1; i < pts.Length; i++) g.LineTo(pts[i]);
            g.EndFigure(isClosed: false);
        }

        ctx.DrawGeometry(null, new Pen(new SolidColorBrush(Color.FromArgb(65, color.R, color.G, color.B)), 5.0, lineCap: PenLineCap.Round), lineGeo);
        ctx.DrawGeometry(null, new Pen(new SolidColorBrush(color), 2.0, lineCap: PenLineCap.Round), lineGeo);
    }
}
