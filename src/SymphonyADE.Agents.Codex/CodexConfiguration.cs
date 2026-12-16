using System.Diagnostics;
using System.Text;
using System.Text.Json.Nodes;

namespace SymphonyADE;

public sealed record CodexModel(string Model, string DisplayName, string[] Efforts, string? DefaultEffort, bool IsDefault);
public sealed record CodexModelCatalog(CodexModel[] Models, string? LocalModel, string? LocalEffort);

public sealed partial class CodexSession
{
    static readonly object ClientInfo = new
    {
        name = "symphonyade", title = "SymphonyADE",
        version = (System.Reflection.Assembly.GetEntryAssembly()?.GetName().Version ??
            typeof(CodexSession).Assembly.GetName().Version)!.ToString(3)
    };
    JsonObject policy = null!;
    bool Enabled(string name) => policy["features"]?[name]?.GetValue<bool>() == true;
    bool Mcp => policy["symphony"]!["mcp"]!.GetValue<bool>();
    string ToolMode => Text(policy["symphony"], "tools_approval");

    static ProcessStartInfo ProcessInfo(string cwd, RunSettings settings) => new(CodexBinary.Find(settings.Executable))
    {
        WorkingDirectory = cwd,
        UseShellExecute = false,
        CreateNoWindow = true,
        RedirectStandardInput = true,
        RedirectStandardOutput = true,
        RedirectStandardError = true,
        StandardInputEncoding = new UTF8Encoding(false),
        StandardOutputEncoding = new UTF8Encoding(false, true),
        StandardErrorEncoding = Encoding.UTF8
    };

    // No thread or turn is created when validating settings.
    public static async Task Validate(string cwd, RunSettings settings, CancellationToken ct, JsonObject? resolved = null)
    {
        var info = ProcessInfo(cwd, settings);
        settings.Configure(info, resolved);
        foreach (var arg in new[] { "app-server", "--strict-config", "--print-startup-config",
            "--startup-client-info", System.Text.Json.JsonSerializer.Serialize(ClientInfo) }) info.ArgumentList.Add(arg);
        using var process = Process.Start(info)!;
        process.StandardInput.Close();
        using var stop = ct.Register(() => { try { process.Kill(true); } catch (InvalidOperationException) { } });
        var output = process.StandardOutput.ReadToEndAsync(ct);
        var error = process.StandardError.BaseStream.CopyToAsync(Stream.Null, ct);
        await Task.WhenAll(output, error, process.WaitForExitAsync(ct));
        if (process.ExitCode == 0)
        {
            var startup = JsonNode.Parse(await output);
            CheckRequirements(resolved ?? settings.Effective(), startup?["configRequirements"]);
            return;
        }
        var message = "Codex 無法接受這份設定，請核對版本、欄位及管理政策。";
        // Report schema diagnostics, never include values or raw config.
        try
        {
            var detail = JsonNode.Parse(await output)?["error"]?["data"]?["detail"]?.ToString() ?? "";
            var match = System.Text.RegularExpressions.Regex.Match(detail, @"(?:unknown|duplicate|missing) field .([a-zA-Z0-9_.-]+)");
            if (match.Success) message += " 請檢查 " + match.Groups[1].Value;
        }
        catch (System.Text.Json.JsonException) { }
        throw new InvalidDataException(message);
    }

    internal static void CheckRequirements(JsonObject config, JsonNode? requirements)
    {
        if (requirements == null) return;
        foreach (var (key, rule) in new[] { ("sandbox_mode","allowedSandboxModes"),
            ("approvals_reviewer","allowedApprovalsReviewers"),
            ("approval_policy","allowedApprovalPolicies"), ("web_search","allowedWebSearchModes"),
            ("model_provider","allowedModelProviders") })
        {
            if (key == "sandbox_mode" && config["default_permissions"] != null) continue;
            if (requirements[rule] is JsonArray allowed && config[key] is { } value &&
                !allowed.Any(a => JsonNode.DeepEquals(a, value)))
                throw new InvalidDataException($"管理政策不允許指定的 {key}。");
        }
        if (requirements["featureRequirements"] is JsonObject pinned)
            foreach (var (feature, value) in pinned)
                if (config["features"]?[feature] is { } choice && !JsonNode.DeepEquals(value, choice))
                    throw new InvalidDataException($"管理政策已固定 features.{feature}。");
    }

    async Task<string> Connect(string cwd, CancellationToken ct, bool inspect = false, bool includeProvider = false)
    {
        var start = ProcessInfo(cwd, settings);
        if (inspect)
        {
            CodexBinary.FilterEnvironment(start);
            if (includeProvider)
            {
                var selected = settings.Effective();
                foreach (var key in new[] { "model_provider", "model_providers" })
                    if (selected[key] is { } value)
                    {
                        start.ArgumentList.Add("-c");
                        start.ArgumentList.Add(key + "=" + RunSettings.Literal(value));
                    }
            }
        }
        else settings.Configure(start, ExecutionPolicy);
        start.ArgumentList.Add("app-server");
        start.ArgumentList.Add("--stdio");
        child = Process.Start(start)!;
        _ = child.StandardError.BaseStream.CopyToAsync(Stream.Null, readerStop.Token);
        pump = Read(child);
        var init = await Call("initialize", new
        {
            clientInfo = ClientInfo,
            capabilities = new { experimentalApi = true }
        }, ct);
        await Send(new { method = "initialized" }, ct);
        return version = Text(init, "userAgent").Split(' ')[0];
    }

    public async Task<CodexModelCatalog> ListModels(string cwd, CancellationToken ct)
    {
        // Read the CLI's own values for inheritance, without applying the draft or starting a thread.
        await Connect(cwd, ct, inspect: true);
        var config = (await Call("config/read", new { cwd, includeLayers = false }, ct))["config"];
        var provider = settings.Effective()["model_provider"]?.GetValue<string>();
        var models = await Models(provider, ct);
        return new(models, config?["model"]?.GetValue<string>(), config?["model_reasoning_effort"]?.GetValue<string>());
    }

    Task<CodexModel[]> Models(string? modelProvider, CancellationToken ct) =>
        ReadModels(cursor => Call("model/list", new { cursor, modelProvider, includeHidden = false }, ct));

    internal static async Task<CodexModel[]> ReadModels(Func<string?, Task<JsonNode>> readPage)
    {
        var models = new List<CodexModel>();
        var seen = new HashSet<string>();
        var cursors = new HashSet<string>();
        string? cursor = null;
        do
        {
            var page = await readPage(cursor);
            foreach (var item in page["data"]?.AsArray().OfType<JsonObject>() ?? [])
            {
                string model = Text(item, "model");
                if (item["hidden"]?.GetValue<bool>() == true || string.IsNullOrWhiteSpace(model) || !seen.Add(model)) continue;
                var efforts = item["supportedReasoningEfforts"]?.AsArray().OfType<JsonObject>()
                    .Select(e => Text(e, "reasoningEffort")).Where(e => !string.IsNullOrWhiteSpace(e)).Distinct().ToArray() ?? [];
                models.Add(new(model, Text(item, "displayName"), efforts, item["defaultReasoningEffort"]?.GetValue<string>(),
                    item["isDefault"]?.GetValue<bool>() == true));
            }
            cursor = page["nextCursor"]?.GetValue<string>();
        } while (!string.IsNullOrEmpty(cursor) && cursors.Add(cursor));
        return models.ToArray();
    }

    public async Task<object> Inspect(string cwd, CancellationToken ct)
    {
        string version = await Connect(cwd, ct, true, includeProvider: true);
        var read = await Call("config/read", new { cwd, includeLayers = true }, ct);
        var cfg = read["config"]!;
        var req = await Requirements(ct);
        var environment = await Evaluate(cwd, cfg, req, ct);
        var ready = await Call("windowsSandbox/readiness", null, ct);
        var warnings = new List<string>();
        async Task<JsonArray> List(string method, object args, string prop = "data")
        {
            try { return (await Call(method, args, ct))[prop]?.AsArray() ?? []; }
            catch (Exception e) when (e is InvalidOperationException or TimeoutException) { warnings.Add(method + " 無法取得"); return []; }
        }
        var dirs = new { cwds = new[] { cwd } };
        var skills = (await List("skills/list", dirs)).SelectMany(d => d!["skills"]!.AsArray());
        var hooks = (await List("hooks/list", dirs)).SelectMany(d => d!["hooks"]!.AsArray());
        var plugins = (await List("plugin/installed", dirs, "marketplaces")).SelectMany(m => m!["plugins"]!.AsArray());
        CodexModel[] models;
        try { models = await Models(null, ct); }
        catch (Exception e) when (e is InvalidOperationException or TimeoutException)
        {
            warnings.Add("model/list 無法取得");
            models = [];
        }
        var apps = await List("app/installed", new { forceRefresh = false }, "apps");
        var names = new[] { "model", "model_reasoning_effort", "approval_policy", "approvals_reviewer", "web_search", "sandbox_mode", "default_permissions" };
        var local = new JsonObject();
        foreach (var k in names) if (cfg[k] is JsonValue) local[k] = cfg[k]!.DeepClone();
        var features = new JsonObject();
        foreach (string key in new[] { "hooks", "plugins", "apps", "multi_agent", "multi_agent_v2", "request_permissions_tool" })
            if (cfg["features"]?[key] is JsonValue flag) features[key] = flag.DeepClone();
        local["features"] = features;
        if (cfg["sandbox_workspace_write"]?["network_access"] is JsonValue net)
            local["sandbox_workspace_write"] = new JsonObject { ["network_access"] = net.DeepClone() };
        return new
        {
            version,
            environment,
            network = CodexEnvironmentService.Network(),
            sandbox = Text(ready, "status"),
            warnings,
            local,
            apps = apps.Select(a => Text(a, "runtimeName") + (a?["callable"]?.GetValue<bool>() == true ? " · 可用" : " · 未連接")),
            layers = read["layers"]?.AsArray().Select(l => new { type = Text(l?["name"], "type"), active = l?["disabledReason"] == null }),
            requirements = new { sandbox = req?["allowedSandboxModes"], search = req?["allowedWebSearchModes"],
                approval = req?["allowedApprovalPolicies"], reviewer = req?["allowedApprovalsReviewers"],
                login = req?["allowedLoginMethods"], provider = req?["allowedModelProviders"] },
            mcp = cfg["mcp_servers"]?.AsObject().Where(p => p.Value?["enabled"]?.GetValue<bool>() != false).Select(p => p.Key).ToArray() ?? [],
            models = models.Select(m => m.Model),
            skills = skills.Where(s => s?["enabled"]?.GetValue<bool>() == true).Select(s => Text(s, "name")),
            plugins = plugins.Where(p => p?["enabled"]?.GetValue<bool>() == true).Select(p => Text(p, "id")),
            hooks = hooks.Select(h => Text(h, "eventName") + " · " + Text(h, "trustStatus"))
        };
    }

    async Task<List<JsonNode>> Servers(string? id, CancellationToken ct)
    {
        var items = new List<JsonNode>();
        string? cursor = null;
        do
        {
            var page = await Call("mcpServerStatus/list", new { threadId = id, cursor, detail = "toolsAndAuthOnly" }, ct);
            items.AddRange(page["data"]!.AsArray().OfType<JsonNode>());
            cursor = page["nextCursor"]?.ToString();
        } while (!string.IsNullOrEmpty(cursor));
        return items;
    }

    internal static JsonObject ToolRules(JsonNode? existing, string mode, string? reviewer = null)
    {
        var patch = new JsonObject();
        if (mode != "inherit")
        {
            string Rule(string current) => current == "prompt" && mode == "writes" ? current : mode;
            patch["default_tools_approval_mode"] = Rule(Text(existing, "default_tools_approval_mode"));
            if (existing?["tools"] is JsonObject tools)
            {
                var entries = new JsonObject();
                foreach (var (k, tool) in tools)
                {
                    var current = tool?["approval_mode"] ?? existing["default_tools_approval_mode"];
                    var value = new JsonObject { ["approval_mode"] = Rule(current?.ToString() ?? "") };
                    if (reviewer != null) value["approvals_reviewer"] = reviewer;
                    entries[k] = value;
                }
                patch["tools"] = entries;
            }
        }
        if (reviewer != null) patch["approvals_reviewer"] = reviewer;
        return patch;
    }

    async Task<JsonObject> Options(JsonNode cfg, CancellationToken ct)
    {
        var options = policy.DeepClone().AsObject();
        options.Remove("symphony");
        var mcp = new JsonObject();
        foreach (var (name, server) in cfg["mcp_servers"]?.AsObject() ?? [])
        {
            if (!Mcp) mcp[name] = new JsonObject { ["enabled"] = false };
            else if (ToolMode != "inherit") mcp[name] = ToolRules(server, ToolMode);
        }
        var plugins = new JsonObject();
        if (!Enabled("plugins"))
            foreach (var (name, _) in cfg["plugins"]?.AsObject() ?? [])
                plugins[name] = new JsonObject { ["enabled"] = false };
        else if (Mcp && ToolMode != "inherit")
        {
            foreach (var item in await Servers(null, ct))
            {
                var plugin = Text(item, "pluginId");
                if (plugin == "") continue;
                var name = Text(item, "name");
                if (name.StartsWith(plugin + ":", StringComparison.Ordinal)) name = name[(plugin.Length + 1)..];
                plugins[plugin] ??= new JsonObject { ["mcp_servers"] = new JsonObject() };
                plugins[plugin]!["mcp_servers"]![name] = ToolRules(cfg["plugins"]?[plugin]?["mcp_servers"]?[name], ToolMode);
            }
        }
        var extra = new JsonObject { ["mcp_servers"] = mcp, ["plugins"] = plugins };
        if (Enabled("apps") && ToolMode != "inherit")
        {
            var apps = new JsonObject();
            string? reviewer = policy["approvals_reviewer"]?.ToString();
            apps["_default"] = ToolRules(cfg["apps"]?["_default"], ToolMode, reviewer);
            foreach (var (key, app) in cfg["apps"]?.AsObject() ?? [])
                if (key != "_default") apps[key] = ToolRules(app, ToolMode, reviewer);
            extra["apps"] = apps;
        }
        RunSettings.Merge(options, extra);
        return options;
    }

    internal static void Verify(JsonNode session, string cwd, JsonObject config, bool implicitProfile = false)
    {
        string expected = Text(config, "sandbox_mode") switch
        {
            "workspace-write" => "workspaceWrite",
            "read-only" => "readOnly",
            "danger-full-access" => "dangerFullAccess",
            _ => throw new InvalidDataException("不支援的沙箱模式。")
        };
        var sandbox = session["sandbox"]!;
        var profile = config["default_permissions"]?.ToString();
        if (string.IsNullOrEmpty(Text(session["thread"], "id")) || !Paths.Same(Text(session, "cwd"), cwd) ||
            !JsonNode.DeepEquals(session["approvalPolicy"], config["approval_policy"]) ||
            config["approvals_reviewer"] != null && Text(session, "approvalsReviewer") != Text(config, "approvals_reviewer") ||
            (profile == null ? Text(sandbox, "type") != expected :
                Text(session["activePermissionProfile"], "id") != profile))
            throw new InvalidOperationException("Codex 未套用指定的工作目錄、核准策略或沙箱。");
        if (config["model_provider"] is { } provider && Text(session, "modelProvider") != provider.ToString() ||
            config["model"] is { } model && Text(session, "model") != model.ToString())
            throw new InvalidDataException("Codex 未套用指定的模型或供應商，請核對模型清單和管理政策。");
        if (profile != null)
        {
            string? expectedProfile = profile switch
            {
                ":read-only" => "readOnly",
                ":workspace" => "workspaceWrite",
                ":danger-full-access" => "dangerFullAccess",
                _ => null
            };
            if (expectedProfile != null && Text(sandbox, "type") != expectedProfile)
                throw new InvalidDataException("實際沙箱不符合內建權限設定檔。");
            if (!implicitProfile) return;
        }
        var write = config["sandbox_workspace_write"]!;
        if (expected == "workspaceWrite")
        {
            var roots = write["writable_roots"]!.AsArray().Select(x => Path.GetFullPath(x!.ToString(), cwd)).Append(cwd).ToArray();
            if (sandbox["networkAccess"]!.GetValue<bool>() != write["network_access"]!.GetValue<bool>() ||
                sandbox["excludeTmpdirEnvVar"]!.GetValue<bool>() != write["exclude_tmpdir_env_var"]!.GetValue<bool>() ||
                sandbox["excludeSlashTmp"]!.GetValue<bool>() != write["exclude_slash_tmp"]!.GetValue<bool>() ||
                sandbox["writableRoots"]!.AsArray().Any(r => !roots.Any(path => Paths.Same(path, r!.ToString()))))
                throw new InvalidOperationException("Codex 回報的網路或額外寫入目錄與設定不一致。");
        }
    }
}
