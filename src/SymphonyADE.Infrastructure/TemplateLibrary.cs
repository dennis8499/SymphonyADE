using System.Text.Json.Serialization;

namespace SymphonyADE;

public sealed record TemplateItem(string Id, string Kind, string Title, string Text, int Version = 1);
public sealed record TemplateRule(string Label, string Workflow, string[] Skills, bool Enabled = true);
public sealed record TemplateRoutes(long Project, TemplateRule? Default, TemplateRule[] Rules);

// The order of Rules is intentional. A single match supplies both the workflow and its skills.
public sealed record TemplateLibrary(int Revision, TemplateItem[] Custom, TemplateRoutes[] Routes)
{
    public static readonly TemplateLibrary Empty = new(0, [], []);
    public static readonly TemplateItem[] BuiltIn = Presets().ToArray();
    [JsonIgnore] public IEnumerable<TemplateItem> Items => BuiltIn.Concat(Custom);

    static IEnumerable<TemplateItem> Presets()
    {
        (string Name, string Title, string Goal, string Guide)[] presets =
        [
            ("implement-feature", "功能開發", "把需求轉成可驗收的行為，完成必要實作及測試。",
                "依需求列出輸入、預期結果及相容性限制。追蹤現有資料流，沿用專案慣例。驗證主要路徑及邊界，說明對既有使用者的影響。"),
            ("fix-bug", "錯誤修復", "先重現問題、找出根因，再修正並驗證回歸。",
                "記錄能重現的最小條件和正常對照組。用失敗案例定位第一個錯誤結果，修正根因後重跑相同案例與相關測試。無法重現時清楚區分觀察和推測。"),
            ("review-code", "程式碼審查", "只審查相關變更，列出可重現的風險與改進建議，不修改檔案。",
                "檢查變更的呼叫端、錯誤處理與測試覆蓋。依嚴重度列出檔案位置、觸發條件、實際影響和修正建議。沒有發現時說明檢查範圍及剩餘風險。"),
            ("verify-tests", "測試驗證", "從驗收條件推導測試案例，執行並整理驗證結果。",
                "列出每個驗收條件的輸入、預期與觀察結果。先執行最相關的測試，再檢查回歸。分別記錄通過、失敗、略過及環境限制，提供可重現的指令。")
        ];
        foreach (var (name, title, goal, guide) in presets)
        {
            var body = "請處理 {{ issue.identifier }}「{{ issue.title }}」。\n" +
                "{% if attempt %}這是第 {{ attempt }} 次重試，先檢查現有進度。{% endif %}\n\n" +
                goal + "\n" + guide + "\n\n遵循專案的 AGENTS.md，保留編碼及換行。不要自行提交、推送、建立 MR 或修改 GitLab。以繁體中文回報結果、驗證及待確認事項，交由使用者審查。\n";
            yield return new("workflow-" + name, "workflow", title,
                TemplateDocument.Generate("workflow", new(body, Turns: 20, TimeoutMs: 60000, GitLab: true)));
            yield return new("skill-" + name, "skill", title, $"---\nname: {name}\ndescription: 適用於{title}。{goal}\n---\n# {title}\n\n{guide}\n");
        }
    }
    public TemplateItem Get(string id, string? kind = null) =>
        Items.FirstOrDefault(t => t.Id == id && (kind == null || t.Kind == kind))
        ?? throw new InvalidDataException("找不到指定的範本或類型不符，請重新選取。");

    SelectedSkill Bind(string id)
    {
        if (id.StartsWith("project:", StringComparison.Ordinal) || id.StartsWith("installed:", StringComparison.Ordinal))
        {
            string[] parts = id.Split(':', 2);
            TemplateDocument.CheckName(parts[1]);
            return new(parts[1], parts[0]);
        }
        var item = Get(id, "skill");
        var skill = TemplateDocument.Parse("skill", item.Text);
        return new(skill.Name, "library", item.Text, item.Version);
    }
    WorkflowSelection Resolve(TemplateRule rule, string reason)
    {
        if (string.IsNullOrEmpty(rule.Workflow)) throw new InvalidDataException("請先選擇工作流程範本，再綁定技能或設定標籤。");
        var workflow = Get(rule.Workflow, "workflow");
        var skills = rule.Skills.Select(Bind).ToArray();
        if (skills.DistinctBy(s => s.Name).Count() != skills.Length)
            throw new InvalidDataException("同一份流程不能綁定同名技能。");
        return new(workflow.Id, workflow.Title, workflow.Version, reason, workflow.Text, skills);
    }
    public WorkflowSelection? Select(long project, IEnumerable<string> labels)
    {
        var scope = Routes.SingleOrDefault(r => r.Project == project);
        var match = scope?.Rules.FirstOrDefault(r => r.Enabled && labels.Contains(r.Label, StringComparer.Ordinal));
        if (match != null) return Resolve(match, "標籤 " + match.Label);
        if (project != 0 && scope?.Default is { } local) return Resolve(local, "專案預設");
        return Routes.SingleOrDefault(r => r.Project == 0)?.Default is { } common ? Resolve(common, "工作區預設") : null;
    }

    public TemplateLibrary WithRoutes(TemplateRoutes scope)
    {
        if (scope.Project < 0 || scope.Project == 0 && scope.Rules.Length > 0)
            throw new InvalidDataException("請選擇專案後再設定標籤。");
        if (scope.Default != null) Resolve(scope.Default, "");
        var seen = new HashSet<string>(StringComparer.Ordinal);
        foreach (var rule in scope.Rules)
        {
            if (string.IsNullOrWhiteSpace(rule.Label) || rule.Label != rule.Label.Trim() || rule.Label.Any(char.IsControl) ||
                (rule.Enabled && !seen.Add(rule.Label))) throw new InvalidDataException("請填寫標籤，啟用的標籤不能重複。");
            Resolve(rule, "");
        }
        var routes = Routes.Where(x => x.Project != scope.Project);
        if (scope.Default != null || scope.Rules.Length > 0) routes = routes.Append(scope);
        return this with { Revision = Revision + 1, Routes = routes.ToArray() };
    }
    public bool Referenced(string id) => Routes.Any(s =>
        s.Rules.Append(s.Default).Any(r => r != null && (r.Workflow == id || r.Skills.Contains(id))));
    public TemplateLibrary Delete(string id)
    {
        if (Referenced(id)) throw new InvalidDataException("此範本仍有規則或預設設定引用，請先解除綁定。");
        if (!Custom.Any(t => t.Id == id)) throw new InvalidDataException("無法刪除內建範本。");
        return this with { Revision = Revision + 1, Custom = Custom.Where(t => t.Id != id).ToArray() };
    }
    public TemplateLibrary Save(string id, string kind, string title, string text)
    {
        title = title.Trim();
        if (title.Length is 0 or > 100 || title.Any(char.IsControl) || title != RunSettings.Redact(title))
            throw new InvalidDataException("請輸入 1 到 100 字的範本標題，勿包含憑證。");
        if (Custom.Any(t => t.Id != id && t.Kind == kind && t.Title.Equals(title, StringComparison.OrdinalIgnoreCase)))
            throw new InvalidDataException("此類別已有同名自訂範本。");
        var original = id == "" ? null : Custom.SingleOrDefault(x => x.Id == id && x.Kind == kind)
            ?? throw new InvalidDataException("找不到自訂範本，請複製內建項目後編輯。");
        TemplateDocument.Parse(kind, text);
        var item = new TemplateItem(original?.Id ?? Guid.NewGuid().ToString("N"), kind, title, text, (original?.Version ?? 0) + 1);
        var updated = this with { Revision = Revision + 1, Custom = [.. Custom.Where(x => x.Id != id), item] };
        foreach (var route in Routes) updated.WithRoutes(route);
        return updated;
    }
}
