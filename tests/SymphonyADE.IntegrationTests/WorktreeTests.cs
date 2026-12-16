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
    [Fact]
    public async Task IsolatedIndexAndGuardedRemovalLeaveRestorableBranch()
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
        var seed = Directory.CreateDirectory(Path.Combine(root, "seed")).FullName;
        await Git(seed, "init", "-b", "main");
        await File.WriteAllTextAsync(Path.Combine(seed, ".gitignore"), "bin/\n.env\n");
        await Git(seed, "add", ".");
        await Git(seed, "-c", "user.name=Fixture", "-c", "user.email=t@example.invalid", "commit", "-m", "seed");
        await Git(seed, "push", repo, "main");
        var sha = await Git(seed, "rev-parse", "HEAD");
        await Git(repo, "branch", "symphony/4/5", sha);
        j.Work = new(repo, dir, "symphony/4/5", "main", sha, "fixture");
        var ct = CancellationToken.None;
        await svc.Restore(j.Work, ct);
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
        Assert.Equal(j.Review.Sha, await Git(repo, "rev-parse", j.Work.Branch));
        await svc.Restore(j.Work, ct);
        Assert.Equal("actual", await File.ReadAllTextAsync(file));
        await Assert.ThrowsAsync<IOException>(() => svc.Check(j.Work with { Id = "wrong" }, ct));
    }
}
