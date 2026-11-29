using System.Globalization;
using System.Windows;
using System.Windows.Media;

namespace EclipseCommand.Services;

public sealed record UiPalettePreset(
    string Id,
    string Title,
    string Subtitle,
    string PrimaryHex,
    string AccentHex,
    bool IsLightTheme = false)
{
    public SolidColorBrush PrimaryPreviewBrush { get; } = CreateFrozenSwatchBrush(PrimaryHex);
    public SolidColorBrush AccentPreviewBrush { get; } = CreateFrozenSwatchBrush(AccentHex);

    private static SolidColorBrush CreateFrozenSwatchBrush(string hex)
    {
        var brush = new SolidColorBrush(ThemePaletteService.ParseHexOrDefault(hex, Colors.Black));
        brush.Freeze();
        return brush;
    }
}

public sealed record PaletteSwatch(string Hex, string Tooltip)
{
    public SolidColorBrush Brush { get; } = CreateFrozenBrush(Hex);

    private static SolidColorBrush CreateFrozenBrush(string hex)
    {
        var brush = new SolidColorBrush(ThemePaletteService.ParseHexOrDefault(hex, Colors.Black));
        brush.Freeze();
        return brush;
    }
}

public sealed class ThemePalette
{
    public required Color PrimaryColor { get; init; }
    public required Color AccentColor { get; init; }
    public required string PrimaryHex { get; init; }
    public required string AccentHex { get; init; }
    public required bool IsLightPrimary { get; init; }

    // Primary-derived colors
    public required Color BgObsidianColor { get; init; }
    public required Color BgCardColor { get; init; }
    public required Color BgCardElevatedColor { get; init; }
    public required Color BgInsetColor { get; init; }
    public required Color BgInputColor { get; init; }
    public required Color CardSurfaceTopColor { get; init; }
    public required Color CardSurfaceBottomColor { get; init; }
    public required Color BorderSubtleColor { get; init; }
    public required Color BorderControlColor { get; init; }
    public required Color LunarWhiteColor { get; init; }
    public required Color LunarMutedColor { get; init; }
    public required Color WindowBorderStartColor { get; init; }
    public required Color WindowBorderMidColor { get; init; }
    public required Color ChartSecondaryColor { get; init; }

    // Accent-derived colors
    public required Color CrimsonColor { get; init; }
    public required Color CrimsonBrightColor { get; init; }
    public required Color CrimsonDeepColor { get; init; }
    public required Color AccentHighlightColor { get; init; }

    // Frozen Primary-derived brushes
    public required SolidColorBrush BgObsidianBrush { get; init; }
    public required SolidColorBrush BgCardBrush { get; init; }
    public required SolidColorBrush BgCardElevatedBrush { get; init; }
    public required SolidColorBrush BgInsetBrush { get; init; }
    public required SolidColorBrush BgInputBrush { get; init; }
    public required SolidColorBrush BgPopupBrush { get; init; }
    public required SolidColorBrush BgLogBrush { get; init; }
    public required SolidColorBrush BgStatusBarBrush { get; init; }
    public required SolidColorBrush BgNavBarBrush { get; init; }
    public required SolidColorBrush BgBadgeBrush { get; init; }
    public required SolidColorBrush BgControlBrush { get; init; }
    public required SolidColorBrush BgControlHoverBrush { get; init; }
    public required SolidColorBrush BgTrackBrush { get; init; }
    public required SolidColorBrush BgScrollThumbBrush { get; init; }
    public required SolidColorBrush SubtleHoverBrush { get; init; }
    public required SolidColorBrush TraySurfaceBrush { get; init; }
    public required SolidColorBrush TrayTileBrush { get; init; }
    public required SolidColorBrush RingInnerFillBrush { get; init; }
    public required SolidColorBrush RingTrackBrush { get; init; }
    public required SolidColorBrush RingInnerBorderBrush { get; init; }
    public required SolidColorBrush HoverBadgeBgBrush { get; init; }
    public required SolidColorBrush KeyboardSurfaceBrush { get; init; }
    public required SolidColorBrush BorderSubtleBrush { get; init; }
    public required SolidColorBrush BorderControlBrush { get; init; }
    public required SolidColorBrush BorderHoverBrush { get; init; }
    public required SolidColorBrush BorderDividerBrush { get; init; }
    public required LinearGradientBrush CardSurfaceBrush { get; init; }
    public required LinearGradientBrush CardBorderBrush { get; init; }
    public required LinearGradientBrush WindowBorderBrush { get; init; }
    public required LinearGradientBrush TopAccentLineBrush { get; init; }
    public required LinearGradientBrush BannerFadeBrush { get; init; }
    public required RadialGradientBrush BannerSkyGlowBrush { get; init; }

    // Frozen Adaptive Text & Chart Brushes
    public required SolidColorBrush LunarWhiteBrush { get; init; }
    public required SolidColorBrush TextStrongBrush { get; init; }
    public required SolidColorBrush TextSecondaryBrush { get; init; }
    public required SolidColorBrush LunarMutedBrush { get; init; }
    public required SolidColorBrush TextDimBrush { get; init; }
    public required SolidColorBrush AccentForegroundBrush { get; init; }
    public required SolidColorBrush PillCheckedForegroundBrush { get; init; }
    public required SolidColorBrush BadgeSuccessTextBrush { get; init; }
    public required SolidColorBrush BadgeWarningTextBrush { get; init; }
    public required SolidColorBrush ChartSecondaryBrush { get; init; }
    public required SolidColorBrush ChartGridHorizontalBrush { get; init; }
    public required SolidColorBrush ChartGridVerticalBrush { get; init; }

    // Frozen Accent-derived Brushes
    public required SolidColorBrush CrimsonBrush { get; init; }
    public required SolidColorBrush CrimsonBrightBrush { get; init; }
    public required SolidColorBrush CrimsonDeepBrush { get; init; }
    public required SolidColorBrush AccentGlowSoftBrush { get; init; }
    public required SolidColorBrush AccentButtonGlowBrush { get; init; }
    public required SolidColorBrush AccentButtonHoverGlowBrush { get; init; }
    public required SolidColorBrush AccentPillPressedBgBrush { get; init; }
    public required SolidColorBrush AccentTagBgBrush { get; init; }
    public required SolidColorBrush AccentTagBorderBrush { get; init; }
    public required SolidColorBrush AccentTagFgBrush { get; init; }
    public required SolidColorBrush AccentBorderFocusBrush { get; init; }
    public required SolidColorBrush AccentBorderBrightBrush { get; init; }
    public required SolidColorBrush AccentBorderHoverBrush { get; init; }
    public required LinearGradientBrush NavCheckedBgBrush { get; init; }
    public required LinearGradientBrush NavCheckedBorderBrush { get; init; }
    public required LinearGradientBrush SegmentedCheckedBgBrush { get; init; }
    public required LinearGradientBrush PrimaryBtnBgBrush { get; init; }
    public required LinearGradientBrush PrimaryBtnHoverBgBrush { get; init; }
    public required SolidColorBrush PrimaryBtnPressedBgBrush { get; init; }
    public required LinearGradientBrush SliderFillBrush { get; init; }
    public required SolidColorBrush SliderThumbGlowBrush { get; init; }
    public required SolidColorBrush SliderThumbFillBrush { get; init; }
    public required SolidColorBrush SliderThumbStrokeBrush { get; init; }
    public required SolidColorBrush ToggleCheckedBgBrush { get; init; }
    public required SolidColorBrush ToggleCheckedBorderBrush { get; init; }
    public required SolidColorBrush ToggleKnobUncheckedBrush { get; init; }
    public required SolidColorBrush ToggleKnobCheckedBrush { get; init; }
    public required SolidColorBrush TextCaretBrush { get; init; }
    public required SolidColorBrush TextSelectionBrush { get; init; }
    public required SolidColorBrush ScrollThumbHoverBrush { get; init; }
    public required SolidColorBrush ScrollThumbDragBrush { get; init; }
}

/// <summary>
/// Computes a harmonious, contrast-safe WPF color and frozen-brush palette from a
/// user-chosen (Primary, Accent) color pair and applies it to ResourceDictionaries.
/// </summary>
public static class ThemePaletteService
{
    public const string DefaultPrimaryHex = "#0C0E13";
    public const string DefaultAccentHex = "#F20D2F";

    public static Color DefaultPrimaryColor => Color.FromRgb(0x0C, 0x0E, 0x13);
    public static Color DefaultAccentColor => Color.FromRgb(0xF2, 0x0D, 0x2F);

    public static IReadOnlyList<UiPalettePreset> Presets { get; } =
    [
        new("obsidian-crimson", "Obsidian & Crimson", "Default Eclipse", "#0C0E13", "#F20D2F"),
        new("carbon-cyan", "Carbon & Ice Cyan", "Arctic Stealth", "#11151D", "#38BDF8"),
        new("void-violet", "Void & Violet", "Nebula Pulse", "#120F1D", "#8B5CF6"),
        new("graphite-emerald", "Graphite & Emerald", "Tactical Jade", "#111816", "#10B981"),
        new("slate-amber", "Slate & Amber", "Solar Forge", "#16181F", "#F59E0B"),
        new("daylight-crimson", "Daylight & Crimson", "Light Contrast", "#EEF2F7", "#E11D48", IsLightTheme: true)
    ];

    public static IReadOnlyList<PaletteSwatch> PrimarySwatches { get; } =
    [
        new("#0C0E13", "Midnight Obsidian (#0C0E13)"),
        new("#11151D", "Carbon Slate (#11151D)"),
        new("#120F1D", "Deep Void (#120F1D)"),
        new("#111816", "Graphite Pine (#111816)"),
        new("#16181F", "Gunmetal (#16181F)"),
        new("#1C1216", "Dark Garnet (#1C1216)"),
        new("#E8EEF5", "Mist Daylight (#E8EEF5)"),
        new("#F8FAFC", "Pure Daylight (#F8FAFC)")
    ];

    public static IReadOnlyList<PaletteSwatch> AccentSwatches { get; } =
    [
        new("#F20D2F", "Vivid Crimson (#F20D2F)"),
        new("#FF2442", "Eclipse Scarlet (#FF2442)"),
        new("#38BDF8", "Ice Cyan (#38BDF8)"),
        new("#8B5CF6", "Nebula Violet (#8B5CF6)"),
        new("#10B981", "Emerald (#10B981)"),
        new("#F59E0B", "Solar Amber (#F59E0B)"),
        new("#EC4899", "Neon Rose (#EC4899)"),
        new("#E2E8F0", "Lunar Silver (#E2E8F0)")
    ];

    public static ThemePalette BuildPalette(string? primaryHex, string? accentHex)
    {
        Color primary = ParseHexOrDefault(primaryHex, DefaultPrimaryColor);
        Color accent = ParseHexOrDefault(accentHex, DefaultAccentColor);
        return BuildPalette(primary, accent);
    }

    public static ThemePalette BuildPalette(Color primary, Color accent)
    {
        primary = MakeOpaque(primary);
        accent = MakeOpaque(accent);

        double primaryLum = GetRelativeLuminance(primary);
        bool isLight = primaryLum >= 0.22;

        Color cardSurfaceTop;
        Color cardSurfaceBottom;
        Color bgCard;
        Color bgCardElevated;
        Color bgInset;
        Color bgInput;
        Color bgPopup;
        Color bgLog;
        Color bgStatusBar;
        Color bgBadge;
        Color bgControl;
        Color bgControlHover;
        Color bgTrack;
        Color bgScrollThumb;
        Color trayBase;
        Color trayTile;
        Color ringInnerFill;
        Color ringTrack;
        Color ringInnerBorder;
        Color borderSubtle;
        Color borderControl;
        Color borderHover;
        Color borderDivider;
        Color windowBorderStart;
        Color cardBorderStart;
        Color cardBorderMid;
        Color subtleHover;
        Color hoverBadgeBg;
        Color keyboardSurface;

        Color textPrimary;
        Color textStrong;
        Color textSecondary;
        Color textMuted;
        Color textDim;
        Color badgeSuccessText;
        Color badgeWarningText;
        Color chartSecondary;
        Color chartGridH;
        Color chartGridV;
        Color toggleKnobUnchecked;
        Color skyGlowInner;
        Color skyGlowMid;

        if (!isLight)
        {
            Color liftTarget = Colors.White;
            Color deepTarget = Colors.Black;

            bgInset = Mix(primary, liftTarget, 0.018);
            cardSurfaceBottom = Mix(primary, liftTarget, 0.018);
            bgCard = Mix(primary, liftTarget, 0.028);
            bgInput = Mix(primary, liftTarget, 0.036);
            bgPopup = Mix(primary, liftTarget, 0.032);
            cardSurfaceTop = Mix(primary, liftTarget, 0.044);
            bgCardElevated = Mix(primary, liftTarget, 0.048);
            bgStatusBar = Mix(primary, liftTarget, 0.012);
            bgLog = Mix(primary, deepTarget, 0.22);
            trayBase = Mix(primary, liftTarget, 0.010);
            trayTile = Mix(primary, liftTarget, 0.030);
            ringInnerFill = Mix(primary, liftTarget, 0.014);
            ringTrack = Mix(primary, liftTarget, 0.135);
            ringInnerBorder = Mix(primary, liftTarget, 0.075);
            bgBadge = Mix(primary, liftTarget, 0.046);
            bgControl = Mix(primary, liftTarget, 0.056);
            bgControlHover = Mix(primary, liftTarget, 0.095);
            bgTrack = Mix(primary, liftTarget, 0.105);
            bgScrollThumb = Mix(primary, liftTarget, 0.175);
            borderSubtle = Mix(primary, liftTarget, 0.115);
            borderControl = Mix(primary, liftTarget, 0.148);
            borderHover = Mix(primary, liftTarget, 0.265);
            borderDivider = Mix(primary, liftTarget, 0.092);
            windowBorderStart = Mix(primary, liftTarget, 0.21);
            cardBorderStart = Mix(primary, liftTarget, 0.195);
            cardBorderMid = Mix(primary, liftTarget, 0.09);
            subtleHover = Color.FromArgb(0x18, 0xFF, 0xFF, 0xFF);
            hoverBadgeBg = WithAlpha(bgCardElevated, 0xCC);
            keyboardSurface = Mix(primary, deepTarget, 0.15);

            textPrimary = Color.FromRgb(0xEE, 0xF2, 0xF9);
            textStrong = Color.FromRgb(0xFF, 0xFF, 0xFF);
            textSecondary = Color.FromRgb(0xD8, 0xDF, 0xEC);
            textMuted = Color.FromRgb(0x94, 0x9C, 0xAD);
            textDim = Color.FromRgb(0x7E, 0x88, 0x9D);
            badgeSuccessText = Color.FromRgb(0x6E, 0xE7, 0xB7);
            badgeWarningText = Color.FromRgb(0xFB, 0xBF, 0x24);
            chartSecondary = Color.FromRgb(0xEB, 0xF0, 0xFA);
            chartGridH = Color.FromArgb(24, 210, 220, 240);
            chartGridV = Color.FromArgb(16, 210, 220, 240);
            toggleKnobUnchecked = Color.FromRgb(0x94, 0xA3, 0xB8);
            skyGlowInner = Color.FromArgb(0x44, 0xDC, 0xE6, 0xF5);
            skyGlowMid = Color.FromArgb(0x1C, 0xE2, 0xE8, 0xF0);
        }
        else
        {
            Color slateDark = Color.FromRgb(0x0F, 0x17, 0x2A);
            Color liftTarget = Colors.White;
            bool ultraBright = primaryLum > 0.90;

            cardSurfaceTop = ultraBright ? Colors.White : Mix(primary, liftTarget, 0.72);
            cardSurfaceBottom = ultraBright ? Color.FromRgb(0xF6, 0xF8, 0xFC) : Mix(primary, liftTarget, 0.45);
            bgCard = ultraBright ? Color.FromRgb(0xFA, 0xFB, 0xFE) : Mix(primary, liftTarget, 0.58);
            bgCardElevated = Colors.White;
            bgInput = ultraBright ? Color.FromRgb(0xF7, 0xF9, 0xFC) : Mix(primary, liftTarget, 0.68);
            bgPopup = Colors.White;
            bgInset = Mix(primary, slateDark, 0.065);
            bgStatusBar = Mix(primary, slateDark, 0.055);
            bgLog = Mix(primary, slateDark, 0.095);
            trayBase = Mix(primary, liftTarget, 0.35);
            trayTile = Mix(primary, slateDark, 0.05);
            ringInnerFill = Mix(primary, slateDark, 0.045);
            ringTrack = Mix(primary, slateDark, 0.16);
            ringInnerBorder = Mix(primary, slateDark, 0.11);
            bgBadge = Mix(primary, slateDark, 0.075);
            bgControl = Mix(primary, slateDark, 0.055);
            bgControlHover = Mix(primary, slateDark, 0.105);
            bgTrack = Mix(primary, slateDark, 0.145);
            bgScrollThumb = Mix(primary, slateDark, 0.26);
            borderSubtle = Mix(primary, slateDark, 0.17);
            borderControl = Mix(primary, slateDark, 0.24);
            borderHover = Mix(primary, slateDark, 0.38);
            borderDivider = Mix(primary, slateDark, 0.14);
            windowBorderStart = Mix(primary, slateDark, 0.28);
            cardBorderStart = Mix(primary, slateDark, 0.22);
            cardBorderMid = Mix(primary, slateDark, 0.13);
            subtleHover = Color.FromArgb(0x12, 0x0F, 0x17, 0x2A);
            hoverBadgeBg = WithAlpha(bgCardElevated, 0xE8);
            keyboardSurface = Color.FromRgb(0x13, 0x17, 0x22);

            textPrimary = Color.FromRgb(0x0F, 0x17, 0x2A);
            textStrong = Color.FromRgb(0x09, 0x0D, 0x16);
            textSecondary = Color.FromRgb(0x1E, 0x29, 0x3B);
            textMuted = Color.FromRgb(0x47, 0x55, 0x69);
            textDim = Color.FromRgb(0x64, 0x74, 0x8B);
            badgeSuccessText = Color.FromRgb(0x04, 0x78, 0x57);
            badgeWarningText = Color.FromRgb(0xB4, 0x53, 0x09);
            chartSecondary = Color.FromRgb(0x33, 0x41, 0x55);
            chartGridH = Color.FromArgb(30, 15, 23, 42);
            chartGridV = Color.FromArgb(18, 15, 23, 42);
            toggleKnobUnchecked = Color.FromRgb(0x64, 0x74, 0x8B);
            skyGlowInner = Color.FromArgb(0x38, 0x0F, 0x17, 0x2A);
            skyGlowMid = Color.FromArgb(0x16, 0x33, 0x41, 0x55);
        }

        // Accent-derived tones
        Color crimsonBright = DeriveAccentBright(accent);
        Color crimsonDeep = DeriveAccentDeep(accent);
        Color accentMidDeep = Mix(accent, Colors.Black, 0.20);
        Color accentPressed = Mix(accent, Colors.Black, 0.30);
        Color accentHoverStart = Mix(accent, Colors.Black, 0.08);
        Color accentPillEnd = Mix(accent, Colors.Black, 0.12);
        Color accentBorderBright = Mix(crimsonBright, Colors.White, 0.22);
        Color accentBorderHover = Mix(crimsonBright, Colors.White, 0.38);
        Color accentHighlight = Mix(crimsonBright, Colors.White, 0.34);

        Color cardBorderEnd = Mix(bgCard, accent, 0.42);
        Color windowBorderMid = Mix(primary, accent, 0.14);

        // Contrast-safe foreground on solid accent fill & semi-transparent checked pill
        Color accentMidBlended = Mix(accentMidDeep, accent, 0.5);
        Color accentFg = ChooseContrastText(accentMidBlended, preferDarkThreshold: 0.38);

        Color checkedPillBase = BlendOver(WithAlpha(accent, 0x66), bgControl);
        Color pillCheckedFg = ChooseContrastText(checkedPillBase, preferDarkThreshold: 0.34);

        Color tagBg = WithAlpha(accent, 0x48);
        Color tagBlended = BlendOver(tagBg, bgInset);
        Color accentTagFg = isLight
            ? Mix(accent, Color.FromRgb(0x0F, 0x17, 0x2A), 0.30)
            : Mix(crimsonBright, Colors.White, 0.45);
        if (GetContrastRatio(accentTagFg, tagBlended) < 3.6)
        {
            accentTagFg = ChooseContrastText(tagBlended, preferDarkThreshold: 0.34);
        }

        Color toggleKnobChecked = ChooseContrastText(accentMidDeep, preferDarkThreshold: 0.42);
        Color sliderThumbFill = Colors.White;
        Color sliderThumbStroke = crimsonBright;

        return new ThemePalette
        {
            PrimaryColor = primary,
            AccentColor = accent,
            PrimaryHex = FormatHex(primary),
            AccentHex = FormatHex(accent),
            IsLightPrimary = isLight,

            BgObsidianColor = primary,
            BgCardColor = bgCard,
            BgCardElevatedColor = bgCardElevated,
            BgInsetColor = bgInset,
            BgInputColor = bgInput,
            CardSurfaceTopColor = cardSurfaceTop,
            CardSurfaceBottomColor = cardSurfaceBottom,
            BorderSubtleColor = borderSubtle,
            BorderControlColor = borderControl,
            LunarWhiteColor = textPrimary,
            LunarMutedColor = textMuted,
            WindowBorderStartColor = windowBorderStart,
            WindowBorderMidColor = windowBorderMid,
            ChartSecondaryColor = chartSecondary,

            CrimsonColor = accent,
            CrimsonBrightColor = crimsonBright,
            CrimsonDeepColor = crimsonDeep,
            AccentHighlightColor = accentHighlight,

            BgObsidianBrush = Freeze(new SolidColorBrush(primary)),
            BgCardBrush = Freeze(new SolidColorBrush(bgCard)),
            BgCardElevatedBrush = Freeze(new SolidColorBrush(bgCardElevated)),
            BgInsetBrush = Freeze(new SolidColorBrush(bgInset)),
            BgInputBrush = Freeze(new SolidColorBrush(bgInput)),
            BgPopupBrush = Freeze(new SolidColorBrush(bgPopup)),
            BgLogBrush = Freeze(new SolidColorBrush(bgLog)),
            BgStatusBarBrush = Freeze(new SolidColorBrush(bgStatusBar)),
            BgNavBarBrush = Freeze(new SolidColorBrush(WithAlpha(bgInset, 0xB8))),
            BgBadgeBrush = Freeze(new SolidColorBrush(bgBadge)),
            BgControlBrush = Freeze(new SolidColorBrush(bgControl)),
            BgControlHoverBrush = Freeze(new SolidColorBrush(bgControlHover)),
            BgTrackBrush = Freeze(new SolidColorBrush(bgTrack)),
            BgScrollThumbBrush = Freeze(new SolidColorBrush(bgScrollThumb)),
            SubtleHoverBrush = Freeze(new SolidColorBrush(subtleHover)),
            TraySurfaceBrush = Freeze(new SolidColorBrush(WithAlpha(trayBase, 0xF5))),
            TrayTileBrush = Freeze(new SolidColorBrush(trayTile)),
            RingInnerFillBrush = Freeze(new SolidColorBrush(ringInnerFill)),
            RingTrackBrush = Freeze(new SolidColorBrush(ringTrack)),
            RingInnerBorderBrush = Freeze(new SolidColorBrush(ringInnerBorder)),
            HoverBadgeBgBrush = Freeze(new SolidColorBrush(hoverBadgeBg)),
            KeyboardSurfaceBrush = Freeze(new SolidColorBrush(keyboardSurface)),
            BorderSubtleBrush = Freeze(new SolidColorBrush(borderSubtle)),
            BorderControlBrush = Freeze(new SolidColorBrush(borderControl)),
            BorderHoverBrush = Freeze(new SolidColorBrush(borderHover)),
            BorderDividerBrush = Freeze(new SolidColorBrush(borderDivider)),

            CardSurfaceBrush = Freeze(new LinearGradientBrush(cardSurfaceTop, cardSurfaceBottom, new Point(0, 0), new Point(0, 1))),
            CardBorderBrush = Freeze(new LinearGradientBrush(
                new GradientStopCollection
                {
                    new(cardBorderStart, 0),
                    new(cardBorderMid, 0.52),
                    new(cardBorderEnd, 1)
                },
                new Point(0, 0),
                new Point(1, 1))),
            WindowBorderBrush = Freeze(new LinearGradientBrush(
                new GradientStopCollection
                {
                    new(windowBorderStart, 0),
                    new(windowBorderMid, 0.55),
                    new(accent, 1)
                },
                new Point(0, 0),
                new Point(1, 1))),
            TopAccentLineBrush = Freeze(new LinearGradientBrush(
                new GradientStopCollection
                {
                    new(Color.FromArgb(0, accent.R, accent.G, accent.B), 0),
                    new(accent, 0.5),
                    new(Color.FromArgb(0, accent.R, accent.G, accent.B), 1)
                },
                new Point(0, 0),
                new Point(1, 0))),
            BannerFadeBrush = Freeze(new LinearGradientBrush(
                Color.FromArgb(0x00, primary.R, primary.G, primary.B),
                Color.FromArgb(0xEE, primary.R, primary.G, primary.B),
                new Point(0, 0),
                new Point(0, 1))),
            BannerSkyGlowBrush = Freeze(new RadialGradientBrush(
                new GradientStopCollection
                {
                    new(skyGlowInner, 0),
                    new(skyGlowMid, 0.45),
                    new(Color.FromArgb(0x00, primary.R, primary.G, primary.B), 1)
                })),

            LunarWhiteBrush = Freeze(new SolidColorBrush(textPrimary)),
            TextStrongBrush = Freeze(new SolidColorBrush(textStrong)),
            TextSecondaryBrush = Freeze(new SolidColorBrush(textSecondary)),
            LunarMutedBrush = Freeze(new SolidColorBrush(textMuted)),
            TextDimBrush = Freeze(new SolidColorBrush(textDim)),
            AccentForegroundBrush = Freeze(new SolidColorBrush(accentFg)),
            PillCheckedForegroundBrush = Freeze(new SolidColorBrush(pillCheckedFg)),
            BadgeSuccessTextBrush = Freeze(new SolidColorBrush(badgeSuccessText)),
            BadgeWarningTextBrush = Freeze(new SolidColorBrush(badgeWarningText)),
            ChartSecondaryBrush = Freeze(new SolidColorBrush(chartSecondary)),
            ChartGridHorizontalBrush = Freeze(new SolidColorBrush(chartGridH)),
            ChartGridVerticalBrush = Freeze(new SolidColorBrush(chartGridV)),

            CrimsonBrush = Freeze(new SolidColorBrush(accent)),
            CrimsonBrightBrush = Freeze(new SolidColorBrush(crimsonBright)),
            CrimsonDeepBrush = Freeze(new SolidColorBrush(crimsonDeep)),
            AccentGlowSoftBrush = Freeze(new SolidColorBrush(WithAlpha(accent, 0x4A))),
            AccentButtonGlowBrush = Freeze(new SolidColorBrush(WithAlpha(accent, 0x60))),
            AccentButtonHoverGlowBrush = Freeze(new SolidColorBrush(WithAlpha(crimsonBright, 0x96))),
            AccentPillPressedBgBrush = Freeze(new SolidColorBrush(WithAlpha(accent, 0x52))),
            AccentTagBgBrush = Freeze(new SolidColorBrush(tagBg)),
            AccentTagBorderBrush = Freeze(new SolidColorBrush(WithAlpha(crimsonBright, 0xAA))),
            AccentTagFgBrush = Freeze(new SolidColorBrush(accentTagFg)),
            AccentBorderFocusBrush = Freeze(new SolidColorBrush(accent)),
            AccentBorderBrightBrush = Freeze(new SolidColorBrush(accentBorderBright)),
            AccentBorderHoverBrush = Freeze(new SolidColorBrush(accentBorderHover)),
            NavCheckedBgBrush = Freeze(new LinearGradientBrush(
                WithAlpha(accent, 0x66),
                WithAlpha(accentPillEnd, 0x2A),
                new Point(0, 0),
                new Point(1, 1))),
            NavCheckedBorderBrush = Freeze(new LinearGradientBrush(
                new GradientStopCollection
                {
                    new(crimsonBright, 0),
                    new(accent, 0.6),
                    new(accentHighlight, 1)
                },
                new Point(0, 0),
                new Point(1, 1))),
            SegmentedCheckedBgBrush = Freeze(new LinearGradientBrush(
                WithAlpha(accent, 0x66),
                WithAlpha(accentPillEnd, 0x38),
                new Point(0, 0),
                new Point(1, 1))),
            PrimaryBtnBgBrush = Freeze(new LinearGradientBrush(
                accentMidDeep,
                accent,
                new Point(0, 0),
                new Point(1, 0))),
            PrimaryBtnHoverBgBrush = Freeze(new LinearGradientBrush(
                accentHoverStart,
                crimsonBright,
                new Point(0, 0),
                new Point(1, 0))),
            PrimaryBtnPressedBgBrush = Freeze(new SolidColorBrush(accentPressed)),
            SliderFillBrush = Freeze(new LinearGradientBrush(
                new GradientStopCollection
                {
                    new(crimsonDeep, 0),
                    new(accent, 0.6),
                    new(crimsonBright, 1)
                },
                new Point(0, 0),
                new Point(1, 0))),
            SliderThumbGlowBrush = Freeze(new SolidColorBrush(WithAlpha(crimsonBright, 0x99))),
            SliderThumbFillBrush = Freeze(new SolidColorBrush(sliderThumbFill)),
            SliderThumbStrokeBrush = Freeze(new SolidColorBrush(sliderThumbStroke)),
            ToggleCheckedBgBrush = Freeze(new SolidColorBrush(accentMidDeep)),
            ToggleCheckedBorderBrush = Freeze(new SolidColorBrush(crimsonBright)),
            ToggleKnobUncheckedBrush = Freeze(new SolidColorBrush(toggleKnobUnchecked)),
            ToggleKnobCheckedBrush = Freeze(new SolidColorBrush(toggleKnobChecked)),
            TextCaretBrush = Freeze(new SolidColorBrush(crimsonBright)),
            TextSelectionBrush = Freeze(new SolidColorBrush(WithAlpha(accent, 0x77))),
            ScrollThumbHoverBrush = Freeze(new SolidColorBrush(accent)),
            ScrollThumbDragBrush = Freeze(new SolidColorBrush(crimsonBright))
        };
    }

    public static void ApplyToResources(ResourceDictionary resources, ThemePalette palette)
    {
        ArgumentNullException.ThrowIfNull(resources);
        ArgumentNullException.ThrowIfNull(palette);

        resources["BgObsidianColor"] = palette.BgObsidianColor;
        resources["BgCardColor"] = palette.BgCardColor;
        resources["BgCardElevatedColor"] = palette.BgCardElevatedColor;
        resources["BgInsetColor"] = palette.BgInsetColor;
        resources["BgInputColor"] = palette.BgInputColor;
        resources["CardSurfaceTopColor"] = palette.CardSurfaceTopColor;
        resources["CardSurfaceBottomColor"] = palette.CardSurfaceBottomColor;
        resources["BorderSubtleColor"] = palette.BorderSubtleColor;
        resources["BorderControlColor"] = palette.BorderControlColor;
        resources["LunarWhiteColor"] = palette.LunarWhiteColor;
        resources["LunarMutedColor"] = palette.LunarMutedColor;
        resources["WindowBorderStartColor"] = palette.WindowBorderStartColor;
        resources["WindowBorderMidColor"] = palette.WindowBorderMidColor;
        resources["ChartSecondaryColor"] = palette.ChartSecondaryColor;

        resources["CrimsonColor"] = palette.CrimsonColor;
        resources["CrimsonBrightColor"] = palette.CrimsonBrightColor;
        resources["CrimsonDeepColor"] = palette.CrimsonDeepColor;
        resources["AccentHighlightColor"] = palette.AccentHighlightColor;

        resources["BgObsidianBrush"] = palette.BgObsidianBrush;
        resources["BgCardBrush"] = palette.BgCardBrush;
        resources["BgCardElevatedBrush"] = palette.BgCardElevatedBrush;
        resources["BgInsetBrush"] = palette.BgInsetBrush;
        resources["BgInputBrush"] = palette.BgInputBrush;
        resources["BgPopupBrush"] = palette.BgPopupBrush;
        resources["BgLogBrush"] = palette.BgLogBrush;
        resources["BgStatusBarBrush"] = palette.BgStatusBarBrush;
        resources["BgNavBarBrush"] = palette.BgNavBarBrush;
        resources["BgBadgeBrush"] = palette.BgBadgeBrush;
        resources["BgControlBrush"] = palette.BgControlBrush;
        resources["BgControlHoverBrush"] = palette.BgControlHoverBrush;
        resources["BgTrackBrush"] = palette.BgTrackBrush;
        resources["BgScrollThumbBrush"] = palette.BgScrollThumbBrush;
        resources["SubtleHoverBrush"] = palette.SubtleHoverBrush;
        resources["TraySurfaceBrush"] = palette.TraySurfaceBrush;
        resources["TrayTileBrush"] = palette.TrayTileBrush;
        resources["RingInnerFillBrush"] = palette.RingInnerFillBrush;
        resources["RingTrackBrush"] = palette.RingTrackBrush;
        resources["RingInnerBorderBrush"] = palette.RingInnerBorderBrush;
        resources["HoverBadgeBgBrush"] = palette.HoverBadgeBgBrush;
        resources["KeyboardSurfaceBrush"] = palette.KeyboardSurfaceBrush;
        resources["BorderSubtleBrush"] = palette.BorderSubtleBrush;
        resources["BorderControlBrush"] = palette.BorderControlBrush;
        resources["BorderHoverBrush"] = palette.BorderHoverBrush;
        resources["BorderDividerBrush"] = palette.BorderDividerBrush;
        resources["CardSurfaceBrush"] = palette.CardSurfaceBrush;
        resources["CardBorderBrush"] = palette.CardBorderBrush;
        resources["WindowBorderBrush"] = palette.WindowBorderBrush;
        resources["TopAccentLineBrush"] = palette.TopAccentLineBrush;
        resources["BannerFadeBrush"] = palette.BannerFadeBrush;
        resources["BannerSkyGlowBrush"] = palette.BannerSkyGlowBrush;

        resources["LunarWhiteBrush"] = palette.LunarWhiteBrush;
        resources["TextStrongBrush"] = palette.TextStrongBrush;
        resources["TextSecondaryBrush"] = palette.TextSecondaryBrush;
        resources["LunarMutedBrush"] = palette.LunarMutedBrush;
        resources["TextDimBrush"] = palette.TextDimBrush;
        resources["AccentForegroundBrush"] = palette.AccentForegroundBrush;
        resources["PillCheckedForegroundBrush"] = palette.PillCheckedForegroundBrush;
        resources["BadgeSuccessTextBrush"] = palette.BadgeSuccessTextBrush;
        resources["BadgeWarningTextBrush"] = palette.BadgeWarningTextBrush;
        resources["ChartSecondaryBrush"] = palette.ChartSecondaryBrush;
        resources["ChartGridHorizontalBrush"] = palette.ChartGridHorizontalBrush;
        resources["ChartGridVerticalBrush"] = palette.ChartGridVerticalBrush;

        resources["CrimsonBrush"] = palette.CrimsonBrush;
        resources["CrimsonBrightBrush"] = palette.CrimsonBrightBrush;
        resources["CrimsonDeepBrush"] = palette.CrimsonDeepBrush;
        resources["AccentGlowSoftBrush"] = palette.AccentGlowSoftBrush;
        resources["AccentButtonGlowBrush"] = palette.AccentButtonGlowBrush;
        resources["AccentButtonHoverGlowBrush"] = palette.AccentButtonHoverGlowBrush;
        resources["AccentPillPressedBgBrush"] = palette.AccentPillPressedBgBrush;
        resources["AccentTagBgBrush"] = palette.AccentTagBgBrush;
        resources["AccentTagBorderBrush"] = palette.AccentTagBorderBrush;
        resources["AccentTagFgBrush"] = palette.AccentTagFgBrush;
        resources["AccentBorderFocusBrush"] = palette.AccentBorderFocusBrush;
        resources["AccentBorderBrightBrush"] = palette.AccentBorderBrightBrush;
        resources["AccentBorderHoverBrush"] = palette.AccentBorderHoverBrush;
        resources["NavCheckedBgBrush"] = palette.NavCheckedBgBrush;
        resources["NavCheckedBorderBrush"] = palette.NavCheckedBorderBrush;
        resources["SegmentedCheckedBgBrush"] = palette.SegmentedCheckedBgBrush;
        resources["PrimaryBtnBgBrush"] = palette.PrimaryBtnBgBrush;
        resources["PrimaryBtnHoverBgBrush"] = palette.PrimaryBtnHoverBgBrush;
        resources["PrimaryBtnPressedBgBrush"] = palette.PrimaryBtnPressedBgBrush;
        resources["SliderFillBrush"] = palette.SliderFillBrush;
        resources["SliderThumbGlowBrush"] = palette.SliderThumbGlowBrush;
        resources["SliderThumbFillBrush"] = palette.SliderThumbFillBrush;
        resources["SliderThumbStrokeBrush"] = palette.SliderThumbStrokeBrush;
        resources["ToggleCheckedBgBrush"] = palette.ToggleCheckedBgBrush;
        resources["ToggleCheckedBorderBrush"] = palette.ToggleCheckedBorderBrush;
        resources["ToggleKnobUncheckedBrush"] = palette.ToggleKnobUncheckedBrush;
        resources["ToggleKnobCheckedBrush"] = palette.ToggleKnobCheckedBrush;
        resources["TextCaretBrush"] = palette.TextCaretBrush;
        resources["TextSelectionBrush"] = palette.TextSelectionBrush;
        resources["ScrollThumbHoverBrush"] = palette.ScrollThumbHoverBrush;
        resources["ScrollThumbDragBrush"] = palette.ScrollThumbDragBrush;
    }

    public static bool TryParseHexColor(string? hex, out Color color)
    {
        color = default;
        if (string.IsNullOrWhiteSpace(hex))
            return false;

        string trimmed = hex.Trim();
        if (trimmed.StartsWith('#'))
            trimmed = trimmed[1..];

        if (trimmed.Length == 3)
        {
            if (!TryParseHexByte($"{trimmed[0]}{trimmed[0]}", out byte r) ||
                !TryParseHexByte($"{trimmed[1]}{trimmed[1]}", out byte g) ||
                !TryParseHexByte($"{trimmed[2]}{trimmed[2]}", out byte b))
            {
                return false;
            }

            color = Color.FromRgb(r, g, b);
            return true;
        }

        if (trimmed.Length == 6)
        {
            if (!TryParseHexByte(trimmed[0..2], out byte r) ||
                !TryParseHexByte(trimmed[2..4], out byte g) ||
                !TryParseHexByte(trimmed[4..6], out byte b))
            {
                return false;
            }

            color = Color.FromRgb(r, g, b);
            return true;
        }

        if (trimmed.Length == 8)
        {
            if (!TryParseHexByte(trimmed[0..2], out _) ||
                !TryParseHexByte(trimmed[2..4], out byte r) ||
                !TryParseHexByte(trimmed[4..6], out byte g) ||
                !TryParseHexByte(trimmed[6..8], out byte b))
            {
                return false;
            }

            color = Color.FromRgb(r, g, b);
            return true;
        }

        return false;
    }

    public static Color ParseHexOrDefault(string? hex, Color fallback)
        => TryParseHexColor(hex, out Color parsed) ? parsed : MakeOpaque(fallback);

    public static string FormatHex(Color color)
        => $"#{color.R:X2}{color.G:X2}{color.B:X2}";

    public static double GetRelativeLuminance(Color color)
    {
        static double Linearize(byte channel)
        {
            double c = channel / 255.0;
            return c <= 0.04045 ? c / 12.92 : Math.Pow((c + 0.055) / 1.055, 2.4);
        }

        return 0.2126 * Linearize(color.R) +
               0.7152 * Linearize(color.G) +
               0.0722 * Linearize(color.B);
    }

    public static double GetContrastRatio(Color a, Color b)
    {
        double la = GetRelativeLuminance(a);
        double lb = GetRelativeLuminance(b);
        double lighter = Math.Max(la, lb);
        double darker = Math.Min(la, lb);
        return (lighter + 0.05) / (darker + 0.05);
    }

    public static void ColorToHsv(Color color, out double hue, out double saturation, out double value)
    {
        double r = color.R / 255.0;
        double g = color.G / 255.0;
        double b = color.B / 255.0;

        double max = Math.Max(r, Math.Max(g, b));
        double min = Math.Min(r, Math.Min(g, b));
        double delta = max - min;

        hue = 0;
        if (delta > 1e-6)
        {
            if (Math.Abs(max - r) < 1e-6)
                hue = 60.0 * (((g - b) / delta) % 6.0);
            else if (Math.Abs(max - g) < 1e-6)
                hue = 60.0 * (((b - r) / delta) + 2.0);
            else
                hue = 60.0 * (((r - g) / delta) + 4.0);

            if (hue < 0)
                hue += 360.0;
        }

        saturation = max <= 1e-6 ? 0 : delta / max;
        value = max;
    }

    public static Color HsvToColor(double hue, double saturation, double value)
    {
        double h = ((hue % 360.0) + 360.0) % 360.0;
        double s = Math.Clamp(saturation, 0.0, 1.0);
        double v = Math.Clamp(value, 0.0, 1.0);

        double c = v * s;
        double x = c * (1.0 - Math.Abs((h / 60.0) % 2.0 - 1.0));
        double m = v - c;

        (double r1, double g1, double b1) = h switch
        {
            < 60 => (c, x, 0.0),
            < 120 => (x, c, 0.0),
            < 180 => (0.0, c, x),
            < 240 => (0.0, x, c),
            < 300 => (x, 0.0, c),
            _ => (c, 0.0, x)
        };

        return Color.FromRgb(
            (byte)Math.Clamp(Math.Round((r1 + m) * 255.0), 0, 255),
            (byte)Math.Clamp(Math.Round((g1 + m) * 255.0), 0, 255),
            (byte)Math.Clamp(Math.Round((b1 + m) * 255.0), 0, 255));
    }

    public static Color Mix(Color from, Color to, double amount)
    {
        double t = Math.Clamp(amount, 0.0, 1.0);
        return Color.FromRgb(
            (byte)Math.Clamp(Math.Round(from.R + (to.R - from.R) * t), 0, 255),
            (byte)Math.Clamp(Math.Round(from.G + (to.G - from.G) * t), 0, 255),
            (byte)Math.Clamp(Math.Round(from.B + (to.B - from.B) * t), 0, 255));
    }

    private static Color DeriveAccentBright(Color accent)
    {
        ColorToHsv(accent, out double h, out double s, out double v);
        if (v > 0.88 && s < 0.22)
            return Mix(accent, Colors.White, 0.45);

        Color boosted = HsvToColor(h, Math.Max(s * 0.96, s), Math.Min(1.0, v + 0.08));
        return Mix(boosted, Colors.White, 0.12);
    }

    private static Color DeriveAccentDeep(Color accent)
    {
        ColorToHsv(accent, out double h, out double s, out double v);
        if (v < 0.22)
            return Mix(accent, Colors.Black, 0.25);

        Color deepened = HsvToColor(h, Math.Min(1.0, s * 1.04), Math.Max(0.15, v * 0.64));
        return Mix(deepened, Colors.Black, 0.08);
    }

    private static Color ChooseContrastText(Color background, double preferDarkThreshold)
    {
        Color dark = Color.FromRgb(0x0B, 0x11, 0x20);
        Color light = Colors.White;
        if (GetRelativeLuminance(background) >= preferDarkThreshold)
            return dark;

        return GetContrastRatio(light, background) >= GetContrastRatio(dark, background)
            ? light
            : dark;
    }

    private static Color BlendOver(Color foreground, Color background)
    {
        double a = foreground.A / 255.0;
        return Color.FromRgb(
            (byte)Math.Clamp(Math.Round(foreground.R * a + background.R * (1.0 - a)), 0, 255),
            (byte)Math.Clamp(Math.Round(foreground.G * a + background.G * (1.0 - a)), 0, 255),
            (byte)Math.Clamp(Math.Round(foreground.B * a + background.B * (1.0 - a)), 0, 255));
    }

    private static Color WithAlpha(Color color, byte alpha) =>
        Color.FromArgb(alpha, color.R, color.G, color.B);

    private static Color MakeOpaque(Color color) =>
        Color.FromRgb(color.R, color.G, color.B);

    private static bool TryParseHexByte(string span, out byte value) =>
        byte.TryParse(span, NumberStyles.HexNumber, CultureInfo.InvariantCulture, out value);

    private static T Freeze<T>(T freezable) where T : Freezable
    {
        if (freezable.CanFreeze && !freezable.IsFrozen)
            freezable.Freeze();
        return freezable;
    }
}
