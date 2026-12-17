using System.Globalization;
using System.Net;
using static System.FormattableString;
using System.Net.Http.Json;
using System.Net.Security;
using System.Security.Cryptography.X509Certificates;
using System.Text.Json;
using System.Text.Json.Nodes;

namespace SymphonyADE;

public sealed class GitLabClient : IIssueTracker
{
    readonly HttpClient http;
    readonly Uri site;
    readonly X509Certificate2? ca;
    public static Uri Normalize(string url)
    {
        if (!Uri.TryCreate(url.Trim().TrimEnd('/') + "/", UriKind.Absolute, out var uri) ||
            uri.Scheme is not ("http" or "https") || uri.UserInfo != "" || uri.Query != "" ||
            uri.Fragment != "" || string.IsNullOrWhiteSpace(uri.Host))
            throw new ArgumentException("請輸入 GitLab 的 HTTP 或 HTTPS 基底網址。");
        return uri;
    }
    public GitLabClient(Connection connection, string token, HttpMessageHandler? handler = null)
    {
        site = Normalize(connection.Url);
        if (string.IsNullOrWhiteSpace(token)) throw new ArgumentException("請輸入個人存取權杖。");
        if (handler == null)
        {
            var native = new HttpClientHandler { AllowAutoRedirect = false, UseCookies = false };
            if (!string.IsNullOrWhiteSpace(connection.CaFile))
            {
                ca = X509Certificate2.CreateFromPem(File.ReadAllText(connection.CaFile));
                native.ServerCertificateCustomValidationCallback = (_, cert, _, errors) =>
                {
                    if (errors == SslPolicyErrors.None) return true;
                    if (cert == null || errors != SslPolicyErrors.RemoteCertificateChainErrors) return false;
                    using var chain = new X509Chain();
                    chain.ChainPolicy.TrustMode = X509ChainTrustMode.CustomRootTrust;
                    chain.ChainPolicy.CustomTrustStore.Add(ca);
                    chain.ChainPolicy.RevocationMode = X509RevocationMode.NoCheck;
                    chain.ChainPolicy.ApplicationPolicy.Add(new("1.3.6.1.5.5.7.3.1"));
                    return chain.Build(cert);
                };
            }
            handler = native;
        }
        http = new HttpClient(handler) { BaseAddress = new Uri(site, "api/v4/"), Timeout = TimeSpan.FromSeconds(40) };
        http.DefaultRequestHeaders.Add("PRIVATE-TOKEN", token);
        http.DefaultRequestHeaders.UserAgent.ParseAdd("SymphonyADE/1.0");
    }
    public void Dispose() { http.Dispose(); ca?.Dispose(); }

    async Task<(JsonNode Body, string? Next)> Call(string path, CancellationToken ct, object? body = null)
    {
        using var request = new HttpRequestMessage(body == null ? HttpMethod.Get : HttpMethod.Post, path);
        if (body != null) request.Content = JsonContent.Create(body);
        using var response = await http.SendAsync(request, ct);
        if (!response.IsSuccessStatusCode)
        {
            var retry = response.Headers.RetryAfter;
            var delay = retry?.Delta ?? (retry?.Date - DateTimeOffset.UtcNow);
            var message = response.StatusCode switch
            {
                HttpStatusCode.Unauthorized => "個人存取權杖已失效，請重新登入。",
                HttpStatusCode.Forbidden => "權限不足，請檢查專案角色與 api 權限。",
                HttpStatusCode.NotFound => "找不到 GitLab 資源或已失去存取權。",
                HttpStatusCode.TooManyRequests => "GitLab 暫時限制請求頻率。",
                _ => "GitLab 請求失敗，請確認網址及操作權限。"
            };
            throw new ServiceException($"{message} (HTTP {(int)response.StatusCode})", (int)response.StatusCode, delay);
        }
        var json = await response.Content.ReadFromJsonAsync<JsonNode>(ct)
            ?? throw new InvalidDataException("GitLab 未回傳資料。");
        string? next = response.Headers.TryGetValues("X-Next-Page", out var values) ? values.FirstOrDefault() ?? "" : null;
        return (json, next);
    }
    async Task<JsonNode> Get(string path, CancellationToken ct) => (await Call(path, ct)).Body;
    async Task<List<JsonNode>> Pages(string path, CancellationToken ct)
    {
        var list = new List<JsonNode>();
        var prefix = path + (path.Contains('?') ? "&" : "?") + "per_page=100&page=";
        for (int page = 1; ; page++)
        {
            var (body, next) = await Call(prefix + page.ToString(CultureInfo.InvariantCulture), ct);
            var items = body.AsArray();
            foreach (var node in items) list.Add(node ?? throw new InvalidDataException("無效的 GitLab 清單。"));
            if (next == "" || next == null && items.Count < 100) break;
            if (next != null && next != (page + 1).ToString(CultureInfo.InvariantCulture)) throw new InvalidDataException("GitLab 分頁次序錯誤。");
        }
        return list;
    }
    static long Id(JsonNode n, string name = "id") => n[name]?.GetValue<long>() ?? 0;
    static string Str(JsonNode n, string name) => n[name]?.GetValue<string>() ?? "";
    static bool Flag(JsonNode n, string name) => n[name]?.GetValue<bool>() ?? false;
    static string Escape(string s) => Uri.EscapeDataString(s);
    public async Task<Account> Authenticate(CancellationToken ct)
    {
        var u = await Get("user", ct);
        if (Id(u) <= 0 || u["bot"]?.GetValue<bool>() != false || Str(u, "state") != "active" || Flag(u, "locked"))
            throw new AccessLostException("請使用有效的個人帳號登入，不接受機器人權杖。");
        var t = await Get("personal_access_tokens/self", ct);
        if (!Flag(t, "active") || Flag(t, "revoked") || Id(t, "user_id") != Id(u) ||
            t["scopes"]?.AsArray().Any(s => s?.GetValue<string>() == "api") != true)
            throw new AccessLostException("個人存取權杖必須具備 api 權限。");
        string email = Str(u, "commit_email");
        return new(Id(u), Str(u, "username"), Str(u, "name"), email == "" ? Str(u, "email") : email);
    }

    async Task<List<Project>> Available(long? group, CancellationToken ct)
    {
        string query = group == null ? "projects?" : Invariant($"groups/{group}/projects?with_shared=false&include_subgroups=false&");
        var rows = await Pages(query + "min_access_level=30&archived=false&order_by=id&sort=asc", ct);
        List<Project> result = [];
        foreach (var item in rows)
        {
            var ns = item["namespace"];
            if (ns == null || Str(ns, "kind") != "group" || Id(ns) <= 0 || group != null && Id(ns) != group ||
                Flag(item, "archived") || item["issues_enabled"]?.GetValue<bool>() == false ||
                Str(item, "issues_access_level") == "disabled" || Str(item, "repository_access_level") == "disabled" ||
                Str(item, "default_branch") == "" || Id(item) <= 0) continue;
            string path = Str(item, "path_with_namespace");
            if (!path.Contains('/') || path[..path.LastIndexOf('/')] != Str(ns, "full_path") ||
                path.Split('/').Any(s => s is "" or "." or ".." || s.IndexOfAny(['\\', '?', '#', '%']) >= 0)) continue;
            var remote = new Uri(site, path + ".git");
            if (!site.IsBaseOf(remote) || remote.Authority != site.Authority || remote.Scheme != site.Scheme) continue;
            result.Add(new(Id(item), Id(ns), path, Str(item, "default_branch"), remote.AbsoluteUri));
        }
        return result.DistinctBy(p => p.Id).OrderBy(p => p.Path, StringComparer.Ordinal).ToList();
    }

    public async Task<Group[]> Groups(CancellationToken ct) => (await Available(null, ct))
        .Select(p => new Group(p.GroupId, p.Path[..p.Path.LastIndexOf('/')])).DistinctBy(g => g.Id).ToArray();
    public async Task<Project[]> Projects(long group, CancellationToken ct) => (await Available(group, ct)).ToArray();
    public async Task<string[]> Labels(long projectId, CancellationToken ct)
    {
        if (projectId <= 0) throw new ArgumentOutOfRangeException(nameof(projectId));
        var rows = await Pages(Invariant($"projects/{projectId}/labels?include_ancestor_groups=true"), ct);
        return rows.Where(row => !Flag(row, "archived"))
            .Select(row => Str(row, "name"))
            .Where(name => !string.IsNullOrWhiteSpace(name))
            .Distinct(StringComparer.Ordinal)
            .Order(StringComparer.Ordinal)
            .ToArray();
    }
    static Issue ParseIssue(JsonNode row, bool full)
    {
        long[] assigned = row["assignees"] is JsonArray many ? many.Select(a => a == null ? 0 : Id(a)).ToArray()
            : row["assignee"] is { } one ? [Id(one)] : [];
        return new(Id(row, "project_id"), Id(row, "iid"), Str(row, "title"), full ? Str(row, "description") : "",
            Str(row, "state"), assigned, row["labels"]?.AsArray().Select(l => l!.GetValue<string>()).ToArray() ?? [],
            Str(row, "web_url"), row["created_at"]?.GetValue<DateTimeOffset>() ?? default, row["updated_at"]?.GetValue<DateTimeOffset>());
    }
    public async Task<Issue[]> Issues(Project project, long userId, CancellationToken ct)
    {
        var rows = await Pages(Invariant($"projects/{project.Id}/issues?state=opened&scope=all&assignee_id={userId}&labels={Escape(Eligibility.Label)}&order_by=created_at&sort=asc"), ct);
        return rows.Select(i => ParseIssue(i, false)).Where(i => Eligibility.Accept(i, userId, project.Id))
            .DistinctBy(i => i.Iid).ToArray();
    }
    public async Task<Issue> Verify(Settings settings, Project project, long iid, CancellationToken ct)
    {
        if ((await Authenticate(ct)).Id != settings.User.Id || !settings.Projects.Any(p => p.Id == project.Id) ||
            !(await Projects(settings.Group.Id, ct)).Contains(project))
            throw new AccessLostException("帳戶、群組、專案或預設分支已變更。");
        var issue = ParseIssue(await Get(Invariant($"projects/{project.Id}/issues/{iid}"), ct), true);
        if (issue.Iid != iid || !Eligibility.Accept(issue, settings.User.Id, project.Id))
            throw new AccessLostException("Issue 已失去資格，請檢查指派、標籤及開啟狀態。");
        return issue;
    }
    public async Task<string[]> Branches(long projectId, CancellationToken ct) =>
        (await Pages(Invariant($"projects/{projectId}/repository/branches"), ct)).Select(n => Str(n, "name")).ToArray();
    public async Task<string?> Head(long projectId, string branch, CancellationToken ct)
    {
        try
        {
            var row = await Get(Invariant($"projects/{projectId}/repository/branches/{Escape(branch)}"), ct);
            return row["commit"]?["id"]?.GetValue<string>() ?? throw new InvalidDataException("無法取得分支 SHA。");
        }
        catch (ServiceException ex) when (ex.Status == 404) { return null; }
    }
    static Merge ParseMr(JsonNode row)
    {
        if (Id(row, "source_project_id") != Id(row, "target_project_id")) throw new AccessLostException("無法使用跨專案 MR。");
        return new(Id(row, "iid"), Id(row, "target_project_id"), Str(row, "source_branch"), Str(row, "target_branch"),
            Str(row, "sha"), Str(row, "state"), Flag(row, "draft"), row["merged_at"]?.GetValue<DateTimeOffset>(), Str(row, "web_url"));
    }
    public async Task<Merge[]> Related(long projectId, string source, string target, CancellationToken ct)
    {
        var rows = await Pages(Invariant($"projects/{projectId}/merge_requests?scope=all&state=all&source_branch={Escape(source)}"), ct);
        return rows.Where(n => Id(n, "source_project_id") == projectId && Str(n, "source_branch") == source &&
            (Str(n, "state") == "opened" || Str(n, "target_branch") == target)).Select(ParseMr).ToArray();
    }
    public async Task<Merge> ReadMr(long projectId, long iid, CancellationToken ct) =>
        ParseMr(await Get(Invariant($"projects/{projectId}/merge_requests/{iid}"), ct));
    public async Task<Merge> Draft(Job job, string title, string description, CancellationToken ct) =>
        ParseMr((await Call(Invariant($"projects/{job.Project.Id}/merge_requests"), ct, new
        {
            source_branch = job.Work!.Branch,
            target_branch = job.Target,
            title = "Draft: " + title.Trim(),
            description = description.Trim() + Invariant($"\n\nRelated issue #{job.Issue.Iid}")
        })).Body);
}
