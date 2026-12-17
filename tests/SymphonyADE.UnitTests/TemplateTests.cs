using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;

namespace SymphonyADE.Tests;

public sealed class TemplateTests : IDisposable
{
    readonly string root = Directory.CreateTempSubdirectory("ade-templates-").FullName;
    public void Dispose()
    {
        if (Paths.Same(Path.GetDirectoryName(root)!, Path.GetTempPath()) && Path.GetFileName(root).StartsWith("ade-templates-"))
            Directory.Delete(root, true);
    }
    static TemplateRule Rule(string name, string label = "", bool enabled = true) =>
        new(label, "workflow-" + name, ["skill-" + name], enabled);

    [Fact]
    public void PresetsAreStandaloneAndDoNotChangeWhenCopied()
    {
        var library = TemplateLibrary.Empty;
        Assert.Equal(8, library.Items.Count());
        foreach (var item in library.Items)
        {
            var fields = TemplateDocument.Parse(item.Kind, item.Text);
            var roundTrip = TemplateDocument.Parse(item.Kind, TemplateDocument.Generate(item.Kind, fields));
            Assert.Equal(fields.Body, roundTrip.Body);
            if (item.Kind == "skill")
            {
                Assert.Equal(fields.Name, roundTrip.Name);
                Assert.Equal(fields.Description, roundTrip.Description);
                continue;
            }
            Assert.True(fields.GitLab);
            Assert.False(fields.Advanced);
            Assert.Contains("kind: gitlab", item.Text);
            Assert.Contains(Eligibility.Label, item.Text);
            Assert.True(roundTrip.GitLab);
            var job = RulesTests.Job();
            var first = WorkflowLoader.Resolve(null, job, new(""), item.Text).Result;
            Assert.Equal(20, first.Turns);
            Assert.Equal(60000, first.TimeoutMs);
            Assert.Empty(first.Hooks);
            Assert.Contains("group/project#13", first.Prompt);
            Assert.DoesNotContain("第 1 次重試", first.Prompt);
            job.Attempts = 1;
            Assert.Contains("第 1 次重試", WorkflowLoader.Resolve(null, job, new(""), item.Text).Result.Prompt);
        }
        Assert.Throws<InvalidDataException>(() => library.Delete("skill-fix-bug"));
        Assert.Throws<InvalidDataException>(() => library.Save("workflow-fix-bug", "workflow", "a", "b"));
    }

    [Fact]
    public void PublishedExamplesWorkWithAProjectSpecificGitLabLabel()
    {
        var docs = Path.Combine(AppContext.BaseDirectory, "docs");
        var library = TemplateLibrary.Empty
            .Save("", "workflow", "ERP 修復", File.ReadAllText(Path.Combine(docs, "WORKFLOW.erp.example.md")))
            .Save("", "skill", "ERP 回歸驗證", File.ReadAllText(Path.Combine(docs, "skills", "erp-regression", "SKILL.md")));
        var workflow = library.Custom.Single(t => t.Kind == "workflow").Id;
        var skill = library.Custom.Single(t => t.Kind == "skill").Id;
        const string label = "類型::銷貨單修正";
        var job = RulesTests.Job();
        job.Issue = job.Issue with { Labels = [Eligibility.Label, label] };
        library = library.WithRoutes(new(job.Project.Id, null, [new(label, workflow, ["skill-fix-bug", "skill-verify-tests", skill])]));
        job.Selection = library.Select(job.Project.Id, job.Issue.Labels);
        var first = WorkflowLoader.Resolve(null, job, new("")).Result;
        Assert.Contains("group/project#13", first.Prompt);
        Assert.DoesNotContain("第 1 次重試", first.Prompt);
        Assert.NotNull(first.Skills);
        Assert.Equal(new[] { "fix-bug", "verify-tests", "erp-regression" }, first.Skills.Select(s => s.Name));
        job.Attempts = 1;
        Assert.Contains("第 1 次重試", WorkflowLoader.Resolve(null, job, new("")).Result.Prompt);
    }

    [Fact]
    public void DeclaredNullIsNotAnUnknownVariable()
    {
        string text = "{% if attempt == nil %}first{% endif %}[{{ attempt }}]{% unless issue.priority %}low{% endunless %}";
        Assert.StartsWith("first[]low", WorkflowLoader.Resolve(null,RulesTests.Job(),new(""),text).Result.Prompt);
    }

    [Fact]
    public void LiquidNormalizesLabelsAfterRoutingAndDoesNotReevaluateIssueData()
    {
        var job = RulesTests.Job();
        job.Issue = job.Issue with { Labels = ["Bug", "QA"], Title = "{{ issue.nonexistent }}" };
        var result = WorkflowLoader.Resolve(null, job, new(""), "{{ issue.labels | join: ',' }} {{ issue.title }}");
        Assert.StartsWith("bug,qa {{ issue.nonexistent }}", result.Result.Prompt);
        Assert.Equal("Bug", job.Issue.Labels[0]);
    }

    [Fact]
    public void OrderedLabelSelectionHonorsDisabledAndFallsBackWithinTheWorkspace()
    {
        var library = TemplateLibrary.Empty.WithRoutes(new(0, Rule("verify-tests"), []))
            .WithRoutes(new(11, Rule("review-code"), [Rule("fix-bug", "bug", false),
                Rule("implement-feature", "feature"), Rule("fix-bug", "bug")]));
        Assert.Equal("workflow-implement-feature", library.Select(11, ["bug","feature"])?.Id);
        Assert.Equal("workflow-fix-bug", library.Select(11, ["bug"])?.Id);
        Assert.Equal("workflow-review-code", library.Select(11, ["Bug"])?.Id);
        Assert.Equal("workflow-verify-tests", library.Select(12, ["bug"])?.Id);
        Assert.Null(TemplateLibrary.Empty.Select(11, ["bug"]));
        Assert.Throws<InvalidDataException>(() => library.WithRoutes(new(0, null, [Rule("fix-bug", "bug")])));
        Assert.Throws<InvalidDataException>(() => library.WithRoutes(new(11, null, [Rule("fix-bug", "x"), Rule("review-code", "x")])));
        Assert.Throws<InvalidDataException>(() => library.WithRoutes(new(11, new("", "bad", []), [])));
        Assert.Throws<InvalidDataException>(() => library.WithRoutes(new(11, new("", "workflow-fix-bug", ["skill-fix-bug", "project:fix-bug"]), [])));
    }

    [Fact]
    public void MergingNeverRunsTemplateHooksOverRepositoryOrWritesToDisk()
    {
        var job = RulesTests.Job();
        job.Selection = new("id", "範本", 1, "標籤 bug",
            "---\nagent:\n  max_turns: 4\nhooks:\n  before_run: local\n  before_remove: remove\n---\nFix {{ issue.iid }}",
            [new("check", "installed")]);
        var settings = new RunSettings("", new("", "work"), new("", "project"));
        Workflow Read() => WorkflowLoader.Resolve(root, job, settings).Result;
        var noFile = Read();
        Assert.Empty(Directory.EnumerateFileSystemEntries(root));
        Assert.Equal(4, noFile.Turns);
        Assert.Equal("local", noFile.Hooks["before_run"]);
        Assert.Contains("Fix 13\nwork\nproject", noFile.Prompt);
        Assert.Contains("$check", noFile.Prompt);
        var path = Path.Combine(root, "WORKFLOW.md");
        var original = "---\nhooks:\n  after_run: team\n---\n  repository  ";
        File.WriteAllText(path, original);
        var repo = Read();
        Assert.Equal(20, repo.Turns);
        Assert.Equal("team", Assert.Single(repo.Hooks).Value);
        Assert.StartsWith("repository\n\nFix 13\nwork\nproject", repo.Prompt);
        settings = settings with { Project = new("", "---\nprompt_mode: replace\n---\ncustom") };
        var replaced = Read();
        Assert.Empty(replaced.Skills!);
        Assert.DoesNotContain("$check", replaced.Prompt);
        Assert.Contains("replace", replaced.Source);
        Assert.Equal(original, File.ReadAllText(path));
        File.WriteAllText(path, "---\n- bad\n---\ntext");
        Assert.Throws<InvalidDataException>(() => Read());
    }

    [Theory]
    [InlineData("{{ unknown }}", "template_render_error")]
    [InlineData("{{ issue.bad }}", "template_render_error")]
    [InlineData("{{ issue.title | bogus }}", "template_render_error")]
    [InlineData("{% if attempt %}", "template_parse_error")]
    public void StrictLiquidErrorsHaveCodes(string source, string code)
    {
        var error = Assert.Throws<InvalidDataException>(() => WorkflowLoader.Resolve(null, RulesTests.Job(), new(""), source));
        Assert.Contains(code, error.Message);
    }

    [Theory]
    [InlineData("---\ninvalid")]
    [InlineData("---\n- list\n---")]
    [InlineData("---\nagent:\n  max_turns: 0\n---")]
    [InlineData("---\nhooks:\n  timeout_ms: -1\n---")]
    [InlineData("---\ntracker:\n  provider: bad\n---")]
    [InlineData("---\ntracker:\n  active_states: opened\n---")]
    [InlineData("---\ntracker:\n  provider:\n    api_key: literal\n---")]
    [InlineData("---\ntracker:\n  provider:\n    token: [literal]\n---")]
    [InlineData("---\nbad: [abc\n---")]
    [InlineData("---\npolling:\n  interval_ms: none\n---")]
    [InlineData("---\nprompt_mode: replace\n---")]
    [InlineData("glpat-fake")]
    public void BadFrontMatterOrCredentialsAreRejected(string source) =>
        Assert.Throws<InvalidDataException>(() => TemplateDocument.Parse("workflow",source));

    [Theory]
    [InlineData("../a")]
    [InlineData("CON")]
    [InlineData("com1")]
    [InlineData("-read")]
    [InlineData("a--b")]
    [InlineData("name-")]
    [InlineData("a/../b")]
    [InlineData("X")]
    public void InvalidSkillNamesCannotEscapeTheSkillRoot(string name) =>
        Assert.Throws<InvalidDataException>(() => TemplateDocument.CheckName(name));

    [Fact]
    public void AdvancedSourcePreservesUnknownKeysCommentsAndProviderSecretsByReference()
    {
        var header = "---\n# 保留\ntracker:\n  kind: gitlab\n  provider:\n    token: $MY_TOKEN\n    extra: 7\n" +
            "polling:\n  interval_ms: 50\nworkspace:\n  root: $WORKSPACE\ncodex:\n  stall_timeout_ms: 0\n" +
            "extension:\n  name: custom\n---\n";
        var original = header+"old";
        var fields = TemplateDocument.Parse("workflow", original);
        Assert.True(fields.Advanced);
        Assert.Equal(header+"new", TemplateDocument.Generate("workflow", fields with { Body = "new" }, original));
        Assert.Equal(header+"new", TemplateDocument.Generate("workflow", fields with { Body = "new" }, header.TrimEnd()));
        var extended = TemplateLibrary.Empty.Get("workflow-fix-bug").Text.Replace("agent:", "  provider:\n    scope: demo\nagent:");
        Assert.True(TemplateDocument.Parse("workflow", extended).Advanced);
        Assert.Contains("scope: demo", TemplateDocument.Generate("workflow", fields with { Body = "new" }, extended));
        Assert.Throws<InvalidDataException>(() => TemplateDocument.Parse("workflow", new string('中', 50000)));
        Assert.Throws<InvalidDataException>(() => TemplateDocument.Parse("skill","---\nname: a\n---\ntest"));
        Assert.Throws<InvalidDataException>(() => TemplateDocument.Parse("skill","---\nname: a\ndescription: test\n---\n"));
        Assert.Throws<InvalidDataException>(() => TemplateDocument.CheckName(new string('a',65)));
    }

    [Fact]
    public void EncryptedLibraryAndJobPinSurviveRenameDeleteAndRestart()
    {
        var job = RulesTests.Job();
        var config = new Settings(root, new("http://localhost"), new(7,"dev","Dev",""), new(4,"group"), [new(11)]);
        string secret = "template-private-349638";
        using (var store = new Store(config, root))
        {
            var a = store.Templates().Save("", "workflow", "A", secret);
            store.SaveTemplates(a);
            Assert.Throws<InvalidOperationException>(() => store.SaveTemplates(a));
            string id = a.Custom.Single().Id;
            var b = a.WithRoutes(new(11, new("",id,["skill-fix-bug"]),[]));
            store.SaveTemplates(b);
            Assert.Throws<InvalidDataException>(()=>b.Delete(id));
            job.Selection = store.SelectWorkflow(job.Issue);
            store.Save(job);
            var c = b.Save(id,"workflow","B","changed");
            store.SaveTemplates(c);
            Assert.Equal(2, store.SelectWorkflow(job.Issue)?.Version);
        }
        var db = Directory.GetFiles(root, "state.db", SearchOption.AllDirectories).Single();
        Assert.DoesNotContain(secret, Encoding.UTF8.GetString(File.ReadAllBytes(db)));
        using var reopened = new Store(config, root);
        var loaded = Assert.Single(reopened.Jobs());
        Assert.Equal(secret, loaded.Selection?.Markdown);
        Assert.Equal("B", reopened.SelectWorkflow(loaded.Issue)?.Title);
        var lib = reopened.Templates().WithRoutes(new(11,null,[]));
        reopened.SaveTemplates(lib);
        reopened.SaveTemplates(lib.Delete(lib.Custom.Single().Id));
        Assert.Empty(reopened.Templates().Custom);
        Assert.Equal(1, loaded.Selection?.Version);
    }

    [Fact]
    public void ExportUsesFixedDestinationAndRejectsStaleOrReplayedDiff()
    {
        var work = RulesTests.Job().Work! with { Path = root };
        var item = TemplateLibrary.Empty.Get("skill-fix-bug");
        var diff = TemplateExport.Preview(work, item);
        Assert.Empty(Directory.EnumerateFileSystemEntries(root));
        Assert.Equal(".agents/skills/fix-bug/SKILL.md",diff.File);
        string file = TemplateExport.Write(work,item,diff.Version);
        Assert.Equal(item.Text, File.ReadAllText(Path.Combine(root,file)));
        Assert.Throws<IOException>(()=>TemplateExport.Write(work,item,diff.Version));
        var other = TemplateLibrary.Empty.Get("workflow-fix-bug");
        var workflow = Path.Combine(root, "WORKFLOW.md");
        File.WriteAllText(workflow, "old\r\n", new UTF8Encoding(true));
        var preview = TemplateExport.Preview(work, other);
        File.WriteAllText(workflow,"external\r\n",new UTF8Encoding(true));
        Assert.Throws<IOException>(()=>TemplateExport.Write(work,other,preview.Version));
        Assert.Equal("external\r\n", File.ReadAllText(workflow));
        TemplateExport.Write(work,other,TemplateExport.Preview(work,other).Version);
        Assert.True(File.ReadAllBytes(workflow).AsSpan().StartsWith(Encoding.UTF8.Preamble));
        Assert.Contains("\r\n", File.ReadAllText(workflow));
    }

    [Fact]
    public void ConcurrentSkillLeasesRemainSeparateAndResolveOnlyVerifiedPaths()
    {
        var selected = new SelectedSkill("verify-tests","library",TemplateLibrary.Empty.Get("skill-verify-tests").Text);
        using var a = new SkillLease();
        using var b = new SkillLease();
        a.Add(selected);
        b.Add(selected);
        Assert.NotEqual(a.Root,b.Root);
        string path = Path.Combine(a.Root,selected.Name,"SKILL.md");
        JsonNode Response(int count, bool enabled = true, string scope = "user") =>
            JsonSerializer.SerializeToNode(new { data = new[]{ new { skills = Enumerable.Repeat(new { name=selected.Name,path,enabled,scope },count) } } })!;
        Assert.Single(CodexSession.ResolveSkills(Response(1),[selected],root,a.Root));
        Assert.Throws<InvalidDataException>(()=>CodexSession.ResolveSkills(Response(1),[selected],root,b.Root));
        Assert.Throws<InvalidDataException>(()=>CodexSession.ResolveSkills(Response(1,false),[selected],root,a.Root));
        Assert.Throws<InvalidDataException>(()=>CodexSession.ResolveSkills(Response(0),[selected],root,a.Root));
        Assert.Throws<InvalidDataException>(()=>CodexSession.ResolveSkills(Response(2),[selected],root,a.Root));
        Assert.Single(CodexSession.ResolveSkills(Response(1),[selected with { Source = "installed" }],root,null));
        path = Path.Combine(root,".agents","skills",selected.Name,"SKILL.md");
        Assert.Single(CodexSession.ResolveSkills(Response(1,scope:"repo"),[selected with { Source = "project" }],root,null));
        SkillLease.Sweep();
        Assert.True(Directory.Exists(a.Root));
        a.Dispose();
        Assert.False(Directory.Exists(a.Root));
        Assert.True(Directory.Exists(b.Root));
    }
}
