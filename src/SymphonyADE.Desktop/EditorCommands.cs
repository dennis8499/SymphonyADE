using System.Diagnostics;
using System.IO;
using System.Security.Cryptography;
using System.Text.Json.Nodes;

namespace SymphonyADE;

internal sealed partial class DesktopModel
{
    async Task CloseTerminal(string key)
    {
        if (terminals.TryGetValue(key, out var p))
        {
            await p.DisposeAsync();
            terminals.Remove(key);
            send(new { type = "termClosed", key });
        }
    }
    async Task<object?> EditorCommand(string action, string key, JsonNode a)
    {
        if (action == "closeTerm") { await CloseTerminal(key); return null; }
        if (action == "dirty")
        {
            if (B(a, "value")) dirty.Add(key); else dirty.Remove(key);
            return null;
        }
        var e = Current;
        if (!e.Jobs.TryGetValue(key, out var job) || job.Work == null || job.CleanedAt != null ||
            job.Removing || job.Deleting || job.DeletePending) throw new IOException("無法使用這個工作目錄。");
        var root = job.Work.Path;
        Paths.Inside(e.Config.Root, Path.GetRelativePath(e.Config.Root, root));
        var relative = S(a, "file");
        string path = Paths.Inside(root, relative);
        if (action == "folder")
        {
            Process.Start(new ProcessStartInfo("explorer.exe") { UseShellExecute = false, ArgumentList = { root } });
            return null;
        }
        if (!e.Eligible(key) && (action != "save" || !e.CanSaveLocal(key)))
            throw new AccessLostException("請確認 Issue 資格。");
        var big5First = e.Config.Resolve(job.Project.Id).Big5First;
        if (action is "gitStatus" or "workingDiff")
        {
            var work = job.Work;
            using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(20));
            object result;
            if (action == "gitStatus") result = await git!.Status(work, timeout.Token);
            else result = await git!.WorkingDiff(work, relative, timeout.Token, big5First,
                S(a, "originalEncoding"), S(a, "modifiedEncoding"));
            if (engine != e || e.Jobs.GetValueOrDefault(key) != job || !e.Eligible(key) || job.Work != work ||
                job.Removing || job.Deleting || job.DeletePending || job.CleanedAt != null)
                throw new IOException("工作目錄已變更，請重新整理。");
            return result;
        }
        if (action == "files")
        {
            return await Task.Run(() => new DirectoryInfo(path).EnumerateFileSystemInfos()
                .Where(i => !i.Name.Equals(".git", StringComparison.OrdinalIgnoreCase) && !i.Attributes.HasFlag(FileAttributes.ReparsePoint))
                .OrderByDescending(i => i is DirectoryInfo).ThenBy(i => i.Name, StringComparer.OrdinalIgnoreCase).Select(i => new
                {
                    name = i.Name,
                    dir = i is DirectoryInfo,
                    file = Path.GetRelativePath(root, i.FullName).Replace('\\', '/')
                }).ToArray());
        }
        static string Hash(byte[] data) => Convert.ToHexString(SHA256.HashData(data));
        if (action is "read" or "save")
        {
            if (new FileInfo(path).Length > TextFileCodec.Limit) throw new IOException("內建編輯器支援 4 MiB 以內的文字檔。");
            var data = await File.ReadAllBytesAsync(path);
            var version = Hash(data);
            if (action == "save" && version != S(a, "version"))
                throw new IOException("檔案已被其他程式修改，請重新開啟後再編輯。");
            var source = TextFileCodec.Decode(data, big5First, S(a, "encoding"));
            if (action == "read") return new { source.Text, source.Format, version };
            if (engine != e || e.Jobs.GetValueOrDefault(key) != job || !e.CanSaveLocal(key))
                throw new InvalidOperationException("目前無法保存到工作目錄。");
            if (source.Format.Name != S(a, "source"))
                throw new IOException("解碼設定已變更，請重新確認檔案編碼。");
            var convert = S(a, "convert");
            var bytes = TextFileCodec.Encode(source, S(a, "text"), convert, B(a, "confirmed"), B(a, "normalize"));
            var saved = TextFileCodec.Decode(bytes, requested: convert.Length == 0 ? source.Format.Name : TextFileCodec.Utf8);
            if (!saved.Format.Supported) throw new IOException("包含二進位資料，未儲存。");
            Paths.Inside(root, relative);
            string temp = path + ".ade-" + Guid.NewGuid().ToString("N");
            try
            {
                File.WriteAllBytes(temp, bytes);
                if (Hash(File.ReadAllBytes(path)) != version) throw new IOException("檔案已被其他程式修改，未儲存。");
                File.Move(temp, path, true);
            }
            finally { if (File.Exists(temp)) File.Delete(temp); }
            return new { version = Hash(bytes), saved.Format };
        }
        if (!e.CanEdit(key)) throw new InvalidOperationException("請先中斷並接手任務。");
        switch (action)
        {
            case "create":
                using (File.Open(path, FileMode.CreateNew, FileAccess.Write, FileShare.None)) { }
                return null;
            case "rename":
                File.Move(path, Paths.Inside(root, S(a, "to")));
                return null;
            case "terminal":
                if (!terminals.TryGetValue(key, out var term) || term.Exited)
                {
                    var shell = await PowerShellHost.Current;
                    if (engine != e || e.Jobs.GetValueOrDefault(key) != job || !e.CanEdit(key) || terminals.GetValueOrDefault(key) != term)
                        throw new InvalidOperationException("終端狀態已變更。");
                    if (term != null) await CloseTerminal(key);
                    terminals[key] = new PowerShellTerminal(root, shell, text => owner.Dispatcher.BeginInvoke(() => send(new { type = "terminal", key, text })));
                    if (shell.Legacy) e.RecordTerminalCompatibility(key, PowerShellHost.Compatibility);
                }
                return null;
            case "resize": terminals[key].Resize(N(a, "cols"), N(a, "rows")); return null;
            case "input": await terminals[key].Write(S(a, "text")); return null;
            default: throw new InvalidOperationException("未知操作。");
        }
    }
}
