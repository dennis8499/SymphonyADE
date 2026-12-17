using System.IO;
using System.Text.Json;
using System.Text.Json.Nodes;

namespace SymphonyADE;

internal sealed partial class DesktopModel
{
    internal static object LibraryView(TemplateLibrary library) => new
    {
        library.Revision, library.Routes,
        items = library.Items.Select(t => new
        {
            t.Id, t.Kind, t.Title, t.Version, t.Text,
            builtIn = TemplateLibrary.BuiltIn.Contains(t),
            name = t.Kind == "skill" ? TemplateDocument.Parse(t.Kind, t.Text).Name : ""
        }).ToArray()
    };

    static Job Sample(long id, Project? project, string[] labels, int attempt) =>
        new(new(id, 42, "更新訂單明細的顯示方式", "新增可折疊的明細區塊。", "opened", [1],
            labels, "https://gitlab.example.com/demo/app/-/issues/42", DateTimeOffset.UtcNow),
            project ?? new(id, 1, "Example/Backend", "main", ""), project?.DefaultBranch ?? "main")
            { Attempts = attempt };

    internal static object Document(JsonNode args)
    {
        var kind = S(args, "kind");
        var text = args["fields"]?.Deserialize<TemplateFields>(Json) is { } fields
            ? TemplateDocument.Generate(kind, fields, args["original"]?.GetValue<string>()) : S(args, "text");
        if (B(args, "generateOnly")) return new { text };
        var parsed = TemplateDocument.Parse(kind, text);
        var labels = args["labels"]?.Deserialize<string[]>() ?? [Eligibility.Label];
        string? preview = null, problem = null;
        if (kind == "workflow")
        {
            try
            {
                preview = WorkflowLoader.Resolve(null, Sample(1, null, labels, N(args, "attempt")), new(""), text).Result.Prompt;
            }
            catch (Exception ex) { problem = RunSettings.Redact(ex.Message); }
        }
        return new { text, fields = parsed, preview, problem };
    }

    internal static object RoutePreview(TemplateLibrary library, Settings cfg, JsonNode args, Project? project, Job? job)
    {
        var route = args["route"]!.Deserialize<TemplateRoutes>(Json)!;
        var labels = args["labels"]!.Deserialize<string[]>()!;
        var sample = Sample(route.Project, project, labels, N(args, "attempt"));
        sample.Selection = library.WithRoutes(route).Select(route.Project, labels);
        var run = cfg.Resolve(route.Project);
        var repository = WorkflowLoader.ReadRepository(job?.Work?.Path);
        var result = WorkflowLoader.Resolve(null, sample, run, repository);
        var flow = result.Result;
        return new
        {
            source = flow.Source ?? (result.Repository ? "專案 WORKFLOW.md" : "內建工作流程"),
            repository = result.Repository, template = sample.Selection?.Markdown,
            repositoryText = repository == null ? null : RunSettings.Redact(WorkflowSettings.Parse(repository, true).Body),
            workspace = run.Workspace?.Workflow, project = run.Project?.Workflow,
            preview = RunSettings.Redact(flow.Prompt), flow.Turns, flow.TimeoutMs,
            hooks = flow.Hooks.ToDictionary(x => x.Key, x => RunSettings.Redact(x.Value))
        };
    }

    async Task<object?> Templates(string action, JsonNode args)
    {
        var engine = Current;
        var cfg = engine.Config;
        var store = workspaceStore ?? throw new InvalidOperationException("請先開啟工作區。");
        if (changing || engine.Stopping) throw new InvalidOperationException("工作區切換中。");
        if (action == "templateLabels")
        {
            long project = args["project"]?.GetValue<long>() ?? 0;
            if (!cfg.Projects.Any(p => p.Id == project) || !engine.Projects.ContainsKey(project))
                throw new AccessLostException("請先同步並選取可存取的專案。");
            using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(40));
            var labels = await api!.Labels(project, timeout.Token);
            if (changing || engine != this.engine || engine.Stopping || !engine.Projects.ContainsKey(project))
                throw new AccessLostException("工作區或專案已變更，請重新選取。");
            return labels;
        }
        if (action == "templateDocument") return Document(args);
        var library = store.Templates();
        if (action == "templateList") return LibraryView(library);
        if (N(args, "revision") != library.Revision) throw new InvalidOperationException("範本庫已更新，請重新載入。");
        string id = S(args, "id");
        if (action is "templateExport" or "templateWrite")
        {
            var key = S(args, "key");
            if (!engine.CanEdit(key) || dirty.Contains(key) || engine.Jobs[key].Work is not { } work)
                throw new InvalidOperationException("請先接手任務並儲存檔案。");
            await git!.Check(work, default);
            if (changing || engine != Current || !engine.CanEdit(key) || dirty.Contains(key) ||
                engine.Jobs[key].Work != work || store.Templates().Revision != library.Revision)
                throw new IOException("工作目錄或範本已變更，請重新預覽。");
            var item = library.Get(id);
            if (action == "templateExport") return TemplateExport.Preview(work, item);
            var file = TemplateExport.Write(work, item, S(args, "version"));
            engine.Invalidate(key);
            return file;
        }
        if (savingConfiguration) throw new InvalidOperationException("正在檢查其他設定，請稍後再試。");
        var next = library;
        var affected = cfg.Projects;
        bool confirm = library.Referenced(id);
        if (action is "templateRoutes" or "templatePreview")
        {
            var route = args["route"]!.Deserialize<TemplateRoutes>(Json)!;
            if (route.Project != 0)
                affected = [cfg.Projects.Single(p => p.Id == route.Project)];
            if (action == "templatePreview")
            {
                Job? job = null;
                if (S(args, "key") is { Length: > 0 } key)
                {
                    if (!engine.Eligible(key) || !engine.Jobs.TryGetValue(key, out job) || job.Project.Id != route.Project ||
                        job.Work == null || job.Removing || job.Deleting || job.CleanedAt != null || job.DeletePending)
                        throw new IOException("請重新選擇有效的工作目錄。");
                    Paths.Inside(cfg.Root, Path.GetRelativePath(cfg.Root, job.Work.Path));
                }
                return RoutePreview(library, cfg, args, engine.Projects.GetValueOrDefault(route.Project), job);
            }
            next = library.WithRoutes(route);
            confirm = true;
        }
        else if (action == "templateDelete") next = library.Delete(id);
        else if (action == "templateSave")
        {
            var text = S(args, "text");
            if (S(args, "kind") == "workflow")
            {
                TemplateDocument.Parse("workflow", text);
                foreach (var attempt in new[] { 0, 1 })
                    WorkflowLoader.Resolve(null, Sample(1, null, [Eligibility.Label], attempt), new(""), text);
            }
            next = library.Save(id, S(args, "kind"), S(args, "title"), text);
        }
        else throw new InvalidOperationException("未知範本操作。");
        if (confirm && (affected.Any(p => p.Auto) || next.Items.Any(t => t.Kind == "workflow" &&
            next.Referenced(t.Id) && WorkflowSettings.Parse(t.Text, true).Hooks.Count > 0)) &&
            !ConfirmExecution(cfg, affected)) return null;
        if (changing || engine != Current || cfg != engine.Config) throw new InvalidOperationException("工作區已變更，請重新檢查。");
        store.SaveTemplates(next);
        return LibraryView(next);
    }
}
