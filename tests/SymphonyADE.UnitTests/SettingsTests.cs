using System.Diagnostics;
using System.Text.Json;
using System.Text.Json.Nodes;

namespace SymphonyADE.Tests;

public class SettingsTests
{
    static readonly Settings Legacy = new(Path.GetTempPath(), new("https://gitlab.example.com"), new(2, "test", "dev", ""),
        new(13, "team"), [new(8), new(9, true)]);

    [Fact]
    public async Task ModelListFollowsCursorsAndPreservesVisibleModelIdsAndEfforts()
    {
        var cursors = new List<string?>();
        var models = await CodexSession.ReadModels(cursor =>
        {
            cursors.Add(cursor);
            return Task.FromResult(JsonNode.Parse(cursor switch
            {
                null => """
                    {"data":[
                      {"model":"hidden","hidden":true},
                      {"id":"catalog-entry","model":"one","displayName":"Model One","isDefault":true,
                       "supportedReasoningEfforts":[{"reasoningEffort":"low"},{"reasoningEffort":"high"},{"reasoningEffort":"low"}],
                       "defaultReasoningEffort":"high"}
                    ],"nextCursor":"page2"}
                    """,
                "page2" => """{"data":[{"model":"one"},{"model":" "},{"model":"two"}],"nextCursor":null}""",
                _ => throw new InvalidOperationException()
            })!);
        });
        Assert.Equal([null, "page2"], cursors);
        Assert.Equal(["one", "two"], models.Select(m => m.Model));
        Assert.Equal("Model One", models[0].DisplayName);
        Assert.True(models[0].IsDefault);
        Assert.Equal(["low", "high"], models[0].Efforts);
        Assert.Equal("high", models[0].DefaultEffort);
        Assert.Empty(models[1].Efforts);
        Assert.Null(models[1].DefaultEffort);
    }

    [Fact]
    public void LegacyProfilesDefaultToRestrictedAndEncryptedOverridesRoundTrip()
    {
        var old = JsonSerializer.Serialize(Legacy, new JsonSerializerOptions { DefaultIgnoreCondition = System.Text.Json.Serialization.JsonIgnoreCondition.WhenWritingNull });
        Assert.DoesNotContain("Custom", old);
        var saved = JsonSerializer.Deserialize<Settings>(old, Store.ProfileJson)!;
        Assert.True(JsonNode.DeepEquals(RunSettings.Parse(RunSettings.Restricted), saved.Resolve(8).Effective()));
        var updated = saved with { Custom = new(RunSettings.Development), Projects = [new(8, Custom: new("model='privateModel'", "my prompt"))] };
        var json = JsonSerializer.Serialize(updated, Store.ProfileJson);
        Assert.DoesNotContain("privateModel", json);
        Assert.DoesNotContain("my prompt", json);
        var restored = JsonSerializer.Deserialize<Settings>(json, Store.ProfileJson)!;
        Assert.Equal(updated.Custom, restored.Custom);
        Assert.Equal(updated.Projects[0], restored.Projects[0]);
    }

    [Fact]
    public void ProjectOverridesAreScopedAndDoNotChangeAnActiveSnapshot()
    {
        var cfg = Legacy with
        {
            Custom = new(RunSettings.Development),
            Projects = [new(8, Custom: new("[features]\napps=false\n[sandbox_workspace_write]\nnetwork_access=false")), new(9)]
        };
        var active = cfg.Resolve(8);
        cfg = cfg with { Projects = Legacy.Projects };
        var held = active.Effective();
        Assert.False(held["features"]!["apps"]!.GetValue<bool>());
        Assert.True(held["features"]!["plugins"]!.GetValue<bool>());
        Assert.False(held["sandbox_workspace_write"]!["network_access"]!.GetValue<bool>());
        Assert.Equal("live", held["web_search"]!.ToString());
        Assert.True(cfg.Resolve(9).Effective()["features"]!["apps"]!.GetValue<bool>());
        Assert.True(cfg.Resolve(8).Effective()["features"]!["apps"]!.GetValue<bool>());
    }

    [Fact]
    public void FormEditsPreserveCommentsAndCustomServers()
    {
        const string server = "[mcp_servers.'company.mcp']\ncommand='tool.exe'\nargs=['中文', 'two words']";
        var text = "# hello\nmodel = 'abc' # test\n[features]\napps = true # keep\n" + server;
        text = RunSettings.Edit(text, "model", "other");
        text = RunSettings.Edit(text, "features.apps", false);
        text = RunSettings.Edit(text, "features.plugins", true);
        text = RunSettings.Edit(text, "sandbox_workspace_write.network_access", true);
        text = RunSettings.Edit(text, "approval_policy", "on-request");
        Assert.Contains("# hello", text);
        Assert.Contains("# test", text);
        Assert.Contains("# keep", text);
        Assert.Contains(server, text);
        Assert.Equal("other", RunSettings.Parse(text)["model"]!.ToString());
        text = RunSettings.Edit(text, "model", null);
        Assert.Null(RunSettings.Parse(text)["model"]);
        var opts = new RunSettings("", new(text)).Effective();
        Assert.False(opts["features"]!["apps"]!.GetValue<bool>());
        Assert.True(opts["features"]!["plugins"]!.GetValue<bool>());
        Assert.True(opts["sandbox_workspace_write"]!["network_access"]!.GetValue<bool>());
        Assert.True(JsonNode.DeepEquals(opts, RunSettings.Parse("doc=" + RunSettings.Literal(opts))["doc"]));
    }

    [Fact]
    public void InvalidSyntaxSecretsAndInvalidModesFailBeforeExecution()
    {
        Assert.Throws<InvalidDataException>(() => RunSettings.Parse("[oops"));
        Assert.Throws<InvalidDataException>(() => RunSettings.Parse("api_key = 'fixture'"));
        Assert.Throws<InvalidDataException>(() => RunSettings.Parse("[mcp_servers.test.env]\nKEY='value'"));
        Assert.Throws<InvalidDataException>(() => RunSettings.Parse("args=['Bearer fixture']"));
        Assert.Throws<InvalidDataException>(() => WorkflowSettings.Parse("Write-Output glpat-fixture"));
        Assert.Equal("header [已遮蔽]", RunSettings.Redact("header Bearer fixture"));
        Assert.Equal("EXAMPLE_KEY", RunSettings.Parse("[env_http_headers]\nAuthorization='EXAMPLE_KEY'")["env_http_headers"]!["Authorization"]!.ToString());
        Assert.Throws<InvalidDataException>(() => new RunSettings("", new("sandbox_mode='unknown'")).Effective());
        Assert.Throws<InvalidDataException>(() => new RunSettings("", new("symphony.tools_approval='bad'")).Effective());
        Assert.Equal("ENV_NAME", RunSettings.Parse("bearer_token_env_var='ENV_NAME'")["bearer_token_env_var"]!.ToString());
    }

    [Fact]
    public void PowerShellHooksRemainOfflineAndTokensAreFiltered()
    {
        var hook = new ProcessStartInfo();
        var agent = new ProcessStartInfo();
        foreach (var info in new[] { hook, agent }) info.Environment["GL_FAKE_TOKEN"] = "secret";
        CodexBinary.Isolate(hook);
        new RunSettings("", new(RunSettings.Development)).Configure(agent);
        Assert.DoesNotContain("GL_FAKE_TOKEN", hook.Environment.Keys);
        Assert.DoesNotContain("GL_FAKE_TOKEN", agent.Environment.Keys);
        Assert.Contains("sandbox_workspace_write.network_access=false", hook.ArgumentList);
        Assert.Contains(agent.ArgumentList, a => a.Contains("\"network_access\" = true"));
    }

    [Fact]
    public void WorkflowOverlayMergesPromptsDisablesHooksAndRendersIssue()
    {
        var job = RulesTests.Job();
        var dir = Directory.CreateTempSubdirectory();
        try
        {
            const string original = "---\nagent:\n  max_turns: 5\nhooks:\n  before_run: old\n  after_run: keep\n---\nrepo";
            File.WriteAllText(Path.Combine(dir.FullName, "WORKFLOW.md"), original);
            var workspace = new WorkflowSettings("append", "team", null, 3210, new() { { "before_run", "local" } });
            var project = new WorkflowSettings("append", "{{ issue.title }}", 7, null, new() { { "before_run", "" }, { "before_remove", "a\nb\n" } });
            var cfg = new RunSettings("test.exe", new("", workspace.ToText()), new("", project.ToText()));
            var resolved = WorkflowLoader.Resolve(dir.FullName, job, cfg);
            Assert.True(resolved.Repository);
            var flow = resolved.Result;
            Assert.Equal("test.exe", flow.Executable);
            Assert.Contains("repo\nteam\n" + job.Issue.Title, flow.Prompt);
            Assert.False(flow.Hooks.ContainsKey("before_run"));
            Assert.Equal("keep", flow.Hooks["after_run"]);
            Assert.Equal("a\nb\n", flow.Hooks["before_remove"]);
            Assert.Equal(7, flow.Turns);
            Assert.Equal(3210, flow.TimeoutMs);
            var replaced = WorkflowLoader.Resolve(dir.FullName, job, cfg with { Project = new("", "---\nprompt_mode: replace\n---\nnew") }).Result;
            Assert.StartsWith("new", replaced.Prompt);
            Assert.DoesNotContain("repo\nteam", replaced.Prompt);
            Assert.Equal(5, replaced.Turns);
            Assert.Equal(original, File.ReadAllText(Path.Combine(dir.FullName, "WORKFLOW.md")));
        }
        finally { dir.Delete(true); }
    }

    [Fact]
    public void InvalidWorkflowStopsPreview()
    {
        Assert.Throws<InvalidDataException>(() => WorkflowSettings.Parse("---\nagent:\n  max_turns: 0\n---\nx"));
        Assert.Throws<InvalidDataException>(() => WorkflowSettings.Parse("---\nhooks:\n  bad_hook: test\n---\nx"));
        Assert.ThrowsAny<Exception>(() => WorkflowLoader.Resolve(null, RulesTests.Job(), new("", new("", "{{ issue.undefined }}"))));
    }

    [Fact]
    public void ManagedRequirementsAndUnexpectedAccessAreRejected()
    {
        var restricted = new RunSettings("").Effective();
        var full = new RunSettings("", new(RunSettings.Development)).Effective();
        var rules = JsonNode.Parse("""{"featureRequirements":{"apps":false},"allowedWebSearchModes":["disabled"]}""");
        CodexSession.CheckRequirements(restricted, rules);
        Assert.Throws<InvalidDataException>(() => CodexSession.CheckRequirements(full, rules));
        full["web_search"] = "disabled";
        Assert.Throws<InvalidDataException>(() => CodexSession.CheckRequirements(full, rules));
        var cwd = Path.GetTempPath();
        var session = JsonNode.Parse("""
            {"thread":{"id":"1"},"approvalPolicy":"on-request","sandbox":{"type":"workspaceWrite",
             "networkAccess":false,"writableRoots":[],"excludeTmpdirEnvVar":true,"excludeSlashTmp":true}}
            """)!;
        session["cwd"] = cwd;
        CodexSession.Verify(session, cwd, restricted);
        session["sandbox"]!["networkAccess"] = true;
        Assert.Throws<InvalidOperationException>(() => CodexSession.Verify(session, cwd, restricted));
        session["sandbox"]!["networkAccess"] = false;
        session["sandbox"]!["writableRoots"]!.AsArray().Add(Path.GetPathRoot(cwd));
        Assert.Throws<InvalidOperationException>(() => CodexSession.Verify(session, cwd, restricted));
    }

    [Fact]
    public void WritesPolicyPreservesStricterRules()
    {
        var original = JsonNode.Parse("""{"default_tools_approval_mode":"prompt","tools":{"a":{"approval_mode":"approve"},"b":{"approval_mode":"prompt"}}}""");
        var patch = CodexSession.ToolRules(original, "writes", "user");
        Assert.Equal("user", patch["approvals_reviewer"]!.ToString());
        Assert.Equal("prompt", patch["default_tools_approval_mode"]!.ToString());
        Assert.Equal("writes", patch["tools"]!["a"]!["approval_mode"]!.ToString());
        Assert.Equal("prompt", patch["tools"]!["b"]!["approval_mode"]!.ToString());
    }

    [Fact]
    public void PublishedExamplesResolveAsLocalOverrides()
    {
        string Example(string name) => File.ReadAllText(Path.Combine(AppContext.BaseDirectory, "docs", name));
        var settings = new RunSettings("", new(Example("Codex.example.toml"), Example("WORKFLOW.override.example.md")));
        var config = settings.Effective();
        Assert.True(config["sandbox_workspace_write"]!["network_access"]!.GetValue<bool>());
        Assert.False(config["symphony"]!["mcp"]!.GetValue<bool>());
        var flow = WorkflowLoader.Resolve(null, RulesTests.Job(), settings).Result;
        Assert.Equal(12, flow.Turns);
        Assert.Equal(90000, flow.TimeoutMs);
        Assert.Contains("Checking worktree", flow.Hooks["before_run"]);
        Assert.False(flow.Hooks.ContainsKey("after_run"));
        Assert.DoesNotContain("{{ issue.", flow.Prompt);
    }

    [Fact]
    public async Task FileApprovalsShowAffectedFilesAndOnlyGrantOnce()
    {
        const string method = "item/fileChange/requestApproval";
        Task<Answer> Approve(Request request, CancellationToken ct)
        {
            Assert.Contains("example.cs", request.Text);
            return Task.FromResult(new Answer([], true));
        }
        var decision = await CodexSession.Decision(method, new JsonObject(), false, "", Approve, default, "example.cs");
        Assert.Equal("accept", JsonSerializer.SerializeToNode(decision)!["decision"]!.ToString());
        var unclear = await CodexSession.Decision(method, new JsonObject(), false, "", Approve, default);
        Assert.Equal("decline", JsonSerializer.SerializeToNode(unclear)!["decision"]!.ToString());
    }

    [Fact]
    public async Task PermissionsAndMcpDecisionsRequireExplicitConsent()
    {
        int calls = 0;
        Task<Answer> Reply(Request request, CancellationToken ct)
        {
            calls++;
            return Task.FromResult(new Answer(new() { { "flag", "true" }, { "count", "3" } }, true));
        }
        async Task<JsonNode> Invoke(string method, bool extra, string json) =>
            JsonSerializer.SerializeToNode(await CodexSession.Decision(method, JsonNode.Parse(json)!, extra, "", Reply, default))!;
        const string permission = """{"permissions":{"network":{"enabled":true}}}""";
        const string grant = "item/permissions/requestApproval";
        Assert.Empty((await Invoke(grant, false, permission))["permissions"]!.AsObject());
        Assert.Equal(0, calls);
        var authorized = await Invoke(grant, true, permission);
        Assert.True(authorized["permissions"]!["network"]!["enabled"]!.GetValue<bool>());
        Assert.Equal("turn", authorized["scope"]!.ToString());
        var form = await Invoke("mcpServer/elicitation/request", true,
            """{"mode":"form","requestedSchema":{"properties":{"count":{"type":"integer"},"flag":{"type":"boolean"}}}}""");
        Assert.Equal(3, form["content"]!["count"]!.GetValue<long>());
        Assert.True(form["content"]!["flag"]!.GetValue<bool>());
        var denied = await Invoke("mcpServer/elicitation/request", true, """{"mode":"url","url":"file:///x"}""");
        Assert.Equal("decline", denied["action"]!.ToString());
        Assert.Equal(2, calls);
    }
}
