namespace SymphonyADE;

public sealed class Publisher(Settings settings, IIssueTracker tracker, IReviewService reviews,
                              IStateStore store, TimeProvider time) : IMergeRequestPublisher
{
    async Task Verify(Job job, CancellationToken ct)
    {
        await reviews.Validate(job, ct);
        if (await tracker.Head(job.Project.Id, job.Target, ct) != (job.ReviewedTarget ?? job.Work!.Base))
            throw new InvalidOperationException("目標分支已更新，請重新檢視差異及發佈摘要。");
        await tracker.Verify(settings, job.Project, job.Issue.Iid, ct);
    }
    async Task<Merge?> Find(Job job, CancellationToken ct)
    {
        var matches = await tracker.Related(job.Project.Id, job.Work!.Branch, job.Target, ct);
        if (matches.Length == 0) return null;
        if (matches.Length != 1 || !matches[0].Matches(job)) throw new InvalidOperationException("存在其他 MR 或歷史版本，請在 GitLab 核對。");
        return matches[0];
    }
    async Task Complete(Job job, Merge mr, CancellationToken ct)
    {
        if (!mr.Matches(job)) throw new InvalidOperationException("MR 與核准版本不符。");
        job.Mr = mr;
        job.PostPending = false;
        job.Phase = mr.State == "merged" ? Phase.Merged : Phase.Published;
        job.Note = "已確認 MR !" + mr.Iid;
        store.Save(job);
        try { await reviews.Align(job, ct); }
        catch (Exception e) { job.Note += "。保留工作目錄。" + e.Message; store.Save(job); }
    }
    async Task<Merge?> FindPending(Job job, CancellationToken ct)
    {
        if ((await tracker.Authenticate(ct)).Id != settings.User.Id ||
            !(await tracker.Projects(settings.Group.Id, ct)).Any(p => p.Id == job.Project.Id))
            throw new AccessLostException("原帳號或專案存取權已變更。");
        return await Find(job, ct);
    }
    public async Task Reconcile(Job job, CancellationToken ct)
    {
        if (!job.PostPending) throw new InvalidOperationException("沒有待核對的發佈。");
        var mr = await FindPending(job, ct) ?? throw new InvalidOperationException("尚未找到相符 MR，請在 GitLab 核對。");
        await Complete(job, mr, ct);
    }
    public async Task Publish(Job job, string title, string description, CancellationToken ct)
    {
        if (job.Phase != Phase.Review || job.PostPending || job.Review == null || job.Work == null ||
            job.PublishAfter > time.GetUtcNow() || job.Mr != null || title.Trim().Length is < 1 or > 248)
            throw new InvalidOperationException("目前不可發佈，請檢查標題與審查狀態。");
        job.Phase = Phase.Publishing;
        try
        {
            store.Save(job);
            await Verify(job, ct);
            var branch = job.Work.Branch;
            var existing = await Find(job, ct);
            var head = await tracker.Head(job.Project.Id, branch, ct);
            if (head != null && head != job.Review.Sha) throw new InvalidOperationException("遠端分支已有其他版本。");
            if (existing != null)
            {
                if (head != job.Review.Sha) throw new InvalidOperationException("遠端 MR 的版本與分支不一致。");
                await Complete(job, existing, ct);
                return;
            }
            if (head == null)
            {
                await Verify(job, ct);
                await reviews.Push(job, ct);
            }
            job.Pushed = true;
            store.Save(job);
            if (await tracker.Head(job.Project.Id, branch, ct) != job.Review.Sha) throw new IOException("推送版本尚未確認。");
            var concurrent = await Find(job, ct);
            await Verify(job, ct);
            if (concurrent != null) { await Complete(job, concurrent, ct); return; }
            job.PostPending = true;
            store.Save(job);
            Merge mr;
            try { mr = await tracker.Draft(job, title, description, ct); }
            catch (ServiceException e) when (e.Status is 400 or 401 or 403 or 404 or 422 or 429)
            {
                job.PostPending = false;
                if (e.Status == 429) job.PublishAfter = time.GetUtcNow() + (e.RetryAfter ?? TimeSpan.FromSeconds(30));
                throw;
            }
            catch (Exception postError) when (!ct.IsCancellationRequested)
            {
                Merge? recovered;
                try { recovered = await FindPending(job, ct); }
                catch (Exception lookupError) when (!ct.IsCancellationRequested)
                {
                    throw new InvalidOperationException(
                        "MR 建立結果仍待核對，請使用「核對 MR」確認，避免重複發佈。",
                        new AggregateException(postError, lookupError));
                }
                if (recovered == null)
                    throw new InvalidOperationException(
                        "MR 建立結果仍待核對，請使用「核對 MR」確認，避免重複發佈。", postError);
                await Complete(job, recovered, ct);
                return;
            }
            await Complete(job, mr, ct);
        }
        finally
        {
            if (job.Phase == Phase.Publishing) job.Phase = job.PostPending ? Phase.Uncertain : Phase.Review;
            store.Save(job);
        }
    }
}
