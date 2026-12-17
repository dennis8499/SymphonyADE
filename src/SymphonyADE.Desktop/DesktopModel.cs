using System.Diagnostics;
using System.IO;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Windows;
using CommunityToolkit.Mvvm.ComponentModel;
using Microsoft.Win32;

namespace SymphonyADE;

internal sealed partial class DesktopModel(Window owner, Action<object> send, Action<string> notify) : ObservableObject, IAsyncDisposable
{
    static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web);
    readonly HashSet<string> dirty = [];
    readonly Dictionary<string, PowerShellTerminal> terminals = [];
    readonly Dictionary<string, Inspection> inspections = [];
    readonly HashSet<string> seenWait = [];
    readonly CodexEnvironmentService codex = new();
    string? codexNotification;
    Engine? engine;
    Store? workspaceStore;
    GitLabClient? api, login;
    Worktrees? git;
    Account? account;
    Connection? server;
    string pendingToken = "", token = "";
    Group[] groups = [];
    Project[] candidates = [];
    Group? selected;
    bool remember, connecting, changing;
    string title = "SymphonyADE";
    string search = "", scope = "";
    int page = 1;
    Engine Current => engine ?? throw new InvalidOperationException("請先連線。");
    public string Title { get => title; private set => SetProperty(ref title, value); }
    public string Safe(string text)
    {
        foreach (var value in new[] { token, pendingToken }) if (value != "") text = text.Replace(value, "[已遮蔽]");
        return RunSettings.Redact(text);
    }
    public bool CanLeave()
    {
        if (savingConfiguration) return false;
        if (configurationDirty && !Confirm("設定尚未儲存", "放棄尚未儲存的設定？")) return false;
        if (engine?.Critical == true || changing || connecting || dirty.Count > 0)
        { MessageBox.Show(owner, "請先儲存尚未寫入的檔案，並等候發佈、清理或刪除完成。"); return false; }
        return engine?.Busy != true && terminals.Count == 0 || Confirm("結束目前作業", "停止執行中的任務和終端？工作目錄將保留。");
    }
    bool Confirm(string caption, string body) => MessageBox.Show(owner, body, caption, MessageBoxButton.YesNo,
        MessageBoxImage.Warning, MessageBoxResult.No) == MessageBoxResult.Yes;
    static string S(JsonNode args, string key) => args[key]?.GetValue<string>() ?? "";
    static bool B(JsonNode args, string key) => args[key]?.GetValue<bool>() == true;
    static int N(JsonNode args, string key) => args[key]?.GetValue<int>() ?? 0;
    bool InUse(Job job) => dirty.Contains(job.Key) || terminals.ContainsKey(job.Key);
    public async Task Tick()
    {
        if (engine == null || changing) return;
        await engine.Tick();
    }
    object Profiles() => Store.Recent().Select(p => new { p.Root, p.Server, p.Group, p.User, projects = PublicProjects(p), p.Dark, remember = Store.Token(p) != "" }).ToArray();
    async Task<object> Login(JsonNode a)
    {
        if (connecting) throw new InvalidOperationException("正在連線。");
        connecting = true;
        try
        {
            var url = GitLabClient.Normalize(S(a, "url"));
            var profile = Store.Recent().FirstOrDefault(p => p.Root == S(a, "profile"));
            if (url.Scheme == "http" && !Confirm("HTTP 連線", $"連線到 {url} 會以明文傳送個人權杖與程式碼。確定繼續？"))
                throw new OperationCanceledException("已取消。");
            server = new(url.AbsoluteUri.TrimEnd('/'), S(a, "ca"));
            pendingToken = S(a, "token").Trim();
            if (pendingToken == "" && profile?.Server == server) pendingToken = Store.Token(profile);
            login?.Dispose();
            selected = null; candidates = []; groups = [];
            login = new(server, pendingToken);
            account = await login.Authenticate(default);
            groups = await login.Groups(default);
            if (groups.Length == 0) throw new InvalidOperationException("找不到具備 Developer 權限的群組專案。");
            return new { groups, account };
        }
        finally { connecting = false; }
    }
    async Task Switch(JsonNode a)
    {
        if (connecting || changing || login == null || selected == null || !CanLeave()) throw new InvalidOperationException("請先登入並選擇專案。");
        changing = true;
        try
        {
            string root = Path.TrimEndingDirectorySeparator(Path.GetFullPath(S(a, "root")));
            if (!Directory.Exists(root) || Paths.Same(root, Path.GetPathRoot(root)!)) throw new IOException("請選擇可寫入的工作區資料夾。");
            var old = Store.Recent().FirstOrDefault(p => Paths.Same(p.Root, root) && p.Server.Url == server!.Url && p.Group.Id == selected.Id && p.User.Id == account!.Id);
            var projects = a["projects"]!.Deserialize<ProjectSetting[]>(Json)!;
            if (projects.Any(p => !candidates.Any(c => c.Id == p.Id && c.GroupId == selected.Id))) throw new AccessLostException("專案不屬於這個群組。");
            var cfg = (old ?? new Settings(root, server!, account!, selected, projects)) with
            {
                User = account!,
                Group = selected,
                Server = server!,
                Projects = projects.Select(p => old?.Projects.FirstOrDefault(previous => previous.Id == p.Id) ?? new ProjectSetting(p.Id)).ToArray(),
                Dark = B(a, "dark")
            };
            cfg.Validate();
            bool same = engine != null && Paths.Same(engine.Config.Root, root);
            if (same) await CloseWorkspace();
            var store = new Store(cfg);
            if (!same) await CloseWorkspace();
            workspaceStore = store;
            api = login; login = null;
            token = pendingToken; pendingToken = "";
            remember = B(a, "remember");
            git = new Worktrees(cfg, token);
            var flow = new WorkflowLoader(() => Current.Config.CodexPath, (cwd, run, ct) => Current.CheckHook(cwd, run, ct));
            engine = new Engine(cfg, api, git, git, store, flow, settings => new CodexSession(settings), InUse, environment: codex);
            engine.Event = (key, e) =>
            {
                if (e.Kind == "cleanup") notify(key + " " + Safe(e.Text));
                send(new { type = "event", key, e.Kind, text = Safe(e.Text) });
            };
            engine.Changed = Changed;
            Title = "SymphonyADE  ·  " + cfg.Group.Path;
            Store.Remember(cfg, remember ? token : null);
            scope = search = ""; page = 1;
            await Task.WhenAll(engine.CheckCodex(), engine.Refresh());
        }
        finally { changing = false; }
    }
    void Changed()
    {
        if (engine == null || engine.Stopping) return;
        var status = engine.Codex;
        var usage = status?.Usage?.Windows.Select(w => w.Used).DefaultIfEmpty().Max();
        string? notice = status?.CanRun == false ? status.Message :
            usage >= 95 ? "Codex 額度已使用至少 95%" : usage >= 80 ? "Codex 額度已使用至少 80%" : null;
        if (notice != null && notice != codexNotification) notify(Safe(notice));
        codexNotification = notice;
        foreach (var job in engine.Jobs.Values)
        {
            if (job.Phase == Phase.Waiting && !job.Deleting)
            {
                if (seenWait.Add(job.Key)) notify($"{job.Project.Path} #{job.Issue.Iid} 等待回答");
            }
            else seenWait.Remove(job.Key);
            if (job.Phase == Phase.Ineligible && terminals.ContainsKey(job.Key)) _ = CloseTerminal(job.Key);
        }
        send(new { type = "updated" });
    }
    object Summary(Job job) => new
    {
        job.Key,
        job.Phase,
        job.Note,
        job.Deleting,
        job.DeletePending,
        canDelete = job.Unpublished && !job.Removing && !Current.Locked(job.Key),
        job.Target,
        job.Project.Path,
        job.Issue.Iid,
        big5First = Current.Config.Resolve(job.Project.Id).Big5First,
        job.Issue.Title,
        job.Mr,
        job.CleanedAt,
        job.StartedAt,
        job.Tokens,
        job.RetryAt,
        job.PublishAfter,
        job.Pushed,
        job.CleanupWarning,
        work = job.Work?.Path,
        branch = job.Work?.Branch,
        hasReview = job.Review != null,
        due = CleanupPolicy.Due(job, Current.Config.RetentionDays),
        blocked = CleanupPolicy.Block(job, Current.Config, DateTimeOffset.UtcNow, true, InUse(job)),
        manual = CleanupPolicy.Block(job, Current.Config, DateTimeOffset.UtcNow, false, InUse(job)),
        inspection = inspections.GetValueOrDefault(job.Key),
        eligible = Current.Eligible(job.Key),
        terminal = terminals.ContainsKey(job.Key),
        locked = Current.Locked(job.Key)
    };
    object State(string key)
    {
        var e = Current;
        var all = e.Issues.Values.Where(i => scope == "" || scope == i.ProjectId.ToString(System.Globalization.CultureInfo.InvariantCulture))
            .Where(i => search.Length == 0 || $"{i.Key} #{i.Iid} {i.Title} {e.Projects[i.ProjectId].Path}".Contains(search, StringComparison.OrdinalIgnoreCase))
            .OrderBy(i => i.Created).ThenBy(i => i.ProjectId).ThenBy(i => i.Iid).ToArray();
        page = Math.Clamp(page, 1, Math.Max(1, (all.Length + 49) / 50));
        var job = e.Jobs.GetValueOrDefault(key);
        return new
        {
            cfg = e.Config with { Custom = null, Projects = PublicProjects(e.Config) },
            e.Fresh,
            e.Poll.Last,
            e.Poll.Next,
            e.Poll.Busy,
            notice = Safe(e.Notice),
            codex = e.Codex,
            e.CheckingCodex,
            e.CodexRevision,
            e.RecheckAt,
            remember,
            projects = e.Projects.Values,
            issues = all.Skip((page - 1) * 50).Take(50).Select(i => new
            {
                i.Key, i.Iid, i.Title, i.ProjectId, i.Created, i.Labels, i.Url,
                manualOnly = e.RequiresManualStart(i.Key)
            }),
            total = e.Issues.Count,
            filtered = all.Length,
            page,
            search,
            scope,
            jobs = e.Jobs.Values.Select(Summary),
            selected = e.Issues.GetValueOrDefault(key),
            request = e.Pending(key),
            detail = job == null ? null : new { job.Work, job.Review, job.TestSummary, job.Issue.Description }
        };
    }
    async Task Configure(JsonNode a)
    {
        var e = Current;
        var projects = a["projects"]!.Deserialize<ProjectSetting[]>(Json)!;
        if (!projects.Select(p => p.Id).Order().SequenceEqual(e.Config.Projects.Select(p => p.Id).Order()))
            throw new InvalidOperationException("請從登入畫面重新選取專案。");
        var settings = e.Config with
        {
            PollSeconds = N(a, "seconds"),
            Sync = B(a, "sync"),
            MaxAgents = N(a, "max"),
            PerProject = N(a, "perProject"),
            AutoClean = B(a, "autoClean"),
            RetentionDays = N(a, "days"),
            CodexPath = S(a, "codexPath"),
            Dark = B(a, "dark"),
            Projects = projects.Select(p => p with { Custom = Layer(e.Config, p.Id) }).ToArray()
        };
        settings.Validate();
        if (settings.CodexPath != "") CodexBinary.Find(settings.CodexPath);
        var routes = workspaceStore!.Templates().Routes;
        var automatic = settings.Projects.Where(p => p.Auto && (p.Custom != null || settings.Custom != null ||
            routes.Any(route => route.Project == 0 || route.Project == p.Id)) &&
            !e.Config.Projects.Any(old => old.Id == p.Id && old.Auto)).ToArray();
        if (automatic.Length > 0 && !ConfirmExecution(settings, automatic))
            throw new OperationCanceledException("已取消，設定尚未儲存。");
        Store.Remember(settings, remember ? token : null);
        e.Configure(settings);
        if (e.Codex == null) await e.CheckCodex();
        if (settings.Sync || settings.AutoClean) await e.Refresh();
    }
    async Task CloseWorkspace()
    {
        if (engine != null) await engine.DisposeAsync();
        foreach (string key in terminals.Keys.ToArray()) await CloseTerminal(key);
        codexNotification = null;
        configurationDirty = false;
        workspaceStore = null;
        engine = null; api = null; git = null; inspections.Clear(); dirty.Clear(); seenWait.Clear(); token = "";
    }
    public async ValueTask DisposeAsync() { login?.Dispose(); await CloseWorkspace(); }

    public async Task<object?> Handle(string action, JsonNode a)
    {
        string key = S(a, "key");
        switch (action)
        {
            case "init": return Profiles();
            case "checkCodex": await Current.CheckCodex(); return null;
            case "codexNetwork": return await Task.Run(() => CodexEnvironmentService.Network());
            case "confirmCodex":
                var current = Current;
                if (current.Codex is { State: CodexState.Changed, Identity: { } identity } &&
                    Confirm("確認 Codex 帳號切換", $"目前登入 {identity.Email ?? identity.Method} · {identity.Plan} · {identity.Workspace ?? "工作區名稱未提供"}\n\n確認後將使用此登入處理工作區的專案及自動派工。保留工作檔，改用新對話。"))
                    await current.CheckCodex(true);
                return null;
            case "encodingInspect": return await PowerShellHost.Inspect(Current.Config.Resolve(a["project"]!.GetValue<long>()).Big5First);
            case "configurationDraft" or "configurationCheck" or "configurationSave" or "configurationInspect" or
                "configurationModels" or "configurationDirty":
                return await Configuration(action, a);
            case "templateList" or "templateLabels" or "templateDocument" or "templateSave" or "templateDelete" or
                "templateRoutes" or "templatePreview" or "templateExport" or "templateWrite":
                return await Templates(action, a);
            case "approvalLink": OpenApprovalLink(key, S(a, "request")); return null;
            case "login": return await Login(a);
            case "group":
                var group = groups.Single(g => g.Id == a["group"]!.GetValue<long>());
                var list = await login!.Projects(group.Id, default);
                selected = group; candidates = list;
                return list;
            case "detectCodex": return await Task.Run(CodexBinary.Detect);
            case "pick":
                if (S(a, "kind") == "root")
                {
                    OpenFolderDialog folder = new() { Title = "選擇 Workspace 根目錄" };
                    return folder.ShowDialog(owner) == true ? folder.FolderName : null;
                }
                var file = new OpenFileDialog { Filter = S(a, "kind") == "ca" ? "CA 憑證|*.pem;*.crt" : "Codex|*.exe" };
                return file.ShowDialog(owner) == true ? file.FileName : null;
            case "open": await Switch(a); return State("");
            case "state": return State(key);
            case "filter": search = S(a, "search"); scope = S(a, "scope"); page = N(a, "page"); return State(key);
            case "settings": await Configure(a); return null;
            case "theme":
                var appearance = Current.Config with { Dark = B(a, "dark") };
                Store.Remember(appearance, remember ? token : null);
                Current.Configure(appearance); return null;
            case "sync": await Current.Refresh(); return null;
            case "branches":
                long id = a["project"]!.GetValue<long>();
                if (!Current.Projects.ContainsKey(id)) throw new AccessLostException("請重新同步。");
                return await api!.Branches(id, default);
            case "start": Current.Invalidate(key); Current.Enqueue(key, S(a, "prompt"), S(a, "target")); return null;
            case "stop": await Current.Stop(key); return null;
            case "deleteJob":
                if (changing) throw new InvalidOperationException("切換工作區中，請稍後再試。");
                if (dirty.Contains(key)) throw new InvalidOperationException("請先儲存檔案或關閉分頁並放棄編輯。");
                if (terminals.ContainsKey(key)) throw new InvalidOperationException("請先關閉此任務的終端機。");
                await Current.DeleteJob(key);
                inspections.Remove(key);
                seenWait.Remove(key);
                return null;
            case "edit": await Current.Edit(key); return null;
            case "capture": await Current.Snapshot(key); return null;
            case "steer": await Current.Steer(key, S(a, "text")); return null;
            case "answer": Current.Reply(key, S(a, "request"), new(a["answers"]!.Deserialize<Dictionary<string, string>>()!, B(a, "accept"))); return null;
            case "history": return Current.History(key);
            case "diff":
                if (Current.Jobs[key].Review?.Sha != S(a, "sha"))
                    throw new InvalidOperationException("版本已變更，請重新開啟審查差異。");
                return await Current.Diff(key, S(a, "file"), S(a, "originalEncoding"), S(a, "modifiedEncoding"));
            case "preview":
                return await Current.Preview(key);
            case "publish":
                var job = Current.Jobs[key];
                if (!Confirm("發佈草稿 MR", $"{job.Project.Path}  #{job.Issue.Iid}\n{job.Work!.Branch} → {job.Target}\n" +
                    $"{job.Review!.Sha}\n\n推送全部 {job.Review.Files.Length} 個檔案並建立草稿 MR？")) return false;
                await Current.Publish(key, S(a, "nonce"), S(a, "title"), S(a, "description"), B(a, "encodingConfirmed")); return true;
            case "reconcile": await Current.Reconcile(key); return null;
            case "scan":
                var workspace = Current;
                foreach (var item in workspace.Jobs.Values.Where(j => j.Work != null && j.CleanedAt == null && !j.Busy).ToArray())
                {
                    if (engine != workspace) break;
                    if (item.Deleting || item.DeletePending || workspace.Jobs.GetValueOrDefault(item.Key) != item) continue;
                    Inspection result;
                    try { result = await git!.Inspect(item, default); }
                    catch (Exception ex) { result = new(0, Safe(ex.Message)); }
                    if (engine == workspace && workspace.Jobs.GetValueOrDefault(item.Key) == item && !item.Deleting && !item.DeletePending)
                        inspections[item.Key] = result;
                }
                return null;
            case "restore": await Current.Restore(key); inspections.Remove(key); return null;
            case "clean": return await Clean(a["keys"]!.Deserialize<string[]>()!);
            case "link":
                var raw = S(a, "url");
                var host = GitLabClient.Normalize(Current.Config.Server.Url);
                if (!Uri.TryCreate(raw, UriKind.Absolute, out var link) || !host.IsBaseOf(link) || link.UserInfo != "") throw new AccessLostException("僅可開啟目前 GitLab 站台。");
                Process.Start(new ProcessStartInfo(link.AbsoluteUri) { UseShellExecute = true }); return null;
            default: return await EditorCommand(action, key, a);
        }
    }
    async Task<string[]> Clean(string[] keys)
    {
        List<string> errors = [];
        var targets = new Dictionary<string, Inspection>();
        foreach (var key in keys.Distinct())
        {
            var job = Current.Jobs[key];
            if (CleanupPolicy.Block(job, Current.Config, DateTimeOffset.UtcNow, false, InUse(job)) is { } why) { errors.Add(key + " " + why); continue; }
            var check = inspections[key] = await git!.Inspect(job, default);
            if (check.Blocker != null || check.Extra?.Length > 0 && keys.Length > 1) { errors.Add(key + " 請單獨檢查變更與額外檔案。"); continue; }
            targets[key] = check;
        }
        if (targets.Count == 0) return errors.ToArray();
        string list = string.Join("\n", targets.Keys.Select(k => Current.Jobs[k].Work!.Path));
        if (!Confirm("移除 Worktree", $"將移除 {targets.Count} 個工作目錄 ({targets.Values.Sum(x => x.Bytes) / 1048576d:N1} MB)，保留本機分支。\n" + list)) return [];
        foreach (var (key, check) in targets)
        {
            var extra = check.Extra ?? [];
            if (extra.Length > 0 && !Confirm("刪除額外檔案", $"這些未納入 Git 的檔案將無法從分支復原。確定刪除？\n" + string.Join("\n", extra))) continue;
            try { await Current.Remove(key, false, extra); inspections.Remove(key); }
            catch (Exception ex) { errors.Add(key + " " + Safe(ex.Message)); }
        }
        return errors.ToArray();
    }
}
