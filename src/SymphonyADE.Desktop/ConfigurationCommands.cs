using System.Diagnostics;
using System.IO;
using System.Text.Json;
using System.Text.Json.Nodes;

namespace SymphonyADE;

internal sealed partial class DesktopModel
{
    bool configurationDirty, savingConfiguration;

    static ProjectSetting[] PublicProjects(Settings cfg) => cfg.Projects.Select(p => p with { Custom = null }).ToArray();

    static Overrides? Layer(Settings cfg, long id) => id == 0 ? cfg.Custom : cfg.Projects.Single(p => p.Id == id).Custom;
    static Settings Update(Settings cfg, long id, Overrides? value) => id == 0
        ? cfg with { Custom = value }
        : cfg with { Projects = cfg.Projects.Select(p => p.Id == id ? p with { Custom = value } : p).ToArray() };

    bool ConfirmExecution(Settings cfg, IEnumerable<ProjectSetting> affected)
    {
        var groups = affected.GroupBy(p =>
        {
            var config = cfg.Resolve(p.Id).Effective();
            var mode = (config["default_permissions"] ?? config["sandbox_mode"])!.ToString();
            var network = config["default_permissions"] != null ? "依權限設定檔決定寫入與連網範圍" : mode == "workspace-write"
                ? (config["sandbox_workspace_write"]!["network_access"]!.GetValue<bool>() ? "命令可連網" : "命令離線")
                : mode == "danger-full-access" ? "完整存取" : "唯讀";
            var tools = config["symphony"]!["tools_approval"];
            var approval = config["approval_policy"] is JsonObject ? "自訂" : config["approval_policy"]!.ToString();
            return $"{mode} · {network} · 核准 {approval} · 工具 {tools}";
        });
        var targets = groups.Select(g => g.Key + "\n" + string.Join("、", g.Select(p =>
            (Current.Projects.GetValueOrDefault(p.Id)?.Path ?? "#" + p.Id) + (p.Auto ? "（自動派工）" : "（手動）"))));
        return Confirm("套用自訂執行設定", "以下專案將在下次執行時套用設定。\n\n" + string.Join("\n\n", targets) +
            "\n\n開放網路、完整存取或自動同意工具操作可能讓 Issue 觸發本機指令或外部寫入。" +
            "MCP、Apps 及已信任的 Codex Hooks 具有各自的權限。自動派工也會套用範本及綁定的技能，請先檢閱指引與工作流程腳本。\n\n確認套用？");
    }

    async Task<object?> Configuration(string action, JsonNode args)
    {
        if (action == "configurationDirty") { configurationDirty = B(args, "dirty"); return null; }
        var engine = Current;
        var cfg = engine.Config;
        long id = args["project"]!.GetValue<long>();
        var job = engine.Jobs.Values.Where(j => j.Project.Id == id && j.Work != null && j.CleanedAt == null)
            .OrderByDescending(j => j.StartedAt).FirstOrDefault();
        string? dir = job?.Work?.Path;
        if (dir != null) Paths.Inside(cfg.Root, Path.GetRelativePath(cfg.Root, dir));
        var sample = new Job(new(id, 42, "更新訂單明細的顯示方式", "新增可折疊的明細區塊。", "opened",
            [cfg.User.Id], [Eligibility.Label], "", DateTimeOffset.UtcNow),
            engine.Projects.GetValueOrDefault(id) ?? new(id, cfg.Group.Id, "Example/Backend", "main", ""), "main");
        sample.Selection = workspaceStore!.SelectWorkflow(sample.Issue);
        if (action == "configurationDraft") return Draft(cfg, args, sample, job);
        var original = Layer(cfg, id) ?? new();
        var layer = args["draft"]?.Deserialize<Overrides>(Json) ?? original;
        var next = Update(cfg, id, layer == new Overrides() ? null : layer);
        var run = next.Resolve(id);
        if (action is "configurationModels" or "configurationInspect")
        {
            using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(35));
            await using var session = new CodexSession(run);
            if (action == "configurationModels")
                return await session.ListModels(dir ?? cfg.Root, timeout.Token);
            return await session.Inspect(dir ?? cfg.Root, timeout.Token);
        }

        if (action is "configurationCheck" or "configurationSave")
        {
            var form = WorkflowSettings.Parse(layer.Workflow);
            if (savingConfiguration) throw new InvalidOperationException("正在檢查其他設定。");
            savingConfiguration = true;
            try
            {
                bool save = action == "configurationSave";
                if (save && args["original"]?.Deserialize<Overrides>(Json) != original)
                    throw new InvalidOperationException("設定已變更，請重新載入。");
                var affected = cfg.Projects.Where(p => id == 0 || p.Id == id).ToArray();
                var scopes = affected.Select(p => (p, run: next.Resolve(p.Id))).ToArray();
                foreach (var scope in scopes)
                {
                    _ = scope.run.Effective();
                    var issue = sample.Issue with { ProjectId = scope.p.Id };
                    WorkflowLoader.Resolve(null, new Job(issue, sample.Project, sample.Target)
                        { Selection = workspaceStore.SelectWorkflow(issue) }, scope.run);
                }
                WorkflowLoader.Resolve(dir, sample, run);
                if (save && layer != original && (layer.Toml != original.Toml || form.Hooks.Count > 0 ||
                    WorkflowSettings.Parse(original.Workflow).Hooks.Count > 0 || affected.Any(p => p.Auto)) &&
                    !ConfirmExecution(next, affected)) return false;
                using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(60));
                CodexReadiness? checkedSettings = null;
                async Task<CodexReadiness> Validate(string cwd, RunSettings selected)
                {
                    var status = await codex.Check(cwd, selected, timeout.Token);
                    if (status.State is CodexState.PolicyBlocked or CodexState.Unavailable)
                        throw new InvalidOperationException(status.Message);
                    await CodexSession.Validate(cwd, selected, timeout.Token, status.Effective);
                    return status;
                }
                if (!save || layer.Toml != original.Toml && layer.Toml.Length > 0)
                {
                    checkedSettings = await Validate(dir ?? cfg.Root, run);
                    if (id == 0)
                        foreach (var other in scopes.Select(x => x.run).Where(r => r.Project?.Toml is { Length: > 0 }).Distinct())
                            await Validate(cfg.Root, other);
                }
                if (!save) return checkedSettings;
                if (engine != Current || cfg != Current.Config) throw new InvalidOperationException("工作區已變更，請重新檢查。");
                Store.Remember(next, remember ? token : null);
                configurationDirty = false;
                engine.Configure(next);
                await engine.CheckCodex();
                return true;
            }
            finally { savingConfiguration = false; }
        }

        throw new InvalidOperationException("未知的設定操作。");
    }

    internal static object Draft(Settings cfg, JsonNode args, Job sample, Job? job = null)
    {
        long id = args["project"]!.GetValue<long>();
        var original = Layer(cfg, id) ?? new();
        var layer = args["draft"]?.Deserialize<Overrides>(Json) ?? original;
        string toml = layer.Toml;
        if (S(args, "preset") == "restricted") toml = RunSettings.Restricted;
        else if (S(args, "preset") == "development") toml = RunSettings.Development;
        if (args["edit"] is JsonObject edit) toml = RunSettings.Edit(toml, S(edit, "name"), edit["value"]);
        string workflow = args["form"]?.Deserialize<WorkflowSettings>(Json)?.ToText() ?? layer.Workflow;
        layer = new(toml, workflow);
        var run = Update(cfg, id, layer).Resolve(id);
        var form = WorkflowSettings.Parse(workflow);
        string? dir = job?.Work?.Path;
        string? problem = null, preview = null;
        bool repository = false;
        int? turns = null, timeoutMs = null;
        Dictionary<string, string>? hooks = null;
        try
        {
            var result = WorkflowLoader.Resolve(dir, sample, run);
            repository = result.Repository;
            preview = RunSettings.Redact(result.Result.Prompt);
            turns = result.Result.Turns;
            timeoutMs = result.Result.TimeoutMs;
            hooks = result.Result.Hooks.ToDictionary(h => h.Key, h => RunSettings.Redact(h.Value));
        }
        catch (Exception e) { problem = RunSettings.Redact(e.Message); }
        var effective = run.Effective();
        var local = RunSettings.Parse(toml);
        string mode = JsonNode.DeepEquals(effective, RunSettings.Parse(RunSettings.Restricted)) ? "restricted" :
            JsonNode.DeepEquals(effective, RunSettings.Parse(RunSettings.Development)) ? "development" : "custom";
        return new
        {
            original,
            draft = layer,
            local,
            effective,
            mode,
            form,
            problem,
            preview,
            turns,
            timeoutMs,
            hooks,
            source = (repository ? $"Issue #{job!.Issue.Iid} · WORKFLOW.md" : sample.Selection == null ? "內建工作流程" : "本機範本")
                + (sample.Selection is { } selection ? " · " + selection.Title : ""),
            workspace = id == 0 ? null : RunSettings.Parse(cfg.Custom?.Toml),
            previous = cfg.Resolve(id).Effective()
        };
    }

    void OpenApprovalLink(string key, string id)
    {
        var req = Current.Pending(key);
        if (req?.Id != id || !Current.Eligible(key) || !Uri.TryCreate(req.Url, UriKind.Absolute, out var uri) ||
            uri.UserInfo != "" || !(uri.Scheme == "https" || uri.Scheme == "http" && uri.IsLoopback))
            throw new InvalidOperationException("授權連結無效。");
        if (Confirm("外部工具授權", $"在系統瀏覽器開啟 {uri.GetLeftPart(UriPartial.Authority)}？"))
            Process.Start(new ProcessStartInfo(uri.AbsoluteUri) { UseShellExecute = true });
    }
}
