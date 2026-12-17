using System.Net;
using System.Text;
using System.Text.Json;
namespace SymphonyADE.Tests;

internal sealed class Clock(DateTimeOffset start) : TimeProvider
{
    public DateTimeOffset Now = start;
    public override DateTimeOffset GetUtcNow() => Now;
}

public class RulesTests
{
    static readonly DateTimeOffset Now = new(2026, 12, 1, 12, 0, 0, TimeSpan.Zero);
    static readonly Issue Issue = new(11, 13, "設定", "", "opened", [7], [Eligibility.Label], "", Now);
    static readonly Project Project = new(11, 4, "group/project", "main", "https://localhost/group/project.git");
    static readonly Settings Config = new(@"C:\Temp\fixture", new("https://localhost"), new(7, "user", "User", "u@example.org"),
        new(4, "group"), [new(11)]);
    [Theory]
    [InlineData("opened", 7, "symphony:ready", true)]
    [InlineData("closed", 7, "symphony:ready", false)]
    [InlineData("opened", 8, "symphony:ready", false)]
    [InlineData("opened", 7, "Symphony:ready", false)]
    [InlineData("opened", 7, "symphony-ready", false)]
    [InlineData("opened", 7, "", false)]
    public void AllThreeConditionsRequired(string state, long id, string label, bool expected)
    {
        var issue = Issue with { State = state, Assignees = [id], Labels = ["bug", label] };
        Assert.Equal(expected, Eligibility.Accept(issue, 7, 11));
        Assert.False(Eligibility.Accept(issue, 7, 12));
        Assert.False(Eligibility.Accept(issue with { Assignees = [] }, 7, 11));
    }
    public static Job Job()
    {
        var job = new Job(Issue, Project, "main")
        {
            Work = new("repo", "path", "symphony/7/13", "main", "base", "instance"),
            Review = new("head", "tree", "base", [new("test.cs", "M")], "review"),
            Phase = Phase.Merged,
            Mr = new(15, 11, "symphony/7/13", "main", "head", "merged", false, Now, "url")
        };
        return job;
    }
    [Fact]
    public void MergedAtIsTheOnlyAutomaticRetentionClock()
    {
        var j = Job();
        var due = Now.AddDays(7);
        Assert.Equal(due, CleanupPolicy.Due(j, 7));
        Assert.NotNull(CleanupPolicy.Block(j, Config, due.AddTicks(-1), true, false));
        Assert.Null(CleanupPolicy.Block(j, Config, due, true, false));
        Assert.Null(CleanupPolicy.Block(j, Config with { RetentionDays = 0 }, Now, true, false));
        Assert.NotNull(CleanupPolicy.Block(j, Config with { AutoClean = false }, due, true, false));
        Assert.NotNull(CleanupPolicy.Block(j, Config, due, true, true));
        j.Mr = j.Mr! with { Sha = "different" };
        Assert.Null(CleanupPolicy.Due(j, 0));
        j.Mr = j.Mr with { Sha = "head", State = "closed" };
        Assert.NotNull(CleanupPolicy.Block(j, Config, due, true, false));
        j.Mr = null;
        j.Issue = Issue with { State = "closed" };
        Assert.NotNull(CleanupPolicy.Block(j, Config, due, true, false));
    }
    [Theory]
    [InlineData(Phase.Editing)]
    [InlineData(Phase.Waiting)]
    [InlineData(Phase.Running)]
    [InlineData(Phase.Publishing)]
    [InlineData(Phase.Uncertain)]
    [InlineData(Phase.Review)]
    public void NeverRemoveInUseWork(Phase phase)
    {
        var j = Job(); j.Phase = phase;
        Assert.NotNull(CleanupPolicy.Block(j, Config, Now.AddYears(1), false, false));
    }
    [Fact]
    public async Task PollChangesWithoutRestartNeverOverlapsAndHonorsThrottling()
    {
        var time = new Clock(Now);
        var gate = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        int count = 0;
        var poll = new Polling(time, async ct =>
        {
            if (++count == 2) throw new ServiceException("rate", 429, TimeSpan.FromMinutes(4));
            await gate.Task;
        });
        poll.Configure(30, true);
        Assert.Equal(Now.AddSeconds(30), poll.Next);
        var first = poll.Refresh(default);
        await poll.Refresh(default);
        Assert.Equal(1, count);
        poll.Configure(8, true);
        gate.SetResult();
        await first;
        Assert.Equal(Now.AddSeconds(8), poll.Next);
        await Assert.ThrowsAsync<ServiceException>(() => poll.Refresh(default));
        poll.Configure(12, true);
        Assert.Equal(Now.AddMinutes(4), poll.Next);
        await Assert.ThrowsAsync<InvalidOperationException>(() => poll.Refresh(default));
        time.Now = Now.AddMinutes(4);
        await poll.Refresh(default);
        Assert.Equal(time.Now, poll.Last);
        poll.Configure(20, false);
        Assert.Null(poll.Next);
        Assert.Throws<ArgumentOutOfRangeException>(() => poll.Configure(0, true));
    }
    [Fact]
    public void SQLiteDeletionForgetsOnlyOneJobAndRetainsManualStartAcrossReopen()
    {
        var root = Directory.CreateTempSubdirectory("ade-delete-").FullName;
        var settings = Config with { Root = root };
        var job = Job();
        job.Mr = null;
        job.Phase = Phase.Paused;
        job.DeletePending = true;
        job.Thread = "old";
        var other = new Job(job.Issue with { ProjectId = 12 }, job.Project with { Id = 12 }, "main");
        try
        {
            using (var store = new Store(settings, root))
            {
                store.Save(job);
                store.Save(other);
                store.Log(job.Key, new(Now, "message", "discard"));
                store.Log(other.Key, new(Now, "message", "keep"));
            }
            using (var store = new Store(settings, root))
            {
                Assert.True(store.Jobs().Single(j => j.Key == job.Key).DeletePending);
                store.DeleteJob(job.Key);
            }
            using (var store = new Store(settings, root))
            {
                Assert.Equal(other.Key, Assert.Single(store.Jobs()).Key);
                Assert.Empty(store.Read(job.Key));
                Assert.Equal("keep", Assert.Single(store.Read(other.Key)).Text);
                Assert.Equal(job.Key, Assert.Single(store.ManualOnly()));
                store.Save(new(job.Issue, job.Project, "release"));
            }
            using var reopened = new Store(settings, root);
            Assert.Empty(reopened.ManualOnly());
            var fresh = reopened.Jobs().Single(j => j.Key == job.Key);
            Assert.Null(fresh.Thread);
            Assert.Null(fresh.Review);
            Assert.Equal("release", fresh.Target);
        }
        finally
        {
            if (Paths.Same(Path.GetDirectoryName(root)!, Path.GetTempPath()) && Path.GetFileName(root).StartsWith("ade-delete-"))
                Directory.Delete(root, true);
        }
    }
    [Fact]
    public void SQLiteRecoveryAndWorkflowReload()
    {
        string root = Directory.CreateDirectory(Path.Combine(Path.GetTempPath(), "ade-state-" + Guid.NewGuid().ToString("N"))).FullName;
        var settings = Config with { Root = root };
        var loader = new WorkflowLoader(() => "");
        var job = Job();
        try
        {
            using (var store = new Store(settings, root))
            {
                Assert.Null(store.ReadOwner());
                store.SaveOwner(new("fixture-account-identity", Guid.NewGuid()));
                Assert.Throws<IOException>(() => new Store(settings, root));
                job.Phase = Phase.Publishing; job.PostPending = true;
                store.Save(job);
                store.Log(job.Key, new(Now, "event", "測試"));
            }
            var database = Assert.Single(Directory.GetFiles(root, "state.db", SearchOption.AllDirectories));
            Assert.DoesNotContain("fixture-account-identity", System.Text.Encoding.UTF8.GetString(File.ReadAllBytes(database)));
            using var again = new Store(settings, root);
            Assert.Equal("fixture-account-identity", again.ReadOwner()!.Fingerprint);
            var restored = Assert.Single(again.Jobs());
            restored.Recover();
            Assert.Equal(Phase.Uncertain, restored.Phase);
            Assert.Equal("測試", Assert.Single(again.Read(job.Key)).Text);
            Assert.Contains("工作目錄", loader.Load(root, restored).Prompt);
            string path = Path.Combine(root, "WORKFLOW.md");
            File.WriteAllText(path, "---\nhooks:\n  timeout_ms: 2000\n  after_run: echo done\nagent:\n  max_turns: 4\n---\nTask {{ issue.iid }}");
            var flow = loader.Load(root, restored);
            Assert.Contains("Task 13", flow.Prompt);
            Assert.Equal(4, flow.Turns);
            Assert.Equal(2000, flow.TimeoutMs);
            Assert.Equal("echo done", flow.Hooks["after_run"]);
            File.WriteAllText(path, "{{ typo }}");
            Assert.ThrowsAny<Exception>(() => loader.Load(root, restored));
            Assert.Throws<IOException>(() => Paths.Inside(root, @"..\outside"));
        }
        finally
        {
            if (Paths.Same(Path.GetDirectoryName(root)!, Path.GetTempPath()) && Path.GetFileName(root).StartsWith("ade-state-"))
                Directory.Delete(root, true);
        }
    }
    sealed class Handler(Func<HttpRequestMessage, HttpResponseMessage> callback) : HttpMessageHandler
    {
        protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken ct) => Task.FromResult(callback(request));
    }
    [Fact]
    public async Task LabelsReadAllProjectAndGroupPagesAndPreserveExactNames()
    {
        int page = 0;
        using var client = new GitLabClient(new("https://localhost/gitlab"), "fixture", new Handler(req =>
        {
            Assert.Equal(HttpMethod.Get, req.Method);
            Assert.Equal("/gitlab/api/v4/projects/11/labels", req.RequestUri!.AbsolutePath);
            Assert.Contains("include_ancestor_groups=true", req.RequestUri.Query);
            Assert.EndsWith($"per_page=100&page={++page}", req.RequestUri.Query);
            var body = page switch
            {
                1 => """[{"name":"ERP 修正"},{"name":"bug"},{"name":"已封存","archived":true}]""",
                2 => """[{"name":"Bug"},{"name":"bug"},{"name":"類型::訂單","is_project_label":false},{"name":"   "}]""",
                _ => throw new InvalidOperationException()
            };
            var response = new HttpResponseMessage(HttpStatusCode.OK) { Content = new StringContent(body, Encoding.UTF8, "application/json") };
            response.Headers.Add("X-Next-Page", page == 1 ? "2" : "");
            return response;
        }));
        Assert.Equal(new[] { "Bug", "ERP 修正", "bug", "類型::訂單" }, await client.Labels(11, default));
        Assert.Equal(2, page);
    }

    [Fact]
    public async Task LabelsRejectInvalidProjectsAndDoNotTreatPermissionFailuresAsEmptyLists()
    {
        int requests = 0;
        using var client = new GitLabClient(new("https://localhost"), "fixture", new Handler(_ =>
        {
            requests++;
            return new HttpResponseMessage(HttpStatusCode.Forbidden);
        }));
        await Assert.ThrowsAsync<ArgumentOutOfRangeException>(() => client.Labels(0, default));
        var error = await Assert.ThrowsAsync<ServiceException>(() => client.Labels(11, default));
        Assert.Equal(403, error.Status);
        Assert.Equal(1, requests);
    }

    [Theory]
    [InlineData(1000)]
    [InlineData(10000)]
    public async Task AllPagesAndAssigneeAreCheckedEvenIfServerSendsOutOfScopeIssues(int count)
    {
        int pages = 0;
        using var client = new GitLabClient(new("https://localhost/gitlab"), "fixture", new Handler(req =>
        {
            Assert.Equal("/gitlab/api/v4/projects/11/issues", req.RequestUri!.AbsolutePath);
            Assert.Contains("assignee_id=7", req.RequestUri.Query);
            Assert.Contains("labels=symphony%3Aready", req.RequestUri.Query);
            Assert.DoesNotContain("fixture", req.RequestUri.Query);
            var items = Enumerable.Range(pages * 100 + 1, 100).Select(i => new { project_id = 11, iid = i, title = "Issue", state = "opened", labels = new[] { Eligibility.Label }, assignees = new[] { new { id = i % 10 == 0 ? 8 : 7 } } });
            var r = new HttpResponseMessage(HttpStatusCode.OK) { Content = new StringContent(JsonSerializer.Serialize(items), Encoding.UTF8, "application/json") };
            pages++;
            r.Headers.Add("X-Next-Page", pages * 100 < count ? (pages + 1).ToString() : "");
            return r;
        }));
        var result = await client.Issues(Project, 7, default);
        Assert.Equal(count / 100, pages);
        Assert.Equal(count * 9 / 10, result.Length);
        Assert.All(result, i => Assert.True(Eligibility.Accept(i, 7, 11)));
    }
}
