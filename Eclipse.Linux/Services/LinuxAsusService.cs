using System.Globalization;
using System.IO;
using System.Text.RegularExpressions;
using Avalonia.Media;
using EclipseLinux.Models;

namespace EclipseLinux.Services;

public sealed partial class LinuxAsusService
{
    public event Action<string>? LogMessage;

    public LinuxAsusState State { get; private set; } = new();

    public static string GetSystemModel()
    {
        try
        {
            const string path = "/sys/class/dmi/id/product_name";
            if (File.Exists(path))
            {
                string raw = File.ReadAllText(path).Trim();
                if (!string.IsNullOrWhiteSpace(raw))
                {
                    int idx = raw.IndexOf('_');
                    return idx > 0 ? raw[..idx] : raw;
                }
            }
        }
        catch { }

        return "ASUS TUF Gaming A18";
    }

    public async Task<LinuxAsusState> ProbeCapabilitiesAsync()
    {
        var next = new LinuxAsusState
        {
            ModelName = GetSystemModel()
        };

        var infoTask = ProcessRunner.RunAsync("asusctl", "info");
        var profileTask = ProcessRunner.RunAsync("asusctl", "profile get");
        var batteryTask = ProcessRunner.RunAsync("asusctl", "battery info");
        var ledsTask = ProcessRunner.RunAsync("asusctl", "leds get");
        var curveTask = ProcessRunner.RunAsync("asusctl", "fan-curve --get-enabled");
        var armouryTask = ProcessRunner.RunAsync("asusctl", "armoury list");

        await Task.WhenAll(infoTask, profileTask, batteryTask, ledsTask, curveTask, armouryTask).ConfigureAwait(false);

        var info = infoTask.Result;
        if (info.Success)
        {
            next.IsConnected = true;
            foreach (string line in info.StdOut.Split('\n'))
            {
                string trimmed = line.Trim();
                if (trimmed.StartsWith("Software version:", StringComparison.OrdinalIgnoreCase))
                    next.AsusctlVersion = trimmed.Split(':', 2)[1].Trim();
                else if (trimmed.StartsWith("Product family:", StringComparison.OrdinalIgnoreCase))
                    next.ModelName = trimmed.Split(':', 2)[1].Trim();
                else if (trimmed.StartsWith("Board name:", StringComparison.OrdinalIgnoreCase))
                    next.BoardName = trimmed.Split(':', 2)[1].Trim();
            }
            next.Summary = string.IsNullOrWhiteSpace(next.AsusctlVersion)
                ? "asusd Connected"
                : $"asusd {next.AsusctlVersion} ({next.BoardName})";
        }
        else
        {
            next.IsConnected = false;
            next.Summary = "asusd Unavailable (check systemd service)";
            Log($"asusctl info failed: {info.Combined}");
        }

        var profile = profileTask.Result;
        if (profile.Success)
        {
            var m = ActiveProfileRegex().Match(profile.StdOut);
            if (m.Success) next.ActiveProfile = ParseProfileName(m.Groups[1].Value);

            var acMatch = AcProfileRegex().Match(profile.StdOut);
            if (acMatch.Success) next.AcProfile = ParseProfileName(acMatch.Groups[1].Value);

            var batMatch = BatteryProfileRegex().Match(profile.StdOut);
            if (batMatch.Success) next.BatteryProfile = ParseProfileName(batMatch.Groups[1].Value);
        }

        var battery = batteryTask.Result;
        if (battery.Success)
        {
            var m = BatteryLimitRegex().Match(battery.StdOut);
            if (m.Success && int.TryParse(m.Groups[1].Value, out int pct))
                next.BatteryLimit = Math.Clamp(pct, 20, 100);
        }

        var leds = ledsTask.Result;
        if (leds.Success)
        {
            string lower = leds.StdOut.ToLowerInvariant();
            next.KeyboardBrightness = lower switch
            {
                _ when lower.Contains("off") => 0,
                _ when lower.Contains("low") => 1,
                _ when lower.Contains("med") => 2,
                _ => 3
            };
        }

        var curves = curveTask.Result;
        if (curves.Success)
        {
            foreach (string line in curves.StdOut.Split('\n'))
            {
                string t = line.Trim();
                if (t.StartsWith("CPU:", StringComparison.OrdinalIgnoreCase))
                {
                    next.CpuCurveEnabled = t.Contains("enabled: true", StringComparison.OrdinalIgnoreCase);
                    var pts = ParseFanCurvePoints(t);
                    if (pts.Count == 8) next.CpuCurve = pts;
                }
                else if (t.StartsWith("GPU:", StringComparison.OrdinalIgnoreCase))
                {
                    next.GpuCurveEnabled = t.Contains("enabled: true", StringComparison.OrdinalIgnoreCase);
                    var pts = ParseFanCurvePoints(t);
                    if (pts.Count == 8) next.GpuCurve = pts;
                }
            }
        }

        var armoury = armouryTask.Result;
        if (armoury.Success || !string.IsNullOrWhiteSpace(armoury.StdOut))
        {
            ParseArmouryList(armoury.StdOut, next);
        }

        State = next;
        return next;
    }

    public async Task<bool> SetPerformanceModeAsync(PerformanceMode mode)
    {
        string profileName = ToAsusctlProfile(mode);
        var res = await ProcessRunner.RunAsync("asusctl", $"profile set {profileName}").ConfigureAwait(false);
        if (res.Success)
        {
            State.ActiveProfile = mode;
            Log($"Performance profile set to {mode} ({profileName}).");
            return true;
        }
        Log($"Failed to set profile {profileName}: {res.Combined}");
        return false;
    }

    public async Task<bool> SetAcBatteryProfilesAsync(PerformanceMode acMode, PerformanceMode batteryMode)
    {
        string acName = ToAsusctlProfile(acMode);
        string batName = ToAsusctlProfile(batteryMode);
        var r1 = await ProcessRunner.RunAsync("asusctl", $"profile set -a {acName}").ConfigureAwait(false);
        var r2 = await ProcessRunner.RunAsync("asusctl", $"profile set -b {batName}").ConfigureAwait(false);
        if (r1.Success && r2.Success)
        {
            State.AcProfile = acMode;
            State.BatteryProfile = batteryMode;
            Log($"Synced power profiles: AC={acName}, Battery={batName}.");
            return true;
        }
        Log($"AC/Battery profile sync failed: {r1.Combined} {r2.Combined}".Trim());
        return false;
    }

    public async Task<bool> SetBatteryLimitAsync(int percent)
    {
        int clamped = Math.Clamp(percent, 40, 100);
        var res = await ProcessRunner.RunAsync("asusctl", $"battery limit {clamped}").ConfigureAwait(false);
        if (res.Success)
        {
            State.BatteryLimit = clamped;
            Log($"Battery charge limit set to {clamped}%.");
            return true;
        }
        Log($"Failed to set battery limit: {res.Combined}");
        return false;
    }

    public async Task<bool> ApplyFanCurveAsync(PerformanceMode mode, string fan, List<FanCurvePoint> points)
    {
        if (points.Count == 0) return false;
        string profileName = ToAsusctlProfile(mode);
        string data = string.Join(",", points.Select(p => $"{p.TemperatureC}c:{p.SpeedPercent}%"));
        string args = $"fan-curve --mod-profile {profileName} --fan {fan} --data {data} --enable-fan-curve true";
        var res = await ProcessRunner.RunAsync("asusctl", args).ConfigureAwait(false);
        if (res.Success)
        {
            Log($"Applied {fan.ToUpperInvariant()} fan curve on {profileName}: {data}");
            return true;
        }
        Log($"Fan curve apply failed ({fan}): {res.Combined}");
        return false;
    }

    public async Task<bool> SetFanCurveEnabledAsync(PerformanceMode mode, string fan, bool enabled)
    {
        string profileName = ToAsusctlProfile(mode);
        string val = enabled ? "true" : "false";
        string args = $"fan-curve --mod-profile {profileName} --fan {fan} --enable-fan-curve {val}";
        var res = await ProcessRunner.RunAsync("asusctl", args).ConfigureAwait(false);
        if (res.Success)
        {
            Log($"{fan.ToUpperInvariant()} custom curve {(enabled ? "enabled" : "disabled")} on {profileName}.");
            return true;
        }
        Log($"Failed to toggle {fan} curve: {res.Combined}");
        return false;
    }

    public async Task<bool> ResetFanCurvesAsync()
    {
        var res = await ProcessRunner.RunAsync("asusctl", "fan-curve --default").ConfigureAwait(false);
        if (res.Success)
        {
            Log("Reset fan curves for active profile to firmware defaults.");
            return true;
        }
        Log($"Failed to reset fan curves: {res.Combined}");
        return false;
    }

    public async Task<bool> SetPanelOverdriveAsync(bool enable)
    {
        int val = enable ? 1 : 0;
        var res = await ProcessRunner.RunAsync("asusctl", $"armoury set panel_overdrive {val}").ConfigureAwait(false);
        if (res.Success)
        {
            State.PanelOverdriveEnabled = enable;
            Log($"Panel Overdrive {(enable ? "enabled" : "disabled")}.");
            return true;
        }
        Log($"Panel Overdrive failed: {res.Combined}");
        return false;
    }

    public async Task<bool> SetGpuModeAsync(GpuMode mode)
    {
        string args = mode switch
        {
            GpuMode.Eco => "armoury set dgpu_disable 1",
            GpuMode.Ultimate => "armoury set gpu_mux_mode 0",
            _ => "armoury set dgpu_disable 0"
        };

        var res = await ProcessRunner.RunAsync("asusctl", args, timeoutMs: 8000).ConfigureAwait(false);
        if (res.Success)
        {
            if (mode == GpuMode.Eco) State.IsDgpuDisabled = true;
            else if (mode is GpuMode.Standard or GpuMode.Optimized) State.IsDgpuDisabled = false;
            else if (mode == GpuMode.Ultimate) State.IsMuxUltimate = true;

            Log(mode == GpuMode.Ultimate
                ? "GPU MUX set to Ultimate (reboot required to take effect)."
                : $"GPU mode switched to {mode}.");
            return true;
        }

        Log($"GPU mode switch ({mode}) failed: {res.Combined}");
        return false;
    }

    public async Task<bool> ApplyAuraAsync(AuraEffectMode mode, Color color, AuraSpeed speed, int brightness)
    {
        int clampedBrightness = Math.Clamp(brightness, 0, 3);
        string level = clampedBrightness switch
        {
            0 => "off",
            1 => "low",
            2 => "med",
            _ => "high"
        };

        var brightRes = await ProcessRunner.RunAsync("asusctl", $"leds set {level}").ConfigureAwait(false);
        if (!brightRes.Success)
            Log($"LED brightness '{level}': {brightRes.Combined}");

        string hex = $"{color.R:X2}{color.G:X2}{color.B:X2}";
        string speedArg = speed switch
        {
            AuraSpeed.Slow => "low",
            AuraSpeed.Fast => "high",
            _ => "med"
        };

        string effectArgs = mode switch
        {
            AuraEffectMode.Breathing => $"aura effect breathe --colour {hex} --colour2 0C0E13 --speed {speedArg}",
            AuraEffectMode.ColorCycle => $"aura effect rainbow-cycle --speed {speedArg}",
            AuraEffectMode.Pulse => $"aura effect pulse -c {hex}",
            _ => $"aura effect static -c {hex}"
        };

        var res = await ProcessRunner.RunAsync("asusctl", effectArgs).ConfigureAwait(false);
        if (res.Success)
        {
            State.KeyboardBrightness = clampedBrightness;
            Log($"Aura applied: {mode} #{hex} (brightness: {level}).");
            return true;
        }
        Log($"Aura apply failed: {res.Combined}");
        return false;
    }

    public async Task<bool> SetAuraPowerTufAsync(bool boot, bool awake, bool sleep)
    {
        string b = boot ? "true" : "false";
        string a = awake ? "true" : "false";
        string s = sleep ? "true" : "false";
        string args = $"aura power-tuf --keyboard --boot {b} --awake {a} --sleep {s}";
        var res = await ProcessRunner.RunAsync("asusctl", args).ConfigureAwait(false);
        if (res.Success)
        {
            Log($"TUF Aura power states updated: Boot={b}, Awake={a}, Sleep={s}.");
            return true;
        }
        Log($"TUF Aura power states failed: {res.Combined}");
        return false;
    }

    public static string ToAsusctlProfile(PerformanceMode mode) => mode switch
    {
        PerformanceMode.Silent => "Quiet",
        PerformanceMode.Turbo => "Performance",
        _ => "Balanced"
    };

    private static PerformanceMode ParseProfileName(string name) => name.Trim().ToLowerInvariant() switch
    {
        "quiet" => PerformanceMode.Silent,
        "performance" => PerformanceMode.Turbo,
        _ => PerformanceMode.Balanced
    };

    private static List<FanCurvePoint> ParseFanCurvePoints(string line)
    {
        var list = new List<FanCurvePoint>(8);
        foreach (Match m in FanPointRegex().Matches(line))
        {
            if (int.TryParse(m.Groups[1].Value, NumberStyles.Integer, CultureInfo.InvariantCulture, out int temp) &&
                int.TryParse(m.Groups[2].Value, NumberStyles.Integer, CultureInfo.InvariantCulture, out int pct))
            {
                list.Add(new FanCurvePoint
                {
                    TemperatureC = Math.Clamp(temp, 25, 100),
                    SpeedPercent = Math.Clamp(pct, 0, 100)
                });
            }
        }
        return list;
    }

    private static void ParseArmouryList(string text, LinuxAsusState state)
    {
        string? section = null;
        foreach (string rawLine in text.Split('\n'))
        {
            string line = rawLine.Trim();
            if (string.IsNullOrEmpty(line)) continue;

            if (!rawLine.StartsWith(' ') && line.EndsWith(':'))
            {
                section = line.TrimEnd(':');
                if (section == "dgpu_disable") state.SupportsEco = true;
                else if (section == "gpu_mux_mode") state.SupportsMux = true;
                else if (section == "panel_overdrive") state.SupportsPanelOverdrive = true;
                continue;
            }

            if (section is null || !line.StartsWith("current:", StringComparison.OrdinalIgnoreCase))
                continue;

            bool isOneSelected = line.Contains("(1)", StringComparison.Ordinal);
            bool isZeroSelected = line.Contains("(0)", StringComparison.Ordinal);

            if (section == "dgpu_disable" && isOneSelected)
                state.IsDgpuDisabled = true;
            else if (section == "gpu_mux_mode" && isZeroSelected)
                state.IsMuxUltimate = true;
            else if (section == "panel_overdrive" && isOneSelected)
                state.PanelOverdriveEnabled = true;
        }
    }

    private void Log(string msg) => LogMessage?.Invoke(msg);

    [GeneratedRegex(@"Active profile:\s*(\w+)", RegexOptions.IgnoreCase)]
    private static partial Regex ActiveProfileRegex();

    [GeneratedRegex(@"AC profile\s+(\w+)", RegexOptions.IgnoreCase)]
    private static partial Regex AcProfileRegex();

    [GeneratedRegex(@"Battery profile\s+(\w+)", RegexOptions.IgnoreCase)]
    private static partial Regex BatteryProfileRegex();

    [GeneratedRegex(@"(\d+)%")]
    private static partial Regex BatteryLimitRegex();

    [GeneratedRegex(@"(\d+)c:(\d+)%")]
    private static partial Regex FanPointRegex();
}
