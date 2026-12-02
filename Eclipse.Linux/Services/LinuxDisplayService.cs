using System.Text.RegularExpressions;

namespace EclipseLinux.Services;

public sealed record DisplayInfo(string OutputName, int Width, int Height, int CurrentHz, List<int> AvailableRates);

public sealed partial class LinuxDisplayService
{
    public async Task<DisplayInfo> ProbeAsync()
    {
        var fallback = new DisplayInfo("eDP-1", 1920, 1200, 144, [60, 144]);
        var res = await ProcessRunner.RunAsync("kscreen-doctor", "-o").ConfigureAwait(false);
        if (!res.Success || string.IsNullOrWhiteSpace(res.StdOut))
            return fallback;

        string clean = AnsiRegex().Replace(res.StdOut, "");
        string outputName = "eDP-1";
        int activeW = 1920;
        int activeH = 1200;
        int activeHz = 144;
        var allModes = new List<(int W, int H, int Hz, bool Current)>();

        foreach (string rawLine in clean.Split('\n'))
        {
            string line = rawLine.Trim();
            var outMatch = OutputRegex().Match(line);
            if (outMatch.Success)
            {
                outputName = outMatch.Groups[1].Value;
                continue;
            }

            if (line.StartsWith("Modes:", StringComparison.OrdinalIgnoreCase))
            {
                foreach (Match m in ModeRegex().Matches(line))
                {
                    if (int.TryParse(m.Groups[1].Value, out int w) &&
                        int.TryParse(m.Groups[2].Value, out int h) &&
                        double.TryParse(m.Groups[3].Value, System.Globalization.NumberStyles.Float,
                            System.Globalization.CultureInfo.InvariantCulture, out double hzRaw))
                    {
                        int hz = (int)Math.Round(hzRaw);
                        bool isCurrent = m.Groups[4].Value.Contains('*');
                        allModes.Add((w, h, hz, isCurrent));
                        if (isCurrent)
                        {
                            activeW = w;
                            activeH = h;
                            activeHz = hz;
                        }
                    }
                }
                break;
            }
        }

        var rates = allModes
            .Where(m => m.W == activeW && m.H == activeH && m.Hz is >= 48 and <= 360)
            .Select(m => m.Hz)
            .Distinct()
            .OrderBy(x => x)
            .ToList();

        if (rates.Count == 0)
            rates = [60, 144];

        return new DisplayInfo(outputName, activeW, activeH, activeHz, rates);
    }

    public async Task<bool> SetRefreshRateAsync(DisplayInfo display, int targetHz)
    {
        if (display.CurrentHz == targetHz) return true;
        string modeArg = $"output.{display.OutputName}.mode.{display.Width}x{display.Height}@{targetHz}";
        var res = await ProcessRunner.RunAsync("kscreen-doctor", modeArg).ConfigureAwait(false);
        return res.Success;
    }

    [GeneratedRegex(@"\x1B\[[0-9;]*m")]
    private static partial Regex AnsiRegex();

    [GeneratedRegex(@"^Output:\s*\d+\s+(\S+)")]
    private static partial Regex OutputRegex();

    [GeneratedRegex(@"\d+:(\d+)x(\d+)@([\d.]+)([*!]*)")]
    private static partial Regex ModeRegex();
}
