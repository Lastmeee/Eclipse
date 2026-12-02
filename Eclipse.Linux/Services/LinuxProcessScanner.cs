using System.IO;
using EclipseLinux.Models;

namespace EclipseLinux.Services;

public static class LinuxProcessScanner
{
    public static ScenarioRule? FindFirstMatchingScenario(IEnumerable<ScenarioRule> rules)
    {
        var enabled = rules.Where(r => r.IsEnabled && !string.IsNullOrWhiteSpace(r.ProcessName)).ToList();
        if (enabled.Count == 0) return null;

        var normalizedTargets = enabled
            .Select(r => (Rule: r, Target: NormalizeProcessName(r.ProcessName)))
            .Where(x => x.Target.Length > 0)
            .ToList();

        if (normalizedTargets.Count == 0) return null;

        try
        {
            foreach (string procDir in Directory.EnumerateDirectories("/proc"))
            {
                string dirName = Path.GetFileName(procDir);
                if (!int.TryParse(dirName, out _)) continue;

                string commPath = Path.Combine(procDir, "comm");
                if (File.Exists(commPath))
                {
                    string comm = NormalizeProcessName(File.ReadAllText(commPath).Trim());
                    foreach (var (rule, target) in normalizedTargets)
                    {
                        if (string.Equals(comm, target, StringComparison.OrdinalIgnoreCase))
                            return rule;
                    }
                }

                string cmdPath = Path.Combine(procDir, "cmdline");
                if (File.Exists(cmdPath))
                {
                    string raw = File.ReadAllText(cmdPath);
                    if (string.IsNullOrEmpty(raw)) continue;
                    string arg0 = raw.Split('\0', StringSplitOptions.RemoveEmptyEntries).FirstOrDefault() ?? "";
                    if (arg0.Length == 0) continue;

                    // Handle both Unix paths and Wine/Proton Windows paths (e.g. C:\Games\Cyberpunk2077.exe)
                    int slashIdx = arg0.LastIndexOfAny(['/', '\\']);
                    string exeName = slashIdx >= 0 ? arg0[(slashIdx + 1)..] : arg0;
                    string norm = NormalizeProcessName(exeName);

                    foreach (var (rule, target) in normalizedTargets)
                    {
                        if (string.Equals(norm, target, StringComparison.OrdinalIgnoreCase))
                            return rule;
                    }
                }
            }
        }
        catch { }

        return null;
    }

    private static string NormalizeProcessName(string name)
    {
        string trimmed = name.Trim();
        if (trimmed.EndsWith(".exe", StringComparison.OrdinalIgnoreCase))
            trimmed = trimmed[..^4];
        return trimmed;
    }
}
