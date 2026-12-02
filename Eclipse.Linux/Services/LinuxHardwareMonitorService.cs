using System.Globalization;
using System.IO;
using EclipseLinux.Models;

namespace EclipseLinux.Services;

public sealed class LinuxHardwareMonitorService
{
    private readonly Dictionary<string, string> _hwmonPaths = new(StringComparer.OrdinalIgnoreCase);
    private string _cpuName = "AMD Ryzen Processor";
    private string? _igpuBusyPath;
    private string? _raplEnergyPath;
    private long _prevCpuTotal;
    private long _prevCpuIdle;
    private long _prevRaplUj;
    private DateTime _prevRaplTime = DateTime.MinValue;
    private double _cachedSsdTemp;
    private DateTime _nextSsdPollUtc = DateTime.MinValue;

    public LinuxHardwareMonitorService()
    {
        DiscoverSensors();
    }

    private void DiscoverSensors()
    {
        try
        {
            const string hwmonRoot = "/sys/class/hwmon";
            if (Directory.Exists(hwmonRoot))
            {
                foreach (string dir in Directory.GetDirectories(hwmonRoot))
                {
                    string nameFile = Path.Combine(dir, "name");
                    if (!File.Exists(nameFile)) continue;
                    string name = File.ReadAllText(nameFile).Trim();
                    _hwmonPaths.TryAdd(name, dir);
                }
            }

            if (File.Exists("/proc/cpuinfo"))
            {
                foreach (string line in File.ReadLines("/proc/cpuinfo"))
                {
                    if (line.StartsWith("model name", StringComparison.OrdinalIgnoreCase))
                    {
                        int idx = line.IndexOf(':');
                        if (idx > 0)
                        {
                            _cpuName = line[(idx + 1)..].Trim();
                            break;
                        }
                    }
                }
            }

            const string drmRoot = "/sys/class/drm";
            if (Directory.Exists(drmRoot))
            {
                foreach (string card in Directory.GetDirectories(drmRoot, "card*"))
                {
                    string busy = Path.Combine(card, "device", "gpu_busy_percent");
                    if (File.Exists(busy))
                    {
                        _igpuBusyPath = busy;
                        break;
                    }
                }
            }

            const string rapl = "/sys/class/powercap/intel-rapl:0/energy_uj";
            if (File.Exists(rapl))
            {
                try
                {
                    _ = File.ReadAllText(rapl);
                    _raplEnergyPath = rapl;
                }
                catch { }
            }
        }
        catch { }
    }

    public async Task<HardwareSnapshot> SampleAsync(bool skipDgpu)
    {
        var snap = new HardwareSnapshot
        {
            CpuName = _cpuName,
            HasIgpu = _hwmonPaths.ContainsKey("amdgpu")
        };

        // CPU Temperature (k10temp / coretemp)
        if (TryReadHwmonDouble("k10temp", "temp1_input", 1000.0, out double cpuT) ||
            TryReadHwmonDouble("coretemp", "temp1_input", 1000.0, out cpuT))
        {
            snap.CpuTempC = cpuT;
            snap.HasLiveSensors = true;
        }

        // CPU Load from /proc/stat
        snap.CpuLoadPercent = ReadCpuLoadPercent();

        // CPU Clock from /proc/cpuinfo
        snap.CpuClockGhz = ReadAverageCpuGhz();

        // CPU Power (RAPL if readable)
        snap.CpuWatts = ReadRaplWatts();

        // Fans from asus hwmon
        if (TryReadHwmonInt("asus", "fan1_input", out int cpuRpm))
            snap.CpuFanRpm = cpuRpm;
        if (TryReadHwmonInt("asus", "fan2_input", out int gpuRpm))
            snap.GpuFanRpm = gpuRpm;

        // iGPU (amdgpu hwmon)
        if (snap.HasIgpu)
        {
            if (TryReadHwmonDouble("amdgpu", "temp1_input", 1000.0, out double igpuT))
                snap.IgpuTempC = igpuT;
            if (TryReadHwmonDouble("amdgpu", "power1_average", 1_000_000.0, out double igpuW) ||
                TryReadHwmonDouble("amdgpu", "power1_input", 1_000_000.0, out igpuW))
                snap.IgpuWatts = igpuW;
            if (TryReadHwmonDouble("amdgpu", "freq1_input", 1_000_000.0, out double igpuMhz))
                snap.IgpuClockMhz = igpuMhz;
            if (_igpuBusyPath is not null && TryReadDoubleFile(_igpuBusyPath, out double busy))
                snap.IgpuLoadPercent = busy;
        }

        // RAM (/proc/meminfo)
        ReadMemory(snap);

        // NVMe SSD Temp (polled every 10s)
        if (DateTime.UtcNow >= _nextSsdPollUtc)
        {
            if (TryReadHwmonDouble("nvme", "temp1_input", 1000.0, out double ssdT))
                _cachedSsdTemp = ssdT;
            _nextSsdPollUtc = DateTime.UtcNow.AddSeconds(10);
        }
        snap.SsdTempC = _cachedSsdTemp;

        // Battery & AC
        ReadBattery(snap);

        // dGPU via nvidia-smi
        if (!skipDgpu)
        {
            await ReadNvidiaAsync(snap).ConfigureAwait(false);
        }

        return snap;
    }

    private async Task ReadNvidiaAsync(HardwareSnapshot snap)
    {
        var res = await ProcessRunner.RunAsync(
            "nvidia-smi",
            "--query-gpu=name,temperature.gpu,power.draw,clocks.gr,utilization.gpu,memory.used,memory.total --format=csv,noheader,nounits",
            timeoutMs: 2500).ConfigureAwait(false);

        if (!res.Success || string.IsNullOrWhiteSpace(res.StdOut))
            return;

        string firstLine = res.StdOut.Split('\n')[0];
        string[] parts = firstLine.Split(',');
        if (parts.Length < 7) return;

        snap.HasDgpu = true;
        snap.HasLiveSensors = true;
        snap.GpuName = parts[0].Trim();
        snap.GpuTempC = ParseCsvDouble(parts[1]);
        snap.GpuWatts = ParseCsvDouble(parts[2]);
        snap.GpuClockMhz = ParseCsvDouble(parts[3]);
        snap.GpuLoadPercent = ParseCsvDouble(parts[4]);
        snap.VramUsedGb = ParseCsvDouble(parts[5]) / 1024.0;
        snap.VramTotalGb = ParseCsvDouble(parts[6]) / 1024.0;
    }

    private double ReadCpuLoadPercent()
    {
        try
        {
            if (!File.Exists("/proc/stat")) return 0;
            string? line = File.ReadLines("/proc/stat").FirstOrDefault();
            if (line is null || !line.StartsWith("cpu ", StringComparison.Ordinal)) return 0;

            string[] tokens = line.Split(' ', StringSplitOptions.RemoveEmptyEntries);
            if (tokens.Length < 5) return 0;

            long total = 0;
            for (int i = 1; i < tokens.Length; i++)
                if (long.TryParse(tokens[i], out long v)) total += v;

            long idle = 0;
            if (long.TryParse(tokens[4], out long idleVal)) idle += idleVal;
            if (tokens.Length > 5 && long.TryParse(tokens[5], out long iowaitVal)) idle += iowaitVal;

            bool firstSample = _prevCpuTotal == 0;
            long dTotal = total - _prevCpuTotal;
            long dIdle = idle - _prevCpuIdle;
            _prevCpuTotal = total;
            _prevCpuIdle = idle;

            if (firstSample || dTotal <= 0)
                return 0;

            double pct = (1.0 - (double)dIdle / dTotal) * 100.0;
            return Math.Clamp(pct, 0, 100);
        }
        catch
        {
            return 0;
        }
    }

    private static double ReadAverageCpuGhz()
    {
        try
        {
            if (!File.Exists("/proc/cpuinfo")) return 0;
            double sum = 0;
            int count = 0;
            foreach (string line in File.ReadLines("/proc/cpuinfo"))
            {
                if (line.StartsWith("cpu MHz", StringComparison.OrdinalIgnoreCase))
                {
                    int idx = line.IndexOf(':');
                    if (idx > 0 && double.TryParse(line[(idx + 1)..].Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out double mhz))
                    {
                        sum += mhz;
                        count++;
                    }
                }
            }
            return count > 0 ? (sum / count) / 1000.0 : 0;
        }
        catch
        {
            return 0;
        }
    }

    private double ReadRaplWatts()
    {
        if (_raplEnergyPath is null) return 0;
        try
        {
            if (!long.TryParse(File.ReadAllText(_raplEnergyPath).Trim(), out long uj))
                return 0;
            var now = DateTime.UtcNow;
            if (_prevRaplTime == DateTime.MinValue)
            {
                _prevRaplUj = uj;
                _prevRaplTime = now;
                return 0;
            }
            double dt = (now - _prevRaplTime).TotalSeconds;
            long duj = uj - _prevRaplUj;
            _prevRaplUj = uj;
            _prevRaplTime = now;
            if (dt <= 0.05 || duj < 0) return 0;
            return duj / 1_000_000.0 / dt;
        }
        catch
        {
            return 0;
        }
    }

    private static void ReadMemory(HardwareSnapshot snap)
    {
        try
        {
            if (!File.Exists("/proc/meminfo")) return;
            double totalKb = 0;
            double availKb = 0;
            foreach (string line in File.ReadLines("/proc/meminfo"))
            {
                if (line.StartsWith("MemTotal:", StringComparison.Ordinal))
                    totalKb = ExtractMemKb(line);
                else if (line.StartsWith("MemAvailable:", StringComparison.Ordinal))
                    availKb = ExtractMemKb(line);
                if (totalKb > 0 && availKb > 0) break;
            }
            if (totalKb > 0)
            {
                snap.RamTotalGb = totalKb / (1024.0 * 1024.0);
                snap.RamUsedGb = Math.Max(0, (totalKb - availKb) / (1024.0 * 1024.0));
            }
        }
        catch { }
    }

    private static double ExtractMemKb(string line)
    {
        string[] parts = line.Split(' ', StringSplitOptions.RemoveEmptyEntries);
        return parts.Length >= 2 && double.TryParse(parts[1], NumberStyles.Float, CultureInfo.InvariantCulture, out double v) ? v : 0;
    }

    private static void ReadBattery(HardwareSnapshot snap)
    {
        try
        {
            string? batDir = Directory.Exists("/sys/class/power_supply/BAT1")
                ? "/sys/class/power_supply/BAT1"
                : Directory.Exists("/sys/class/power_supply/BAT0")
                    ? "/sys/class/power_supply/BAT0"
                    : null;

            if (batDir is not null)
            {
                if (TryReadDoubleFile(Path.Combine(batDir, "capacity"), out double cap))
                    snap.BatteryPercent = Math.Clamp((int)Math.Round(cap), 0, 100);
                if (TryReadDoubleFile(Path.Combine(batDir, "power_now"), out double uW))
                    snap.BatteryRateWatts = uW / 1_000_000.0;
            }

            const string acOnline = "/sys/class/power_supply/ACAD/online";
            if (File.Exists(acOnline))
                snap.IsAcConnected = File.ReadAllText(acOnline).Trim() == "1";
        }
        catch { }
    }

    private bool TryReadHwmonDouble(string driverName, string fileName, double divisor, out double value)
    {
        value = 0;
        if (!_hwmonPaths.TryGetValue(driverName, out string? dir)) return false;
        string path = Path.Combine(dir, fileName);
        if (!TryReadDoubleFile(path, out double raw)) return false;
        value = raw / divisor;
        return true;
    }

    private bool TryReadHwmonInt(string driverName, string fileName, out int value)
    {
        value = 0;
        if (!_hwmonPaths.TryGetValue(driverName, out string? dir)) return false;
        string path = Path.Combine(dir, fileName);
        try
        {
            if (!File.Exists(path)) return false;
            return int.TryParse(File.ReadAllText(path).Trim(), NumberStyles.Integer, CultureInfo.InvariantCulture, out value);
        }
        catch
        {
            return false;
        }
    }

    private static bool TryReadDoubleFile(string path, out double value)
    {
        value = 0;
        try
        {
            if (!File.Exists(path)) return false;
            return double.TryParse(File.ReadAllText(path).Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out value);
        }
        catch
        {
            return false;
        }
    }

    private static double ParseCsvDouble(string raw)
    {
        string s = raw.Trim();
        return double.TryParse(s, NumberStyles.Float, CultureInfo.InvariantCulture, out double v) ? v : 0;
    }
}
