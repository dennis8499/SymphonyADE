using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.IO.Pipes;
using System.Runtime.InteropServices;
using System.Text;
using Microsoft.Win32.SafeHandles;

namespace SymphonyADE;

internal sealed partial class PowerShellTerminal : IAsyncDisposable
{
    [StructLayout(LayoutKind.Sequential)]
    struct Startup
    {
        public int Size;
        public nint Reserved, Desktop, Title;
        public int X, Y, XSize, YSize, XCount, YCount, Fill, Flags;
        public short Show, ReservedSize;
        public nint Data, Input, Output, Error, Attributes;
    }
    [StructLayout(LayoutKind.Sequential)]
    struct ProcessInfo { public nint Process, Thread; public int Id, ThreadId; }

    sealed class ConsoleHandle : SafeHandleZeroOrMinusOneIsInvalid
    {
        public ConsoleHandle() : base(true) { }
        protected override bool ReleaseHandle() { ClosePseudoConsole(handle); return true; }
    }
    [LibraryImport("kernel32")]
    private static partial int CreatePseudoConsole(int size, SafePipeHandle input, SafePipeHandle output, uint flags, out ConsoleHandle console);
    [LibraryImport("kernel32")]
    private static partial int ResizePseudoConsole(ConsoleHandle handle, int size);
    [LibraryImport("kernel32")]
    private static partial void ClosePseudoConsole(nint handle);
    [LibraryImport("kernel32", SetLastError = true)]
    private static partial int InitializeProcThreadAttributeList(nint list, int count, int flags, ref nuint size);
    [LibraryImport("kernel32", SetLastError = true)]
    private static partial int UpdateProcThreadAttribute(nint list, int flags, nuint attr, ConsoleHandle handle, nuint size, nint previous, nint returned);
    [LibraryImport("kernel32")]
    private static partial void DeleteProcThreadAttributeList(nint list);
    [LibraryImport("kernel32", SetLastError = true, StringMarshalling = StringMarshalling.Utf16)]
    private static unsafe partial int CreateProcessW(string app, char* line, nint processSecurity, nint threadSecurity,
        int inherit, uint flags, nint env, string cwd, ref Startup startup, out ProcessInfo process);

    readonly AnonymousPipeServerStream input = new(PipeDirection.Out, HandleInheritability.None);
    readonly AnonymousPipeServerStream output = new(PipeDirection.In, HandleInheritability.None);
    readonly ConsoleHandle console;
    readonly Process process;
    readonly Task read;
    readonly SemaphoreSlim writer = new(1);
    bool disposed;
    public bool Exited => disposed || process.HasExited;
    internal int? ExitCode => process.HasExited ? process.ExitCode : null;
    static int Size(int cols, int rows) => Math.Clamp(cols, 10, 500) | (Math.Clamp(rows, 2, 300) << 16);
    public void Resize(int cols, int rows) => Marshal.ThrowExceptionForHR(ResizePseudoConsole(console, Size(cols, rows)));

    public PowerShellTerminal(string path, Action<string> onData)
    {
        try
        {
            Marshal.ThrowExceptionForHR(CreatePseudoConsole(Size(100, 24), input.ClientSafePipeHandle, output.ClientSafePipeHandle, 0, out console));
            process = Launch(path);
            input.DisposeLocalCopyOfClientHandle(); output.DisposeLocalCopyOfClientHandle();
            read = Task.Run(async () =>
            {
                using var text = new StreamReader(output, Encoding.UTF8);
                char[] buffer = new char[4096];
                try
                {
                    while (await text.ReadAsync(buffer.AsMemory()) is int count && count > 0)
                        onData(new string(buffer, 0, count));
                }
                catch (IOException) { }
                catch (ObjectDisposedException) { }
            });
        }
        catch { console?.Dispose(); input.Dispose(); output.Dispose(); throw; }
    }

    unsafe Process Launch(string cwd)
    {
        string app = (Environment.GetEnvironmentVariable("PATH") ?? "").Split(';').Where(Path.IsPathFullyQualified)
            .Select(d => Path.Combine(d, "pwsh.exe")).FirstOrDefault(File.Exists)
            ?? Path.Combine(Environment.SystemDirectory, @"WindowsPowerShell\v1.0\powershell.exe");
        var command = ("\"" + app + "\" -NoLogo -NoProfile -NoExit\0").ToCharArray();
        nuint bytes = 0;
        InitializeProcThreadAttributeList(0, 1, 0, ref bytes);
        // STARTF_USESTDHANDLES with null handles avoids forwarding a launcher's redirected stdio.
        var start = new Startup { Size = sizeof(Startup), Flags = 0x100, Attributes = Marshal.AllocHGlobal((nint)bytes) };
        bool ready = false;
        try
        {
            if (InitializeProcThreadAttributeList(start.Attributes, 1, 0, ref bytes) == 0) throw new Win32Exception();
            ready = true;
            if (UpdateProcThreadAttribute(start.Attributes, 0, 0x20016, console, (nuint)nint.Size, 0, 0) == 0) throw new Win32Exception();
            fixed (char* line = command)
            {
                if (CreateProcessW(app, line, 0, 0, 0, 0x80000, 0, cwd, ref start, out var info) == 0) throw new Win32Exception();
                using var h = new SafeProcessHandle(info.Process, true);
                using var t = new SafeFileHandle(info.Thread, true);
                var instance = Process.GetProcessById(info.Id);
                _ = instance.SafeHandle;
                return instance;
            }
        }
        finally
        {
            if (ready) DeleteProcThreadAttributeList(start.Attributes);
            Marshal.FreeHGlobal(start.Attributes);
        }
    }
    public async Task Write(string value)
    {
        await writer.WaitAsync();
        try { await input.WriteAsync(Encoding.UTF8.GetBytes(value)); }
        finally { writer.Release(); }
    }
    public async ValueTask DisposeAsync()
    {
        if (disposed) return;
        disposed = true;
        try
        {
            if (!process.HasExited) process.Kill(true);
        }
        catch (InvalidOperationException) { }
        finally
        {
            input.Dispose();
            await Task.Run(console.Dispose);
            output.Dispose();
            process.Dispose();
            await read.WaitAsync(TimeSpan.FromSeconds(5));
        }
    }
}
