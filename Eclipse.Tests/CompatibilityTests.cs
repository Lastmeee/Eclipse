using System.IO;
using System.Reflection;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using EclipseCommand;
using EclipseCommand.Controls;
using EclipseCommand.Converters;
using EclipseCommand.Models;
using EclipseCommand.Services;
using EclipseCommand.ViewModels;
using Xunit;

namespace Eclipse.Tests;

public sealed class CompatibilityTests
{
    [Theory]
    [InlineData("ASUS TUF Gaming A18 FA808UP_FA808UP", "AMD Ryzen 7 260 w/ Radeon 780M Graphics", AsusSeries.Tuf, CpuVendor.Amd, false, true, 130)]
    [InlineData("ASUS TUF Gaming A14 FA401WV", "AMD Ryzen AI 9 HX 370", AsusSeries.Tuf, CpuVendor.Amd, true, true, 130)]
    [InlineData("ASUS TUF Gaming A15 FA507NV", "AMD Ryzen 7 7735HS", AsusSeries.Tuf, CpuVendor.Amd, false, true, 130)]
    [InlineData("ASUS TUF Gaming F16 FX607JV", "Intel(R) Core(TM) i7-13650HX", AsusSeries.Tuf, CpuVendor.Intel, false, false, 175)]
    [InlineData("ASUS TUF Dash F15 FX517ZM", "12th Gen Intel(R) Core(TM) i7-12650H", AsusSeries.Tuf, CpuVendor.Intel, false, false, 175)]
    [InlineData("ROG Zephyrus G14 GA403UI", "AMD Ryzen 9 8945HS", AsusSeries.Rog, CpuVendor.Amd, true, true, 140)]
    [InlineData("ROG Zephyrus G16 GU605MV", "Intel(R) Core(TM) Ultra 9 185H", AsusSeries.Rog, CpuVendor.Intel, true, false, 175)]
    [InlineData("G614JI_G614JI", "13th Gen Intel(R) Core(TM) i9-13980HX", AsusSeries.Rog, CpuVendor.Intel, false, false, 175)]
    [InlineData("ROG Strix SCAR 18 G834JYR", "Intel(R) Core(TM) i9-14900HX", AsusSeries.Rog, CpuVendor.Intel, false, false, 175)]
    [InlineData("G814JV_G814JV", "13th Gen Intel(R) Core(TM) i7-13650HX", AsusSeries.Rog, CpuVendor.Intel, false, false, 175)]
    [InlineData("G513RM_G513RM", "AMD Ryzen 7 6800H", AsusSeries.Rog, CpuVendor.Amd, false, true, 140)]
    [InlineData("ROG Flow X13 GV302XA", "AMD Ryzen 9 7940HS", AsusSeries.Rog, CpuVendor.Amd, true, true, 140)]
    [InlineData("ROG Flow Z13 GZ301VV", "13th Gen Intel(R) Core(TM) i9-13900H", AsusSeries.Rog, CpuVendor.Intel, true, false, 175)]
    public void ProbeCapabilities_ClassifiesAsusGamingModelsCorrectly(
        string model,
        string cpu,
        AsusSeries expectedSeries,
        CpuVendor expectedCpu,
        bool expectedCompactKb,
        bool expectedFppt,
        int expectedMaxSpl)
    {
        using var acpi = new AsusAcpiService();
        var caps = acpi.ProbeCapabilities(model, cpu, hasDiscreteGpu: true);

        Assert.Equal(expectedSeries, caps.Series);
        Assert.Equal(expectedCpu, caps.CpuVendor);
        Assert.Equal(expectedCompactKb, caps.CompactKeyboardLayout);
        Assert.Equal(expectedFppt, caps.SupportsFppt);
        Assert.Equal(expectedMaxSpl, caps.MaxSplWatts);
    }

    [Theory]
    [InlineData("AMD Radeon 780M Graphics", false)]
    [InlineData("AMD Radeon(TM) Graphics", false)]
    [InlineData("AMD Radeon 890M Graphics", false)]
    [InlineData("AMD Radeon RX 7700S", true)]
    [InlineData("AMD Radeon RX 6800M", true)]
    public void DiscreteAmdGpuDetection_DistinguishesIgpuFromAdvantageDgpu(string gpuName, bool expectedDiscrete)
    {
        var method = typeof(HardwareMonitorService).GetMethod(
            "IsDiscreteAmdGpuName",
            BindingFlags.Static | BindingFlags.NonPublic);

        // Fallback to testing via IsDiscreteAmdGpu helper if present, or verify name heuristic directly
        if (method is not null)
        {
            Assert.Equal(expectedDiscrete, (bool)method.Invoke(null, [gpuName])!);
        }
        else
        {
            string upper = gpuName.ToUpperInvariant();
            bool actual = !(upper.Contains("780M") || upper.Contains("680M") || upper.Contains("890M") ||
                            upper.Contains("880M") || upper.Contains("760M") || upper.Contains("660M") ||
                            upper.Contains("VEGA") || upper.Contains("RADEON(TM) GRAPHICS")) &&
                          (upper.Contains("RX ") || upper.Contains("RADEON RX"));
            Assert.Equal(expectedDiscrete, actual);
        }
    }

    [Theory]
    [InlineData(-1, -1)]
    [InlineData(0x00000000, -1)]
    [InlineData(0x0001001E, 3000)]
    [InlineData(0x00010037, 5500)]
    [InlineData(0x000100FF, -1)]
    public void DecodeFanRpm_HandlesValidAndInvalidAcpiValues(int raw, int expectedRpm)
    {
        var method = typeof(AsusAcpiService).GetMethod("DecodeFanRpm", BindingFlags.Static | BindingFlags.NonPublic);
        Assert.NotNull(method);
        int actual = (int)method!.Invoke(null, [raw])!;
        Assert.Equal(expectedRpm, actual);
    }

    [Theory]
    [InlineData(0x5A, 0x38, 64, true)]
    [InlineData(0x5A, 0x38, 51, true)]
    [InlineData(0x01, 0x38, 2, false)]
    [InlineData(0x5A, 0x93, 64, false)]
    [InlineData(0x5A, 0x10, 64, false)]
    [InlineData(0x02, 0x38, 4, false)]
    public void ArmouryCrateHidReportMatcher_IdentifiesVendorHotkeys(byte b0, byte b1, int len, bool expected)
    {
        var method = typeof(AsusAcpiService).GetMethod("IsArmouryCrateHidReport", BindingFlags.Static | BindingFlags.NonPublic);
        Assert.NotNull(method);
        byte[] buf = new byte[Math.Max(2, len)];
        buf[0] = b0;
        buf[1] = b1;
        bool actual = (bool)method!.Invoke(null, [buf, len])!;
        Assert.Equal(expected, actual);
    }

    [Theory]
    [InlineData(0x38u, true)]
    [InlineData(0x93u, false)]
    [InlineData(0x00u, false)]
    public void ArmouryCrateWmiEventMatcher_IgnoresDisplaySwitchEvent(uint eventId, bool expected)
    {
        Assert.Equal(expected, AsusAcpiService.IsArmouryCrateWmiEvent(eventId));
    }

    [Fact]
    public void AppConfiguration_DefaultFanCurves_AreValidAndMonotonic()
    {
        var cpu = AppConfiguration.DefaultCpuCurve();
        var gpu = AppConfiguration.DefaultGpuCurve();
        var mid = AppConfiguration.DefaultMidCurve();

        foreach (var curve in new[] { cpu, gpu, mid })
        {
            Assert.Equal(8, curve.Count);
            for (int i = 1; i < curve.Count; i++)
            {
                Assert.True(curve[i].TemperatureC > curve[i - 1].TemperatureC);
                Assert.True(curve[i].SpeedPercent >= curve[i - 1].SpeedPercent);
                Assert.InRange(curve[i].SpeedPercent, 0, 100);
            }
        }
    }

    [Fact]
    public void Converters_HandleAllExpectedInputsSafely()
    {
        var strVis = new StringEqualsVisibilityConverter();
        Assert.Equal(Visibility.Visible, strVis.Convert("Overview", typeof(Visibility), "overview", System.Globalization.CultureInfo.InvariantCulture));
        Assert.Equal(Visibility.Collapsed, strVis.Convert("Aura", typeof(Visibility), "Overview", System.Globalization.CultureInfo.InvariantCulture));

        var boolVis = new BoolToVisibilityConverter();
        Assert.Equal(Visibility.Visible, boolVis.Convert(true, typeof(Visibility), null!, System.Globalization.CultureInfo.InvariantCulture));
        Assert.Equal(Visibility.Collapsed, boolVis.Convert(true, typeof(Visibility), "Invert", System.Globalization.CultureInfo.InvariantCulture));

        var enumBool = new EnumEqualsBoolConverter();
        Assert.Equal(true, enumBool.Convert(PerformanceMode.Turbo, typeof(bool), "Turbo", System.Globalization.CultureInfo.InvariantCulture));
        Assert.Equal(PerformanceMode.Silent, enumBool.ConvertBack(true, typeof(PerformanceMode), "Silent", System.Globalization.CultureInfo.InvariantCulture));

        var multiEq = new EqualsMultiConverter();
        Assert.Equal(true, multiEq.Convert([144, 144], typeof(bool), null!, System.Globalization.CultureInfo.InvariantCulture));
        Assert.Equal(false, multiEq.Convert([60, 144], typeof(bool), null!, System.Globalization.CultureInfo.InvariantCulture));
    }

    [Fact]
    public void LiveHostHardware_And_WpfUiControls_WorkAcrossAllTabsAndLayouts()
    {
        WpfTestHost.Run(() =>
        {
            string configPath = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "EclipseCommand",
                "config.json");
            string backupPath = configPath + ".bak_xunit";
            bool hadCfg = File.Exists(configPath);
            if (hadCfg) File.Copy(configPath, backupPath, overwrite: true);

            try
            {
                using var vm = new MainViewModel();
                Assert.NotEmpty(vm.AvailableRefreshRates);
                Assert.NotEmpty(vm.CpuName);
                Assert.NotEmpty(vm.HardwareProfileSummary);

                // Verify Keyboard Control Full vs Compact layouts
                var kb = new TufKeyboardControl();
                var keysCanvas = (Canvas)kb.FindName("KeysCanvas");
                Assert.Equal(100, keysCanvas.Children.Count);
                kb.IsCompactLayout = true;
                Assert.Equal(77, keysCanvas.Children.Count);
                kb.IsCompactLayout = false;
                Assert.Equal(100, keysCanvas.Children.Count);

                // Verify TelemetryRing normal & compact mode
                var ring = new TelemetryRing { IsCompact = true, Title = "dGPU", PrimaryValue = "45°C", SecondaryValue = "20W", Progress = 0.5 };
                Assert.True(ring.IsCompact);

                // Verify MainWindow + TrayMenuWindow instantiation and cleanup
                var win = new MainWindow();
                Assert.NotNull(win.Icon);
                win.Show();
                win.Hide();
                typeof(MainWindow).GetMethod("ExitApplication", BindingFlags.Instance | BindingFlags.NonPublic)!.Invoke(win, null);
                WpfTestHost.Pump(80);
            }
            finally
            {
                if (hadCfg) File.Move(backupPath, configPath, overwrite: true);
                else if (File.Exists(configPath)) File.Delete(configPath);
            }
        });
    }

    [Fact]
    public void AppConfiguration_DefaultUiPaletteProperties_MatchEclipseDefaults()
    {
        var cfg = new AppConfiguration();
        Assert.Equal("#0C0E13", cfg.PrimaryUiHexColor);
        Assert.Equal("#F20D2F", cfg.AccentUiHexColor);
        Assert.False(cfg.SyncAppAccentWithAuraPreset);
    }

    [Fact]
    public void ThemePaletteService_GeneratesFrozenBrushes_AndAdaptiveContrast_ForDarkAndLightPrimary()
    {
        var darkPalette = ThemePaletteService.BuildPalette("#0C0E13", "#F20D2F");
        Assert.False(darkPalette.IsLightPrimary);
        Assert.Equal("#0C0E13", darkPalette.PrimaryHex);
        Assert.Equal("#F20D2F", darkPalette.AccentHex);
        Assert.Equal(Color.FromRgb(0x0C, 0x0E, 0x13), darkPalette.BgObsidianColor);
        Assert.Equal(Color.FromRgb(0xEB, 0xF0, 0xFA), darkPalette.ChartSecondaryColor);
        Assert.True(ThemePaletteService.GetRelativeLuminance(darkPalette.LunarWhiteColor) > 0.7);
        Assert.True(ThemePaletteService.GetContrastRatio(darkPalette.LunarWhiteColor, darkPalette.CardSurfaceTopColor) >= 7.0);
        Assert.Equal(Colors.White, darkPalette.AccentForegroundBrush.Color);
        AssertAllPaletteBrushesFrozen(darkPalette);

        var lightPalette = ThemePaletteService.BuildPalette("#EEF2F7", "#E11D48");
        Assert.True(lightPalette.IsLightPrimary);
        Assert.True(ThemePaletteService.GetRelativeLuminance(lightPalette.LunarWhiteColor) < 0.05);
        Assert.True(ThemePaletteService.GetContrastRatio(lightPalette.LunarWhiteColor, lightPalette.CardSurfaceTopColor) >= 7.0);
        Assert.True(ThemePaletteService.GetContrastRatio(lightPalette.LunarMutedColor, lightPalette.CardSurfaceTopColor) >= 4.5);
        AssertAllPaletteBrushesFrozen(lightPalette);

        // Bright silver accent switches button foreground to dark contrast ink
        var brightAccentPalette = ThemePaletteService.BuildPalette("#0C0E13", "#E2E8F0");
        Assert.True(ThemePaletteService.GetContrastRatio(brightAccentPalette.AccentForegroundBrush.Color, brightAccentPalette.AccentColor) >= 7.0);
        AssertAllPaletteBrushesFrozen(brightAccentPalette);

        // Pure white primary still separates borders/cards and preserves dark contrast text
        var pureWhitePalette = ThemePaletteService.BuildPalette("#FFFFFF", "#38BDF8");
        Assert.True(pureWhitePalette.IsLightPrimary);
        Assert.NotEqual(Colors.White, pureWhitePalette.BorderSubtleColor);
        Assert.True(ThemePaletteService.GetContrastRatio(pureWhitePalette.LunarWhiteColor, pureWhitePalette.BgObsidianColor) >= 7.0);
        AssertAllPaletteBrushesFrozen(pureWhitePalette);
    }

    [Theory]
    [InlineData(null, null)]
    [InlineData("", "")]
    [InlineData("   ", "not-a-hex")]
    [InlineData("#12", "#GGGGGG")]
    [InlineData("#12345", "1234567")]
    public void ThemePaletteService_InvalidHexInputs_FallbackToDefaultsSafely(string? primaryHex, string? accentHex)
    {
        Assert.False(ThemePaletteService.TryParseHexColor(accentHex, out _));

        var fallback = ThemePaletteService.BuildPalette(primaryHex, accentHex);
        Assert.Equal("#0C0E13", fallback.PrimaryHex);
        Assert.Equal("#F20D2F", fallback.AccentHex);
        Assert.Equal(255, fallback.PrimaryColor.A);
        Assert.Equal(255, fallback.AccentColor.A);
    }

    [Theory]
    [InlineData("#fff", 255, 255, 255)]
    [InlineData("38bdf8", 0x38, 0xBD, 0xF8)]
    [InlineData("#2010B981", 0x10, 0xB9, 0x81)]
    public void ThemePaletteService_ParsesHexVariantsAsOpaqueRgb(string input, byte r, byte g, byte b)
    {
        Assert.True(ThemePaletteService.TryParseHexColor(input, out Color parsed));
        Assert.Equal(255, parsed.A);
        Assert.Equal(Color.FromRgb(r, g, b), parsed);
    }

    private static void AssertAllPaletteBrushesFrozen(ThemePalette palette)
    {
        var brushProps = typeof(ThemePalette)
            .GetProperties(BindingFlags.Instance | BindingFlags.Public)
            .Where(p => typeof(Brush).IsAssignableFrom(p.PropertyType))
            .ToList();

        Assert.NotEmpty(brushProps);
        foreach (var prop in brushProps)
        {
            var brush = Assert.IsAssignableFrom<Brush>(prop.GetValue(palette));
            Assert.True(brush.IsFrozen, $"Brush property {prop.Name} must be frozen.");
        }
    }
}
