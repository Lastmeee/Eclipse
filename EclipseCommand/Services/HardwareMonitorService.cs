using System.Management;
using System.Runtime.InteropServices;
using System.Windows.Forms;
using EclipseCommand.Models;
using LibreHardwareMonitor.Hardware;

namespace EclipseCommand.Services;

/// <summary>
/// Polls real-time CPU, GPU, Fan, RAM, Storage, and Battery telemetry via
/// LibreHardwareMonitorLib + ASUS ATKACPI fan sensors + Windows Win32/PowerStatus.
/// </summary>
public sealed class HardwareMonitorService : IDisposable
{
    private readonly AsusAcpiService _acpi;
    private readonly Func<HardwareSnapshot>? _customSampler;
    private readonly object _hwSync = new();
    private Computer _computer;
    private bool _initialized;
    private bool _hasNvidiaGpu;
    private bool _hasDiscreteAmdGpu;
    private bool _isEcoModeActive;
    private int _wakeProbeAttempts;
    private DateTime _nextNvidiaProbeUtc = DateTime.MinValue;
    private DateTime _nextStoragePollUtc = DateTime.MinValue;
    private double _cachedSsdTempC;

    public string SystemModelName { get; private set; } = "ASUS TUF Gaming A18";
    public string CpuDisplayName { get; private set; } = "AMD Ryzen Processor";
    public string GpuDisplayName { get; private set; } = "NVIDIA GeForce RTX";
    public string IgpuDisplayName { get; private set; } = "Integrated Graphics";
    public bool HasDiscreteGpu => _customSampler is not null ? _customHasDgpu : (_hasNvidiaGpu || _hasDiscreteAmdGpu);
    private readonly bool _customHasDgpu;

    public HardwareMonitorService(AsusAcpiService acpi)
    {
        _acpi = acpi;
        _computer = CreateComputer();
        Initialize();
    }

    internal HardwareMonitorService(
        AsusAcpiService acpi,
        Func<HardwareSnapshot> customSampler,
        string systemModelName,
        string cpuName,
        string gpuName,
        string igpuName,
        bool hasDiscreteGpu)
    {
        _acpi = acpi;
        _customSampler = customSampler;
        _computer = new Computer();
        SystemModelName = systemModelName;
        CpuDisplayName = cpuName;
        GpuDisplayName = gpuName;
        IgpuDisplayName = igpuName;
        _customHasDgpu = hasDiscreteGpu;
    }

    private static Computer CreateComputer() => new()
    {
        IsCpuEnabled = true,
        IsGpuEnabled = true,
        IsMemoryEnabled = false,
        IsStorageEnabled = true,
        IsBatteryEnabled = false
    };

    private void Initialize()
    {
        bool ecoActive = _acpi.IsAcpiConnected && _acpi.GetGpuEco() == 1;
        lock (_hwSync)
        {
            OpenComputerUnsafe(ecoActive);
        }

        QueryStaticWmiInfo();
    }

    /// <summary>
    /// Releases native NVML / NVAPI handles BEFORE ACPI disables the discrete GPU in Eco mode,
    /// preventing native AccessViolationException inside LibreHardwareMonitorLib.
    /// </summary>
    public void SuspendDiscreteGpu()
    {
        lock (_hwSync)
        {
            _isEcoModeActive = true;
            _hasNvidiaGpu = false;
            CloseComputerUnsafe();
        }
    }

    public void ReopenMonitoring(bool ecoActive)
    {
        lock (_hwSync)
        {
            _isEcoModeActive = ecoActive;
            _wakeProbeAttempts = 0;
            _nextNvidiaProbeUtc = ecoActive ? DateTime.MaxValue : DateTime.UtcNow.AddSeconds(2);
            CloseComputerUnsafe();
            OpenComputerUnsafe(ecoActive);
        }
    }

    private void OpenComputerUnsafe(bool ecoActive)
    {
        _isEcoModeActive = ecoActive;
        _hasNvidiaGpu = false;
        _hasDiscreteAmdGpu = false;
        string? detectedIgpu = null;
        string? detectedDgpu = null;

        try
        {
            _computer = CreateComputer();
            _computer.Open();
            _initialized = true;

            foreach (var hw in _computer.Hardware)
            {
                if (hw.HardwareType == HardwareType.Cpu)
                    CpuDisplayName = hw.Name;
                else if (hw.HardwareType == HardwareType.GpuNvidia && !ecoActive)
                {
                    detectedDgpu = hw.Name;
                    _hasNvidiaGpu = true;
                }
                else if (hw.HardwareType == HardwareType.GpuAmd)
                {
                    if (IsDiscreteAmdGpu(hw) && !ecoActive)
                    {
                        detectedDgpu ??= hw.Name;
                        _hasDiscreteAmdGpu = true;
                    }
                    else
                    {
                        detectedIgpu ??= hw.Name;
                    }
                }
                else if (hw.HardwareType == HardwareType.GpuIntel)
                {
                    detectedIgpu ??= hw.Name;
                }
            }

            if (!string.IsNullOrWhiteSpace(detectedDgpu))
                GpuDisplayName = detectedDgpu;
            if (!string.IsNullOrWhiteSpace(detectedIgpu))
                IgpuDisplayName = detectedIgpu;
        }
        catch
        {
            _initialized = false;
        }
    }

    private static bool IsDiscreteAmdGpu(IHardware hw) => IsDiscreteAmdGpuName(hw.Name);

    internal static bool IsDiscreteAmdGpuName(string name)
    {
        string upper = (name ?? string.Empty).ToUpperInvariant();
        if (upper.Contains("780M") || upper.Contains("680M") || upper.Contains("890M") ||
            upper.Contains("880M") || upper.Contains("760M") || upper.Contains("660M") ||
            upper.Contains("VEGA") || upper.Contains("RADEON(TM) GRAPHICS"))
            return false;

        return upper.Contains("RX ") || upper.Contains("RADEON RX");
    }

    private void CloseComputerUnsafe()
    {
        if (_initialized)
        {
            try { _computer.Close(); } catch { }
            _initialized = false;
        }
    }

    private void QueryStaticWmiInfo()
    {
        try
        {
            using var cs = new ManagementObjectSearcher("SELECT Manufacturer, Model FROM Win32_ComputerSystem");
            foreach (var obj in cs.Get())
            {
                string? model = obj["Model"]?.ToString();
                if (!string.IsNullOrWhiteSpace(model))
                    SystemModelName = model.Trim();
            }
        }
        catch
        {
            // Keep default label
        }

        try
        {
            if (CpuDisplayName == "AMD Ryzen Processor")
            {
                using var cpu = new ManagementObjectSearcher("SELECT Name FROM Win32_Processor");
                foreach (var obj in cpu.Get())
                {
                    string? name = obj["Name"]?.ToString();
                    if (!string.IsNullOrWhiteSpace(name))
                    {
                        CpuDisplayName = name.Trim();
                        break;
                    }
                }
            }
        }
        catch
        {
            // Ignore
        }
    }

    public HardwareSnapshot Sample()
    {
        if (_customSampler is not null)
            return _customSampler();

        var snap = new HardwareSnapshot
        {
            CpuName = CpuDisplayName,
            GpuName = GpuDisplayName,
            IgpuName = IgpuDisplayName
        };

        bool anySensorRead = false;

        lock (_hwSync)
        {
            if (_acpi.IsAcpiConnected && _acpi.Capabilities.SupportsGpuEco)
            {
                int eco = _acpi.GetGpuEco();
                if (eco == 1)
                {
                    if (!_isEcoModeActive || _hasNvidiaGpu)
                    {
                        CloseComputerUnsafe();
                        OpenComputerUnsafe(ecoActive: true);
                    }
                }
                else if (eco == 0)
                {
                    _isEcoModeActive = false;
                    if (!HasDiscreteGpu && _wakeProbeAttempts < 4 && DateTime.UtcNow >= _nextNvidiaProbeUtc)
                    {
                        _wakeProbeAttempts++;
                        _nextNvidiaProbeUtc = DateTime.UtcNow.AddSeconds(3);
                        CloseComputerUnsafe();
                        OpenComputerUnsafe(ecoActive: false);
                    }
                }
            }

            snap.CpuName = CpuDisplayName;
            snap.GpuName = GpuDisplayName;
            snap.IgpuName = IgpuDisplayName;

            if (_initialized)
            {
                DateTime nowUtc = DateTime.UtcNow;
                bool pollStorage = nowUtc >= _nextStoragePollUtc;
                if (pollStorage)
                    _nextStoragePollUtc = nowUtc.AddSeconds(10);

                try
                {
                    foreach (var hw in _computer.Hardware)
                    {
                        if (hw.HardwareType == HardwareType.GpuNvidia && _isEcoModeActive)
                            continue;

                        if (hw.HardwareType == HardwareType.Storage)
                        {
                            if (pollStorage)
                            {
                                hw.Update();
                                ReadStorageSensors(hw, snap);
                                if (snap.SsdTempC > 0)
                                    _cachedSsdTempC = snap.SsdTempC;
                            }
                            else if (_cachedSsdTempC > 0 && snap.SsdTempC == 0)
                            {
                                snap.SsdTempC = _cachedSsdTempC;
                            }
                            continue;
                        }

                        hw.Update();

                        switch (hw.HardwareType)
                        {
                            case HardwareType.Cpu:
                                ReadCpuSensors(hw, snap, ref anySensorRead);
                                break;
                            case HardwareType.GpuNvidia:
                                snap.HasDgpu = true;
                                snap.GpuName = hw.Name;
                                ReadDiscreteGpuSensors(hw, snap, ref anySensorRead);
                                break;
                            case HardwareType.GpuAmd:
                                if (IsDiscreteAmdGpu(hw) && !_isEcoModeActive)
                                {
                                    snap.HasDgpu = true;
                                    snap.GpuName = hw.Name;
                                    ReadDiscreteGpuSensors(hw, snap, ref anySensorRead);
                                }
                                else
                                {
                                    snap.HasIgpu = true;
                                    snap.IgpuName = hw.Name;
                                    ReadIntegratedGpuSensors(hw, snap, ref anySensorRead);
                                }
                                break;
                            case HardwareType.GpuIntel:
                                snap.HasIgpu = true;
                                snap.IgpuName = hw.Name;
                                ReadIntegratedGpuSensors(hw, snap, ref anySensorRead);
                                break;
                        }
                    }
                }
                catch
                {
                    // Keep partial snapshot
                }
            }
        }

        ReadSystemMemory(snap);

        // Poll ACPI fan speeds directly from ASUS EC
        int cpuFan = _acpi.GetFanRpm(isGpu: false);
        int gpuFan = _acpi.GetFanRpm(isGpu: true);
        int midFan = _acpi.Capabilities.SupportsMidFan ? _acpi.GetMidFanRpm() : -1;
        if (cpuFan > 0) snap.CpuFanRpm = cpuFan;
        if (gpuFan > 0) snap.GpuFanRpm = gpuFan;
        if (midFan > 0) snap.MidFanRpm = midFan;

        // Battery readout from WinForms SystemInformation (no WMI/LHM overhead)
        var power = System.Windows.Forms.SystemInformation.PowerStatus;
        snap.IsAcConnected = power.PowerLineStatus == PowerLineStatus.Online;
        if (power.BatteryLifePercent <= 1.0f)
            snap.BatteryPercent = (int)Math.Round(power.BatteryLifePercent * 100);

        snap.HasLiveSensors = anySensorRead || cpuFan > 0 || gpuFan > 0 || midFan > 0;
        return snap;
    }

    private static void ReadCpuSensors(IHardware hw, HardwareSnapshot snap, ref bool any)
    {
        double clockSum = 0;
        int clockCount = 0;
        foreach (var s in hw.Sensors)
        {
            if (s.Value is null || !float.IsFinite(s.Value.Value)) continue;
            float v = s.Value.Value;

            if (s.SensorType == SensorType.Temperature &&
                (s.Name.Contains("Tctl", StringComparison.OrdinalIgnoreCase) ||
                 s.Name.Contains("Package", StringComparison.OrdinalIgnoreCase) ||
                 snap.CpuTempC == 0))
            {
                snap.CpuTempC = Math.Round(v, 1);
                any = true;
            }
            else if (s.SensorType == SensorType.Power &&
                     s.Name.Contains("Package", StringComparison.OrdinalIgnoreCase))
            {
                snap.CpuWatts = Math.Round(v, 1);
                any = true;
            }
            else if (s.SensorType == SensorType.Load &&
                     s.Name.Contains("Total", StringComparison.OrdinalIgnoreCase))
            {
                snap.CpuLoadPercent = Math.Round(v, 1);
                any = true;
            }
            else if (s.SensorType == SensorType.Clock &&
                     s.Name.Contains("Core", StringComparison.OrdinalIgnoreCase) &&
                     v > 0)
            {
                clockSum += v;
                clockCount++;
            }
        }

        if (clockCount > 0)
            snap.CpuClockGhz = Math.Round((clockSum / clockCount) / 1000.0, 2);
    }

    private static void ReadDiscreteGpuSensors(IHardware hw, HardwareSnapshot snap, ref bool any)
    {
        var metrics = ExtractGpuMetrics(hw, ref any);
        snap.GpuTempC = metrics.TempC;
        snap.GpuWatts = metrics.Watts;
        snap.GpuClockMhz = metrics.ClockMhz;
        snap.GpuLoadPercent = metrics.LoadPercent;
        snap.VramUsedGb = metrics.VramUsedGb;
        snap.VramTotalGb = metrics.VramTotalGb;
        if (metrics.FanRpm > 0 && snap.GpuFanRpm == 0)
            snap.GpuFanRpm = metrics.FanRpm;
    }

    private static void ReadIntegratedGpuSensors(IHardware hw, HardwareSnapshot snap, ref bool any)
    {
        var metrics = ExtractGpuMetrics(hw, ref any);
        snap.IgpuTempC = metrics.TempC;
        snap.IgpuWatts = metrics.Watts;
        snap.IgpuClockMhz = metrics.ClockMhz;
        snap.IgpuLoadPercent = metrics.LoadPercent;
    }

    private static (double TempC, double Watts, double ClockMhz, double LoadPercent, double VramUsedGb, double VramTotalGb, int FanRpm)
        ExtractGpuMetrics(IHardware hw, ref bool any)
    {
        double tempC = 0, watts = 0, clockMhz = 0, loadPercent = 0, vramUsed = 0, vramTotal = 0;
        int fanRpm = 0;

        foreach (var s in hw.Sensors)
        {
            if (s.Value is null || !float.IsFinite(s.Value.Value)) continue;
            float v = s.Value.Value;

            if (s.SensorType == SensorType.Temperature &&
                !s.Name.Contains("Memory Junction", StringComparison.OrdinalIgnoreCase) &&
                v is > 0 and < 150 &&
                (s.Name.Contains("Core", StringComparison.OrdinalIgnoreCase) || tempC == 0))
            {
                tempC = Math.Round(v, 1);
                any = true;
            }
            else if (s.SensorType == SensorType.Power &&
                     (s.Name.Contains("Package", StringComparison.OrdinalIgnoreCase) ||
                      s.Name.Contains("GPU Core", StringComparison.OrdinalIgnoreCase) ||
                      (s.Name.Contains("GPU", StringComparison.OrdinalIgnoreCase) && watts == 0)))
            {
                watts = Math.Round(v, 1);
                any = true;
            }
            else if (s.SensorType == SensorType.Clock &&
                     s.Name.Contains("Core", StringComparison.OrdinalIgnoreCase))
            {
                clockMhz = Math.Round(v, 0);
            }
            else if (s.SensorType == SensorType.Load &&
                     s.Name.Contains("Core", StringComparison.OrdinalIgnoreCase))
            {
                loadPercent = Math.Round(v, 1);
            }
            else if (s.SensorType == SensorType.SmallData &&
                     s.Name.Contains("Memory Used", StringComparison.OrdinalIgnoreCase))
            {
                vramUsed = Math.Round(v / 1024.0, 1);
            }
            else if (s.SensorType == SensorType.SmallData &&
                     s.Name.Contains("Memory Total", StringComparison.OrdinalIgnoreCase))
            {
                vramTotal = Math.Round(v / 1024.0, 1);
            }
            else if (s.SensorType == SensorType.Fan && fanRpm == 0)
            {
                fanRpm = (int)Math.Round(v);
            }
        }

        return (tempC, watts, clockMhz, loadPercent, vramUsed, vramTotal, fanRpm);
    }

    private static void ReadSystemMemory(HardwareSnapshot snap)
    {
        var mem = new MEMORYSTATUSEX { dwLength = (uint)Marshal.SizeOf<MEMORYSTATUSEX>() };
        if (!GlobalMemoryStatusEx(ref mem) || mem.ullTotalPhys == 0)
            return;

        const double bytesPerGb = 1024.0 * 1024.0 * 1024.0;
        double totalGb = mem.ullTotalPhys / bytesPerGb;
        double usedGb = (mem.ullTotalPhys - mem.ullAvailPhys) / bytesPerGb;
        snap.RamUsedGb = Math.Round(usedGb, 1);
        snap.RamTotalGb = Math.Round(totalGb, 1);
    }

    private static void ReadStorageSensors(IHardware hw, HardwareSnapshot snap)
    {
        foreach (var s in hw.Sensors)
        {
            if (s.Value is null || !float.IsFinite(s.Value.Value) || s.SensorType != SensorType.Temperature) continue;
            if (snap.SsdTempC == 0)
                snap.SsdTempC = Math.Round(s.Value.Value, 1);
        }
    }

    [DllImport("kernel32.dll", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool GlobalMemoryStatusEx(ref MEMORYSTATUSEX lpBuffer);

    [StructLayout(LayoutKind.Sequential)]
    private struct MEMORYSTATUSEX
    {
        public uint dwLength;
        public uint dwMemoryLoad;
        public ulong ullTotalPhys;
        public ulong ullAvailPhys;
        public ulong ullTotalPageFile;
        public ulong ullAvailPageFile;
        public ulong ullTotalVirtual;
        public ulong ullAvailVirtual;
        public ulong ullAvailExtendedVirtual;
    }

    public void Dispose()
    {
        lock (_hwSync)
        {
            CloseComputerUnsafe();
        }
    }
}
