namespace SymphonyADE;

public sealed class Cleanup(Func<Settings> configuration, IIssueTracker tracker, IWorkspaceManager worktrees,
    IStateStore store, IWorkflowLoader loader, TimeProvider clock, Func<Job, bool> inUse) : IWorktreeCleanupService
{
    public Task<Inspection> Inspect(Job job, CancellationToken ct) => worktrees.Inspect(job, ct);
    public async Task Remove(Job job, bool automatic, string[] allowed, CancellationToken ct)
    {
        var settings = configuration();
        void Ensure()
        {
            var reason = CleanupPolicy.Block(job, settings, clock.GetUtcNow(), automatic, inUse(job));
            if (reason != null) throw new InvalidOperationException(reason);
            if (configuration() != settings) throw new InvalidOperationException("設定已變更，請重新檢查。");
        }
        Ensure();
        if (automatic && allowed.Length > 0) throw new InvalidOperationException("自動清理不移除額外檔案。");
        if ((await tracker.Authenticate(ct)).Id != settings.User.Id ||
            !(await tracker.Projects(settings.Group.Id, ct)).Any(p => p.Id == job.Project.Id && p.Path == job.Project.Path))
            throw new AccessLostException("無法確認專案歸屬。");
        if (job.Mr != null)
        {
            var updated = await tracker.ReadMr(job.Project.Id, job.Mr.Iid, ct);
            if (updated.Iid != job.Mr.Iid || !updated.Matches(job)) throw new IOException("MR 版本已變更。");
            job.Mr = updated;
        }
        var work = job.Work!;
        var inspection = await Inspect(job, ct);
        if (inspection.Blocker != null || !(inspection.Extra ?? []).SequenceEqual(allowed))
            throw new IOException(inspection.Blocker ?? "含額外檔案，請人工核對。");
        Ensure();
        job.Removing = true;
        try
        {
            store.Save(job);
            await loader.Hook("before_remove", work, loader.Load(work.Path, job, settings.Resolve(job.Project.Id)), ct,
                text => store.Log(job.Key, new(clock.GetUtcNow(), "status", text)));
            if (inUse(job) || configuration() != settings) throw new IOException("工作目錄已使用或設定變更。");
            await worktrees.Remove(job, allowed, ct);
            job.CleanedAt = clock.GetUtcNow();
            job.CleanupWarning = "";
            job.Note = "已移除工作目錄，保留分支和審查紀錄。";
        }
        finally { job.Removing = false; store.Save(job); }
    }
}
