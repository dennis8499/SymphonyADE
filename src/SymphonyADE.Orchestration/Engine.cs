using System.Collections.Concurrent;

namespace SymphonyADE;

/// <summary>One workspace, one dispatcher. Asynchronous I/O returns to that dispatcher before changing jobs.</summary>
public sealed partial class Engine : IAsyncDisposable
{
    readonly IIssueTracker tracker;
    readonly IWorkspaceManager git;
    readonly IReviewService reviews;
    readonly IStateStore store;
    readonly IWorkflowLoader loader;
    readonly Func<RunSettings, IAgentSession> sessions;
    readonly Func<Job, bool> inUse;
    readonly TimeProvider time;
    readonly CancellationTokenSource lifetime = new();
    readonly Dictionary<string, Run> running = [];
    readonly HashSet<string> reserved = [];
    readonly HashSet<string> manualOnly;
    readonly Dictionary<string, List<(Request Ask, TaskCompletionSource<Answer> Response)>> requests = [];
    public Dictionary<string, Job> Jobs { get; }
    public Dictionary<string, Issue> Issues { get; private set; } = [];
    public Dictionary<long, Project> Projects { get; private set; } = [];
    public Settings Config { get; private set; }
    public Polling Poll { get; }
    public string Notice { get; private set; } = "";
    public bool Fresh { get; private set; }
    Issue[] candidates = [];
    public bool Stopping => lifetime.IsCancellationRequested;
    public bool Busy => running.Count > 0 || reserved.Count > 0 || Poll.Busy || checking;
    public Action<string, AgentEvent>? Event { get; set; }
    public Action? Changed { get; set; }
    public Request? Pending(string key) => !reserved.Contains(key) && requests.TryGetValue(key, out var r) ? r[0].Ask : null;
    public Activity[] History(string key) => store.Read(key);
    public bool Locked(string key) => reserved.Contains(key);
    public bool RequiresManualStart(string key) => manualOnly.Contains(key);
    public bool Eligible(string key) => Fresh && Issues.ContainsKey(key);
    public Engine(Settings settings, IIssueTracker tracker, IWorkspaceManager git, IReviewService reviews, IStateStore store,
        IWorkflowLoader loader, Func<RunSettings, IAgentSession> sessions, Func<Job, bool> inUse, TimeProvider? clock = null,
        ICodexEnvironmentService? environment = null)
    {
        Config = settings; this.tracker = tracker; this.git = git; this.reviews = reviews; this.store = store;
        this.loader = loader; this.sessions = sessions; this.inUse = inUse; time = clock ?? TimeProvider.System;
        this.environment = environment;
        owner = (store as ICodexOwnerStore)?.ReadOwner();
        manualOnly = [.. store.ManualOnly()];
        Jobs = store.Jobs().ToDictionary(j => j.Key);
        foreach (var job in Jobs.Values)
        {
            job.Recover();
            if (environment != null && (owner == null || job.ThreadGeneration != owner.Generation))
            {
                job.Thread = null;
                job.ThreadGeneration = null;
                job.ThreadProvider = null;
            }
            if (job.Removing)
            {
                if (job.Work != null && !Directory.Exists(job.Work.Path)) job.CleanedAt = time.GetUtcNow();
                job.Note = "清理作業中斷，請核對本機資料。";
                job.Removing = false;
            }
            store.Save(job);
        }
        Poll = new(time, Sync);
        Poll.Configure(settings.PollSeconds, settings.Sync);
    }
    public void Configure(Settings next)
    {
        next.Validate();
        if (next.Identity != Config.Identity || next.Root != Config.Root) throw new InvalidOperationException("請切換工作區。");
        foreach (var job in Jobs.Values)
            if (Config.Resolve(job.Project.Id).Big5First != next.Resolve(job.Project.Id).Big5First)
                Invalidate(job.Key);
        if (environment != null && (next.CodexPath != Config.CodexPath || next.Custom != Config.Custom ||
            !next.Projects.Select(p => p.Custom).SequenceEqual(Config.Projects.Select(p => p.Custom))))
        {
            checks.Clear();
            nextCheck = time.GetUtcNow();
            revision++;
        }
        Config = next;
        Poll.Configure(next.PollSeconds, next.Sync);
        foreach (var job in Jobs.Values.Where(j => j.Automatic && j.Phase is Phase.Queued or Phase.Retry))
            if (!next.Projects.Any(p => p.Id == job.Project.Id && p.Auto))
                Set(job, Phase.Paused, "已停用自動派工。");
        Changed?.Invoke();
    }
    public async Task Refresh()
    {
        if (Stopping || Poll.Busy) return;
        var task = Poll.Refresh(lifetime.Token);
        Changed?.Invoke();
        try { await task; }
        catch (Exception ex) when (!Stopping) { Notice = ex.Message; }
        finally { Changed?.Invoke(); }
    }
    public async Task Tick()
    {
        if (Stopping) return;
        if (environment != null && !checking && switching == null && (nextCheck <= time.GetUtcNow() || RecheckAt <= time.GetUtcNow()))
            await CheckCodex();
        if (Stopping) return;
        if (Poll.Next <= time.GetUtcNow() && !Poll.Busy) await Refresh();
        if (!Poll.Busy && Fresh) Dispatch();
    }

    async Task Sync(CancellationToken ct)
    {
        Settings current = Config;
        try
        {
            if ((await tracker.Authenticate(ct)).Id != current.User.Id) throw new AccessLostException("帳號已變更。");
            var selected = current.Projects.Select(p => p.Id).ToHashSet();
            var projects = (await tracker.Projects(current.Group.Id, ct)).Where(p => selected.Contains(p.Id)).ToDictionary(p => p.Id);
            ConcurrentDictionary<string, Issue> all = new();
            await Parallel.ForEachAsync(projects.Values, new ParallelOptions { MaxDegreeOfParallelism = 4, CancellationToken = ct }, async (p, token) =>
            {
                try
                {
                    foreach (var issue in await tracker.Issues(p, current.User.Id, token))
                        if (Eligibility.Accept(issue, current.User.Id, p.Id)) all[issue.Key] = issue;
                }
                catch (ServiceException ex) when (ex.Status is 403 or 404) { /* The project is no longer routable. */ }
            });
            ct.ThrowIfCancellationRequested();
            if (Config != current) return;
            Projects = projects;
            Issues = new(all);
            Fresh = true;
            Notice = "";
            foreach (var job in Jobs.Values.ToArray())
            {
                if (!Issues.ContainsKey(job.Key)) Invalidate(job.Key);
                if (!Issues.ContainsKey(job.Key) && job.Phase is Phase.Running or Phase.Waiting or Phase.Queued or Phase.Retry or Phase.Editing)
                {
                    if (running.TryGetValue(job.Key, out var run)) { run.Disqualified = true; run.Cancel.Cancel(); }
                    else Set(job, Phase.Ineligible, "已失去 Issue 資格。");
                }
            }
            candidates = Issues.Values.Where(i => !Jobs.ContainsKey(i.Key) && !manualOnly.Contains(i.Key))
                .OrderBy(i => i.Created).ThenBy(i => i.ProjectId).ThenBy(i => i.Iid).ToArray();
            Dispatch();
            foreach (var job in Jobs.Values.ToArray())
            {
                if (job.CleanedAt != null || job.Work == null || job.Mr == null || !projects.ContainsKey(job.Project.Id) ||
                    job.Busy || reserved.Contains(job.Key)) continue;
                try
                {
                    if (job.Mr.State != "merged")
                    {
                        var mr = await tracker.ReadMr(job.Project.Id, job.Mr.Iid, ct);
                        if (!mr.Matches(job) || mr.Iid != job.Mr.Iid) { job.Note = "MR 版本不同，已保留本機工作目錄。"; continue; }
                        if (mr != job.Mr)
                        {
                            job.Mr = mr;
                            Set(job, mr.State == "merged" ? Phase.Merged : Phase.Published, $"MR !{mr.Iid} · {mr.State}");
                        }
                    }
                    if (CleanupPolicy.Block(job, Config, time.GetUtcNow(), true, inUse(job)) == null)
                        await Remove(job.Key, true, []);
                }
                catch (ServiceException ex) when (ex.Status == 429) { throw; }
                catch (Exception e) when (!ct.IsCancellationRequested)
                {
                    var why = "已保留工作目錄。" + e.Message;
                    if (job.CleanupWarning != why)
                    {
                        job.CleanupWarning = why;
                        store.Save(job);
                        Log(job, "cleanup", why);
                    }
                }
            }
        }
        catch (Exception ex)
        {
            Fresh = false;
            if (ex is AccessLostException or ServiceException { Status: 401 or 403 or 404 })
            {
                Issues.Clear();
                foreach (var run in running.Values) { run.Disqualified = true; run.Cancel.Cancel(); }
            }
            throw;
        }
    }
    void Set(Job job, Phase phase, string note)
    {
        note = RunSettings.Redact(note);
        job.Phase = phase; job.Note = note;
        store.Save(job);
        if (note.Length > 0) Log(job, "status", note);
        Changed?.Invoke();
    }
    public void RecordTerminalCompatibility(string key, string message) => Log(Jobs[key], "status", message);
    void Log(Job job, string kind, string text)
    {
        text = RunSettings.Redact(text);
        if (kind is not ("delta" or "output")) store.Log(job.Key, new(time.GetUtcNow(), kind, text));
        Event?.Invoke(job.Key, new(kind, text));
    }
    public Job Enqueue(string key, string prompt, string target, bool automatic = false)
    {
        if (automatic && manualOnly.Contains(key)) throw new InvalidOperationException("此 Issue 正在等待手動派工。");
        if (!Eligible(key) || reserved.Contains(key) || running.ContainsKey(key))
            throw new InvalidOperationException("請先同步並確認 Issue 資格。");
        var issue = Issues[key];
        var project = Projects[issue.ProjectId];
        if (Blocked(project.Id) is { } block) throw new InvalidOperationException(block.Message);
        var option = Config.Projects.Single(p => p.Id == project.Id);
        if (!Jobs.TryGetValue(key, out var job))
        {
            if (string.IsNullOrWhiteSpace(target)) target = option.Target;
            if (string.IsNullOrWhiteSpace(target)) target = project.DefaultBranch;
            job = new(issue, project, target);
        }
        if (!job.Unpublished || job.DeletePending || job.CleanedAt != null || inUse(job) ||
            job.Phase is Phase.Running or Phase.Waiting || (automatic && !option.Auto))
            throw new InvalidOperationException("請先確認任務狀態，儲存檔案並關閉終端。");
        if (job.Review != null) { job.History.Add(job.Review); job.Review = null; }
        job.Prompt = prompt;
        job.Automatic = automatic;
        job.Attempts = 0;
        job.RetryAt = null;
        job.Phase = Phase.Queued;
        job.Note = "等待執行";
        store.Save(job);
        Jobs[key] = job;
        if (!automatic) manualOnly.Remove(key);
        if (prompt != "") Log(job, "user", prompt);
        Log(job, "status", job.Note);
        Changed?.Invoke();
        if (!automatic) Dispatch();
        return job;
    }

    void Dispatch()
    {
        if (Stopping || !Fresh) return;
        // Materialize only a bounded queue, even when a large group returns thousands of issues.
        if (running.Count < Config.MaxAgents)
        {
            var capacity = Config.Projects.Where(p => p.Auto && Blocked(p.Id) == null).ToDictionary(p => p.Id, p => Config.PerProject * 2);
            foreach (var job in Jobs.Values)
                if (capacity.ContainsKey(job.Project.Id) && job.Phase is Phase.Queued or Phase.Running or Phase.Waiting)
                    capacity[job.Project.Id]--;
            foreach (var candidate in candidates)
            {
                if (capacity.Count == 0) break;
                if (capacity.GetValueOrDefault(candidate.ProjectId) <= 0 || Jobs.ContainsKey(candidate.Key) ||
                    manualOnly.Contains(candidate.Key) || reserved.Contains(candidate.Key)) continue;
                Enqueue(candidate.Key, "", "", true);
                if (--capacity[candidate.ProjectId] <= 0) capacity.Remove(candidate.ProjectId);
            }
        }
        foreach (var job in Jobs.Values.OrderBy(j => j.Issue.Created).ThenBy(j => j.Project.Id).ThenBy(j => j.Issue.Iid).ToArray())
        {
            if (running.Count >= Config.MaxAgents) break;
            if (!Issues.ContainsKey(job.Key) || job.DeletePending || reserved.Contains(job.Key) || running.ContainsKey(job.Key) || inUse(job) ||
               job.Phase != Phase.Queued && !(job.Phase == Phase.Retry && job.RetryAt <= time.GetUtcNow())) continue;
            if (Blocked(job.Project.Id) != null) continue;
            if (running.Keys.Count(k => Jobs[k].Project.Id == job.Project.Id) >= Config.PerProject) continue;
            var run = new Run(CancellationTokenSource.CreateLinkedTokenSource(lifetime.Token));
            running.Add(job.Key, run);
            run.Task = Execute(job, run);
        }
    }
    public async ValueTask DisposeAsync()
    {
        lifetime.Cancel();
        await Task.WhenAll(running.Values.Select(r => r.Task).ToArray());
        while (Poll.Busy || checking || reserved.Count > 0) await Task.Delay(40);
        lifetime.Dispose();
        tracker.Dispose();
        store.Dispose();
    }
}
