namespace SymphonyADE;

public sealed partial class Worktrees
{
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
    public async Task<FileDiff> WorkingDiff(Checkout work, string file, CancellationToken ct, bool big5First = false,
        string? originalEncoding = null, string? modifiedEncoding = null)
    {
        await Check(work, ct);
        var path = Paths.Inside(work.Path, file);
        Require(file.Length > 0 && file == Path.GetRelativePath(work.Path, path).Replace('\\', '/'), "無效的檔案路徑。");
        var entry = await Read(work.Path, ct, "ls-tree", "-z", "HEAD", "--", file);
        DecodedText? before = null;
        if (entry.Length != 0)
        {
            var fields = entry[..entry.IndexOf('\t')].Split(' ');
            Require(fields[1] == "blob", "僅支援檔案差異。");
            before = await git.Blobs(work.Repository, ct, blobs => blobs.Read(fields[2], big5First, originalEncoding));
        }
        Paths.Inside(work.Path, file);
        if (Directory.Exists(path)) throw new IOException("僅支援檔案差異。");
        try
        {
            await using var stream = new FileStream(path, FileMode.Open, FileAccess.Read,
                FileShare.ReadWrite | FileShare.Delete, 4096, FileOptions.Asynchronous);
            var size = stream.Length;
            if (size > TextFileCodec.Limit) return new(before, TextFileCodec.Summary("檔案過大", size));
            var bytes = new byte[size];
            await stream.ReadExactlyAsync(bytes, ct);
            return new(before, TextFileCodec.Decode(bytes, big5First, modifiedEncoding));
        }
        catch (Exception error) when (error is FileNotFoundException or DirectoryNotFoundException)
        {
            return new(before, null);
        }
    }
}
