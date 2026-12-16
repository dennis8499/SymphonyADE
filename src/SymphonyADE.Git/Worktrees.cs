using System.Collections.Concurrent;
using System.Text.RegularExpressions;

namespace SymphonyADE;

public sealed partial class Worktrees(Settings settings, string token) : IWorkspaceManager, IReviewService
{
    readonly GitProcess git = new(settings, token);
    readonly ConcurrentDictionary<long, SemaphoreSlim> locks = new();
    string Root => settings.Root;
    string Folder(Project p) => FormattableString.Invariant($"{p.Id}-") + Regex.Replace(p.Path.Split('/').Last(), @"[^a-zA-Z0-9_-]", "_")[..Math.Min(40, p.Path.Split('/').Last().Length)];
    string Repo(Project p) => Paths.Inside(Root, "repositories/" + Folder(p));
    string Work(Job j) => Paths.Inside(Root, FormattableString.Invariant($"worktrees/{Folder(j.Project)}/Issue-{j.Issue.Iid}"));
    static string Ref(Checkout w, string sha) => $"refs/symphony/{w.Id}/{sha}";
    static void Require(bool ok, string message = "工作目錄或 Git 參照與紀錄不符。")
    {
        if (!ok) throw new IOException(message);
    }
    async Task<string> Read(string cwd, CancellationToken ct, params string[] args) =>
        (await git.Run(cwd, ct, args)).TrimEnd('\r', '\n');

    public async Task<Checkout> Prepare(Job job, CancellationToken ct)
    {
        if (job.Work != null)
        {
            await Check(job.Work, ct);
            return job.Work;
        }
        var gate = locks.GetOrAdd(job.Project.Id, _ => new(1, 1));
        await gate.WaitAsync(ct);
        try
        {
            var repo = Repo(job.Project);
            var path = Work(job);
            string branch = Eligibility.Branch(settings.User.Id, job.Issue.Iid);
            Require(!Directory.Exists(path) && !File.Exists(path), "同名目錄已存在，不會覆蓋。");
            var marker = Path.Combine(repo, "symphony-project");
            if (!Directory.Exists(repo))
            {
                Directory.CreateDirectory(Path.GetDirectoryName(repo)!);
                ct.ThrowIfCancellationRequested();
                await git.Run(Root, CancellationToken.None, ["init", "--bare", repo]);
                await File.WriteAllTextAsync(marker, settings.Identity + "|" + job.Project.Id);
            }
            Paths.NoLink(marker);
            Require(File.Exists(marker) && await File.ReadAllTextAsync(marker, ct) == settings.Identity + "|" + job.Project.Id,
                "儲存庫已存在且不屬於這個專案。");
            await Read(repo, ct, "check-ref-format", "--branch", job.Target);
            var target = $"refs/remotes/origin/{job.Target}";
            await git.Run(repo, ct, ["fetch","--no-tags","--no-recurse-submodules",job.Project.Remote,
                $"+refs/heads/{job.Target}:{target}"], auth: true);
            var sha = await Read(repo, ct, "rev-parse", target);
            Directory.CreateDirectory(Path.GetDirectoryName(path)!);
            // Finish registering a checkout once add starts. The caller saves it before observing cancellation.
            ct.ThrowIfCancellationRequested();
            await Read(repo, CancellationToken.None, "worktree", "add", "-b", branch, path, sha);
            var work = new Checkout(repo, path, branch, job.Target, sha, Guid.NewGuid().ToString("N"));
            await Mark(work, CancellationToken.None);
            return work;
        }
        finally { gate.Release(); }
    }

    async Task<string> Metadata(Checkout w, CancellationToken ct)
    {
        Require(Paths.Same(Paths.Inside(Root, Path.GetRelativePath(Root, w.Repository)), w.Repository) &&
            Paths.Same(Paths.Inside(Root, Path.GetRelativePath(Root, w.Path)), w.Path));
        Paths.NoLink(Path.Combine(w.Path, ".git"));
        Require(File.Exists(Path.Combine(w.Path, ".git")) && Directory.Exists(w.Repository));
        var root = await Read(w.Path, ct, "rev-parse", "--path-format=absolute", "--git-common-dir");
        Require(Paths.Same(root, w.Repository));
        var meta = await Read(w.Path, ct, "rev-parse", "--absolute-git-dir");
        var admin = Paths.Inside(w.Repository, "worktrees");
        Require(Paths.Same(Path.GetDirectoryName(meta)!, admin));
        return Paths.Inside(admin, Path.GetFileName(meta) + "/symphony-id");
    }
    async Task Mark(Checkout w, CancellationToken ct) =>
        await File.WriteAllTextAsync(await Metadata(w, ct), w.Id, ct);

    async Task<string[][]> Entries(Checkout w, CancellationToken ct)
    {
        var list = await git.Run(w.Repository, ct, ["worktree", "list", "--porcelain", "-z"]);
        return list.Split("\0\0", StringSplitOptions.RemoveEmptyEntries).Select(s => s.Split('\0')).ToArray();
    }
    public async Task Check(Checkout w, CancellationToken ct)
    {
        Require(await File.ReadAllTextAsync(await Metadata(w, ct), ct) == w.Id);
        var entry = (await Entries(w, ct))
            .SingleOrDefault(row => row[0].StartsWith("worktree ", StringComparison.Ordinal) && Paths.Same(row[0][9..], w.Path));
        Require(entry != null && entry.Contains("branch refs/heads/" + w.Branch) && !entry.Any(v => v.StartsWith("locked", StringComparison.Ordinal)));
    }
    public async Task Restore(Checkout work, CancellationToken ct)
    {
        Paths.Inside(Root, Path.GetRelativePath(Root, work.Path));
        Paths.Inside(Root, Path.GetRelativePath(Root, work.Repository));
        Require(!Directory.Exists(work.Path) && !File.Exists(work.Path), "路徑已存在，無法重建。");
        await Read(work.Repository, ct, "worktree", "add", work.Path, work.Branch);
        await Mark(work, ct);
        await Check(work, ct);
    }
    public async Task<Inspection> Inspect(Job job, CancellationToken ct)
    {
        var w = job.Work!;
        await Check(w, ct);
        Require(Paths.Same(Repo(job.Project), w.Repository) && Paths.Same(Work(job), w.Path) &&
            w.Branch == Eligibility.Branch(settings.User.Id, job.Issue.Iid));
        var sha = await Read(w.Path, ct, "rev-parse", "HEAD");
        var expected = job.Mr?.Matches(job) == true ? job.Mr.Sha : w.Base;
        string? reason = sha == expected ? null : "分支有額外提交或版本不同";
        string status = await git.Run(w.Path, ct, ["status", "--porcelain=v1", "-z", "--untracked-files=all", "--ignore-submodules=none"]);
        if (status != "") reason = "含未提交、暫存或未追蹤的檔案";
        var extras = (await git.Run(w.Path, ct, ["ls-files", "--others", "--ignored", "--exclude-standard", "-z"]))
            .Split('\0', StringSplitOptions.RemoveEmptyEntries).Order(StringComparer.Ordinal).ToArray();
        return new(await ScanTree(w, ct), reason, extras);
    }
    static Task<long> ScanTree(Checkout w, CancellationToken ct, bool checkInUse = false) =>
        Task.Run(() =>
        {
            long size = 0;
            var dirs = new Stack<DirectoryInfo>();
            dirs.Push(new(w.Path));
            while (dirs.TryPop(out var dir))
                foreach (var entry in dir.EnumerateFileSystemInfos())
                {
                    ct.ThrowIfCancellationRequested();
                    Require(!entry.Attributes.HasFlag(FileAttributes.ReparsePoint), "包含連結，請手動檢查。");
                    if (entry.Name.Equals(".git", StringComparison.OrdinalIgnoreCase))
                        Require(entry is FileInfo && Paths.Same(dir.FullName, w.Path), "包含巢狀儲存庫。");
                    if (entry is DirectoryInfo sub) { dirs.Push(sub); continue; }
                    if (entry.Name.Equals("HEAD", StringComparison.OrdinalIgnoreCase) &&
                        Directory.Exists(Path.Combine(dir.FullName, "objects")) && Directory.Exists(Path.Combine(dir.FullName, "refs")))
                        throw new IOException("包含巢狀 Git 儲存庫。");
                    size += ((FileInfo)entry).Length;
                    if (!checkInUse) continue;
                    // On Windows Git can unlink .git before it encounters a locked file.
                    try
                    {
                        using var handle = File.OpenHandle(entry.FullName, FileMode.Open, FileAccess.Read, FileShare.None);
                    }
                    catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
                    {
                        throw new IOException("檔案正在使用或無法存取，請關閉後重試。" + Path.GetRelativePath(w.Path, entry.FullName), ex);
                    }
                }
            return size;
        }, ct);
    public async Task Remove(Job job, string[] approvedExtras, CancellationToken ct)
    {
        var check = await Inspect(job, ct);
        Require(check.Blocker == null && (check.Extra ?? []).SequenceEqual(approvedExtras),
            "清理條件已變更，請重新檢視。");
        var w = job.Work!;
        await Read(w.Repository, ct, "worktree", "remove", w.Path);
    }
}
