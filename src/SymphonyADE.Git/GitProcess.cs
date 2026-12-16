using System.Diagnostics;
using System.Text;

namespace SymphonyADE;

internal sealed class GitProcess(Settings settings, string token)
{
    public Task<string> Run(string cwd, CancellationToken ct, string[] args, bool auth = false,
        string? index = null, int[]? allow = null, string? input = null) =>
        Execute(cwd, ct, args, async process =>
        {
            var output = process.StandardOutput.ReadToEndAsync();
            if (input != null) await process.StandardInput.WriteAsync(input);
            process.StandardInput.Close();
            return await output;
        }, auth, index, allow);

    public Task<T> Blobs<T>(string repository, CancellationToken ct, Func<GitBlobs, Task<T>> read) =>
        Execute(repository, ct, ["cat-file", "--batch-command"], async process =>
        {
            var blobs = new GitBlobs(process.StandardInput, process.StandardOutput.BaseStream, ct);
            var result = await read(blobs);
            process.StandardInput.Close();
            return result;
        });

    async Task<T> Execute<T>(string cwd, CancellationToken ct, string[] args, Func<Process, Task<T>> exchange,
        bool auth = false, string? index = null, int[]? allow = null)
    {
        ct.ThrowIfCancellationRequested();
        var start = new ProcessStartInfo("git.exe")
        {
            WorkingDirectory = cwd,
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            RedirectStandardInput = true,
            StandardOutputEncoding = new UTF8Encoding(false, true),
            StandardErrorEncoding = Encoding.UTF8,
            StandardInputEncoding = new UTF8Encoding(false)
        };
        foreach (var key in start.Environment.Keys.Where(k => k.StartsWith("GIT_", StringComparison.OrdinalIgnoreCase)).ToArray())
            start.Environment.Remove(key);
        start.Environment["GIT_CONFIG_NOSYSTEM"] = "1";
        start.Environment["GIT_CONFIG_GLOBAL"] = "NUL";
        start.Environment["GIT_TERMINAL_PROMPT"] = "0";
        start.Environment["GIT_AUTHOR_NAME"] = start.Environment["GIT_COMMITTER_NAME"] = settings.User.Name;
        start.Environment["GIT_AUTHOR_EMAIL"] = start.Environment["GIT_COMMITTER_EMAIL"] = settings.User.Email;
        start.Environment["GIT_LITERAL_PATHSPECS"] = "1";
        if (index != null) start.Environment["GIT_INDEX_FILE"] = index;
        if (auth)
        {
            start.Environment["GIT_ALLOW_PROTOCOL"] = "http:https";
            start.Environment["GIT_CONFIG_COUNT"] = "1";
            start.Environment["GIT_CONFIG_KEY_0"] = "http." + settings.Server.Url.TrimEnd('/') + "/.extraHeader";
            start.Environment["GIT_CONFIG_VALUE_0"] = "Authorization: Basic " +
                Convert.ToBase64String(Encoding.UTF8.GetBytes("oauth2:" + token));
            if (settings.Server.CaFile != "") start.Environment["GIT_SSL_CAINFO"] = settings.Server.CaFile;
        }
        foreach (var arg in new[] { "-c","credential.helper=","-c","core.hooksPath=NUL","-c","core.fsmonitor=false",
                 "-c","http.followRedirects=false","-c","core.longpaths=true","-c","core.quotepath=false" }.Concat(args))
            start.ArgumentList.Add(arg);
        using var process = Process.Start(start) ?? throw new IOException("無法啟動 Git。");
        using var timeout = CancellationTokenSource.CreateLinkedTokenSource(ct);
        timeout.CancelAfter(TimeSpan.FromMinutes(10));
        using var registration = timeout.Token.Register(() => { try { process.Kill(true); } catch { } });
        var error = process.StandardError.ReadToEndAsync();
        T value;
        try { value = await exchange(process); }
        catch
        {
            if (!process.HasExited) try { process.Kill(true); } catch (InvalidOperationException) { }
            timeout.Token.ThrowIfCancellationRequested();
            throw;
        }
        await process.WaitForExitAsync();
        var message = await error;
        timeout.Token.ThrowIfCancellationRequested();
        if (process.ExitCode != 0 && !(allow?.Contains(process.ExitCode) ?? false))
            throw new IOException(auth ? $"Git {args[0]} 失敗，請檢查網址、憑證與讀寫權限。" :
                $"Git {args[0]} 失敗。{message.Trim()[..Math.Min(450, message.Trim().Length)]}");
        return value;
    }
}
