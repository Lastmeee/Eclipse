using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Effects;
using System.Windows.Threading;
using EclipseCommand.Models;

namespace EclipseCommand.Controls;

public partial class TufKeyboardControl : UserControl
{
    public static readonly DependencyProperty IsCompactLayoutProperty =
        DependencyProperty.Register(nameof(IsCompactLayout), typeof(bool), typeof(TufKeyboardControl),
            new PropertyMetadata(false, (d, _) => ((TufKeyboardControl)d).RebuildLayout()));

    public bool IsCompactLayout
    {
        get => (bool)GetValue(IsCompactLayoutProperty);
        set => SetValue(IsCompactLayoutProperty, value);
    }

    private static readonly SolidColorBrush NormalFillBrush = CreateFrozenBrush(Color.FromRgb(0x14, 0x17, 0x20));

    private readonly List<(Border Box, TextBlock Label, bool IsWasd)> _keyVisuals = new();
    private readonly DispatcherTimer _animTimer;

    private Color _baseColor = Color.FromRgb(0xF2, 0x0D, 0x2F);
    private AuraEffectMode _effectMode = AuraEffectMode.Static;
    private int _brightness = 3;
    private double _phase;
    private Color? _lastRenderedColor;
    private double _lastRenderedIntensity = -1;

    public TufKeyboardControl()
    {
        InitializeComponent();
        BuildLayout();

        _animTimer = new DispatcherTimer(DispatcherPriority.Background)
        {
            Interval = TimeSpan.FromMilliseconds(66)
        };
        _animTimer.Tick += (_, _) => AnimateStep();

        Loaded += (_, _) => UpdateAnimationTimerState();
        Unloaded += (_, _) => _animTimer.Stop();
        IsVisibleChanged += (_, _) => UpdateAnimationTimerState();
    }

    private void RebuildLayout()
    {
        BuildLayout();
        _lastRenderedColor = null;
        RenderKeys(_baseColor, _brightness / 3.0);
    }

    public void UpdateAura(Color color, AuraEffectMode mode, int brightness)
    {
        _baseColor = color;
        _effectMode = mode;
        _brightness = Math.Clamp(brightness, 0, 3);
        _lastRenderedColor = null;
        RenderKeys(_brightness == 0 ? Colors.Transparent : _baseColor, _brightness / 3.0);
        UpdateAnimationTimerState();
    }

    private void UpdateAnimationTimerState()
    {
        bool shouldAnimate = IsLoaded &&
                             IsVisible &&
                             _brightness > 0 &&
                             _effectMode is AuraEffectMode.Breathing or AuraEffectMode.ColorCycle or AuraEffectMode.Strobing;

        if (shouldAnimate)
        {
            if (!_animTimer.IsEnabled)
                _animTimer.Start();
        }
        else if (_animTimer.IsEnabled)
        {
            _animTimer.Stop();
        }
    }

    private void AnimateStep()
    {
        if (!IsVisible)
        {
            _animTimer.Stop();
            return;
        }

        double brightScale = _brightness / 3.0;
        if (_brightness == 0)
        {
            RenderKeys(Colors.Transparent, 0);
            _animTimer.Stop();
            return;
        }

        Color activeColor = _baseColor;
        double intensity = brightScale;

        switch (_effectMode)
        {
            case AuraEffectMode.Breathing:
                _phase += 0.11;
                intensity = brightScale * (0.25 + 0.75 * (0.5 + 0.5 * Math.Sin(_phase)));
                break;
            case AuraEffectMode.ColorCycle:
                _phase = (_phase + 0.018) % 1.0;
                activeColor = HsvToColor(_phase * 360.0, 0.85, 1.0);
                break;
            case AuraEffectMode.Strobing:
                _phase += 0.24;
                intensity = Math.Sin(_phase) > 0.1 ? brightScale : brightScale * 0.12;
                break;
            case AuraEffectMode.Static:
            case AuraEffectMode.ThermalReactive:
            default:
                intensity = brightScale;
                break;
        }

        RenderKeys(activeColor, intensity);
    }

    private void RenderKeys(Color color, double intensity)
    {
        if (_lastRenderedColor == color && Math.Abs(_lastRenderedIntensity - intensity) < 0.005)
            return;

        _lastRenderedColor = color;
        _lastRenderedIntensity = intensity;

        byte glowAlpha = (byte)Math.Clamp(intensity * 235, 0, 245);

        var borderColor = Color.FromArgb(glowAlpha, color.R, color.G, color.B);
        var wasdFill = Color.FromArgb((byte)Math.Clamp(intensity * 130, 22, 148), color.R, color.G, color.B);

        UnderGlow.Fill = CreateFrozenBrush(Color.FromArgb((byte)(glowAlpha / 2), color.R, color.G, color.B));

        var normalBorderBrush = CreateFrozenBrush(borderColor);
        var wasdFillBrush = CreateFrozenBrush(wasdFill);
        var textBrush = CreateFrozenBrush(Color.FromArgb(
            (byte)Math.Clamp(110 + intensity * 145, 90, 255),
            (byte)Math.Min(255, color.R + 90),
            (byte)Math.Min(255, color.G + 90),
            (byte)Math.Min(255, color.B + 90)));

        foreach (var (box, label, isWasd) in _keyVisuals)
        {
            box.BorderBrush = normalBorderBrush;
            box.Background = isWasd ? wasdFillBrush : NormalFillBrush;
            label.Foreground = textBrush;
        }
    }

    private static SolidColorBrush CreateFrozenBrush(Color color)
    {
        var brush = new SolidColorBrush(color);
        brush.Freeze();
        return brush;
    }

    private void BuildLayout()
    {
        KeysCanvas.Children.Clear();
        _keyVisuals.Clear();

        // Full-size (18.4-unit with NumPad) vs Compact 14"/16" TUF/ROG (14-unit without NumPad)
        (string Label, double WidthUnits)[][] rows = IsCompactLayout
            ?
            [
                [("ESC", 1.1), ("F1", 1), ("F2", 1), ("F3", 1), ("F4", 1), ("F5", 1), ("F6", 1), ("F7", 1), ("F8", 1), ("F9", 1), ("F10", 1), ("F11", 1), ("F12", 1), ("DEL", 1.1)],
                [("`", 1), ("1", 1), ("2", 1), ("3", 1), ("4", 1), ("5", 1), ("6", 1), ("7", 1), ("8", 1), ("9", 1), ("0", 1), ("-", 1), ("=", 1), ("BKSP", 1.8)],
                [("TAB", 1.4), ("Q", 1), ("W", 1), ("E", 1), ("R", 1), ("T", 1), ("Y", 1), ("U", 1), ("I", 1), ("O", 1), ("P", 1), ("[", 1), ("]", 1), ("\\", 1.4)],
                [("CAPS", 1.7), ("A", 1), ("S", 1), ("D", 1), ("F", 1), ("G", 1), ("H", 1), ("J", 1), ("K", 1), ("L", 1), (";", 1), ("'", 1), ("ENTER", 2.1)],
                [("SHIFT", 2.1), ("Z", 1), ("X", 1), ("C", 1), ("V", 1), ("B", 1), ("N", 1), ("M", 1), (",", 1), (".", 1), ("/", 1), ("SHIFT", 2.7)],
                [("CTRL", 1.25), ("FN", 1), ("WIN", 1.1), ("ALT", 1.25), ("SPACE", 5.2), ("ALT", 1.1), ("CTRL", 1.1), ("◄", 0.9), ("▼", 0.9), ("►", 0.9)]
            ]
            :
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

        KeysCanvas.Width = IsCompactLayout ? 360 : 476;

        const double unitW = 24.0;
        const double keyH = 16.5;
        const double gap = 2.5;

        for (int r = 0; r < rows.Length; r++)
        {
            double x = 2;
            double y = 3 + r * (keyH + gap);

            foreach (var (text, units) in rows[r])
            {
                double kw = units * unitW - gap;
                if (string.IsNullOrEmpty(text))
                {
                    x += units * unitW;
                    continue;
                }

                bool isWasd = text is "W" or "A" or "S" or "D";

                var tb = new TextBlock
                {
                    Text = text,
                    FontSize = text.Length > 2 ? 6.5 : 8,
                    FontWeight = isWasd ? FontWeights.Bold : FontWeights.Medium,
                    HorizontalAlignment = HorizontalAlignment.Center,
                    VerticalAlignment = VerticalAlignment.Center
                };

                var box = new Border
                {
                    Width = Math.Max(12, kw),
                    Height = keyH,
                    CornerRadius = new CornerRadius(3),
                    BorderThickness = new Thickness(isWasd ? 1.3 : 0.9),
                    Child = tb
                };

                if (isWasd)
                {
                    box.Effect = new DropShadowEffect
                    {
                        Color = Color.FromRgb(0xF2, 0x0D, 0x2F),
                        BlurRadius = 6,
                        ShadowDepth = 0,
                        Opacity = 0.65
                    };
                }

                Canvas.SetLeft(box, x);
                Canvas.SetTop(box, y);
                KeysCanvas.Children.Add(box);
                _keyVisuals.Add((box, tb, isWasd));

                x += units * unitW;
            }
        }
    }

    private static Color HsvToColor(double h, double s, double v)
    {
        int hi = Convert.ToInt32(Math.Floor(h / 60)) % 6;
        double f = h / 60 - Math.Floor(h / 60);
        v *= 255;
        byte vB = (byte)v;
        byte p = (byte)(v * (1 - s));
        byte q = (byte)(v * (1 - f * s));
        byte t = (byte)(v * (1 - (1 - f) * s));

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
