using System.Diagnostics;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;
using Tomlyn;
using Tomlyn.Model;
using Tomlyn.Parsing;
using Tomlyn.Syntax;

namespace SymphonyADE;

// Only local overrides are persisted. The CLI reads its own user and trusted project
// layers on each launch. These defaults intentionally match the original launcher.
public sealed record RunSettings(string Executable, Overrides? Workspace = null, Overrides? Project = null, bool Big5First = false)
{
    public SelectedSkill[] Skills { get; init; } = [];
    public const string Restricted = """
        sandbox_mode = "workspace-write"
        approval_policy = "on-request"
        web_search = "disabled"

        [sandbox_workspace_write]
        network_access = false
        writable_roots = []
        exclude_tmpdir_env_var = true
        exclude_slash_tmp = true

        [features]
        hooks = false
        apps = false
        plugins = false
        multi_agent = false
        multi_agent_v2 = false
        request_permissions_tool = false

        [symphony]
        mcp = false
        tools_approval = "inherit"
        """;
    public const string Development = """
        sandbox_mode = "workspace-write"
        approval_policy = "on-request"
        approvals_reviewer = "user"
        web_search = "live"

        [sandbox_workspace_write]
        network_access = true
        writable_roots = []
        exclude_tmpdir_env_var = true
        exclude_slash_tmp = true

        [features]
        hooks = true
        apps = true
        plugins = true
        multi_agent = true
        multi_agent_v2 = false
        request_permissions_tool = true

        [symphony]
        mcp = true
        tools_approval = "writes"
        """;

    public static JsonObject Parse(string? text)
    {
        if (string.IsNullOrWhiteSpace(text)) return [];
        try
        {
            var table = TomlSerializer.Deserialize<TomlTable>(text)!;
            var obj = JsonSerializer.SerializeToNode(table)!.AsObject();
            Check(obj);
            return obj;
        }
        catch (TomlException e) { throw new InvalidDataException($"TOML 格式錯誤，請檢查第 {(e.Span?.Start.Line ?? 0) + 1} 行。", e); }
    }

    const string SecretPattern = @"(?i)\b(bearer\s+\S+|glpat-\S+|sk-[a-z0-9_-]{18,}|(?:api[_-]?key|access[_-]?token|password|secret)\s*=\s*['""]?[\w.+/-]{6,})";

    public static string Redact(string text) => Regex.Replace(Regex.Replace(text, SecretPattern, "[已遮蔽]"),
        @"(?i)\b(https?://)[^/\s@]+@", "$1[已遮蔽]@");

    static void Check(JsonNode? node)
    {
        if (node is JsonValue v && v.TryGetValue<string>(out var s) &&
            (Regex.IsMatch(s, SecretPattern) || Uri.TryCreate(s, UriKind.Absolute, out var url) && url.UserInfo.Length != 0))
            throw new InvalidDataException("請移除明文憑證，改用環境變數名稱引用。");
        if (node is JsonArray list) foreach (var child in list) Check(child);
        if (node is not JsonObject o) return;
        foreach (var (name, value) in o)
        {
            if (name == "env_http_headers" && value is JsonObject headers &&
                headers.All(h => h.Value is JsonValue field && field.TryGetValue<string>(out var env) &&
                    Regex.IsMatch(env, "^[a-zA-Z_][a-zA-Z_0-9]*$"))) continue;
            if (Regex.IsMatch(name, @"(?i)(^|_)(token|password|secret|api_key|authorization|http_headers|experimental_bearer_token)$") ||
                name is "env" && value is JsonObject { Count: > 0 })
                throw new InvalidDataException("請移除明文憑證或環境變數值，改用環境變數名稱引用。");
            Check(value);
        }
    }

    public static void Merge(JsonObject target, JsonObject source)
    {
        foreach (var (k, v) in source)
            if (v is JsonObject sub && target[k] is JsonObject obj) Merge(obj, sub);
            else target[k] = v?.DeepClone();
    }

    public JsonObject Effective()
    {
        var obj = Parse(Restricted);
        Merge(obj, Parse(Workspace?.Toml));
        Merge(obj, Parse(Project?.Toml));
        if (obj["features"]?["multi_agent_v2"]?.GetValue<bool>() == true &&
            obj["agents"]?["enabled"] is JsonValue enabled &&
            enabled.TryGetValue<bool>(out var agentToolsEnabled) && !agentToolsEnabled)
            throw new InvalidDataException("Multi-Agent V2 需要 agents.enabled=true；目前設定已停用子 Agent 工具。請啟用 agents.enabled 或關閉 V2。");
        if (obj["agents"] is JsonObject agents &&
            agents.TryGetPropertyValue("max_concurrent_threads_per_session", out var childAgentLimit) &&
            childAgentLimit is not null &&
            (childAgentLimit is not JsonValue limitValue || !limitValue.TryGetValue<long>(out var limit) ||
             limit < 1))
            throw new InvalidDataException("子 Agent 並行上限必須是正整數，或留白沿用 CLI 預設。");
        if (obj.Any(p => p.Key is "forced_chatgpt_workspace_id" or "forced_login_method" or "cli_auth_credentials_store" or "chatgpt_base_url"))
            throw new InvalidDataException("請在 Codex CLI 或企業管理政策中設定登入方式與工作區。");
        if (obj["default_permissions"] is { } profile && string.IsNullOrWhiteSpace(profile.GetValue<string>()))
            throw new InvalidDataException("請選擇有效的 Codex 權限設定檔。");
        var ade = obj["symphony"]!.AsObject();
        if (ade.Any(p => p.Key is not ("mcp" or "tools_approval")) ||
            ade["tools_approval"]?.ToString() is not ("inherit" or "prompt" or "writes" or "auto" or "approve"))
            throw new InvalidDataException("無效的 symphony 工具設定。");
        _ = ade["mcp"]!.GetValue<bool>();
        if (obj["sandbox_mode"]?.ToString() is not ("read-only" or "workspace-write" or "danger-full-access"))
            throw new InvalidDataException("無效的沙箱模式。");
        if (obj["approval_policy"] is JsonObject approval && approval["granular"] is JsonObject granular)
        {
            granular["request_permissions"] ??= false;
            granular["skill_approval"] ??= false;
        }
        else if (obj["approval_policy"]?.ToString() is not ("never" or "on-request"))
            throw new InvalidDataException("請使用 on-request、never 或 granular 核准策略。");
        return obj;
    }

    // Convert one top-level table at a time. Dots in plugin ids must not become
    // path separators on the CLI. Arguments are passed directly, never via a shell.
    public static string Literal(JsonNode? value) => value switch
    {
        JsonObject o => "{" + string.Join(", ", o.Select(e => Literal(e.Key) + " = " + Literal(e.Value))) + "}",
        JsonArray a => "[" + string.Join(", ", a.Select(Literal)) + "]",
        JsonValue v when v.TryGetValue<string>(out var s) => "\"" + Regex.Replace(s, "[\\x00-\\x1f\\x7f\"\\\\]",
            m => m.Value switch { "\"" => "\\\"", "\\" => "\\\\", _ => $"\\u{(int)m.Value[0]:X4}" }) + "\"",
        JsonValue v => v.ToJsonString(),
        _ => throw new InvalidDataException("TOML 不接受空值。")
    };

    public void Configure(ProcessStartInfo info, JsonObject? resolved = null)
    {
        CodexBinary.FilterEnvironment(info);
        var config = resolved?.DeepClone().AsObject() ?? Effective();
        if (config["default_permissions"] != null)
        {
            config.Remove("sandbox_mode");
            config.Remove("sandbox_workspace_write");
        }
        if (!config["symphony"]!["mcp"]!.GetValue<bool>() && config["mcp_servers"] is JsonObject servers)
            foreach (var (_, server) in servers) server!["enabled"] = false;
        foreach (var (name, value) in config)
        {
            if (name == "symphony") continue;
            if (!Regex.IsMatch(name, "^[a-zA-Z_][a-zA-Z_0-9-]*$")) throw new InvalidDataException("無效的 Codex 設定名稱。");
            info.ArgumentList.Add("-c");
            info.ArgumentList.Add(name + "=" + Literal(value));
        }
        if (info.ArgumentList.Sum(x => x.Length + x.Count(c => c is '"' or '\\') + 3) > 31000)
            throw new InvalidDataException("設定超過 Windows 命令列長度，請將大型定義移到本機 Codex 設定。");
    }

    // Edit only the requested scalar. Keep unrelated TOML comments, tables,
    // arrays and unknown options exactly as typed, even on a form round trip.
    public static string Edit(string text, string key, JsonNode? value)
    {
        if (!Regex.IsMatch(key, "^[a-z_][a-z_0-9]*(\\.[a-z_][a-z_0-9]*)*$"))
            throw new InvalidDataException("無效的設定鍵。");
        Parse(text);
        var doc = SyntaxParser.ParseStrict(text);
        static string Name(KeySyntax name) => string.Join(".", new[] { name.Key!.ToString().Trim().Trim('\'', '"') }
            .Concat(name.DotKeys.Select(d => d.Key!.ToString().Trim().Trim('\'', '"'))));
        string? Replace(IEnumerable<KeyValueSyntax> entries, string prefix)
        {
            foreach (var item in entries)
            {
                var path = prefix + Name(item.Key!);
                if (path != key) continue;
                if (value == null)
                    return text.Remove(item.Key!.Span.Start.Offset, item.Value!.Span.End.Offset + 1 - item.Key.Span.Start.Offset);
                var span = item.Value!.Span;
                return text[..span.Start.Offset] + Literal(value) + text[(span.End.Offset + 1)..];
            }
            return null;
        }
        var result = Replace(doc.KeyValues, "");
        foreach (var table in doc.Tables)
            result ??= Replace(table.Items, Name(table.Name!) + ".");
        if (result == null && value != null)
        {
            var dot = key.LastIndexOf('.');
            string group = dot < 0 ? "" : key[..dot];
            var section = doc.Tables.FirstOrDefault(t => Name(t.Name!) == group);
            if (section != null)
            {
                int pos = text.IndexOf('\n', section.CloseBracket!.Span.End.Offset);
                var line = key[(dot + 1)..] + " = " + Literal(value) + "\n";
                result = pos < 0 ? text + "\n" + line : text.Insert(pos + 1, line);
            }
            else result = key + " = " + Literal(value) + "\n" + text;
        }
        result ??= text;
        var parsed = Parse(result);
        JsonNode? actual = parsed;
        foreach (var part in key.Split('.')) actual = actual?[part];
        if (!JsonNode.DeepEquals(actual, value)) throw new InvalidDataException("請在進階編輯器中調整這個內嵌設定。");
        return string.IsNullOrWhiteSpace(result) ? "" : result;
    }
}
