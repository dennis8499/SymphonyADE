namespace SymphonyADE;

public sealed partial class Worktrees
{
    // This is the explicit, single-job discard path. Normal worktree cleanup never forces removal.
    public async Task Discard(Job job, Func<Task> beforeRemove, Action beginRemoval, CancellationToken ct)
    {
        var work = job.Work ?? throw new InvalidOperationException("沒有工作目錄紀錄。");
        var gate = locks.GetOrAdd(job.Project.Id, _ => new(1, 1));
        await gate.WaitAsync(ct);
        try
        {
            var (exists, refs) = await CheckDiscard(job, work, ct);
            if (exists)
            {
                await beforeRemove();
                var checkedAgain = await CheckDiscard(job, work, ct, checkInUse: true);
                Require(checkedAgain.Exists, "執行清理腳本後工作目錄已變更。");
                refs = checkedAgain.Refs;
            }

            // Persist the retry point before the first irreversible operation.
            beginRemoval();
            if (exists)
            {
                await Read(work.Repository, ct, "worktree", "remove", "--force", work.Path);
                Require(!Directory.Exists(work.Path) && !File.Exists(work.Path), "工作目錄未完全移除，請核對本機資料。");
            }
            if (refs.Count != 0)
            {
                // Delete together, only if every ref still has the inspected value.
                var input = string.Concat(refs.Select(r => $"delete {r.Name} {r.Sha}\n"));
                await git.Run(work.Repository, ct, ["update-ref", "--no-deref", "--stdin"], input: input);
            }
        }
        finally { gate.Release(); }
    }

    async Task<(bool Exists, List<(string Name, string Sha)> Refs)> CheckDiscard(
        Job job, Checkout w, CancellationToken ct, bool checkInUse = false)
    {
        Require(job.Unpublished && job.Work == w && job.Project.Id == job.Issue.ProjectId &&
            job.Project.GroupId == settings.Group.Id && Paths.Same(Repo(job.Project), w.Repository) &&
            Paths.Same(Work(job), w.Path) && w.Branch == Eligibility.Branch(settings.User.Id, job.Issue.Iid) &&
            w.Target == job.Target && Guid.TryParseExact(w.Id, "N", out _));
        var marker = Paths.Inside(w.Repository, "symphony-project");
        Require(await File.ReadAllTextAsync(marker, ct) == settings.Identity + "|" + job.Project.Id &&
            Paths.Same(await Read(w.Repository, ct, "rev-parse", "--path-format=absolute", "--git-common-dir"), w.Repository),
            "無法確認本機儲存庫歸屬。");

        var exists = Directory.Exists(w.Path);
        if (exists)
        {
            Require(job.CleanedAt == null);
            await Check(w, ct);
            await ScanTree(w, ct, checkInUse);
        }
        else
        {
            // A previous normal cleanup or interrupted discard may already have removed the directory.
            Require(!File.Exists(w.Path) && (job.CleanedAt != null || job.DeletePending), "工作目錄遺失，請先核對。");
        }
        var branch = "refs/heads/" + w.Branch;
        var entries = await Entries(w, ct);
        foreach (var row in entries)
        {
            var samePath = row[0].StartsWith("worktree ", StringComparison.Ordinal) && Paths.Same(row[0][9..], w.Path);
            if (samePath || row.Contains("branch " + branch))
                Require(exists && samePath && row.Contains("branch " + branch), "任務分支或工作目錄仍被其他 Worktree 使用。");
        }

        var output = await git.Run(w.Repository, ct, ["for-each-ref", "--format=%(refname) %(objectname) %(symref)",
            branch, $"refs/symphony/{w.Id}/"]);
        List<(string Name, string Sha)> refs = [];
        foreach (var line in output.Split('\n', StringSplitOptions.RemoveEmptyEntries))
        {
            var fields = line.TrimEnd().Split(' ');
            Require(fields.Length == 2, "分支或審查參照指向其他參照。");
            var (name, sha) = (fields[0], fields[1]);
            if (name == branch) Require(sha == w.Base, "任務分支有額外提交或版本不同，已保留本機任務。");
            else Require(name == Ref(w, sha), "審查參照與任務不符。");
            refs.Add((name, sha));
        }
        Require(refs.Any(r => r.Name == branch) || (!exists && job.DeletePending && refs.Count == 0),
            "找不到原本的任務分支，請先核對。");
        return (exists, refs);
    }
}
