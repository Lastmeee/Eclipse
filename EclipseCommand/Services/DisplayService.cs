using System.Runtime.InteropServices;

namespace EclipseCommand.Services;

/// <summary>
/// Enumerates and switches display refresh rates (e.g. 60Hz, 144Hz, 165Hz, 240Hz, 300Hz)
/// on the ASUS TUF / ROG primary panel using Win32 Display APIs.
/// </summary>
public sealed class DisplayService
{
    private const int EnumCurrentSettings = -1;
    private const int DmDisplayFrequency = 0x00400000;
    private const int CdsUpdateregistry = 0x00000001;
    private const int DispChangeSuccessful = 0;

    private readonly Func<List<int>>? _ratesProvider;
    private readonly Func<int>? _currentProvider;
    private readonly Func<int, bool>? _setRateHandler;

    public DisplayService()
    {
    }

    internal DisplayService(
        Func<List<int>> ratesProvider,
        Func<int> currentProvider,
        Func<int, bool> setRateHandler)
    {
        _ratesProvider = ratesProvider;
        _currentProvider = currentProvider;
        _setRateHandler = setRateHandler;
    }

    public List<int> GetAvailableRefreshRates()
    {
        if (_ratesProvider is not null)
            return _ratesProvider();

        var rates = new SortedSet<int>();
        var dm = CreateDevMode();
        int i = 0;

        while (EnumDisplaySettings(null, i++, ref dm))
        {
            if (dm.dmDisplayFrequency is >= 48 and <= 360)
                rates.Add(dm.dmDisplayFrequency);
        }

        if (rates.Count == 0)
        {
            rates.Add(60);
            rates.Add(144);
        }

        return rates.ToList();
    }

    public int GetCurrentRefreshRate()
    {
        if (_currentProvider is not null)
            return _currentProvider();

        var dm = CreateDevMode();
        if (EnumDisplaySettings(null, EnumCurrentSettings, ref dm))
            return dm.dmDisplayFrequency;
        return 144;
    }

    public bool SetRefreshRate(int targetHz)
    {
        if (_setRateHandler is not null)
            return _setRateHandler(targetHz);
        var current = CreateDevMode();
        if (!EnumDisplaySettings(null, EnumCurrentSettings, ref current))
            return false;

        if (current.dmDisplayFrequency == targetHz)
            return true;

        var candidate = CreateDevMode();
        int i = 0;
        while (EnumDisplaySettings(null, i++, ref candidate))
        {
            if (candidate.dmPelsWidth == current.dmPelsWidth &&
                candidate.dmPelsHeight == current.dmPelsHeight &&
                candidate.dmBitsPerPel == current.dmBitsPerPel &&
                candidate.dmDisplayFrequency == targetHz)
            {
                candidate.dmFields = DmDisplayFrequency;
                int res = ChangeDisplaySettingsEx(null, ref candidate, IntPtr.Zero, CdsUpdateregistry, IntPtr.Zero);
                return res == DispChangeSuccessful;
            }
        }

        return false;
    }

    private static DEVMODE CreateDevMode()
    {
        var dm = new DEVMODE();
        dm.dmSize = (short)Marshal.SizeOf<DEVMODE>();
        return dm;
    }

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern bool EnumDisplaySettings(string? lpszDeviceName, int iModeNum, ref DEVMODE lpDevMode);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern int ChangeDisplaySettingsEx(
        string? lpszDeviceName,
        ref DEVMODE lpDevMode,
        IntPtr hwnd,
        int dwflags,
        IntPtr lParam);

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    private struct DEVMODE
    {
        private const int CchDeviceName = 32;
        private const int CchFormName = 32;

        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = CchDeviceName)]
        public string dmDeviceName;
        public short dmSpecVersion;
        public short dmDriverVersion;
        public short dmSize;
        public short dmDriverExtra;
        public int dmFields;
        public int dmPositionX;
        public int dmPositionY;
        public int dmDisplayOrientation;
        public int dmDisplayFixedOutput;
        public short dmColor;
        public short dmDuplex;
        public short dmYResolution;
        public short dmTTOption;
        public short dmCollate;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = CchFormName)]
        public string dmFormName;
        public short dmLogPixels;
        public int dmBitsPerPel;
        public int dmPelsWidth;
        public int dmPelsHeight;
        public int dmDisplayFlags;
        public int dmDisplayFrequency;
        public int dmICMMethod;
        public int dmICMIntent;
        public int dmMediaType;
        public int dmDitherType;
        public int dmReserved1;
        public int dmReserved2;
        public int dmPanningWidth;
        public int dmPanningHeight;
    }
}
