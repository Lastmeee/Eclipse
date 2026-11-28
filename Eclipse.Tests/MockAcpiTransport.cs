using System.Windows.Media;
using EclipseCommand.Models;
using EclipseCommand.Services;

namespace Eclipse.Tests;

internal sealed class MockAcpiTransport : IAcpiTransport
{
    public bool IsConnected { get; set; } = true;
    public bool HasHidAura { get; set; }
    public string ConnectionSummary { get; set; } = "Emulated ASUS ATKACPI";
    public bool RejectTufKbStateSaveBit { get; set; }

    public Dictionary<uint, int> DstsRegisters { get; } = new();
    public List<(uint DeviceId, byte[] Args)> DevsCalls { get; } = new();
    public List<(byte Mode, Color Color, AuraSpeed Speed, int Brightness, bool Boot, bool Awake, bool Sleep)> HidAuraCalls { get; } = new();

    public int DeviceGet(uint deviceId)
    {
        return DstsRegisters.TryGetValue(deviceId, out int val) ? val : -1;
    }

    public int DeviceSet(uint deviceId, byte[] args)
    {
        byte[] copy = (byte[])args.Clone();
        DevsCalls.Add((deviceId, copy));

        if (deviceId == AsusAcpiService.DevTufKeyboardState && copy.Length >= 8)
        {
            int state = BitConverter.ToInt32(copy, 4);
            if (RejectTufKbStateSaveBit && (state & (0x01 << 8)) != 0)
                return 0; // Simulate 2025 EC rejecting save bit
            return 1;
        }

        if (deviceId == AsusAcpiService.DevTufKeyboard && !DstsRegisters.ContainsKey(AsusAcpiService.DevTufKeyboard))
            return 0;

        if (deviceId == AsusAcpiService.DevGpuEco && copy.Length >= 8 && DstsRegisters.ContainsKey(AsusAcpiService.DevGpuEco))
        {
            int val = BitConverter.ToInt32(copy, 4) & 0x1;
            DstsRegisters[AsusAcpiService.DevGpuEco] = 0x00010000 | val;
        }

        return 1;
    }

    public void SendHidAura(byte mode, Color color, AuraSpeed speed, int brightness, bool boot, bool awake, bool sleep)
    {
        HidAuraCalls.Add((mode, color, speed, brightness, boot, awake, sleep));
    }

    public int? GetLastDevsInt(uint deviceId)
    {
        for (int i = DevsCalls.Count - 1; i >= 0; i--)
        {
            if (DevsCalls[i].DeviceId == deviceId && DevsCalls[i].Args.Length >= 8)
                return BitConverter.ToInt32(DevsCalls[i].Args, 4);
        }
        return null;
    }

    public byte[]? GetLastDevsPayload(uint deviceId)
    {
        for (int i = DevsCalls.Count - 1; i >= 0; i--)
        {
            if (DevsCalls[i].DeviceId == deviceId && DevsCalls[i].Args.Length > 4)
                return DevsCalls[i].Args[4..];
        }
        return null;
    }

    public int GetGpuEco() =>
        DstsRegisters.TryGetValue(AsusAcpiService.DevGpuEco, out int v) ? (v & 0x1) : -1;

    public void Dispose()
    {
    }
}
