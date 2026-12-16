namespace SymphonyADE;

public sealed partial class Engine
{
    readonly Dictionary<string, string> opened = [];
    readonly Dictionary<string, string> previews = [];
    readonly HashSet<string> critical = [];
    public bool Critical => critical.Count > 0;
    public void Invalidate(string key) { opened.Remove(key); previews.Remove(key); }
    public bool CanEdit(string key) => Eligible(key) && !reserved.Contains(key) && Jobs.TryGetValue(key, out var job) &&
        job.Phase == Phase.Editing && job.Work != null && !job.Removing;

    async Task Exclusive(string key, Func<Job, CancellationToken, Task> action)
    {
        if (Stopping || running.ContainsKey(key) || !Jobs.TryGetValue(key, out var job) || !reserved.Add(key))
            throw new InvalidOperationException("任務正在使用中。");
        try { await action(job, lifetime.Token); }
        finally { reserved.Remove(key); Changed?.Invoke(); }
    }
    public Task Edit(string key) => Exclusive(key, async (j, ct) =>
    {
        if (j.Work == null || j.Mr != null || j.PostPending || j.Pushed || j.CleanedAt != null || !Eligible(key))
            throw new InvalidOperationException("目前無法接手。");
        await tracker.Verify(Config, j.Project, j.Issue.Iid, ct);
        await git.Check(j.Work, ct);
        Invalidate(key);
        Set(j, Phase.Editing, "人工接手中，儲存並關閉終端後可交回 Codex。");
    });
    public Task Snapshot(string key) => Exclusive(key, async (j, ct) =>
    {
        if (j.Work == null || j.Mr != null || j.PostPending || j.Pushed || j.CleanedAt != null || !Eligible(key) || inUse(j))
            throw new InvalidOperationException("請先儲存檔案並關閉終端。");
        await tracker.Verify(Config, j.Project, j.Issue.Iid, ct);
        Invalidate(key);
        await Capture(j, ct);
    });
    public async Task<(string Before, string After)> Diff(string key, string file)
    {
        var j = Jobs[key];
        var review = j.Review;
        if (review == null || !Eligible(key) || j.Phase != Phase.Review || j.PublishAfter > time.GetUtcNow()) throw new InvalidOperationException("目前無法審查。");
        var content = await reviews.Diff(j, file, lifetime.Token);
        if (j.Review != review || j.Phase != Phase.Review) throw new InvalidOperationException("版本已變更。");
        opened[key] = review.Sha;
        return content;
    }
    public async Task<string> Preview(string key)
    {
        string nonce = Guid.NewGuid().ToString("N");
        await Exclusive(key, async (j, ct) =>
        {
            if (!Eligible(key) || j.Phase != Phase.Review || j.Review == null || opened.GetValueOrDefault(key) != j.Review.Sha)
                throw new InvalidOperationException("請先開啟本版本至少一份差異。");
            await reviews.Validate(j, ct);
            var head = await tracker.Head(j.Project.Id, j.Target, ct) ?? throw new IOException("找不到目標分支。");
            await reviews.CheckTarget(j, head, ct);
            j.ReviewedTarget = head;
            previews[key] = nonce + ":" + j.Review.Sha;
        });
        return nonce;
    }
    public Task Publish(string key, string nonce, string title, string description) => Exclusive(key, async (j, ct) =>
    {
        if (!Eligible(key) || inUse(j) || !previews.Remove(key, out var stamp) || stamp != nonce + ":" + j.Review?.Sha)
            throw new InvalidOperationException("核准已失效，請重新審查。");
        Invalidate(key);
        critical.Add(key);
        try { await new Publisher(Config, tracker, reviews, store, time).Publish(j, title, description, ct); }
        finally { critical.Remove(key); }
    });
    public Task Reconcile(string key) => Exclusive(key, (j, ct) => new Publisher(Config, tracker, reviews, store, time).Reconcile(j, ct));
    public Task Remove(string key, bool automatic, string[] extras) => Exclusive(key, async (j, ct) =>
    {
        critical.Add(key);
        try { await new Cleanup(() => Config, tracker, git, store, loader, time, inUse).Remove(j, automatic, extras, ct); }
        finally { critical.Remove(key); }
    });
    public Task Restore(string key) => Exclusive(key, async (j, ct) =>
    {
        if (j.Work == null || j.CleanedAt == null) throw new InvalidOperationException("尚未清理。");
        await git.Restore(j.Work, ct);
        j.CleanedAt = null;
        j.Restored = true;
        j.Note = "已重建本機工作目錄。";
        store.Save(j);
    });
}
