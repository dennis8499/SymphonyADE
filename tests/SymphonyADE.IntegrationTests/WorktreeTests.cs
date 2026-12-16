using System.Diagnostics;

namespace SymphonyADE.Tests;

public sealed class WorktreeTests : IDisposable
{
    readonly string root = Path.Combine(Path.GetTempPath(), "ade-test-" + Guid.NewGuid().ToString("N"));
    public WorktreeTests() => Directory.CreateDirectory(root);
    public void Dispose()
    {
        if (Paths.Same(Path.GetDirectoryName(root)!, Path.GetTempPath()) &&
            Path.GetFileName(root).StartsWith("ade-test-"))
        {
            foreach (var f in Directory.EnumerateFiles(root, "*", SearchOption.AllDirectories))
                File.SetAttributes(f, FileAttributes.Normal);
            Directory.Delete(root, true);
        }
    }
    async Task<string> Git(string cwd, params string[] args)
    {
        ProcessStartInfo start = new("git.exe")
        {
            WorkingDirectory = cwd,
            CreateNoWindow = true,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            UseShellExecute = false
        };
        start.Environment["GIT_CONFIG_GLOBAL"] = "NUL";
        start.Environment["GIT_CONFIG_NOSYSTEM"] = "1";
        foreach (var s in args) start.ArgumentList.Add(s);
        using var p = Process.Start(start)!;
        string output = await p.StandardOutput.ReadToEndAsync();
        await p.WaitForExitAsync();
        Assert.True(p.ExitCode == 0, await p.StandardError.ReadToEndAsync());
        return output.Trim();
    }
    async Task<(Worktrees Service, Job Job)> Prepare()
    {
        var p = new Project(17, 3, "group/repo", "main", "http://localhost/group/repo.git");
        var cfg = new Settings(root, new("http://localhost"), new(4, "user", "Tester", "test@example.invalid"), new(3, "group"), [new(17)]);
        var svc = new Worktrees(cfg, "");
        var j = new Job(new(17, 5, "修正", "", "opened", [4], [Eligibility.Label], "", default), p, "main");
        var repo = Path.Combine(root, "repositories", "17-repo");
        var dir = Path.Combine(root, "worktrees", "17-repo", "Issue-5");
        Directory.CreateDirectory(Path.GetDirectoryName(dir)!);
        Directory.CreateDirectory(repo);
        await Git(repo, "init", "--bare", "-b", "main");
        await File.WriteAllTextAsync(Path.Combine(repo, "symphony-project"), cfg.Identity + "|" + p.Id);
        var seed = Directory.CreateDirectory(Path.Combine(root, "seed")).FullName;
        await Git(seed, "init", "-b", "main");
        await File.WriteAllTextAsync(Path.Combine(seed, ".gitignore"), "bin/\n.env\n");
        await File.WriteAllBytesAsync(Path.Combine(seed, "訂單.sql"), [0xa4, 0xa4, 0x0d, 0x0a]);
        await Git(seed, "add", ".");
        await Git(seed, "-c", "user.name=Fixture", "-c", "user.email=t@example.invalid", "commit", "-m", "seed");
        await Git(seed, "push", repo, "main");
        var sha = await Git(seed, "rev-parse", "HEAD");
        await Git(repo, "branch", "symphony/4/5", sha);
        j.Work = new(repo, dir, "symphony/4/5", "main", sha, Guid.NewGuid().ToString("N"));
        await svc.Restore(j.Work, CancellationToken.None);
        return (svc, j);
    }
    static Task Discard(Worktrees service, Job job, Func<Task>? hook = null) =>
        service.Discard(job, hook ?? (() => Task.CompletedTask), () => job.DeletePending = true, default);

    [Fact]
    public async Task OnlyExplicitExportsEnterTheGitReview()
    {
        var (git, job) = await Prepare();
        var work = job.Work!;
        var library = TemplateLibrary.Empty.WithRoutes(new(job.Project.Id,
            new("", "workflow-fix-bug", ["skill-fix-bug"]), []));
        job.Selection = library.Select(job.Project.Id, job.Issue.Labels);
        var flow = WorkflowLoader.Resolve(work.Path, job, new("")).Result;
        Assert.Contains("$fix-bug", flow.Prompt);
        Assert.Equal("", await Git(work.Path, "status", "--porcelain"));
        foreach (var id in new[] { "workflow-fix-bug", "skill-fix-bug" })
        {
            var item = library.Get(id);
            var preview = TemplateExport.Preview(work, item);
            Assert.False(File.Exists(Path.Combine(work.Path, preview.File)));
            TemplateExport.Write(work, item, preview.Version);
        }
        var review = await git.Snapshot(job, default);
        Assert.NotNull(review);
        Assert.Equal([".agents/skills/fix-bug/SKILL.md", "WORKFLOW.md"], review.Files.Select(file => file.Path).Order());
    }

    [Fact]
    public async Task DiscardRemovesDirtyWorkAndOwnedRefsOnlyAndReleasesTheBranchName()
    {
        var (svc, j) = await Prepare();
        var w = j.Work!;
        var tracked = Path.Combine(w.Path, "訂單.sql");
        await File.WriteAllTextAsync(tracked, "staged");
        await Git(w.Path, "add", ".");
        await File.WriteAllTextAsync(tracked, "unstaged");
        await File.WriteAllTextAsync(Path.Combine(w.Path, ".env"), "ignored");
        await File.WriteAllTextAsync(Path.Combine(w.Path, "new.txt"), "untracked");
        j.Review = await svc.Snapshot(j, default);
        await File.WriteAllTextAsync(tracked, "next version");
        await svc.Snapshot(j, default); // A snapshot ref may exist before the job was saved.
        await Git(w.Repository, "update-ref", "refs/symphony/other/keep", w.Base);
        await Git(w.Repository, "branch", "symphony/4/50", w.Base);
        await Assert.ThrowsAsync<IOException>(() => svc.Remove(j, [], default));
        int hooks = 0;
        await Discard(svc, j, () => { hooks++; return Task.CompletedTask; });
        Assert.True(j.DeletePending);
        Assert.False(Directory.Exists(w.Path));
        Assert.Equal("", await Git(w.Repository, "for-each-ref", "refs/symphony/" + w.Id, "refs/heads/" + w.Branch));
        Assert.Equal(w.Base, await Git(w.Repository, "rev-parse", "refs/symphony/other/keep"));
        Assert.Equal(w.Base, await Git(w.Repository, "rev-parse", "symphony/4/50"));
        await Discard(svc, j, () => { hooks++; return Task.CompletedTask; }); // SQLite commit was interrupted.
        Assert.Equal(1, hooks);
        await Git(w.Repository, "worktree", "add", "-b", w.Branch, w.Path, w.Base);
        Assert.False(File.Exists(Path.Combine(w.Path, ".env")));
        Assert.False(File.Exists(Path.Combine(w.Path, "new.txt")));
        await Assert.ThrowsAnyAsync<IOException>(() => Discard(svc, j));
        Assert.True(Directory.Exists(w.Path));
    }

    [Fact]
    public async Task InterruptedRefTransactionPreservesBranchAndReviewForRetry()
    {
        var (svc, j) = await Prepare();
        var w = j.Work!;
        await File.WriteAllTextAsync(Path.Combine(w.Path, "change.txt"), "new");
        j.Review = await svc.Snapshot(j, default);
        var reviewRef = $"refs/symphony/{w.Id}/{j.Review!.Sha}";
        var blocker = Path.Combine(w.Repository, reviewRef + ".lock");
        await File.WriteAllTextAsync(blocker, "");
        await Assert.ThrowsAsync<IOException>(() => Discard(svc, j));
        Assert.False(Directory.Exists(w.Path));
        Assert.True(j.DeletePending);
        Assert.Equal(w.Base, await Git(w.Repository, "rev-parse", w.Branch));
        Assert.Equal(j.Review.Sha, await Git(w.Repository, "rev-parse", reviewRef));
        File.Delete(blocker);
        j.Recover();
        await Discard(svc, j);
        Assert.Equal("", await Git(w.Repository, "for-each-ref", reviewRef, "refs/heads/" + w.Branch));
    }

    [Fact]
    public async Task DiscardCanRetryAfterAFileIsUnlocked()
    {
        var (svc, j) = await Prepare();
        var work = j.Work!;
        var file = Path.Combine(work.Path, "locked.txt");
        await using (var locked = File.Open(file, FileMode.CreateNew, FileAccess.Write, FileShare.Read))
        {
            var ex = await Assert.ThrowsAsync<IOException>(() => Discard(svc, j));
            Assert.Contains("locked.txt", ex.Message);
            Assert.False(j.DeletePending);
            Assert.True(File.Exists(Path.Combine(work.Path, ".git")));
            Assert.True(File.Exists(Path.Combine(work.Path, "訂單.sql")));
            Assert.Equal(work.Base, await Git(work.Repository, "rev-parse", work.Branch));
        }
        await Discard(svc, j);
        Assert.False(Directory.Exists(work.Path));
    }

    [Fact]
    public async Task DiscardRechecksCommitAfterHookAndGuardsOwnershipAndNestedRepositories()
    {
        var (svc, j) = await Prepare();
        var w = j.Work!;
        j.Work = w with { Id = Guid.NewGuid().ToString("N") };
        await Assert.ThrowsAsync<IOException>(() => Discard(svc, j));
        j.Work = w;
        var inner = Directory.CreateDirectory(Path.Combine(w.Path, "bin")).FullName;
        var nested = Path.Combine(inner, ".git");
        await File.WriteAllTextAsync(nested, "gitdir: other");
        await Assert.ThrowsAsync<IOException>(() => Discard(svc, j));
        File.Delete(nested);
        await Assert.ThrowsAsync<IOException>(() => Discard(svc, j, () => Git(w.Path,
            "-c", "user.name=Fixture", "-c", "user.email=test@example.invalid", "commit", "--allow-empty", "-m", "manual")));
        var ex = await Assert.ThrowsAsync<IOException>(() => Discard(svc, j));
        Assert.Contains("額外提交", ex.Message);
        Assert.False(j.DeletePending);
        Assert.Equal("manual", await Git(w.Path, "log", "-1", "--format=%s"));
    }

    [Theory]
    [InlineData(true)]
    [InlineData(false)]
    public async Task DiscardCanFinishAfterOrdinaryCleanupOrInterruptedRefDeletion(bool cleaned)
    {
        var (svc, j) = await Prepare();
        var w = j.Work!;
        await svc.Remove(j, [], default);
        await Assert.ThrowsAsync<IOException>(() => Discard(svc, j));
        if (cleaned) j.CleanedAt = DateTimeOffset.UtcNow;
        else j.DeletePending = true;
        await Discard(svc, j, () => throw new InvalidOperationException("No directory to run a hook in"));
        Assert.Equal("", await Git(w.Repository, "for-each-ref", "refs/heads/" + w.Branch));
    }
    [Fact]
    public async Task WorkingDiffReadsHeadAndDiskWithoutChangingIndexOrCreatingReview()
    {
        var (svc, job) = await Prepare();
        var work = job.Work!;
        var ct = CancellationToken.None;
        Assert.Empty(await svc.Status(work, ct));
        var original = Path.Combine(work.Path, ".gitignore");
        await File.WriteAllTextAsync(original, "staged\n");
        await Git(work.Path, "add", ".gitignore");
        await File.WriteAllTextAsync(original, "on disk\n");
        const string added = "目錄/new [1].txt";
        Directory.CreateDirectory(Path.Combine(work.Path, "目錄"));
        await File.WriteAllTextAsync(Path.Combine(work.Path, added), "new file");
        var changes = await svc.Status(work, ct);
        Assert.Contains(new Change(".gitignore", "M"), changes);
        Assert.Contains(new Change(added, "?"), changes);
        var edited = await svc.WorkingDiff(work, ".gitignore", ct);
        Assert.Equal(("bin/\n.env\n", "on disk\n"), (edited.Before, edited.After));
        var untracked = await svc.WorkingDiff(work, added, ct);
        Assert.Equal(("", "new file"), (untracked.Before, untracked.After));
        File.Delete(original);
        Assert.Contains(new Change(".gitignore", "D"), await svc.Status(work, ct));
        var deleted = await svc.WorkingDiff(work, ".gitignore", ct);
        Assert.Equal(("bin/\n.env\n", ""), (deleted.Before, deleted.After));
        Assert.Equal("staged", await Git(work.Path, "show", ":.gitignore"));
        Assert.Null(job.Review);
        Assert.Equal(work.Base, await Git(work.Path, "rev-parse", "HEAD"));
    }
    [Fact]
    public async Task GitPreservesOriginalBytesAndScansAllChangesWithoutOpeningEveryDiff()
    {
        var (svc, job) = await Prepare();
        var work = job.Work!;
        var ct = CancellationToken.None;
        await File.WriteAllTextAsync(Path.Combine(work.Path, "訂單.sql"), "中文字\n", System.Text.Encoding.UTF8);
        await File.WriteAllTextAsync(Path.Combine(work.Path, "新檔案.cs"), "日本語😀", System.Text.Encoding.BigEndianUnicode);
        await File.WriteAllBytesAsync(Path.Combine(work.Path, "asset.bin"), [0, 1, 2]);
        await File.WriteAllTextAsync(Path.Combine(work.Path, "損壞.txt"), "文字�");
        await File.WriteAllBytesAsync(Path.Combine(work.Path, "過大.dat"), new byte[TextFileCodec.Limit + 1]);
        var disk = await svc.WorkingDiff(work, "訂單.sql", ct);
        Assert.Equal("中\r\n", disk.Before);
        Assert.Equal("Big5", disk.BeforeFormat!.Name);
        Assert.Equal("中文字\n", disk.After);
        Assert.True(disk.AfterFormat!.Bom);
        job.Review = await svc.Snapshot(job, ct);
        Assert.NotNull(job.Review);
        var notices = await svc.CheckEncodings(job, false, ct);
        Assert.Contains(notices, n => n.Path == "訂單.sql" && n.Message.Contains("Big5 → UTF-8 BOM") && n.Message.Contains("CRLF → LF"));
        Assert.Contains(notices, n => n.Path == "asset.bin" && n.Unchecked);
        Assert.Contains(notices, n => n.Path == "過大.dat" && n.Unchecked);
        Assert.Contains(notices, n => n.Path == "損壞.txt" && n.Message.Contains("替代字元"));
        Assert.Equal(disk, await svc.Diff(job, "訂單.sql", ct));
        var added = await svc.Diff(job, "新檔案.cs", ct);
        Assert.Equal("UTF-16 BE BOM", added.AfterFormat!.Label);
        Assert.Equal("日本語😀", added.After);
        Assert.Null(added.BeforeFormat);
    }
    [Fact]
    public async Task WorkingDiffRestrictsPathsAndSummarizesUnsupportedFiles()
    {
        var (svc, job) = await Prepare();
        var work = job.Work!;
        var ct = CancellationToken.None;
        foreach (var path in new[] { "../other", ".git", work.Path, "" })
            await Assert.ThrowsAsync<IOException>(() => svc.WorkingDiff(work, path, ct));
        await File.WriteAllBytesAsync(Path.Combine(work.Path, "binary"), [0, 1, 2]);
        Assert.Contains("二進位", (await svc.WorkingDiff(work, "binary", ct)).After);
        await File.WriteAllBytesAsync(Path.Combine(work.Path, "large"), new byte[4 * 1024 * 1024 + 1]);
        Assert.Contains("檔案過大", (await svc.WorkingDiff(work, "large", ct)).After);
        await Assert.ThrowsAsync<IOException>(() => svc.Status(work with { Id = "other" }, ct));
    }
    [Fact]
    public async Task IsolatedIndexAndGuardedRemovalLeaveRestorableBranch()
    {
        var (svc, j) = await Prepare();
        var dir = j.Work!.Path;
        var ct = CancellationToken.None;
        Assert.Null(await svc.Snapshot(j, ct));
        string file = Path.Combine(dir, "新檔案.txt");
        await File.WriteAllTextAsync(file, "staged");
        await Git(dir, "add", ".");
        await File.WriteAllTextAsync(file, "actual");
        j.Review = await svc.Snapshot(j, ct);
        Assert.NotNull(j.Review);
        Assert.Equal("staged", await Git(dir, "show", ":新檔案.txt"));
        Assert.Equal("actual", (await svc.Diff(j, "新檔案.txt", ct)).After);
        await Assert.ThrowsAsync<IOException>(() => svc.Align(j, ct));
        await Git(dir, "restore", "--staged", "新檔案.txt");
        await svc.Align(j, ct);
        j.Mr = new(1, 17, j.Work.Branch, "main", j.Review.Sha, "merged", false, DateTimeOffset.UtcNow, "");
        Assert.True((await svc.Inspect(j, ct)).Safe);
        await File.AppendAllTextAsync(file, "newer");
        await Assert.ThrowsAsync<IOException>(() => svc.Remove(j, [], ct));
        await File.WriteAllTextAsync(file, "actual");
        await File.WriteAllTextAsync(Path.Combine(dir, ".env"), "local");
        await Assert.ThrowsAsync<IOException>(() => svc.Remove(j, [], ct));
        Assert.Equal([".env"], (await svc.Inspect(j, ct)).Extra!);
        await svc.Remove(j, [".env"], ct);
        Assert.False(Directory.Exists(dir));
        Assert.Equal(j.Review.Sha, await Git(j.Work.Repository, "rev-parse", j.Work.Branch));
        await svc.Restore(j.Work, ct);
        Assert.Equal("actual", await File.ReadAllTextAsync(file));
        await Assert.ThrowsAsync<IOException>(() => svc.Check(j.Work with { Id = "wrong" }, ct));
    }
}
