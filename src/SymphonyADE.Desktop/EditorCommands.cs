using System.Diagnostics;
using System.IO;
using System.Security.Cryptography;
using System.Text;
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
        var job = e.Jobs[key];
        if (job.Work == null || job.CleanedAt != null || job.Removing) throw new IOException("無法使用這個工作目錄。");
        var root = job.Work.Path;
        Paths.Inside(e.Config.Root, Path.GetRelativePath(e.Config.Root, root));
        var relative = S(a, "file");
        string path = Paths.Inside(root, relative);
        if (action == "folder")
        {
            Process.Start(new ProcessStartInfo("explorer.exe") { UseShellExecute = false, ArgumentList = { root } });
            return null;
        }
        if (!e.Eligible(key)) throw new AccessLostException("請確認 Issue 資格。");
        if (action is "gitStatus" or "workingDiff")
        {
            var work = job.Work;
            using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(20));
            object result;
            if (action == "gitStatus") result = await git!.Status(work, timeout.Token);
            else
            {
                var (before, after) = await git!.WorkingDiff(work, relative, timeout.Token);
                result = new { before, after };
            }
            if (engine != e || !e.Eligible(key) || job.Work != work || job.Removing || job.CleanedAt != null)
                throw new IOException("工作目錄已變更，請重新整理。");
            return result;
        }
        if (action == "files")
        {
            return await Task.Run(() => new DirectoryInfo(path).EnumerateFileSystemInfos()
                .Where(i => !i.Name.Equals(".git", StringComparison.OrdinalIgnoreCase) && !i.Attributes.HasFlag(FileAttributes.ReparsePoint))
                .OrderByDescending(i => i is DirectoryInfo).ThenBy(i => i.Name).Select(i => new
                {
                    name = i.Name,
                    dir = i is DirectoryInfo,
                    file = Path.GetRelativePath(root, i.FullName).Replace('\\', '/')
                }).ToArray());
        }
        static string Hash(byte[] data) => Convert.ToHexString(SHA256.HashData(data));
        if (action == "read")
        {
            if (new FileInfo(path).Length > 4 * 1024 * 1024) throw new IOException("內建編輯器支援 4 MB 以內的文字檔。");
            var data = await File.ReadAllBytesAsync(path);
            if (data.Contains((byte)0)) throw new IOException("無法編輯二進位檔案。");
            string text = new UTF8Encoding(false, true).GetString(data);
            return new { text = text.TrimStart('\uFEFF'), version = Hash(data) };
        }
        if (!e.CanEdit(key)) throw new InvalidOperationException("請先中斷並接手任務。");
        switch (action)
        {
            case "save":
                var data = await File.ReadAllBytesAsync(path);
                if (Hash(data) != S(a, "version")) throw new IOException("檔案已被其他程式修改，請重新開啟後再編輯。");
                if (!e.CanEdit(key)) throw new InvalidOperationException("已失去寫入權限。");
                Paths.Inside(root, relative);
                var encoding = new UTF8Encoding(data.AsSpan().StartsWith(Encoding.UTF8.Preamble));
                string temp = path + ".ade-" + Guid.NewGuid().ToString("N");
                try
                {
                    File.WriteAllText(temp, S(a, "text"), encoding);
                    File.Move(temp, path, true);
                }
                finally { if (File.Exists(temp)) File.Delete(temp); }
                return Hash(File.ReadAllBytes(path));
            case "create":
                using (File.Open(path, FileMode.CreateNew, FileAccess.Write, FileShare.None)) { }
                return null;
            case "rename":
                File.Move(path, Paths.Inside(root, S(a, "to")));
                return null;
            case "terminal":
                if (!terminals.TryGetValue(key, out var term) || term.Exited)
                {
                    if (term != null) await CloseTerminal(key);
                    terminals[key] = new PowerShellTerminal(root, text => owner.Dispatcher.BeginInvoke(() => send(new { type = "terminal", key, text })));
                }
                return null;
            case "resize": terminals[key].Resize(N(a, "cols"), N(a, "rows")); return null;
            case "input": await terminals[key].Write(S(a, "text")); return null;
            default: throw new InvalidOperationException("未知操作。");
        }
    }
}
