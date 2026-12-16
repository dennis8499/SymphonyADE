namespace SymphonyADE;

public sealed partial class Engine
{
    public async Task DeleteJob(string key)
    {
        if (Stopping || !Jobs.TryGetValue(key, out var job) || job.Removing || reserved.Contains(key))
            throw new InvalidOperationException("找不到任務或任務正在使用中。");

        var settings = Config;
        void Ensure()
        {
            lifetime.Token.ThrowIfCancellationRequested();
            if (!job.Unpublished) throw new InvalidOperationException("已推送、發佈中或待核對 MR 的任務不能刪除。");
            if (inUse(job)) throw new InvalidOperationException("請先儲存或放棄編輯，並關閉此任務的終端機。");
            if (Config != settings || Jobs.GetValueOrDefault(key) != job)
                throw new InvalidOperationException("設定或任務已變更，請重新檢查。");
        }

        Ensure();
        // Reserve before awaiting cancellation so dispatch cannot restart this issue in between.
        reserved.Add(key);
        critical.Add(key);
        job.Deleting = true;
        try
        {
            Invalidate(key);
            Changed?.Invoke();
            await StopRun(key);
            Ensure();
            if (job.Work is { } work)
            {
                async Task BeforeRemove()
                {
                    Ensure();
                    var flow = loader.Load(work.Path, job, settings.Resolve(job.Project.Id));
                    await loader.Hook("before_remove", work, flow, lifetime.Token, text => Log(job, "status", text));
                }
                void BeginRemoval()
                {
                    Ensure();
                    // Only enter retry-only mode once the checks and hook have passed.
                    job.DeletePending = true;
                    job.Phase = Phase.Paused;
                    job.Note = "本機任務刪除未完成，請重試刪除。";
                    store.Save(job);
                }
                await git.Discard(job, BeforeRemove, BeginRemoval, lifetime.Token);
            }
            store.DeleteJob(key);
            manualOnly.Add(key);
            Jobs.Remove(key);
        }
        finally
        {
            job.Deleting = false;
            critical.Remove(key);
            reserved.Remove(key);
            Changed?.Invoke();
        }
    }
}
