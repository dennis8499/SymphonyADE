using System.Security.Cryptography;
using System.Text.Json;
using System.Text.Json.Nodes;

namespace SymphonyADE;

public sealed class CodexEnvironmentService : ICodexEnvironmentService
{
    public async Task<CodexReadiness> Check(string cwd, RunSettings settings, CancellationToken ct)
    {
        using var timeout = CancellationTokenSource.CreateLinkedTokenSource(ct);
        timeout.CancelAfter(TimeSpan.FromSeconds(35));
        try
        {
            await using var session = new CodexSession(settings);
            return await session.CheckEnvironment(cwd, timeout.Token);
        }
        catch (Exception ex) when (!ct.IsCancellationRequested)
        {
            return new(ex is CodexBlockedException block ? block.State : CodexState.Unavailable, Describe(ex));
        }
    }

    internal static string Describe(Exception ex)
    {
        var message = ex.Message.ToLowerInvariant();
        if (ex is CodexBlockedException) return ex.Message;
        if (ex is FileNotFoundException) return "找不到 Codex CLI，請確認原生 codex.exe 路徑。";
        if (message.Contains("certificate") || message.Contains("tls") || message.Contains("ssl"))
            return "Codex TLS 憑證驗證失敗，請確認企業根憑證及 CODEX_CA_CERTIFICATE。";
        if (message.Contains("proxy") || message.Contains("407")) return "Codex Proxy 連線失敗，請確認 Windows 代理伺服器設定。";
        if (message.Contains("unauthorized") || message.Contains("401") || message.Contains("login") || message.Contains("sso"))
            return "登入已失效，請在 Codex CLI 重新登入或完成公司 SSO。";
        if (ex is OperationCanceledException or TimeoutException || message.Contains("timed out") || message.Contains("逾時"))
            return "Codex 連線逾時，請確認網路及 Proxy 後重新檢查。";
        if (ex is InvalidDataException) return RunSettings.Redact(ex.Message);
        return "無法確認 Codex 執行環境，請檢查 CLI 版本、登入、網路及管理政策後重試。";
    }

    public static Dictionary<string, string> Network(Func<string, string?>? read = null)
    {
        read ??= Environment.GetEnvironmentVariable;
        var result = new Dictionary<string, string>();
        foreach (var key in new[] { "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY" })
            result[key] = string.IsNullOrWhiteSpace(read(key)) ? "未設定" : "已設定";
        foreach (var key in new[] { "CODEX_CA_CERTIFICATE", "SSL_CERT_FILE" })
        {
            var file = read(key);
            if (string.IsNullOrWhiteSpace(file)) { result[key] = "未設定"; continue; }
            try
            {
                using var stream = File.OpenRead(file);
                result[key] = stream.Length > 0 ? "可讀取" : "檔案為空";
            }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException or ArgumentException or NotSupportedException)
            { result[key] = "不存在或無法讀取"; }
        }
        return result;
    }
}

public sealed partial class CodexSession : ICheckedCodexSession
{
    public Action<CodexReadiness>? EnvironmentChecked { get; set; }
    public JsonObject? ExecutionPolicy { get; set; }
    string version = "";
    CodexReadiness? verified;
    string? workspaceId;
    async Task<JsonNode?> OptionalRead(string method, object args, CancellationToken ct)
    {
        using var timeout = CancellationTokenSource.CreateLinkedTokenSource(ct);
        timeout.CancelAfter(TimeSpan.FromSeconds(5));
        try { return await Call(method, args, timeout.Token); }
        catch (Exception e) when (!ct.IsCancellationRequested &&
            e is InvalidOperationException or TimeoutException or OperationCanceledException) { return null; }
    }
    static string Fingerprint(params string[] parts) =>
        Convert.ToHexString(SHA256.HashData(JsonSerializer.SerializeToUtf8Bytes(parts)));

    internal static CodexIdentity Identify(JsonNode response, string provider, JsonNode? active, out string? workspace)
    {
        workspace = null;
        var account = response["account"];
        var type = Text(account, "type");
        if (account == null && response["requiresOpenaiAuth"]?.GetValue<bool>() != false)
            throw new CodexBlockedException(CodexState.LoginRequired, "請先在 Codex CLI 登入，企業帳號請完成 SSO。");
        if (type != "chatgpt")
        {
            if (type == "") type = "provider";
            return new(type, null, null, null, Fingerprint(type, provider), true);
        }
        var user = Text(response, "userId");
        var email = Text(account, "email");
        var at = email.IndexOf('@');
        string? masked = at > 0 ? email[..1] + "***" + email[at..] : null;
        workspace = response["workspaceRouting"]?["chatgptAccountId"]?.ToString() ??
            active?["selectedWorkspaceAccountId"]?.ToString();
        var selected = workspace;
        var name = account?["workspaceName"]?.ToString() ?? (active?["workspaces"] as JsonArray)?
            .FirstOrDefault(w => w?["accountId"]?.ToString() == selected)?["name"]?.ToString();
        var stable = (user != "" || email != "") && !string.IsNullOrWhiteSpace(workspace);
        return new(type, account?["planType"]?.ToString(), masked, name,
            Fingerprint(type, user != "" ? user : email, workspace ?? name ?? ""), stable);
    }

    async Task<CodexIdentity> Identity(string provider, CancellationToken ct)
    {
        var account = await Call("account/read", new { refreshToken = false }, ct);
        JsonNode? active = null;
        if (Text(account["account"], "type") == "chatgpt" &&
            (account["workspaceRouting"]?["chatgptAccountId"] == null || account["account"]?["workspaceName"] == null))
        {
            var logins = await OptionalRead("accountSession/list", new { refreshWorkspaceMetadata = false }, ct);
            active = (logins?["sessions"] as JsonArray)?.FirstOrDefault(s => s?["isActive"]?.GetValue<bool>() == true);
            if (active?["userId"] != null && account["userId"] != null &&
                Text(active, "userId") != Text(account, "userId")) active = null;
        }
        return Identify(account, provider, active, out workspaceId);
    }

    async Task<PermissionChoice[]?> Profiles(string cwd, CancellationToken ct)
    {
        var list = new List<PermissionChoice>();
        var cursors = new HashSet<string>();
        string? cursor = null;
        try
        {
            do
            {
                var page = await OptionalRead("permissionProfile/list", new { cwd, cursor }, ct);
                if (page == null) return null;
                foreach (var item in page["data"]?.AsArray() ?? [])
                    if (Text(item, "id") is { Length: > 0 } id)
                        list.Add(new(id, item?["allowed"]?.GetValue<bool>() == true, item?["description"]?.ToString()));
                cursor = page["nextCursor"]?.ToString();
            } while (!string.IsNullOrEmpty(cursor) && cursors.Add(cursor));
            return [.. list];
        }
        catch (Exception e) when (e is InvalidOperationException or TimeoutException) { return null; }
    }

    async Task<CodexUsage?> Usage(string? model, CancellationToken ct)
    {
        using var timeout = CancellationTokenSource.CreateLinkedTokenSource(ct);
        timeout.CancelAfter(TimeSpan.FromSeconds(8));
        try
        {
            var result = await Call("account/rateLimits/read", new { threadId }, timeout.Token);
            if (workspaceId != null && result["accountId"] is { } id && id.ToString() != workspaceId) return null;
            return CodexUsageMonitor.Read(result, model);
        }
        catch (Exception e) when (!ct.IsCancellationRequested &&
            e is InvalidOperationException or TimeoutException or OperationCanceledException or JsonException or FormatException)
        { return null; }
    }

    internal async Task<CodexReadiness> CheckEnvironment(string cwd, CancellationToken ct)
    {
        await Connect(cwd, ct, inspect: true, includeProvider: true);
        var cfg = (await Call("config/read", new { cwd, includeLayers = false }, ct))["config"]!;
        var req = await Requirements(ct);
        return await Evaluate(cwd, cfg, req, ct);
    }

    async Task<JsonNode?> Requirements(CancellationToken ct)
    {
        var result = await Call("configRequirements/read", null, ct);
        if (result is not JsonObject obj || !obj.ContainsKey("requirements") || obj["requirements"] is not (null or JsonObject))
            throw new InvalidDataException("無法驗證企業管理政策，請更新 CLI 後重試。");
        return obj["requirements"];
    }

    async Task<CodexReadiness> Evaluate(string cwd, JsonNode cfg, JsonNode? req, CancellationToken ct)
    {
        var requested = settings.Effective();
        var provider = (requested["model_provider"] ?? cfg["model_provider"])?.ToString() ?? "openai";
        var locks = new Dictionary<string, string>();
        var warnings = new List<string>();
        var profiles = await Profiles(cwd, ct);
        CodexIdentity? identity = null;
        try
        {
            var resolved = CodexPolicy.Resolve(requested, req, cfg, profiles, locks, warnings);
            identity = await Identity(provider, ct);
            CodexPolicy.VerifyLogin(identity, workspaceId, cfg, req);
            if (!identity.CanResume) warnings.Add("無法確認工作區識別碼，將使用新對話。");
            if (identity.Method == "chatgpt" && provider == "openai" && requested["model"] is { } model)
            {
                var catalog = await Models(null, ct);
                var entry = catalog.FirstOrDefault(m => m.Model == model.ToString());
                if (entry == null)
                    throw new InvalidDataException("指定模型不在此帳號可用的清單中，請重新整理模型或恢復繼承。");
                if (requested["model_reasoning_effort"] is { } effort && entry.Efforts.Length > 0 &&
                    !entry.Efforts.Contains(effort.ToString()))
                    throw new InvalidDataException("指定的推理強度不適用於所選模型，請調整執行環境。");
            }
            var inherited = cfg["model"]?.ToString();
            var usage = identity?.Method == "chatgpt" ? await Usage(requested["model"]?.ToString() ?? inherited, ct) : null;
            if (identity?.Method == "chatgpt" && usage == null) warnings.Add("無法取得使用額度");
            var state = usage?.Available == false ? CodexState.Exhausted :
                warnings.Count > 0 ? CodexState.Restricted : CodexState.Ready;
            string message = state == CodexState.Exhausted ? usage?.Reason ?? "額度不足" :
                state == CodexState.Ready ? "已就緒" : string.Join("、", warnings);
            if ((resolved["default_permissions"] ?? resolved["sandbox_mode"])?.ToString() is not ("danger-full-access" or ":danger-full-access") &&
                Text(await Call("windowsSandbox/readiness", null, ct), "status") != "ready")
            {
                state = CodexState.Unavailable;
                message = "請先在 Codex CLI 設定 Windows 沙箱。";
            }
            return new(state, message, identity, version, provider, usage, profiles, [.. warnings], locks,
                CodexPolicy.CanRunHooks(req, cfg)) { Effective = resolved, InheritedModel = inherited };
        }
        catch (Exception e) when (e is InvalidDataException or CodexBlockedException)
        {
            return new(e is CodexBlockedException b ? b.State : CodexState.PolicyBlocked, e.Message,
                identity, version, provider, null, profiles, [.. warnings], locks, false);
        }
    }

    async Task VerifyIdentity(CancellationToken ct)
    {
        if (verified?.Identity is not { } previous) return;
        CodexIdentity current;
        try { current = await Identity(verified.Provider!, ct); }
        catch (CodexBlockedException e) when (e.State == CodexState.LoginRequired)
        {
            EnvironmentChecked?.Invoke(verified with { State = e.State, Message = e.Message, Identity = null, Usage = null });
            throw;
        }
        if (current.Fingerprint != previous.Fingerprint)
        {
            EnvironmentChecked?.Invoke(verified with { Identity = current, Usage = null, State = CodexState.Changed });
            throw new CodexBlockedException(CodexState.Changed, "Codex 登入身分已變更，請重新確認。");
        }
    }
}
