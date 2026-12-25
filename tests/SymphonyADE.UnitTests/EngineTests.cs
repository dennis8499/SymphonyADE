namespace SymphonyADE.Tests;

public sealed class EngineTests
{
    static readonly DateTimeOffset Now = new(2026, 12, 1, 12, 0, 0, TimeSpan.Zero);
    sealed class Fake : IIssueTracker, IWorkspaceManager, IReviewService, IWorkflowLoader, IStateStore, ICodexOwnerStore, ITemplateSource
    {
        public TemplateLibrary Library = TemplateLibrary.Empty;
        public string? VerifiedLabel;
        public WorkflowSelection? SelectWorkflow(Issue issue) => Library.Select(issue.ProjectId, issue.Labels);
        public readonly Settings Config = new(@"C:\Temp\fixtures", new("http://localhost"), new(7, "dev", "Dev", "test@example.org"),
            new(4, "group"), [new(11, true), new(12, true)]);
        public readonly List<Job> Seed = [];
        public readonly Clock Time = new(Now);
        public string? Revoked;
        public int Pushes, Posts, Removals, Restores, Discards;
        public bool InUse, KeepRunning, FailBeforeRemove, FailDiscard, FailShutdown;
        public TaskCompletionSource? FinishPrepare, FinishDiscard;
        public readonly HashSet<string> Manual = [];
        public bool RevokeDuringPush, Offline, Uncertain, NoRemoteAfterPostFailure, WrongShaAfterPostFailure, DuplicateRelated;
        public string[] Ignored = [];
        public Merge? Remote;
        public int Current, Max;
        public bool MultipleRequests;
        public readonly Project[] Available = [RulesTests.Job().Project, new(12, 4, "group/other", "main", "https://localhost/group/other.git")];
        public List<RunSettings> Sessions { get; } = [];
        public CodexOwner? Owner;
        public CodexOwner? ReadOwner() => Owner;
        public void SaveOwner(CodexOwner value) => Owner = value;
        public List<string?> Threads { get; } = [];
        public bool ExceedOnce;
        public CodexState? AfterRunFailure;
        public CodexReadiness? OnConnect;
        public AgentEvent[] AgentEvents = [];
        public Engine Create(ICodexEnvironmentService? environment = null) => new(Config, this, this, this, this, this, settings =>
        {
            Sessions.Add(settings);
            return new Agent(this);
        }, _ => InUse, Time, environment);
        public Task<Account> Authenticate(CancellationToken ct) => Offline ? throw new HttpRequestException() : Task.FromResult(Config.User);
        public Task<Group[]> Groups(CancellationToken ct) => Task.FromResult(new[] { Config.Group });
        public Task<Project[]> Projects(long group, CancellationToken ct) => Task.FromResult(Available);
        Issue Row(long pid, long iid) => RulesTests.Job().Issue with { ProjectId = pid, Iid = iid };
        public Task<Issue[]> Issues(Project p, long u, CancellationToken ct)
            => Task.FromResult(new[] { Row(p.Id, 13), Row(p.Id, 14) }.Where(i => i.Key != Revoked).ToArray());
        public Task<Issue> Verify(Settings settings, Project p, long iid, CancellationToken ct)
        {
            var issue = Row(p.Id, iid);
            if (issue.Key == Revoked) throw new AccessLostException("revoked");
            return Task.FromResult(VerifiedLabel == null ? issue : issue with { Labels = [Eligibility.Label, VerifiedLabel] });
        }
        public Task<string[]> Branches(long id, CancellationToken ct) => Task.FromResult(new[] { "main" });
        public Task<string?> Head(long id, string name, CancellationToken ct) => Task.FromResult(name == "main" ? "base" : Pushes > 0 ? "head" : null);
        public Task<Merge[]> Related(long id, string source, string target, CancellationToken ct) =>
            Task.FromResult<Merge[]>(Remote == null ? [] : DuplicateRelated ? [Remote, Remote] : [Remote]);
        public Task<Merge> ReadMr(long id, long iid, CancellationToken ct) => Task.FromResult(Remote!);
        public Task<Merge> Draft(Job j, string title, string desc, CancellationToken ct)
        {
            Posts++;
            if (!NoRemoteAfterPostFailure || !Uncertain)
                Remote = new(1, j.Project.Id, j.Work!.Branch, j.Target,
                    WrongShaAfterPostFailure ? "different" : "head", "opened", true, null, "http://localhost/mr");
            if (Uncertain) throw new HttpRequestException();
            return Task.FromResult(Remote!);
        }
        public async Task<Checkout> Prepare(Job j, CancellationToken ct)
        {
            if (FinishPrepare != null) await FinishPrepare.Task;
            return new Checkout("repo", j.Key, Eligibility.Branch(7, j.Issue.Iid), j.Target, "base", "id");
        }
        public Task Check(Checkout w, CancellationToken ct) => Task.CompletedTask;
        public Task Restore(Checkout w, CancellationToken ct) { Restores++; return Task.CompletedTask; }
        public Task<Inspection> Inspect(Job j, CancellationToken ct) => Task.FromResult(new Inspection(20, null, Ignored));
        public Task Remove(Job j, string[] approved, CancellationToken ct) { Removals++; return Task.CompletedTask; }
        public async Task Discard(Job job, Func<Task> beforeRemove, Action beginRemoval, CancellationToken ct)
        {
            await beforeRemove();
            beginRemoval();
            Discards++;
            if (FailDiscard) throw new IOException("Git failed");
            if (FinishDiscard != null) await FinishDiscard.Task.WaitAsync(ct);
        }
        public Task<Review?> Snapshot(Job j, CancellationToken ct) => Task.FromResult(RulesTests.Job().Review);
        public EncodingNotice[] Notices = [];
        public Task<FileDiff> Diff(Job j, string file, CancellationToken ct, bool big5First = false,
            string? originalEncoding = null, string? modifiedEncoding = null) =>
            Task.FromResult(new FileDiff("before", "after", new("UTF-8"), new("UTF-8")));
        public Task<EncodingNotice[]> CheckEncodings(Job j, bool big5First, CancellationToken ct) => Task.FromResult(Notices);
        public Task Validate(Job j, CancellationToken ct) => Task.CompletedTask;
        public Task CheckTarget(Job j, string head, CancellationToken ct) => Task.CompletedTask;
        public Task Push(Job j, CancellationToken ct) { Pushes++; if (RevokeDuringPush) Revoked = j.Key; return Task.CompletedTask; }
        public Task Align(Job j, CancellationToken ct) => Task.CompletedTask;
        public Workflow Load(string path, Job j, RunSettings settings) => j.Selection == null
            ? new("test", []) : WorkflowLoader.Resolve(null, j, settings).Result;
        public Task Hook(string name, Checkout w, Workflow flow, CancellationToken ct, Action<string>? notice = null) =>
            name == "before_remove" && FailBeforeRemove ? throw new IOException("hook failed") :
            name == "after_run" && AfterRunFailure is { } state
                ? throw new CodexBlockedException(state, "after_run blocked") : Task.CompletedTask;
        public void Save(Job j) { if (!j.Automatic && j.Phase == Phase.Queued) Manual.Remove(j.Key); }
        public string[] ManualOnly() => [.. Manual];
        public void DeleteJob(string key) { Seed.RemoveAll(j => j.Key == key); Manual.Add(key); }
        public Job[] Jobs() => [.. Seed];
        public void Log(string k, Activity activity) { }
        public Activity[] Read(string k, int count) => [];
        public void Dispose() { }
    }
    sealed class Agent(Fake f) : IAgentSession, ICheckedCodexSession
    {
        public Action<CodexReadiness>? EnvironmentChecked { get; set; }
        public System.Text.Json.Nodes.JsonObject? ExecutionPolicy { get; set; }
        public async Task Run(string path, string? thread, string prompt, Action<AgentEvent> receive, Func<Request, CancellationToken, Task<Answer>> ask, CancellationToken ct)
        {
            f.Max = Math.Max(++f.Current, f.Max);
            try
            {
                if (f.OnConnect != null) EnvironmentChecked?.Invoke(f.OnConnect);
                f.Threads.Add(thread);
                receive(new("thread", thread ?? "new-thread"));
                foreach (var item in f.AgentEvents) receive(item);
                if (f.KeepRunning) await Task.Delay(Timeout.Infinite, ct);
                if (f.ExceedOnce)
                {
                    f.ExceedOnce = false;
                    throw new CodexBlockedException(CodexState.Exhausted, "額度已耗盡");
                }
                var answer = ask(new("id", "input", "question", [new("q", "choice", [])]), ct);
                if (f.MultipleRequests)
                {
                    var approval = ask(new("other", "mcp", "private", []), ct);
                    await Task.WhenAll(answer, approval);
                }
                else await answer;
                receive(new("message", "done"));
            }
            finally { f.Current--; }
        }
        public Task Steer(string text, CancellationToken ct) => Task.CompletedTask;
        public ValueTask DisposeAsync() => f.FailShutdown ? ValueTask.FromException(new IOException("still running")) : ValueTask.CompletedTask;
    }
    static void Answer(Engine e, string key) => e.Reply(key, "id", new(new() { { "q", "ok" } }));
    static async Task Until(Func<bool> condition)
    {
        using var end = new CancellationTokenSource(4000);
        while (!condition()) await Task.Delay(10, end.Token);
    }

    [Theory]
    [InlineData(true)]
    [InlineData(false)]
    public async Task DeleteStopsOneRunBeforeDiscardAndWaitsForManualStartAcrossSyncAndRestart(bool running)
    {
        const string key = "11:13";
        var f = new Fake { KeepRunning = running, MultipleRequests = true, FinishDiscard = new(TaskCreationOptions.RunContinuationsAsynchronously) };
        await using (var e = f.Create())
        {
            await e.Refresh();
            var job = e.Jobs[key];
            Assert.Equal(running ? Phase.Running : Phase.Waiting, job.Phase);
            var deleting = e.DeleteJob(key);
            try
            {
                await Until(() => f.Discards == 1);
                Assert.True(job.Deleting && e.Locked(key) && e.Critical);
                Assert.Null(e.Pending(key));
                Assert.Equal(1, f.Current);
                Assert.Throws<InvalidOperationException>(() => Answer(e, key));
                Assert.Throws<InvalidOperationException>(() => e.Enqueue(key, "", ""));
                await Assert.ThrowsAsync<InvalidOperationException>(() => e.DeleteJob(key));
                await e.Refresh();
                Assert.Same(job, e.Jobs[key]);
            }
            finally { f.FinishDiscard.SetResult(); }
            await deleting;
            Assert.False(e.Critical);
            Assert.True(e.Issues.ContainsKey(key));
            Assert.True(e.RequiresManualStart(key));
            Assert.False(e.RequiresManualStart("12:13"));
            Assert.True(e.Jobs.ContainsKey("12:13"));
            Assert.False(e.Jobs.ContainsKey(key));
            Assert.Throws<InvalidOperationException>(() => e.Enqueue(key, "", "", true));
            await e.Tick();
            await e.Refresh();
            Assert.False(e.Jobs.ContainsKey(key));
        }
        await using var next = f.Create();
        await next.Refresh();
        Assert.False(next.Jobs.ContainsKey(key));
        Assert.True(next.RequiresManualStart(key));
        await next.Stop("11:14");
        var fresh = next.Enqueue(key, "new", "release");
        Assert.False(next.RequiresManualStart(key));
        Assert.Empty(f.Manual);
        Assert.Null(f.Threads.Last());
        Assert.Equal("release", fresh.Target);
        Assert.Empty(fresh.History);
        Assert.Equal(1, f.Discards);
        Assert.Equal(0, f.Pushes + f.Posts);
    }

    [Fact]
    public async Task ChildAgentActivityPersistsAndReplays()
    {
        var root = Path.Combine(Path.GetTempPath(), "symphonyade-child-activity-" + Guid.NewGuid().ToString("N"));
        var f = new Fake { AgentEvents = [new("tool", "子 Agent · subAgentActivity · completed · 已完成")] };
        var config = f.Config with { Root = root, Projects = [new(11)] };
        const string text = "子 Agent · subAgentActivity · completed · 已完成";
        var live = new List<AgentEvent>();
        try
        {
            await using (var engine = new Engine(config, f, f, f, new Store(config, root), f,
                _ => new Agent(f), _ => false, f.Time))
            {
                engine.Event = (_, item) => { lock (live) live.Add(item); };
                await engine.Refresh();
                engine.Enqueue("11:13", "", "main");
                await Until(() => { lock (live) return live.Any(item => item.Kind == "tool" && item.Text == text); });
                await engine.Stop("11:13");
                Assert.Contains(engine.History("11:13"), item => item.Kind == "tool" && item.Text == text);
            }
            using var reopened = new Store(config, root);
            var replayed = Assert.Single(reopened.Read("11:13"), item => item.Kind == "tool" && item.Text == text);
            Assert.Equal("tool", replayed.Kind);
            Assert.Equal(text, replayed.Text);
        }
        finally { if (Directory.Exists(root)) Directory.Delete(root, true); }
    }

    [Fact]
    public async Task DeletePreservesCheckoutIfAgentShutdownFails()
    {
        var f = new Fake { FailShutdown = true };
        await using var e = f.Create();
        e.Configure(f.Config with { Projects = [new(11)] });
        await e.Refresh();
        var job = e.Enqueue("11:13", "", "");
        var ex = await Assert.ThrowsAsync<IOException>(() => e.DeleteJob(job.Key));
        Assert.Contains("無法確認 Codex 已停止", ex.Message);
        Assert.Equal(0, f.Discards);
        Assert.Same(job, e.Jobs[job.Key]);
        Assert.False(job.DeletePending || e.Critical);
    }

    [Fact]
    public async Task DeleteDuringPrepareWaitsForCheckoutAndNeverStartsAgent()
    {
        var f = new Fake { FinishPrepare = new(TaskCreationOptions.RunContinuationsAsynchronously) };
        await using var e = f.Create();
        e.Configure(f.Config with { Projects = [new(11)] });
        await e.Refresh();
        var job = e.Enqueue("11:13", "", "");
        Assert.Null(job.Work);
        var deletion = e.DeleteJob(job.Key);
        f.FinishPrepare.SetResult();
        await deletion;
        Assert.NotNull(job.Work);
        Assert.Empty(f.Sessions);
        Assert.Equal(1, f.Discards);
        Assert.Empty(e.Jobs);
    }

    [Theory]
    [InlineData(Phase.Queued)]
    [InlineData(Phase.Retry)]
    [InlineData(Phase.Paused)]
    [InlineData(Phase.Failed)]
    [InlineData(Phase.NoChanges)]
    [InlineData(Phase.Editing)]
    [InlineData(Phase.Ineligible)]
    public async Task DeleteUnpublishedJobWithoutRequiringCurrentEligibility(Phase phase)
    {
        var f = new Fake();
        await using var e = f.Create();
        var job = RulesTests.Job();
        job.Mr = null;
        job.Phase = phase;
        if (phase is Phase.Queued or Phase.Retry) job.Work = null;
        e.Jobs.Add(job.Key, job);
        await e.DeleteJob(job.Key);
        Assert.Empty(e.Jobs);
        Assert.Equal(job.Work == null ? 0 : 1, f.Discards);
        Assert.True(e.RequiresManualStart(job.Key));
    }

    [Fact]
    public async Task DeleteBlocksPublishedOrInUseAndKeepsReviewOnHookFailure()
    {
        var f = new Fake();
        await using var e = f.Create();
        var job = RulesTests.Job();
        e.Jobs.Add(job.Key, job);
        Task Delete() => e.DeleteJob(job.Key);
        job.Phase = Phase.Review;
        await Assert.ThrowsAsync<InvalidOperationException>(Delete);
        job.Mr = null;
        foreach (var phase in new[] { Phase.Published, Phase.Publishing, Phase.Merged, Phase.Uncertain })
        {
            job.Phase = phase;
            await Assert.ThrowsAsync<InvalidOperationException>(Delete);
        }
        job.Phase = Phase.Review;
        job.Pushed = true;
        await Assert.ThrowsAsync<InvalidOperationException>(Delete);
        job.Pushed = false;
        job.PostPending = true;
        await Assert.ThrowsAsync<InvalidOperationException>(Delete);
        job.PostPending = false;
        f.InUse = true;
        await Assert.ThrowsAsync<InvalidOperationException>(Delete);
        f.InUse = false;
        f.FailBeforeRemove = true;
        await Assert.ThrowsAsync<IOException>(Delete);
        Assert.False(job.DeletePending || job.Deleting || e.Locked(job.Key));
        Assert.Equal(Phase.Review, job.Phase);
        Assert.Equal(0, f.Discards);
        f.FailBeforeRemove = false;
        await Delete();
        Assert.Empty(e.Jobs);
    }

    [Fact]
    public async Task InterruptedDeleteOnlyAllowsRetryEvenAfterRecovery()
    {
        var f = new Fake { FailDiscard = true };
        var job = RulesTests.Job();
        job.Phase = Phase.Review;
        job.Mr = null;
        f.Seed.Add(job);
        await using (var e = f.Create())
        {
            await Assert.ThrowsAsync<IOException>(() => e.DeleteJob(job.Key));
            Assert.True(job.DeletePending);
            Assert.False(e.RequiresManualStart(job.Key));
        }
        await using var again = f.Create();
        await again.Refresh();
        Assert.Equal(Phase.Paused, job.Phase);
        Assert.Throws<InvalidOperationException>(() => again.Enqueue(job.Key, "", ""));
        await Assert.ThrowsAsync<InvalidOperationException>(() => again.Edit(job.Key));
        await Assert.ThrowsAsync<InvalidOperationException>(() => again.Remove(job.Key, false, []));
        f.FailDiscard = false;
        await again.DeleteJob(job.Key);
        Assert.DoesNotContain(job.Key, again.Jobs.Keys);
        Assert.True(again.RequiresManualStart(job.Key));
    }

    sealed class Runtime : ICodexEnvironmentService
    {
        public CodexReadiness Result = new(CodexState.Ready, "ok",
            new("chatgpt", "pro", null, null, "person", true), Usage: new([], true, null));
        public Func<RunSettings, CodexReadiness>? Read;
        public Task<CodexReadiness> Check(string cwd, RunSettings config, CancellationToken ct) => Task.FromResult(Read?.Invoke(config) ?? Result);
    }

    [Fact]
    public async Task IdentityChangeCancelsActiveTasksAndRequiresConfirmingTheSameNewIdentity()
    {
        var f = new Fake();
        var runtime = new Runtime();
        await using var e = f.Create(runtime);
        await e.CheckCodex();
        await e.Refresh();
        var job = e.Jobs["11:13"];
        Assert.Equal("new-thread", job.Thread);
        var work = job.Work;
        var previous = f.Owner;
        runtime.Result = runtime.Result with { Identity = new("chatgpt","enterprise",null,"Team","other",true) };
        await e.CheckCodex();
        await Until(() => job.Phase == Phase.Paused);
        Assert.Equal(CodexState.Changed, e.Codex!.State);
        Assert.Throws<InvalidOperationException>(() => e.Enqueue(job.Key, "next", ""));
        runtime.Result = runtime.Result with { Identity = runtime.Result.Identity! with { Fingerprint = "third" } };
        await e.CheckCodex(true);
        Assert.Equal(previous, f.Owner);
        await e.CheckCodex(true);
        Assert.Equal("third", f.Owner!.Fingerprint);
        Assert.NotEqual(previous!.Generation, f.Owner.Generation);
        Assert.Null(job.Thread);
        Assert.Same(work, job.Work);
        Assert.True(e.Codex!.CanRun);
    }

    [Fact]
    public async Task LastMomentSwitchIsCaughtOnTheActualTransport()
    {
        var runtime = new Runtime();
        var f = new Fake { OnConnect = runtime.Result with
            { Identity = new("chatgpt", "enterprise", null, "Work", "work", true) } };
        await using var e = f.Create(runtime);
        await e.CheckCodex();
        await e.Refresh();
        Assert.Equal(CodexState.Changed, e.Codex!.State);
        Assert.Empty(f.Threads);
        Assert.Equal(Phase.Paused, e.Jobs["11:13"].Phase);
    }

    [Fact]
    public async Task UnidentifiedWorkspaceCannotResumePreviouslyVerifiedThread()
    {
        var f = new Fake();
        var runtime = new Runtime();
        await using var e = f.Create(runtime);
        e.Configure(f.Config with { Projects = [new(11), new(12)] });
        await e.CheckCodex();
        await e.Refresh();
        var job = e.Enqueue("11:13", "", "");
        Answer(e, job.Key);
        await Until(() => job.Phase == Phase.Review);
        runtime.Result = runtime.Result with { Identity = runtime.Result.Identity! with { CanResume = false } };
        e.Enqueue(job.Key, "continue", "");
        Assert.Equal(2, f.Threads.Count);
        Assert.Null(f.Threads[1]);
    }

    [Fact]
    public async Task UpgradeClearsOnlyUnattributedThreadsAndKeepsReview()
    {
        var f = new Fake { Owner = new("person", Guid.NewGuid()) };
        var job = RulesTests.Job();
        var review = job.Review;
        job.Thread = "old-private";
        f.Seed.Add(job);
        await using var first = f.Create(new Runtime());
        Assert.Null(job.Thread);
        Assert.Same(review, job.Review);
        job.ThreadGeneration = f.Owner.Generation;
        job.Thread = "verified";
        await using var second = f.Create(new Runtime());
        Assert.Equal("verified", job.Thread);
    }

    [Theory]
    [InlineData(CodexState.LoginRequired)]
    [InlineData(CodexState.PolicyBlocked)]
    [InlineData(CodexState.Unavailable)]
    public async Task BlockedCodexStillSyncsGitLabAndRecovers(CodexState state)
    {
        var f = new Fake();
        var runtime = new Runtime { Result = new(state, "blocked") };
        await using var e = f.Create(runtime);
        await e.CheckCodex();
        await e.Refresh();
        Assert.True(e.Fresh);
        Assert.Equal(4, e.Issues.Count);
        Assert.Empty(f.Sessions);
        Assert.Throws<InvalidOperationException>(() => e.Enqueue("11:13", "", ""));
        runtime.Result = new Runtime().Result;
        await e.CheckCodex();
        Assert.NotEmpty(f.Sessions);
    }

    [Fact]
    public async Task QuotaGateWaitsForExplicitRecoveryAndRetainsQueue()
    {
        var f = new Fake { ExceedOnce = true };
        var runtime = new Runtime();
        await using var e = f.Create(runtime);
        await e.CheckCodex();
        await e.Refresh();
        Assert.Equal(CodexState.Exhausted, e.Codex!.State);
        Assert.Single(f.Sessions);
        Assert.Equal(Phase.Queued, e.Jobs["11:13"].Phase);
        Assert.Equal(Now.AddMinutes(5), e.RecheckAt);
        var original = runtime.Result;
        runtime.Result = original with { Usage = null };
        f.Time.Now = Now.AddMinutes(5);
        await e.Tick();
        Assert.Single(f.Sessions);
        Assert.Equal(CodexState.Exhausted, e.Codex!.State);
        Assert.Equal(Now.AddMinutes(10), e.RecheckAt);
        runtime.Result = original;
        f.Time.Now = Now.AddMinutes(10);
        await e.Tick();
        Assert.Null(e.RecheckAt);
        Assert.Equal(Phase.Waiting, e.Jobs["11:13"].Phase);
        Assert.Equal("new-thread", f.Threads[1]);
    }

    [Fact]
    public async Task PostRunFailureNeitherMasksQuotaNorReplaysSuccessfulWork()
    {
        var f = new Fake { ExceedOnce = true, AfterRunFailure = CodexState.PolicyBlocked };
        var runtime = new Runtime();
        await using var engine = f.Create(runtime);
        engine.Configure(f.Config with { Projects = [new(11), new(12)] });
        await engine.CheckCodex();
        await engine.Refresh();
        var job = engine.Enqueue("11:13", "change", "");
        Assert.Equal(Phase.Queued, job.Phase);
        Assert.Equal(CodexState.Exhausted, engine.Codex!.State);
        f.AfterRunFailure = CodexState.Exhausted;
        await engine.CheckCodex();
        Answer(engine, job.Key);
        await Until(() => job.Phase == Phase.Paused);
        await engine.CheckCodex();
        Assert.Equal(2, f.Sessions.Count);
        Assert.Equal(Phase.Paused, job.Phase);
    }

    [Fact]
    public async Task OnlyProjectsUsingTheExhaustedModelWaitForRecovery()
    {
        var f = new Fake();
        var runtime = new Runtime();
        bool exhausted = true;
        runtime.Read = settings =>
        {
            var report = runtime.Result with { Effective = settings.Effective(), InheritedModel = "model-x" };
            return exhausted && report.Model == "model-x" ? report with
            {
                State = CodexState.Exhausted,
                Usage = new([], false, Now.AddMinutes(1), LimitedModel: "model-x")
            } : report;
        };
        await using var engine = f.Create(runtime);
        engine.Configure(f.Config with { Projects = [new(11, true), new(12, true, Custom: new("model='model-y'"))] });
        await engine.CheckCodex();
        await engine.Refresh();
        Assert.Equal("model-y", Assert.Single(f.Sessions).Effective()["model"]!.ToString());
        Assert.Equal(Phase.Waiting, engine.Jobs["12:13"].Phase);
        Assert.Throws<InvalidOperationException>(() => engine.Enqueue("11:13", "", ""));
        exhausted = false;
        f.Time.Now = Now.AddMinutes(1);
        await engine.Tick();
        Assert.Null(engine.RecheckAt);
        Assert.Equal(Phase.Waiting, engine.Jobs["11:13"].Phase);
    }

    [Fact]
    public async Task ReportedResetWakesDispatchButDoesNotCancelGitLabPolling()
    {
        var f = new Fake();
        var runtime = new Runtime();
        var original = runtime.Result;
        runtime.Result = original with { State = CodexState.Exhausted, Usage = new([], false, Now.AddMinutes(2)) };
        await using var e = f.Create(runtime);
        await e.CheckCodex();
        await e.Refresh();
        Assert.Equal(Now.AddMinutes(2), e.RecheckAt);
        runtime.Result = original;
        f.Time.Now = Now.AddMinutes(1);
        await e.Tick();
        Assert.Empty(f.Sessions);
        Assert.Equal(f.Time.Now, e.Poll.Last);
        f.Time.Now = Now.AddMinutes(2);
        await e.Tick();
        Assert.NotEmpty(f.Sessions);
    }

    [Fact]
    public async Task RoutesUseVerifiedLabelsForBothDispatchPathsAndIsolateProjects()
    {
        var f = new Fake { VerifiedLabel = "bug" };
        f.Library = f.Library.WithRoutes(new(11, null, [new("bug", "workflow-fix-bug", ["skill-fix-bug"])]))
            .WithRoutes(new(12, new("", "workflow-verify-tests", ["skill-verify-tests"]), []));
        await using var engine = f.Create();
        engine.Configure(f.Config with { Projects = [new(11, true), new(12)] });
        await engine.Refresh();
        var manual = engine.Enqueue("12:13", "", "");
        Assert.DoesNotContain("bug", engine.Issues[manual.Key].Labels);
        Assert.Equal("fix-bug", Assert.Single(f.Sessions[0].Skills).Name);
        Assert.Equal("verify-tests", Assert.Single(f.Sessions[1].Skills).Name);
        f.Library = TemplateLibrary.Empty;
        Assert.Equal("workflow-fix-bug", engine.Jobs["11:13"].Selection?.Id);
        Answer(engine, manual.Key);
        await Until(() => manual.Phase == Phase.Review);
        engine.Enqueue(manual.Key, "", "");
        Assert.Null(manual.Selection);
        Assert.Empty(f.Sessions.Last().Skills);
    }

    [Fact]
    public async Task ManualAndAutomaticDispatchUseTheSavedProjectSettings()
    {
        var f = new Fake();
        await using var e = f.Create();
        var local = new Overrides("web_search='cached'");
        e.Configure(f.Config with
        {
            Custom = new(RunSettings.Development),
            Projects = [new(11, true, Custom: local), new(12, Custom: local)]
        });
        await e.Refresh();
        Assert.True(e.Jobs["11:13"].Automatic);
        Assert.Single(f.Sessions);
        var manual = e.Enqueue("12:13", "", "");
        Assert.False(manual.Automatic);
        Assert.Equal(2, f.Sessions.Count);
        Assert.Equal(f.Sessions[0], f.Sessions[1]);
        var settings = f.Sessions[0].Effective();
        Assert.Equal("cached", settings["web_search"]!.ToString());
        Assert.True(settings["sandbox_workspace_write"]!["network_access"]!.GetValue<bool>());
        e.Configure(f.Config);
        Answer(e, "11:13");
        await Until(() => e.Jobs["11:13"].Phase == Phase.Review);
        await e.Tick();
        Assert.Equal("disabled", f.Sessions[2].Effective()["web_search"]!.ToString());
    }

    [Fact]
    public async Task ConcurrentApprovalsKeepTheirOrderAndDiscardStaleReplies()
    {
        var f = new Fake { MultipleRequests = true };
        await using var e = f.Create();
        await e.Refresh();
        const string key = "11:13";
        Assert.Equal("id", e.Pending(key)!.Id);
        Assert.Throws<InvalidOperationException>(() => e.Reply(key, "other", new(new(), true)));
        Answer(e, key);
        await Until(() => e.Pending(key)?.Id == "other");
        Assert.Equal(Phase.Waiting, e.Jobs[key].Phase);
        Assert.Throws<InvalidOperationException>(() => Answer(e, key));
        e.Reply(key, "other", new(new(), false));
        await Until(() => e.Jobs[key].Phase == Phase.Review);
        Assert.Null(e.Pending(key));
        await e.Stop("12:13");
        Assert.Null(e.Pending("12:13"));
        Assert.Equal(Phase.Paused, e.Jobs["12:13"].Phase);
    }

    [Fact]
    public async Task SameIidAcrossProjectsWaitsIndependentlyAndLosingAssignmentStopsOnlyOne()
    {
        var f = new Fake();
        await using var e = f.Create();
        await e.Refresh();
        Assert.Equal(2, f.Max);
        Assert.NotNull(e.Pending("11:13"));
        Assert.NotNull(e.Pending("12:13"));
        Assert.Equal(Phase.Queued, e.Jobs["12:14"].Phase);
        Answer(e, "11:13");
        await Until(() => e.Jobs["11:13"].Phase == Phase.Review);
        f.Revoked = "12:13";
        await e.Refresh();
        await Until(() => e.Jobs["12:13"].Phase == Phase.Ineligible);
        Assert.False(e.Eligible("12:13"));
        Assert.Equal(0, f.Pushes);
        Assert.Equal(0, f.Removals);
        await e.Tick();
        Assert.NotNull(e.Pending("12:14"));
    }

    [Fact]
    public async Task DisqualifiedEditingCanSaveLocallyButCannotStartAnotherRun()
    {
        var f = new Fake();
        var job = RulesTests.Job();
        job.Mr = null;
        job.Review = null;
        job.Phase = Phase.Paused;
        f.Seed.Add(job);
        await using var e = f.Create();
        await e.Refresh();
        await e.Edit(job.Key);
        Assert.True(e.CanEdit(job.Key));

        f.Revoked = job.Key;
        await e.Refresh();

        Assert.Equal(Phase.Ineligible, job.Phase);
        Assert.False(e.Eligible(job.Key));
        Assert.False(e.CanEdit(job.Key));
        Assert.True(e.CanSaveLocal(job.Key));
        Assert.Throws<InvalidOperationException>(() => e.Enqueue(job.Key, "again", "main"));
        await Assert.ThrowsAsync<InvalidOperationException>(() => e.Edit(job.Key));
        await Assert.ThrowsAsync<InvalidOperationException>(() => e.Publish(job.Key, "", "", ""));
        Assert.Equal(0, f.Posts);

        f.Offline = true;
        await e.Refresh();
        Assert.False(e.Fresh);
        Assert.True(e.CanSaveLocal(job.Key));
    }

    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public async Task PublishRequiresCurrentDiffAndStopsAfterRevocation(bool revoke)
    {
        var f = new Fake { RevokeDuringPush = revoke };
        await using var e = f.Create();
        await e.Refresh();
        Answer(e, "11:13");
        await Until(() => e.Jobs["11:13"].Phase == Phase.Review);
        await Assert.ThrowsAsync<InvalidOperationException>(() => e.Preview("11:13"));
        await e.Diff("11:13", "test.cs");
        string token = (await e.Preview("11:13")).Approval;
        Assert.Equal(0, f.Pushes);
        Task Publish() => e.Publish("11:13", token, "title", "body");
        if (revoke) await Assert.ThrowsAsync<AccessLostException>(Publish);
        else await Publish();
        await Assert.ThrowsAsync<InvalidOperationException>(Publish);
        Assert.Equal(1, f.Pushes);
        Assert.Equal(revoke ? 0 : 1, f.Posts);
    }
    [Fact]
    public async Task EncodingConfirmationIsRequiredAndBoundToOnePreviewAndPreference()
    {
        var f = new Fake { Notices = [new("資料.sql", "Big5 → UTF-8")] };
        await using var e = f.Create();
        await e.Refresh();
        const string key = "11:13";
        Answer(e, key);
        await Until(() => e.Jobs[key].Phase == Phase.Review);
        await e.Diff(key, "test.cs");
        var first = await e.Preview(key);
        Assert.True(first.RequiresConfirmation);
        await Assert.ThrowsAsync<InvalidOperationException>(() => e.Publish(key, first.Approval, "title", ""));
        var second = await e.Preview(key);
        await Assert.ThrowsAsync<InvalidOperationException>(() => e.Publish(key, first.Approval, "title", "", true));
        e.Configure(f.Config with { Projects = [new(11, true, Big5First: true), new(12, true)] });
        await Assert.ThrowsAsync<InvalidOperationException>(() => e.Publish(key, second.Approval, "title", "", true));
        await Assert.ThrowsAsync<InvalidOperationException>(() => e.Preview(key));
        Assert.Equal(0, f.Pushes);
        await e.Diff(key, "test.cs");
        var third = await e.Preview(key);
        await e.Publish(key, third.Approval, "title", "", true);
        Assert.Equal(1, f.Pushes);
        await Assert.ThrowsAsync<InvalidOperationException>(() => e.Publish(key, third.Approval, "title", "", true));
    }

    [Fact]
    public async Task PublishAfterResponseLossFindsCreatedMrAndCompletes()
    {
        var f = new Fake { Uncertain = true };
        var job = RulesTests.Job(); job.Mr = null; job.Phase = Phase.Review;
        var publisher = new Publisher(f.Config, f, f, f, f.Time);
        await publisher.Publish(job, "title", "", default);
        Assert.Equal(1, f.Posts);
        Assert.Equal(Phase.Published, job.Phase);
        Assert.False(job.PostPending);
        Assert.Equal(f.Remote, job.Mr);
    }
    [Fact]
    public async Task PublishAfterResponseLossWithoutCreatedMrRemainsPendingForReconciliation()
    {
        var f = new Fake { Uncertain = true, NoRemoteAfterPostFailure = true };
        var job = RulesTests.Job(); job.Mr = null; job.Phase = Phase.Review;
        var publisher = new Publisher(f.Config, f, f, f, f.Time);
        var error = await Assert.ThrowsAsync<InvalidOperationException>(() => publisher.Publish(job, "title", "", default));
        Assert.Contains("仍待核對", error.Message);
        Assert.Equal(1, f.Posts);
        Assert.Equal(Phase.Uncertain, job.Phase);
        Assert.True(job.PostPending);
        Assert.Null(job.Mr);
        f.Remote = new(1, job.Project.Id, job.Work!.Branch, job.Target, job.Review!.Sha,
            "opened", true, null, "http://localhost/mr");
        await publisher.Reconcile(job, default);
        Assert.Equal(Phase.Published, job.Phase);
        Assert.Equal(1, f.Posts);
    }
    [Fact]
    public async Task PublishAfterResponseLossWithMismatchedMrRemainsUncertain()
    {
        var f = new Fake { Uncertain = true, WrongShaAfterPostFailure = true };
        var job = RulesTests.Job(); job.Mr = null; job.Phase = Phase.Review;
        var publisher = new Publisher(f.Config, f, f, f, f.Time);
        await Assert.ThrowsAsync<InvalidOperationException>(() => publisher.Publish(job, "title", "", default));
        Assert.Equal(1, f.Posts);
        Assert.Equal(Phase.Uncertain, job.Phase);
        Assert.True(job.PostPending);
        Assert.Null(job.Mr);
    }
    [Fact]
    public async Task PublishAfterResponseLossWithMultipleRelatedMrsRemainsUncertain()
    {
        var f = new Fake { Uncertain = true, DuplicateRelated = true };
        var job = RulesTests.Job(); job.Mr = null; job.Phase = Phase.Review;
        var publisher = new Publisher(f.Config, f, f, f, f.Time);
        await Assert.ThrowsAsync<InvalidOperationException>(() => publisher.Publish(job, "title", "", default));
        Assert.Equal(1, f.Posts);
        Assert.Equal(Phase.Uncertain, job.Phase);
        Assert.True(job.PostPending);
        Assert.Null(job.Mr);
    }
    [Fact]
    public async Task PublishAfterResponseLossWhenLookupFailsRemainsUncertain()
    {
        var f = new Fake { Uncertain = true, Offline = true };
        var job = RulesTests.Job(); job.Mr = null; job.Phase = Phase.Review;
        var publisher = new Publisher(f.Config, f, f, f, f.Time);
        await Assert.ThrowsAsync<InvalidOperationException>(() => publisher.Publish(job, "title", "", default));
        Assert.Equal(1, f.Posts);
        Assert.Equal(Phase.Uncertain, job.Phase);
        Assert.True(job.PostPending);
        Assert.Null(job.Mr);
    }
    [Fact]
    public async Task CleanupRequiresFreshMrEvenWhenIssueHasDisappeared()
    {
        var job = RulesTests.Job();
        var f = new Fake { Remote = job.Mr, Revoked = job.Key };
        f.Seed.Add(job);
        await using var e = f.Create();
        f.Time.Now = Now.AddDays(6); await e.Refresh();
        Assert.Equal(0, f.Removals);
        f.Time.Now = Now.AddDays(7);
        f.Ignored = [".env"]; await e.Refresh();
        Assert.Equal(0, f.Removals);
        f.Ignored = []; f.Offline = true; await e.Refresh();
        Assert.Equal(0, f.Removals);
        f.Time.Now = f.Time.Now.AddHours(1); f.Offline = false;
        await e.Refresh();
        Assert.Equal(1, f.Removals);
        Assert.NotNull(job.CleanedAt);
        await e.Restore(job.Key);
        Assert.Equal(1, f.Restores);
        Assert.Null(job.CleanedAt);
        await e.Refresh();
        Assert.Equal(1, f.Removals);
    }
}
