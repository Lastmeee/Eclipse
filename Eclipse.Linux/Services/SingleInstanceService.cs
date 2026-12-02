using System.IO;
using System.Net.Sockets;
using System.Text;

namespace EclipseLinux.Services;

public sealed class SingleInstanceService : IDisposable
{
    private readonly string _socketPath;
    private Socket? _serverSocket;
    private CancellationTokenSource? _cts;

    public SingleInstanceService()
    {
        string runtime = Environment.GetEnvironmentVariable("XDG_RUNTIME_DIR") ?? "/tmp";
        _socketPath = Path.Combine(runtime, "eclipse-linux.sock");
    }

    public bool TryStartServer(Action onShowRequested)
    {
        if (SignalExistingInstance())
            return false;

        try
        {
            if (File.Exists(_socketPath))
                File.Delete(_socketPath);

            var endpoint = new UnixDomainSocketEndPoint(_socketPath);
            _serverSocket = new Socket(AddressFamily.Unix, SocketType.Stream, ProtocolType.Unspecified);
            _serverSocket.Bind(endpoint);
            _serverSocket.Listen(4);

            _cts = new CancellationTokenSource();
            var token = _cts.Token;
            _ = Task.Run(async () =>
            {
                while (!token.IsCancellationRequested)
                {
                    try
                    {
                        using var client = await _serverSocket.AcceptAsync(token).ConfigureAwait(false);
                        var buf = new byte[32];
                        int read = await client.ReceiveAsync(buf, SocketFlags.None, token).ConfigureAwait(false);
                        string msg = Encoding.UTF8.GetString(buf, 0, read).Trim();
                        if (string.Equals(msg, "SHOW", StringComparison.OrdinalIgnoreCase))
                            onShowRequested();
                    }
                    catch (OperationCanceledException)
                    {
                        break;
                    }
                    catch
                    {
                        if (token.IsCancellationRequested) break;
                    }
                }
            }, token);

            return true;
        }
        catch
        {
            return true;
        }
    }

    public bool SignalExistingInstance()
    {
        if (!File.Exists(_socketPath))
            return false;

        try
        {
            using var client = new Socket(AddressFamily.Unix, SocketType.Stream, ProtocolType.Unspecified);
            client.Connect(new UnixDomainSocketEndPoint(_socketPath));
            byte[] payload = Encoding.UTF8.GetBytes("SHOW\n");
            client.Send(payload);
            return true;
        }
        catch
        {
            return false;
        }
    }

    public void Dispose()
    {
        try { _cts?.Cancel(); } catch { }
        try { _serverSocket?.Dispose(); } catch { }
        try { _cts?.Dispose(); } catch { }
        try
        {
            if (File.Exists(_socketPath))
                File.Delete(_socketPath);
        }
        catch { }
    }
}
