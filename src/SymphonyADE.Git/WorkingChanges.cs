using System.Text;

namespace SymphonyADE;

public sealed partial class Worktrees
{
    const int MaxDiffBytes = 4 * 1024 * 1024;

    public async Task<Change[]> Status(Checkout work, CancellationToken ct)
    {
        await Check(work, ct);
        // Match review paths by showing both sides of a rename. Never refresh the user's index.
        var output = await git.Run(work.Path, ct,
            ["--no-optional-locks", "status", "--porcelain=v1", "-z", "--no-renames", "--untracked-files=all", "--ignore-submodules=none"]);
        Dictionary<string, string> changes = new(StringComparer.Ordinal);
        foreach (var entry in output.Split('\0', StringSplitOptions.RemoveEmptyEntries))
        {
            var path = entry[3..];
            var type = entry[..2] switch
            {
                "??" => changes.ContainsKey(path) ? "M" : "?",
                "DD" or "AU" or "UD" or "UA" or "DU" or "AA" or "UU" => "U",
                _ when entry[1] == 'D' => "D",
                _ when entry[0] == 'A' => "A",
                _ => entry[..2].Trim()[^1].ToString()
            };
            changes[path] = type;
        }
        return changes.Select(pair => new Change(pair.Key, pair.Value)).ToArray();
    }

    // Keep disk previews separate from immutable review versions and their approval state.
    public async Task<(string Before, string After)> WorkingDiff(Checkout work, string file, CancellationToken ct)
    {
        await Check(work, ct);
        var path = Paths.Inside(work.Path, file);
        Require(file.Length > 0 && file == Path.GetRelativePath(work.Path, path).Replace('\\', '/'), "無效的檔案路徑。");
        var entry = await Read(work.Path, ct, "ls-tree", "-z", "HEAD", "--", file);
        var before = "";
        if (entry.Length != 0)
        {
            var fields = entry[..entry.IndexOf('\t')].Split(' ');
            Require(fields[1] == "blob", "僅支援檔案差異。");
            before = await ReadBlob(work.Repository, fields[2], ct);
        }
        Paths.Inside(work.Path, file);
        if (Directory.Exists(path)) throw new IOException("僅支援檔案差異。");
        try
        {
            await using var stream = new FileStream(path, FileMode.Open, FileAccess.Read,
                FileShare.ReadWrite | FileShare.Delete, 4096, FileOptions.Asynchronous);
            var size = stream.Length;
            if (size > MaxDiffBytes) return (before, $"[檔案過大，{size} bytes]");
            var bytes = new byte[size];
            await stream.ReadExactlyAsync(bytes, ct);
            if (!bytes.Contains((byte)0))
            {
                try { return (before, new UTF8Encoding(false, true).GetString(bytes).TrimStart('\uFEFF')); }
                catch (DecoderFallbackException) { /* Show a summary for non-UTF-8 content. */ }
            }
            return (before, $"[二進位檔案，{size} bytes]");
        }
        catch (Exception error) when (error is FileNotFoundException or DirectoryNotFoundException)
        {
            return (before, "");
        }
    }

    async Task<string> ReadBlob(string repository, string obj, CancellationToken ct)
    {
        var size = long.Parse(await Read(repository, ct, "cat-file", "-s", obj));
        if (size > MaxDiffBytes) return $"[檔案過大，{size} bytes]";
        var content = await git.Run(repository, ct, ["cat-file", "blob", obj]);
        return content.Contains('\0') ? $"[二進位檔案，{size} bytes]" : content;
    }
}
