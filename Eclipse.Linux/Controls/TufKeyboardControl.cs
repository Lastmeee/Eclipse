using System.Globalization;
using Avalonia;
using Avalonia.Controls;
using Avalonia.Media;
using Avalonia.Threading;
using EclipseLinux.Models;

namespace EclipseLinux.Controls;

public sealed class TufKeyboardControl : Control
{
    private sealed record KeyRect(string Label, double X, double Y, double W, double H, bool IsWasd);

    private readonly List<KeyRect> _keys = [];
    private readonly DispatcherTimer _animTimer;

    private Color _baseColor = Color.FromRgb(0xF2, 0x0D, 0x2F);
    private AuraEffectMode _effectMode = AuraEffectMode.Static;
    private int _brightness = 3;
    private double _phase;
    private bool _isAttached;

    private static readonly (string Label, double WidthUnits)[][] FullRows =
    [
        [
            ("ESC", 1.1), ("F1", 1), ("F2", 1), ("F3", 1), ("F4", 1),
            ("F5", 1), ("F6", 1), ("F7", 1), ("F8", 1), ("F9", 1),
            ("F10", 1), ("F11", 1), ("F12", 1), ("DEL", 1.1),
            ("", 0.4), ("PRT", 1), ("HOM", 1), ("PGU", 1), ("PWR", 1)
        ],
        [
            ("`", 1), ("1", 1), ("2", 1), ("3", 1), ("4", 1), ("5", 1),
            ("6", 1), ("7", 1), ("8", 1), ("9", 1), ("0", 1), ("-", 1),
            ("=", 1), ("BKSP", 1.8),
            ("", 0.4), ("NUM", 1), ("/", 1), ("*", 1), ("-", 1)
        ],
        [
            ("TAB", 1.4), ("Q", 1), ("W", 1), ("E", 1), ("R", 1), ("T", 1),
            ("Y", 1), ("U", 1), ("I", 1), ("O", 1), ("P", 1), ("[", 1),
            ("]", 1), ("\\", 1.4),
            ("", 0.4), ("7", 1), ("8", 1), ("9", 1), ("+", 1)
        ],
        [
            ("CAPS", 1.7), ("A", 1), ("S", 1), ("D", 1), ("F", 1), ("G", 1),
            ("H", 1), ("J", 1), ("K", 1), ("L", 1), (";", 1), ("'", 1),
            ("ENTER", 2.1),
            ("", 0.4), ("4", 1), ("5", 1), ("6", 1), ("+", 1)
        ],
        [
            ("SHIFT", 2.1), ("Z", 1), ("X", 1), ("C", 1), ("V", 1), ("B", 1),
            ("N", 1), ("M", 1), (",", 1), (".", 1), ("/", 1), ("SHIFT", 2.7),
            ("", 0.4), ("1", 1), ("2", 1), ("3", 1), ("ENT", 1)
        ],
        [
            ("CTRL", 1.25), ("FN", 1), ("WIN", 1.1), ("ALT", 1.25),
            ("SPACE", 5.2),
            ("ALT", 1.1), ("CTRL", 1.1), ("◄", 0.9), ("▼", 0.9), ("►", 0.9),
            ("", 0.4), ("0", 2.0), (".", 1), ("ENT", 1)
        ]
    ];

    public TufKeyboardControl()
    {
        Width = 480;
        Height = 128;
        BuildLayout();

        _animTimer = new DispatcherTimer
        {
            Interval = TimeSpan.FromMilliseconds(66)
        };
        _animTimer.Tick += (_, _) =>
        {
            if (!_isAttached || !IsVisible || _brightness <= 0)
            {
                _animTimer.Stop();
                return;
            }
            _phase += 1.0;
            InvalidateVisual();
        };

        AttachedToVisualTree += (_, _) =>
        {
            _isAttached = true;
            UpdateAnimationState();
        };
        DetachedFromVisualTree += (_, _) =>
        {
            _isAttached = false;
            _animTimer.Stop();
        };
        PropertyChanged += (_, e) =>
        {
            if (e.Property == IsVisibleProperty)
                UpdateAnimationState();
        };
    }

    public void UpdateAura(Color color, AuraEffectMode mode, int brightness)
    {
        _baseColor = color;
        _effectMode = mode;
        _brightness = Math.Clamp(brightness, 0, 3);
        UpdateAnimationState();
        InvalidateVisual();
    }

    private void UpdateAnimationState()
    {
        bool shouldAnimate = _isAttached &&
                             IsVisible &&
                             _brightness > 0 &&
                             _effectMode is AuraEffectMode.Breathing or AuraEffectMode.ColorCycle or AuraEffectMode.Pulse;

        if (shouldAnimate)
        {
            if (!_animTimer.IsEnabled) _animTimer.Start();
        }
        else if (_animTimer.IsEnabled)
        {
            _animTimer.Stop();
        }
    }

    private void BuildLayout()
    {
        _keys.Clear();
        const double unitW = 24.0;
        const double keyH = 17.0;
        const double gap = 2.5;

        for (int r = 0; r < FullRows.Length; r++)
        {
            double x = 6;
            double y = 6 + r * (keyH + gap);
            foreach (var (text, units) in FullRows[r])
            {
                double kw = units * unitW - gap;
                if (string.IsNullOrEmpty(text))
                {
                    x += units * unitW;
                    continue;
                }
                bool isWasd = text is "W" or "A" or "S" or "D";
                _keys.Add(new KeyRect(text, x, y, Math.Max(12, kw), keyH, isWasd));
                x += units * unitW;
            }
        }
    }

    public override void Render(DrawingContext context)
    {
        double w = Bounds.Width > 0 ? Bounds.Width : 480;
        double h = Bounds.Height > 0 ? Bounds.Height : 128;

        // Keyboard deck background
        context.DrawRectangle(
            new SolidColorBrush(Color.FromRgb(0x0B, 0x0D, 0x12)),
            new Pen(new SolidColorBrush(Color.FromRgb(0x26, 0x2B, 0x38)), 1),
            new Rect(0, 0, w, h), 10, 10);

        double brightScale = _brightness / 3.0;
        Color activeColor = _baseColor;
        double intensity = brightScale;

        if (_brightness == 0)
        {
            activeColor = Color.FromRgb(0x2A, 0x30, 0x3C);
            intensity = 0;
        }
        else
        {
            switch (_effectMode)
            {
                case AuraEffectMode.Breathing:
                    intensity = brightScale * (0.25 + 0.75 * (0.5 + 0.5 * Math.Sin(_phase * 0.11)));
                    break;
                case AuraEffectMode.ColorCycle:
                    double hue = (_phase * 6.5) % 360.0;
                    activeColor = HsvToColor(hue, 0.85, 1.0);
                    break;
                case AuraEffectMode.Pulse:
                    intensity = Math.Sin(_phase * 0.24) > 0.1 ? brightScale : brightScale * 0.15;
                    break;
            }
        }

        byte glowAlpha = (byte)Math.Clamp(intensity * 235, 25, 245);
        byte underAlpha = (byte)Math.Clamp(intensity * 52, 0, 60);

        if (underAlpha > 0)
        {
            var underBrush = new RadialGradientBrush
            {
                Center = new RelativePoint(0.5, 0.5, RelativeUnit.Relative),
                GradientStops =
                [
                    new GradientStop(Color.FromArgb(underAlpha, activeColor.R, activeColor.G, activeColor.B), 0),
                    new GradientStop(Color.FromArgb(0, activeColor.R, activeColor.G, activeColor.B), 1)
                ]
            };
            context.FillRectangle(underBrush, new Rect(4, 4, w - 8, h - 8), 8);
        }

        var normalFill = new SolidColorBrush(Color.FromRgb(0x14, 0x17, 0x20));
        var wasdFill = new SolidColorBrush(Color.FromArgb((byte)Math.Clamp(intensity * 130, 20, 148), activeColor.R, activeColor.G, activeColor.B));
        var borderPen = new Pen(new SolidColorBrush(Color.FromArgb(glowAlpha, activeColor.R, activeColor.G, activeColor.B)), 1.0);
        var wasdPen = new Pen(new SolidColorBrush(Color.FromArgb(glowAlpha, activeColor.R, activeColor.G, activeColor.B)), 1.4);
        var textBrush = new SolidColorBrush(Color.FromArgb(
            (byte)Math.Clamp(110 + intensity * 145, 95, 255),
            (byte)Math.Min(255, activeColor.R + 95),
            (byte)Math.Min(255, activeColor.G + 95),
            (byte)Math.Min(255, activeColor.B + 95)));

        foreach (var k in _keys)
        {
            var rect = new Rect(k.X, k.Y, k.W, k.H);
            context.DrawRectangle(k.IsWasd ? wasdFill : normalFill, k.IsWasd ? wasdPen : borderPen, rect, 3, 3);

            var ft = new FormattedText(
                k.Label,
                CultureInfo.InvariantCulture,
                FlowDirection.LeftToRight,
                new Typeface(FontFamily.Default, FontStyle.Normal, k.IsWasd ? FontWeight.Bold : FontWeight.Medium),
                k.Label.Length > 2 ? 6.5 : 8.0,
                textBrush);
            context.DrawText(ft, new Point(k.X + (k.W - ft.Width) / 2.0, k.Y + (k.H - ft.Height) / 2.0));
        }
    }

    private static Color HsvToColor(double h, double s, double v)
    {
        int hi = Convert.ToInt32(Math.Floor(h / 60.0)) % 6;
        double f = h / 60.0 - Math.Floor(h / 60.0);
        v *= 255.0;
        byte vB = (byte)v;
        byte p = (byte)(v * (1.0 - s));
        byte q = (byte)(v * (1.0 - f * s));
        byte t = (byte)(v * (1.0 - (1.0 - f) * s));
        return hi switch
        {
            0 => Color.FromRgb(vB, t, p),
            1 => Color.FromRgb(q, vB, p),
            2 => Color.FromRgb(p, vB, t),
            3 => Color.FromRgb(p, q, vB),
            4 => Color.FromRgb(t, p, vB),
            _ => Color.FromRgb(vB, p, q)
        };
    }
}
