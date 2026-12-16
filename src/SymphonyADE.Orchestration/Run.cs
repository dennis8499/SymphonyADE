namespace SymphonyADE;

public sealed partial class Engine
{
    sealed class Run(CancellationTokenSource cancel)
    {
        public CancellationTokenSource Cancel { get; } = cancel;
        public Task Task { get; set; } = Task.CompletedTask;
        public IAgentSession? Agent;
        public Exception? ShutdownFailure;
        public bool Disqualified;
    }
    async Task Execute(Job job, Run run)
    {
        var ct = run.Cancel.Token;
        var settings = Config.Resolve(job.Project.Id);
        bool modelCompleted = false;
        try
        {
            job.StartedAt = time.GetUtcNow();
            Set(job, Phase.Running, "驗證專案權限與工作目錄");
            job.Issue = await tracker.Verify(Config, job.Project, job.Issue.Iid, ct);
            // Resolve against the full, freshly verified issue, never the polling summary.
            var selection = (store as ITemplateSource)?.SelectWorkflow(job.Issue);
            var branch = Eligibility.Branch(Config.User.Id, job.Issue.Iid);
            if (await tracker.Head(job.Project.Id, branch, ct) != null ||
                (await tracker.Related(job.Project.Id, branch, job.Target, ct)).Length > 0)
                throw new InvalidOperationException("遠端已有這個分支或相關 MR，請先核對。");
            var create = job.Work == null;
            var work = job.Work = await git.Prepare(job, ct);
            job.CreateHookPending |= create;
            job.Selection = selection;
            store.Save(job);
            ct.ThrowIfCancellationRequested();
            var report = await RequireCodex(job, settings, ct);
            var flow = loader.Load(work.Path, job, settings);
            if (flow.Source != null) Log(job, "status", flow.Source);
            void Notice(string text) => Log(job, "status", text);
            if (job.CreateHookPending)
            {
                await loader.Hook("after_create", work, flow, ct, Notice);
                job.CreateHookPending = false;
                store.Save(job);
            }
            await loader.Hook("before_run", work, flow, ct, Notice);
            try
            {
                string continuation = job.Prompt;
                for (int turn = 0; turn < flow.Turns; turn++)
                {
                    ct.ThrowIfCancellationRequested();
                    await git.Check(work, ct);
                    flow = loader.Load(work.Path, job, settings);
                    if (turn > 0)
                    {
                        await tracker.Verify(Config, job.Project, job.Issue.Iid, ct);
                        report = await RequireCodex(job, settings, ct);
                    }
                    Set(job, Phase.Running, "Codex 執行中");
                    string last = "";
                    string prompt = flow.Prompt + "\n" + continuation +
                        "\n若需要使用者回答，請使用提問工具，或讓最後訊息以 [QUESTION] 開頭。需要下一回合繼續工作請以 [CONTINUE] 開頭。完成後直接總結並列出驗證結果。";
                    var agent = sessions(flow.Skills is { Length: > 0 } skills ? settings with { Skills = skills } : settings);
                    try
                    {
                        run.Agent = agent;
                        if (report != null)
                        {
                            if (job.ThreadGeneration != owner?.Generation || report.Identity?.CanResume != true ||
                                job.ThreadProvider != report.Provider)
                                job.Thread = null;
                            if (agent is ICheckedCodexSession guarded)
                            {
                                guarded.ExecutionPolicy = report.Effective;
                                guarded.EnvironmentChecked = actual => CheckTransport(job.Project.Id, report, actual);
                            }
                        }
                        await agent.Run(work.Path, job.Thread, prompt, e =>
                        {
                            if (ct.IsCancellationRequested || running.GetValueOrDefault(job.Key) != run) return;
                            switch (e.Kind)
                            {
                                case "thread":
                                    job.Thread = e.Text;
                                    job.ThreadGeneration = report?.Identity?.CanResume == true ? owner?.Generation : null;
                                    job.ThreadProvider = report?.Provider;
                                    store.Save(job);
                                    break;
                                case "tokens": if (long.TryParse(e.Text, System.Globalization.CultureInfo.InvariantCulture, out var count)) job.Tokens = count; break;
                                case "message": last = e.Text; Log(job, e.Kind, e.Text); break;
                                default: Log(job, e.Kind, e.Text); break;
                            }
                        }, (request, token) => Ask(job, request, token), ct);
                    }
                    finally
                    {
                        run.Agent = null;
                        try { await agent.DisposeAsync(); }
                        catch (Exception error) { run.ShutdownFailure = error; throw; }
                    }
                    ct.ThrowIfCancellationRequested();
                    if (last.TrimStart().StartsWith("[QUESTION]", StringComparison.Ordinal))
                    {
                        var answer = await Ask(job, new("followup", "input", "需要補充資訊", [new("answer", last, [])]), ct);
                        continuation = answer.Responses["answer"];
                    }
                    else if (last.TrimStart().StartsWith("[CONTINUE]", StringComparison.Ordinal)) continuation = "請接續上次進度。";
                    else { job.TestSummary = RunSettings.Redact(last); break; }
                    if (turn + 1 >= flow.Turns) throw new InvalidOperationException("已達回合限制，請確認進度後繼續。");
                }
                modelCompleted = true;
            }
            finally
            {
                try { await loader.Hook("after_run", work, flow, ct, Notice); }
                // A secondary hook failure must not replace the model's original stop reason.
                catch (CodexBlockedException) when (modelCompleted) { throw; }
                catch (Exception e) { Log(job, "status", "after_run 未完成。" + e.Message); }
            }
            ct.ThrowIfCancellationRequested();
            await tracker.Verify(Config, job.Project, job.Issue.Iid, ct);
            await Capture(job, ct);
        }
        catch (Exception e)
        {
            if (run.Disqualified || e is AccessLostException) Set(job, Phase.Ineligible, "Issue 已失去資格，保留本機變更。");
            else if (e is CodexBlockedException blocked) PauseCodex(job, blocked, modelCompleted);
            else if (ct.IsCancellationRequested) Set(job, Phase.Paused, switching?.Message ?? "已中斷，可人工接手。");
            else if ((e is HttpRequestException or TimeoutException or ServiceException { Transient: true }) && ++job.Attempts < 3)
            {
                var delay = TimeSpan.FromSeconds(job.Attempts * 30);
                if (e is ServiceException { RetryAfter: { } retry } && retry > delay) delay = retry;
                job.RetryAt = time.GetUtcNow() + delay;
                Set(job, Phase.Retry, FormattableString.Invariant($"{e.Message} · {job.RetryAt.Value.ToLocalTime():HH:mm:ss} 後重試"));
            }
            else Set(job, Phase.Failed, e.Message);
        }
        finally
        {
            requests.Remove(job.Key);
            running.Remove(job.Key);
            run.Cancel.Dispose();
            Changed?.Invoke();
        }
    }
    async Task<Answer> Ask(Job job, Request q, CancellationToken ct)
    {
        ct.ThrowIfCancellationRequested();
        if (job.Deleting || Jobs.GetValueOrDefault(job.Key) != job) throw new OperationCanceledException();
        var pending = new TaskCompletionSource<Answer>(TaskCreationOptions.RunContinuationsAsynchronously);
        if (!requests.TryGetValue(job.Key, out var queue)) requests[job.Key] = queue = [];
        queue.Add((q, pending));
        // Do not persist tool arguments, authorization URLs or form values in the event store.
        Set(job, Phase.Waiting, q.Kind == "input" ? "Codex 等待回答" : "等待核准操作");
        try { return await pending.Task.WaitAsync(ct); }
        finally
        {
            queue.Remove((q, pending));
            if (queue.Count == 0)
            {
                requests.Remove(job.Key);
                if (job.Phase == Phase.Waiting && running.TryGetValue(job.Key, out var run) && !run.Cancel.IsCancellationRequested)
                    Set(job, Phase.Running, "繼續執行。");
            }
            else Changed?.Invoke();
        }
    }
    public void Reply(string key, string id, Answer answer)
    {
        var q = Pending(key);
        if (!Eligible(key) || reserved.Contains(key) || q == null || q.Id != id ||
            (q.Kind == "input" || answer.Accept) && q.Questions.Any(x => x.Required &&
                (!answer.Responses.TryGetValue(x.Id, out var value) || string.IsNullOrWhiteSpace(value))))
            throw new InvalidOperationException("問題已失效或回覆不完整。");
        if (requests[key][0].Response.TrySetResult(answer))
            Log(Jobs[key], "user", q.Kind == "input" ? "已回答問題" : answer.Accept ? "同意本次操作" : "拒絕本次操作");
    }
    public async Task Steer(string key, string text)
    {
        if (!Eligible(key) || reserved.Contains(key) || !running.TryGetValue(key, out var run) || run.Agent == null || requests.ContainsKey(key))
            throw new InvalidOperationException("目前沒有可補充指示的回合。");
        await run.Agent.Steer(text, run.Cancel.Token);
        if (running.GetValueOrDefault(key) == run && !reserved.Contains(key)) Log(Jobs[key], "user", text);
    }
    async Task Capture(Job job, CancellationToken ct)
    {
        var review = await reviews.Snapshot(job, ct);
        if (job.Review != null && job.Review.Sha != review?.Sha) job.History.Add(job.Review);
        job.Review = review;
        Set(job, review == null ? Phase.NoChanges : Phase.Review, review == null ? "沒有變更" : "已建立本機審查版本。");
    }
    public Task Stop(string key)
    {
        if (reserved.Contains(key)) throw new InvalidOperationException("任務正在使用中。");
        return StopRun(key);
    }
    async Task StopRun(string key)
    {
        if (running.TryGetValue(key, out var run))
        {
            run.Cancel.Cancel();
            await run.Task;
            if (run.ShutdownFailure != null)
                throw new IOException("無法確認 Codex 已停止，請先檢查執行中的程序。", run.ShutdownFailure);
        }
        if (Jobs.TryGetValue(key, out var job) && job.Phase is Phase.Queued or Phase.Retry)
            Set(job, Phase.Paused, "已停止派工。");
    }
}
