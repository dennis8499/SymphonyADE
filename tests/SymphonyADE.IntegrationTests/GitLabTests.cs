using System.Net.Http.Json;
using System.Text.Json.Nodes;
namespace SymphonyADE.Tests;

public sealed class GitLabFactAttribute : FactAttribute
{
    public GitLabFactAttribute()
    {
        if (string.IsNullOrEmpty(Environment.GetEnvironmentVariable("ADE_LOCAL_FIXTURE")))
            Skip = "請透過 scripts/test-gitlab.ps1 啟動拋棄式 GitLab。";
    }
}
public class GitLabTests
{
    sealed class FixtureAgent(RunSettings settings) : IAgentSession
    {
        public async Task Run(string cwd, string? thread, string prompt, Action<AgentEvent> receive,
            Func<Request, CancellationToken, Task<Answer>> ask, CancellationToken ct)
        {
            Assert.Contains("ready", prompt);
            Assert.Contains("驗收錯誤修復", prompt);
            Assert.Contains("$fix-bug", prompt);
            Assert.Contains("$erp-regression", prompt);
            Assert.Equal(new[] { "fix-bug", "verify-tests", "erp-regression" }, settings.Skills.Select(s => s.Name));
            Assert.Contains("驗證單據金額", settings.Skills[2].Markdown);
            Assert.False(File.Exists(Path.Combine(cwd, "WORKFLOW.md")));
            Assert.False(Directory.Exists(Path.Combine(cwd, ".agents")));
            Assert.Contains("保留原編碼", prompt);
            var readme = Path.Combine(cwd, "README.md");
            var original = await File.ReadAllBytesAsync(readme, ct);
            var text = TextFileCodec.Decode(original);
            await File.WriteAllTextAsync(readme, text.Text + "\n測試編碼", new System.Text.UTF8Encoding(!text.Format.Bom), ct);
            await File.WriteAllTextAsync(Path.Combine(cwd, "fixture.txt"), "reviewed", ct);
            receive(new("message", "Tested locally"));
        }
        public Task Steer(string text, CancellationToken ct) => throw new NotSupportedException();
        public ValueTask DisposeAsync() => ValueTask.CompletedTask;
    }
    [GitLabFact]
    public async Task DeveloperPublishesExactlyOneReviewedDraft()
    {
        var url = Environment.GetEnvironmentVariable("ADE_LOCAL_FIXTURE")!;
        Assert.True(new Uri(url).IsLoopback);
        using var admin = new HttpClient { BaseAddress = new(url + "/api/v4/") };
        admin.DefaultRequestHeaders.Add("PRIVATE-TOKEN", Environment.GetEnvironmentVariable("ADE_LOCAL_TOKEN"));
        async Task<JsonNode> Post(string path, object value)
        {
            using var r = await admin.PostAsJsonAsync(path, value);
            if (!r.IsSuccessStatusCode) throw new InvalidOperationException($"Fixture {path} {r.StatusCode}. " + (await r.Content.ReadFromJsonAsync<JsonNode>())?["message"]);
            return (await r.Content.ReadFromJsonAsync<JsonNode>())!;
        }
        async Task<long> Create(string path, object value) => (await Post(path, value))["id"]!.GetValue<long>();
        string name = "ade" + Guid.NewGuid().ToString("N")[..8];
        long user = await Create("users", new { username = name, name, email = name + "@example.org", skip_confirmation = true, password = "Fixture!" + Guid.NewGuid() });
        string token = (await Post($"users/{user}/personal_access_tokens", new { name = "test", scopes = new[] { "api" }, expires_at = DateTime.UtcNow.AddDays(2).ToString("yyyy-MM-dd") }))["token"]!.ToString();
        long group = await Create("groups", new { name, path = name + "-group", visibility = "private" });
        await Post($"groups/{group}/members", new { user_id = user, access_level = 30 });
        long sub = await Create("groups", new { name = "sub", path = "sub", parent_id = group });
        var project = await Create("projects", new { name = "app", namespace_id = group, initialize_with_readme = true });
        await Post("projects", new { name = "nested", namespace_id = sub, initialize_with_readme = true });
        const string issueLabel = "ERP 修正";
        await Post($"projects/{project}/labels", new { name = issueLabel, color = "#1a75ff" });
        await Post($"groups/{group}/labels", new { name = "尚未使用的群組標籤", color = "#008000" });
        await Post($"projects/{project}/issues", new { title = "other", labels = Eligibility.Label });
        await Post($"projects/{project}/issues", new { title = "missing", assignee_ids = new[] { user } });
        await Post($"projects/{project}/issues", new { title = "ready", assignee_ids = new[] { user }, labels = Eligibility.Label + "," + issueLabel });
        using var api = new GitLabClient(new(url), token);
        var me = await api.Authenticate(default);
        Assert.Equal(user, me.Id);
        var groupInfo = Assert.Single(await api.Groups(default), g => g.Id == group);
        var p = Assert.Single(await api.Projects(group, default));
        Assert.Equal(project, p.Id);
        var labels = await api.Labels(project, default);
        Assert.Contains("尚未使用的群組標籤", labels);
        var selectedLabel = Assert.Single(labels, label => label == issueLabel);
        var issue = Assert.Single(await api.Issues(p, user, default));
        Assert.Equal("ready", issue.Title);
        Assert.Contains(selectedLabel, issue.Labels);
        var temp = Directory.CreateDirectory(Path.Combine(Path.GetTempPath(), "ade-live-" + Guid.NewGuid().ToString("N"))).FullName;
        try
        {
            var cfg = new Settings(temp, new(url), me, groupInfo, [new(project, true)], RetentionDays: 0);
            var store = new Store(cfg, temp);
            var git = new Worktrees(cfg, token);
            var library = store.Templates().Save("", "workflow", "錯誤驗收", "驗收錯誤修復 {{ issue.identifier }}");
            store.SaveTemplates(library);
            var workflow = library.Custom.Single().Id;
            library = library.Save("", "skill", "ERP 回歸驗證", "---\nname: erp-regression\ndescription: 檢查單據\n---\n驗證單據金額");
            store.SaveTemplates(library);
            var skill = library.Custom.Single(t => t.Kind == "skill").Id;
            store.SaveTemplates(library.WithRoutes(new(project, null,
                [new(selectedLabel, workflow, ["skill-fix-bug", "skill-verify-tests", skill])])));
            await using var engine = new Engine(cfg, api, git, git, store, new WorkflowLoader(() => ""), s => new FixtureAgent(s), _ => false);
            await engine.Refresh();
            Assert.Equal("", engine.Notice);
            var job = Assert.Single(engine.Jobs.Values);
            using var deadline = new CancellationTokenSource(TimeSpan.FromMinutes(2));
            while (engine.Busy) await Task.Delay(75, deadline.Token);
            Assert.True(job.Phase == Phase.Review, job.Note);
            Assert.NotNull(job.Work);
            Assert.NotNull(job.Review);
            Assert.Equal(new[] { "README.md", "fixture.txt" }, job.Review.Files.Select(x => x.Path).Order(StringComparer.Ordinal));
            Assert.Contains(new Change("fixture.txt", "?"), await git.Status(job.Work, deadline.Token));
            Assert.Equal("reviewed", (await git.WorkingDiff(job.Work, "fixture.txt", deadline.Token)).After);
            await Assert.ThrowsAsync<InvalidOperationException>(() => engine.Preview(job.Key));
            var diff = await engine.Diff(job.Key, "fixture.txt");
            Assert.Equal("reviewed", diff.After);
            var summary = await engine.Preview(job.Key);
            Assert.True(summary.RequiresConfirmation);
            Assert.Contains(summary.Notices, n => n.Path == "README.md" && n.Message.Contains("BOM"));
            string approval = summary.Approval;
            await Assert.ThrowsAsync<InvalidOperationException>(() => engine.Publish(job.Key, approval, "sample", "tested"));
            Assert.Null(await api.Head(project, job.Work.Branch, default));
            Assert.Empty(await api.Related(project, job.Work.Branch, job.Target, default));
            // A teammate updates the target while the human is reading the approval dialog.
            await Post($"projects/{project}/repository/files/teammate.txt",
                new { branch = job.Target, content = "independent", commit_message = "Update the target" });
            await Assert.ThrowsAsync<InvalidOperationException>(() => engine.Publish(job.Key, approval, "sample", "tested", true));
            Assert.Null(await api.Head(project, job.Work.Branch, default));
            Assert.Equal(Phase.Review, job.Phase);
            await engine.Diff(job.Key, "fixture.txt");
            approval = (await engine.Preview(job.Key)).Approval;
            Assert.NotEqual(job.Work.Base, job.ReviewedTarget);
            await engine.Publish(job.Key, approval, "sample", "tested", true);
            Assert.Equal(Phase.Published, job.Phase);
            Assert.True(job.Mr!.Draft);
            Assert.True(job.Mr.Matches(job));
            Assert.Equal(job.Review.Sha, await api.Head(project, job.Work.Branch, default));
            await Assert.ThrowsAsync<InvalidOperationException>(() => engine.Publish(job.Key, approval, "sample", "tested"));
            Assert.Single(await api.Related(project, job.Work.Branch, job.Target, default));
            Assert.True((await git.Inspect(job, default)).Safe);
            await engine.Refresh();
            Assert.True(Directory.Exists(job.Work.Path));
            // Only the disposable fixture administrator can simulate the subsequent human merge.
            var mrPath = $"projects/{project}/merge_requests/{job.Mr.Iid}";
            using var ready = await admin.PutAsJsonAsync(mrPath, new { title = "Reviewed by fixture" });
            ready.EnsureSuccessStatusCode();
            for (int retry = 0; ; retry++)
            {
                using var result = await admin.PutAsJsonAsync(mrPath + "/merge", new { sha = job.Review.Sha });
                if (result.IsSuccessStatusCode) break;
                if (retry >= 15) result.EnsureSuccessStatusCode();
                await Task.Delay(1000);
            }
            var checkedAt = DateTimeOffset.UtcNow;
            await engine.Refresh();
            Assert.True(job.Phase == Phase.Merged, job.Note + " " + engine.Notice);
            // Docker's clock can be a few seconds ahead of the Windows test host.
            // Zero retention still requires the local clock to reach merged_at.
            Assert.NotNull(job.Mr.MergedAt);
            if (job.CleanedAt == null && job.Mr.MergedAt.Value > checkedAt)
            {
                var delay = job.Mr.MergedAt.Value - DateTimeOffset.UtcNow;
                if (delay > TimeSpan.Zero) await Task.Delay(delay + TimeSpan.FromMilliseconds(100), deadline.Token);
                await engine.Refresh();
            }
            Assert.False(Directory.Exists(job.Work.Path), $"{job.Note} {job.CleanupWarning} merged_at={job.Mr.MergedAt:O}");
            await engine.Restore(job.Key);
            Assert.Equal("reviewed", await File.ReadAllTextAsync(Path.Combine(job.Work.Path, "fixture.txt")));
            await engine.Refresh();
            Assert.True(Directory.Exists(job.Work.Path));
        }
        finally
        {
            if (Paths.Same(Path.GetDirectoryName(temp)!, Path.GetTempPath()) && Path.GetFileName(temp).StartsWith("ade-live-"))
            {
                foreach (var f in Directory.EnumerateFiles(temp, "*", SearchOption.AllDirectories)) File.SetAttributes(f, FileAttributes.Normal);
                Directory.Delete(temp, true);
            }
        }
    }
}
