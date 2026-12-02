using System.Globalization;
using Avalonia;
using Avalonia.Controls;
using Avalonia.Input;
using Avalonia.Media;
using EclipseLinux.Models;

namespace EclipseLinux.Controls;

public sealed class FanCurveEditor : Control
{
    public static readonly StyledProperty<Color> AccentColorProperty =
        AvaloniaProperty.Register<FanCurveEditor, Color>(nameof(AccentColor), Color.FromRgb(0xF2, 0x0D, 0x2F));

    private const double PadL = 36;
    private const double PadR = 14;
    private const double PadT = 14;
    private const double PadB = 26;
    private const double MinTemp = 25;
    private const double MaxTemp = 100;

    private List<FanCurvePoint> _points = AppConfiguration.DefaultCpuCurve();
    private double _liveTempC = 50;
    private int _dragIndex = -1;
    private int _hoverIndex = -1;

    public event Action? CurveChanged;

    static FanCurveEditor()
    {
        AffectsRender<FanCurveEditor>(AccentColorProperty);
    }

    public Color AccentColor { get => GetValue(AccentColorProperty); set => SetValue(AccentColorProperty, value); }

    public void SetPoints(List<FanCurvePoint> points)
    {
        _points = points;
        InvalidateVisual();
    }

    public void SetLiveTemperature(double tempC)
    {
        if (Math.Abs(_liveTempC - tempC) < 0.3) return;
        _liveTempC = tempC;
        InvalidateVisual();
    }

    protected override void OnPointerPressed(PointerPressedEventArgs e)
    {
        base.OnPointerPressed(e);
        if (!e.GetCurrentPoint(this).Properties.IsLeftButtonPressed) return;

        var pos = e.GetPosition(this);
        int idx = FindNearestNode(pos, 18);
        if (idx >= 0)
        {
            _dragIndex = idx;
            e.Pointer.Capture(this);
            InvalidateVisual();
        }
    }

    protected override void OnPointerMoved(PointerEventArgs e)
    {
        base.OnPointerMoved(e);
        var pos = e.GetPosition(this);

        if (_dragIndex >= 0 && _dragIndex < _points.Count)
        {
            var (plotW, plotH) = GetPlotSize();
            if (plotW <= 1 || plotH <= 1) return;

            double rawT = MinTemp + ((pos.X - PadL) / plotW) * (MaxTemp - MinTemp);
            double rawP = 100.0 - ((pos.Y - PadT) / plotH) * 100.0;

            int minT = _dragIndex == 0 ? 30 : _points[_dragIndex - 1].TemperatureC + 1;
            int maxT = _dragIndex == _points.Count - 1 ? 100 : _points[_dragIndex + 1].TemperatureC - 1;
            int minP = _dragIndex == 0 ? 0 : _points[_dragIndex - 1].SpeedPercent;
            int maxP = _dragIndex == _points.Count - 1 ? 100 : _points[_dragIndex + 1].SpeedPercent;

            _points[_dragIndex].TemperatureC = Math.Clamp((int)Math.Round(rawT), minT, maxT);
            _points[_dragIndex].SpeedPercent = Math.Clamp((int)Math.Round(rawP), minP, maxP);
            InvalidateVisual();
            return;
        }

        int hover = FindNearestNode(pos, 14);
        if (hover != _hoverIndex)
        {
            _hoverIndex = hover;
            InvalidateVisual();
        }
    }

    protected override void OnPointerReleased(PointerReleasedEventArgs e)
    {
        base.OnPointerReleased(e);
        if (_dragIndex >= 0)
        {
            _dragIndex = -1;
            e.Pointer.Capture(null);
            InvalidateVisual();
            CurveChanged?.Invoke();
        }
    }

    public override void Render(DrawingContext context)
    {
        double w = Bounds.Width;
        double h = Bounds.Height;
        var (plotW, plotH) = GetPlotSize();
        if (plotW <= 10 || plotH <= 10) return;

        // Subtle interactive background catch
        context.FillRectangle(new SolidColorBrush(Color.FromRgb(0x10, 0x13, 0x1A)), new Rect(0, 0, w, h), 8);

        var hGridPen = new Pen(new SolidColorBrush(Color.FromArgb(24, 210, 220, 240)), 1.0);
        var vGridPen = new Pen(new SolidColorBrush(Color.FromArgb(18, 210, 220, 240)), 1.0);
        var labelBrush = new SolidColorBrush(Color.FromRgb(0x76, 0x80, 0x94));

        for (int pct = 0; pct <= 100; pct += 25)
        {
            double y = PadT + plotH * (1.0 - pct / 100.0);
            context.DrawLine(hGridPen, new Point(PadL, y), new Point(PadL + plotW, y));
            var ft = new FormattedText($"{pct}%", CultureInfo.InvariantCulture, FlowDirection.LeftToRight,
                new Typeface(FontFamily.Default), 10, labelBrush);
            context.DrawText(ft, new Point(4, y - ft.Height / 2.0));
        }

        for (int t = 30; t <= 100; t += 10)
        {
            double x = TempToX(t, plotW);
            context.DrawLine(vGridPen, new Point(x, PadT), new Point(x, PadT + plotH));
            var ft = new FormattedText($"{t}°", CultureInfo.InvariantCulture, FlowDirection.LeftToRight,
                new Typeface(FontFamily.Default), 10, labelBrush);
            context.DrawText(ft, new Point(x - ft.Width / 2.0, PadT + plotH + 6));
        }

        // Live temperature marker
        double liveX = TempToX(Math.Clamp(_liveTempC, MinTemp, MaxTemp), plotW);
        var livePen = new Pen(new SolidColorBrush(Color.FromArgb(140, 238, 242, 249)), 1.4,
            dashStyle: new DashStyle([4, 4], 0));
        context.DrawLine(livePen, new Point(liveX, PadT), new Point(liveX, PadT + plotH));

        if (_points.Count == 0) return;

        Color accent = AccentColor;
        var screenPts = _points.Select(p => new Point(TempToX(p.TemperatureC, plotW), PctToY(p.SpeedPercent, plotH))).ToArray();

        // Area fill
        var areaGeo = new StreamGeometry();
        using (var g = areaGeo.Open())
        {
            g.BeginFigure(new Point(screenPts[0].X, PadT + plotH), isFilled: true);
            foreach (var p in screenPts) g.LineTo(p);
            g.LineTo(new Point(screenPts[^1].X, PadT + plotH));
            g.EndFigure(isClosed: true);
        }
        var areaBrush = new LinearGradientBrush
        {
            StartPoint = new RelativePoint(0, 0, RelativeUnit.Relative),
            EndPoint = new RelativePoint(0, 1, RelativeUnit.Relative),
            GradientStops =
            [
                new GradientStop(Color.FromArgb(80, accent.R, accent.G, accent.B), 0),
                new GradientStop(Color.FromArgb(0, accent.R, accent.G, accent.B), 1)
            ]
        };
        context.DrawGeometry(areaBrush, null, areaGeo);

        // Curve line + glow
        var lineGeo = new StreamGeometry();
        using (var g = lineGeo.Open())
        {
            g.BeginFigure(screenPts[0], isFilled: false);
            for (int i = 1; i < screenPts.Length; i++) g.LineTo(screenPts[i]);
            g.EndFigure(isClosed: false);
        }
        context.DrawGeometry(null, new Pen(new SolidColorBrush(Color.FromArgb(75, accent.R, accent.G, accent.B)), 6.0, lineCap: PenLineCap.Round), lineGeo);
        context.DrawGeometry(null, new Pen(new SolidColorBrush(accent), 2.4, lineCap: PenLineCap.Round), lineGeo);

        // Draggable nodes
        var nodeFill = new SolidColorBrush(Color.FromRgb(0xF1, 0xF5, 0xF9));
        var nodeStroke = new Pen(new SolidColorBrush(accent), 2.5);
        for (int i = 0; i < screenPts.Length; i++)
        {
            bool active = i == _dragIndex || i == _hoverIndex;
            double r = active ? 7.0 : 5.5;
            if (active)
            {
                context.DrawEllipse(new SolidColorBrush(Color.FromArgb(90, accent.R, accent.G, accent.B)), null, screenPts[i], 11, 11);
            }
            context.DrawEllipse(nodeFill, nodeStroke, screenPts[i], r, r);
        }

        int badgeIdx = _dragIndex >= 0 ? _dragIndex : _hoverIndex;
        if (badgeIdx >= 0 && badgeIdx < _points.Count)
        {
            var pt = _points[badgeIdx];
            var sp = screenPts[badgeIdx];
            string label = $"{pt.TemperatureC}°C → {pt.SpeedPercent}%";
            var ft = new FormattedText(label, CultureInfo.InvariantCulture, FlowDirection.LeftToRight,
                new Typeface(FontFamily.Default, FontStyle.Normal, FontWeight.SemiBold), 11,
                new SolidColorBrush(Color.FromRgb(0xEE, 0xF2, 0xF9)));
            double bx = Math.Clamp(sp.X - ft.Width / 2.0 - 8, PadL, w - ft.Width - 20);
            double by = Math.Max(4, sp.Y - 32);
            var rect = new Rect(bx, by, ft.Width + 14, ft.Height + 6);
            context.DrawRectangle(new SolidColorBrush(Color.FromArgb(230, 19, 23, 34)),
                new Pen(new SolidColorBrush(accent), 1), rect, 5, 5);
            context.DrawText(ft, new Point(bx + 7, by + 3));
        }
    }

    private (double plotW, double plotH) GetPlotSize() =>
        (Math.Max(0, Bounds.Width - PadL - PadR), Math.Max(0, Bounds.Height - PadT - PadB));

    private static double TempToX(double temp, double plotW) =>
        PadL + plotW * ((temp - MinTemp) / (MaxTemp - MinTemp));

    private static double PctToY(double pct, double plotH) =>
        PadT + plotH * (1.0 - pct / 100.0);

    private int FindNearestNode(Point pos, double maxDist)
    {
        var (plotW, plotH) = GetPlotSize();
        if (plotW <= 1 || plotH <= 1) return -1;

        int best = -1;
        double bestDist = maxDist;
        for (int i = 0; i < _points.Count; i++)
        {
            double x = TempToX(_points[i].TemperatureC, plotW);
            double y = PctToY(_points[i].SpeedPercent, plotH);
            double dx = pos.X - x;
            double dy = pos.Y - y;
            double d = Math.Sqrt(dx * dx + dy * dy);
            if (d < bestDist)
            {
                bestDist = d;
                best = i;
            }
        }
        return best;
    }
}
