using System.ComponentModel;
using System.Diagnostics;
using System.Text;

namespace SymphonyADE;

// Keep the initialization local to the child. Never change a profile or Windows settings.
public sealed record PowerShellHost(string Executable, Version Version, bool Utf8Verified)
{
    public const string Compatibility = "使用 Windows PowerShell 5.1 相容模式。UTF-8 寫入可能包含 BOM，舊檔請明確指定編碼。";
    public bool Legacy => Version.Major == 5;
    public const string Initialize = """
        $OutputEncoding = [System.Text.UTF8Encoding]::new($false)
        [Console]::InputEncoding = $OutputEncoding
        [Console]::OutputEncoding = $OutputEncoding
        if ($PSVersionTable.PSVersion.Major -eq 5) {
            $PSDefaultParameterValues['Get-Content:Encoding'] = 'UTF8'
            $PSDefaultParameterValues['Set-Content:Encoding'] = 'UTF8'
            $PSDefaultParameterValues['Out-File:Encoding'] = 'UTF8'
        }
        """;
    static readonly Lazy<Task<PowerShellHost>> Detected = new(() => Find(Candidates()));
    public static Task<PowerShellHost> Current => Detected.Value;

    static IEnumerable<string> Candidates()
    {
        var dirs = (Environment.GetEnvironmentVariable("PATH") ?? "").Split(';', StringSplitOptions.TrimEntries)
            .Select(s => s.Trim('"')).Where(Path.IsPathFullyQualified)
            .Append(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), @"PowerShell\7"));
        return dirs.Select(d => Path.Combine(d, "pwsh.exe")).Distinct(StringComparer.OrdinalIgnoreCase);
    }

    internal static async Task<PowerShellHost> Find(IEnumerable<string> candidates)
    {
        var fallback = Path.Combine(Environment.SystemDirectory, @"WindowsPowerShell\v1.0\powershell.exe");
        foreach (var path in candidates.Append(fallback).Where(File.Exists))
        {
            try
            {
                const string sample = "繁體中文與日本語";
                var result = await Probe(path, ["-NoLogo", "-NoProfile", "-NonInteractive", "-Command",
                    Initialize + "\n$PSVersionTable.PSVersion.ToString()\n[Console]::ReadLine()"], sample);
                var lines = result.Split(['\r', '\n'], StringSplitOptions.RemoveEmptyEntries);
                if (lines.Length > 0 && Version.TryParse(lines[0].Split('-')[0], out var v) &&
                    (v.Major >= 7 || path == fallback && v.Major == 5 && v.Minor == 1))
                    return new(path, v, lines.Length == 2 && lines[1] == sample);
            }
            catch (Exception e) when (e is Win32Exception or IOException or OperationCanceledException) { }
        }
        throw new IOException("找不到可用的 PowerShell 7 或 Windows PowerShell 5.1。");
    }

    internal static async Task<string> Probe(string executable, string[] args, string? input = null)
    {
        var info = new ProcessStartInfo(executable)
        {
            WorkingDirectory = Environment.SystemDirectory, UseShellExecute = false, CreateNoWindow = true,
            RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true,
            StandardInputEncoding = new UTF8Encoding(false), StandardOutputEncoding = Encoding.UTF8,
            StandardErrorEncoding = Encoding.UTF8
        };
        CodexBinary.FilterEnvironment(info);
        foreach (var arg in args) info.ArgumentList.Add(arg);
        using var process = Process.Start(info) ?? throw new IOException("無法啟動環境檢查。");
        using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(8));
        using var cancel = timeout.Token.Register(() => { try { process.Kill(true); } catch (InvalidOperationException) { } });
        var output = process.StandardOutput.ReadToEndAsync();
        var error = process.StandardError.BaseStream.CopyToAsync(Stream.Null);
        if (input != null) await process.StandardInput.WriteLineAsync(input);
        process.StandardInput.Close();
        await Task.WhenAll(output, error, process.WaitForExitAsync());
        timeout.Token.ThrowIfCancellationRequested();
        return process.ExitCode == 0 ? (await output).TrimEnd('\r', '\n') : "";
    }

    public static async Task<object> Inspect(bool big5First)
    {
        string shell, terminal;
        List<string> warnings = [];
        try
        {
            var host = await Current;
            shell = host.Version.ToString();
            terminal = host.Utf8Verified ? "UTF-8（中文往返成功）" : "中文往返失敗";
            if (!host.Utf8Verified) warnings.Add("PowerShell 無法完整傳遞中文。");
            if (host.Legacy) warnings.Add(Compatibility);
        }
        catch (IOException e) { shell = terminal = "無法驗證"; warnings.Add(e.Message); }

        const string path = "目錄/中文檔案 [1].txt";
        bool git;
        try { git = await Probe("git.exe", ["-c", "core.excludesFile=" + path, "config", "--path", "--get", "core.excludesFile"]) == path; }
        catch (Exception e) when (e is Win32Exception or IOException or OperationCanceledException) { git = false; }
        if (!git) warnings.Add("Git 中文路徑檢查失敗，請檢查 Git for Windows。");
        return new
        {
            culture = System.Globalization.CultureInfo.CurrentCulture.Name,
            uiCulture = System.Globalization.CultureInfo.CurrentUICulture.Name,
            ansi = CodePagesEncodingProvider.Instance.GetEncoding(0)?.CodePage,
            shell, terminal, git, big5First,
            big5 = TextFileCodec.Decode([0xa4, 0xa4], true).Text == "中",
            warnings
        };
    }
}
