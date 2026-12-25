using System.Collections.Concurrent;
using System.Diagnostics;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Threading.Channels;

namespace SymphonyADE;

public sealed partial class CodexSession(RunSettings settings) : IAgentSession
{
    public CodexSession(string executable) : this(new RunSettings(executable)) { }
    readonly ConcurrentDictionary<int, TaskCompletionSource<JsonNode>> calls = new();
    readonly Channel<JsonNode> events = Channel.CreateUnbounded<JsonNode>();
    readonly SemaphoreSlim writer = new(1);
    readonly CancellationTokenSource readerStop = new();
    Process? child;
    Task? pump;
    int serial;
    string? threadId, turnId;
    static string Text(JsonNode? n, string key) => n?[key]?.ToString() ?? "";
    internal static AgentEvent? ReadAgentActivity(string primaryThreadId, string method, JsonNode? data)
    {
        if (method is not ("item/started" or "item/completed")) return null;
        var item = data?["item"];
        var type = Text(item, "type");
        var eventThreadId = Text(data, "threadId");
        bool primary = eventThreadId.Length == 0 || eventThreadId == primaryThreadId;
        if (type is "collabAgentToolCall" or "subAgentActivity")
        {
            string detail, state;
            if (type == "collabAgentToolCall")
            {
                detail = Text(item, "tool");
                if (detail is not ("spawnAgent" or "sendInput" or "resumeAgent" or "wait" or "closeAgent" or
                    "sendMessage" or "followupTask" or "interruptAgent" or "listAgents")) detail = "未知操作";
                state = Text(item, "status") switch
                {
                    "inProgress" => "執行中",
                    "completed" => "已完成",
                    "failed" => "失敗",
                    "interrupted" => "已中斷",
                    _ => "狀態未識別"
                };
            }
            else
            {
                var kind = Text(item, "kind");
                detail = kind is "started" or "interacted" or "completed" or "interrupted" ? kind : "未知狀態";
                state = kind switch
                {
                    "started" => "已開始",
                    "interacted" => "進行中",
                    "completed" => "已完成",
                    "interrupted" => "已中斷",
                    _ => "狀態未識別"
                };
            }
            return new("tool", $"子 Agent · {type} · {detail} · {state}");
        }
        if (!primary) return null;
        if (type is not ("webSearch" or "mcpToolCall")) return null;
        var label = type == "webSearch" ? "網頁搜尋" : Text(item, "server") + " / " + Text(item, "tool");
        return new("tool", label + " · " + (method == "item/started" ? "執行中" : item?["status"]?.ToString() ?? "完成"));
    }

    async Task Read(Process p)
    {
        Exception error = new IOException("Codex 連線中斷。");
        try
        {
            while (await p.StandardOutput.ReadLineAsync(readerStop.Token) is { } json)
            {
                var msg = JsonNode.Parse(json)!;
                if (msg["method"] != null) { events.Writer.TryWrite(msg); continue; }
                if (msg["id"] is JsonValue v && v.TryGetValue<int>(out var id) && calls.TryRemove(id, out var call))
                {
                    if (msg["error"] != null) call.TrySetException(RequestFailure(msg["error"]!));
                    else call.TrySetResult(msg["result"] ?? new JsonObject());
                }
            }
        }
        catch (Exception ex) { error = ex; }
        finally
        {
            events.Writer.TryComplete(error);
            foreach (var value in calls.Values) value.TrySetException(error);
        }
    }
    async Task Send(object payload, CancellationToken ct)
    {
        await writer.WaitAsync(ct);
        try
        {
            var input = child!.StandardInput;
            await input.WriteLineAsync(JsonSerializer.Serialize(payload).AsMemory(), ct);
            await input.FlushAsync(ct);
        }
        finally { writer.Release(); }
    }
    async Task<JsonNode> Call(string method, object? args, CancellationToken ct)
    {
        int id = Interlocked.Increment(ref serial);
        var completion = new TaskCompletionSource<JsonNode>(TaskCreationOptions.RunContinuationsAsynchronously);
        calls[id] = completion;
        try
        {
            await Send(new { id, method, @params = args }, ct);
            return await completion.Task.WaitAsync(TimeSpan.FromSeconds(40), ct);
        }
        finally { calls.TryRemove(id, out _); }
    }
    internal static Exception RequestFailure(JsonNode error)
    {
        var info = error["codexErrorInfo"] ?? (error["data"] as JsonObject)?["codexErrorInfo"];
        var message = Text(error, "message");
        if (info?.ToString() == "usageLimitExceeded" ||
            message.Contains("hit your usage limit", StringComparison.OrdinalIgnoreCase) ||
            message.Contains("usage limit reached", StringComparison.OrdinalIgnoreCase) ||
            message.Contains("usage limit exceeded", StringComparison.OrdinalIgnoreCase))
            return new CodexBlockedException(CodexState.Exhausted, "Codex 額度已達上限，等待重新檢查。");
        if (info?.ToString() is "apiKeySpendLimitExceeded" or "projectSpendLimitExceeded" or "organizationSpendLimitExceeded")
            return new CodexBlockedException(CodexState.PolicyBlocked, "已達供應商支出上限，請核對專案或組織的預算設定。");
        if (info?.ToString() == "inferenceHookDenied")
            return new CodexBlockedException(CodexState.PolicyBlocked, "工作區的推論政策已拒絕本次請求，請洽管理員。");
        if (info?.ToString() == "unauthorized" || message.Contains("unauthorized", StringComparison.OrdinalIgnoreCase))
            return new CodexBlockedException(CodexState.LoginRequired, "Codex 登入失效，請在 CLI 重新登入。");
        if (info?.ToString() == "sandboxError")
            return new CodexBlockedException(CodexState.PolicyBlocked, "Codex 沙箱無法執行，請核對權限設定檔及管理政策。");
        if (info?.ToString() == "modelNotFound" || message.Contains("model", StringComparison.OrdinalIgnoreCase) &&
            (message.Contains("not supported", StringComparison.OrdinalIgnoreCase) ||
             message.Contains("not available", StringComparison.OrdinalIgnoreCase)))
            return new CodexBlockedException(CodexState.PolicyBlocked, "指定模型不可用，請重新整理模型清單並核對管理政策。");
        if (message.Contains("requires experimentalApi", StringComparison.OrdinalIgnoreCase) ||
            error["code"]?.ToString() == "-32601")
            return new InvalidOperationException("Codex CLI 不支援此介面，請更新至已驗證的版本。");
        var reason = new InvalidOperationException(message);
        return new InvalidOperationException("Codex 拒絕請求。" + CodexEnvironmentService.Describe(reason));
    }
    static object[] Input(string text) => [new { type = "text", text, text_elements = Array.Empty<string>() }];
    public async Task Steer(string text, CancellationToken ct)
    {
        if (turnId == null) throw new InvalidOperationException("請等候 Codex 開始執行。");
        await VerifyIdentity(ct);
        await Call("turn/steer", new { threadId, expectedTurnId = turnId, input = Input(text) }, ct);
    }

    async Task<JsonNode> Start(string cwd, string? thread, Action<AgentEvent> receive, CancellationToken ct)
    {
        await ValidateMultiAgentSettingsForRun(cwd, ct);
        await Connect(cwd, ct);
        var config = (await Call("config/read", new { cwd, includeLayers = false }, ct))["config"]!;
        verified = await Evaluate(cwd, config, await Requirements(ct), ct);
        EnvironmentChecked?.Invoke(verified);
        if (!verified.CanRun) throw new CodexBlockedException(verified.State, verified.Message);
        policy = verified.Effective!;
        if (ExecutionPolicy != null && !JsonNode.DeepEquals(policy, ExecutionPolicy))
            throw new CodexBlockedException(CodexState.PolicyBlocked, "管理政策已變更，請重新檢查後執行。");
        if (verified.Identity?.CanResume == false) thread = null;
        receive(new("status", $"Codex {version} · {verified.Provider} · {verified.Profile ?? verified.Sandbox}"));
        foreach (var warning in verified.Warnings ?? []) receive(new("status", warning));
        var options = await Options(config, ct);
        var parameters = new Dictionary<string, object>
        {
            ["cwd"] = cwd,
            ["approvalPolicy"] = policy["approval_policy"]!,
            ["config"] = options
        };
        if (verified.Profile is { } profile)
        {
            options.Remove("sandbox_mode");
            options.Remove("sandbox_workspace_write");
            options.Remove("default_permissions");
            parameters["permissions"] = profile;
        }
        else parameters["sandbox"] = policy["sandbox_mode"]!;
        if (policy["approvals_reviewer"] != null) parameters["approvalsReviewer"] = policy["approvals_reviewer"]!;
        if (policy["model"] != null) parameters["model"] = policy["model"]!;
        if (thread != null) parameters["threadId"] = thread;
        await LoadSkills(cwd, ct);
        await VerifyIdentity(ct);
        var session = await Call(thread == null ? "thread/start" : "thread/resume", parameters, ct);
        threadId = Text(session["thread"], "id");
        try
        {
            if (verified.Profile == null && Text(session["sandbox"], "type") == "workspaceWrite" &&
                session["sandbox"]?["networkAccess"]?.GetValue<bool>() == false && verified.Network == true)
            {
                policy["sandbox_workspace_write"]!["network_access"] = false;
                receive(new("status", "CLI 已將本次命令限制為離線執行。"));
            }
            Verify(session, cwd, policy, verified.Profile != null && settings.Effective()["default_permissions"] == null);
            if (Text(session, "modelProvider") != verified.Provider)
                throw new InvalidDataException("工作階段的模型供應商與檢查結果不同，請確認 CLI 及專案設定。");
        }
        catch (Exception e) when (e is InvalidDataException or InvalidOperationException)
        { throw new CodexBlockedException(CodexState.PolicyBlocked, e.Message); }
        verified = verified with { InheritedModel = session["model"]?.ToString() ?? verified.InheritedModel };
        var servers = await Servers(threadId, ct);
        if (!Mcp && servers.Any(s => (Text(s, "runtimeStatus") != "disabled" ||
                s["tools"] is JsonObject { Count: > 0 } || s["resources"] is JsonArray { Count: > 0 }) &&
                !(Enabled("apps") && Text(s, "name") == "codex_apps")))
            throw new InvalidOperationException("本工作階段需要停用外部 MCP 工具。");
        foreach (var server in servers.Where(s => Text(s, "runtimeStatus") != "disabled"))
            receive(new("tool", $"MCP · {Text(server, "name")} · {Text(server, "runtimeStatus")} · {server["tools"]?.AsObject().Count ?? 0} 項工具"));
        receive(new("status", $"{Text(session, "modelProvider")} · {Text(session, "model")} · {Text(session, "reasoningEffort")} · {verified.Profile ?? Text(session["sandbox"], "type")}"));
        return session["sandbox"]!;
    }

    public async Task Run(string cwd, string? thread, string prompt, Action<AgentEvent> receive,
        Func<Request, CancellationToken, Task<Answer>> ask, CancellationToken ct)
    {
        var sandbox = await Start(cwd, thread, receive, ct);
        receive(new("thread", threadId!));
        var turn = new Dictionary<string, object>
        {
            ["threadId"] = threadId!,
            ["cwd"] = cwd,
            ["input"] = Input(prompt).Concat(skillInputs).ToArray(),
            ["approvalPolicy"] = policy["approval_policy"]!
        };
        if (verified!.Profile is { } profile) turn["permissions"] = profile;
        else turn["sandboxPolicy"] = sandbox;
        if (policy["approvals_reviewer"] != null) turn["approvalsReviewer"] = policy["approvals_reviewer"]!;
        if (policy["model_reasoning_effort"] != null) turn["effort"] = policy["model_reasoning_effort"]!;
        await VerifyIdentity(ct);
        var started = await Call("turn/start", turn, ct);
        turnId = Text(started["turn"], "id");
        if (turnId == "") throw new InvalidDataException("Codex 沒有回傳回合識別碼。");
        var pending = new Dictionary<(string Thread, string Id), (Task Task, CancellationTokenSource Stop)>();
        var changes = new Dictionary<(string Thread, string Item), string>();
        JsonNode? terminalError = null;
        try
        {
            while (true)
            {
                var read = events.Reader.ReadAsync(ct).AsTask();
                var e = pending.Values.Any(p => !p.Task.IsCompleted) ? await read : await read.WaitAsync(TimeSpan.FromMinutes(5), ct);
                var data = e["params"];
                if (Text(e, "method") == "account/updated")
                {
                    await VerifyIdentity(ct);
                    continue;
                }
                if (Text(e, "method") == "account/rateLimits/updated" && verified.Identity?.Method == "chatgpt")
                {
                    var update = CodexUsageMonitor.Read(data!, verified.Model);
                    if (update.Available == false || update.Windows.Any(w => w.Used >= 80))
                    {
                        var snapshot = await Usage(verified.Model, ct);
                        var usage = snapshot == null || (update.Available == false && !snapshot.Available.HasValue)
                            ? update : snapshot;
                        verified = verified with { Usage = usage };
                        EnvironmentChecked?.Invoke(verified);
                    }
                    continue;
                }
                string tidKey = Text(data, "threadId");
                if (e["id"] != null)
                {
                    var key = (tidKey, Text(e, "id"));
                    var stop = CancellationTokenSource.CreateLinkedTokenSource(ct);
                    var files = changes.GetValueOrDefault((tidKey, Text(data, "itemId")));
                    pending.Add(key, (Respond(e, ask, stop.Token, files), stop));
                    continue;
                }
                if (Text(e, "method") == "serverRequest/resolved")
                {
                    if (pending.Remove((tidKey, Text(data, "requestId")), out var response))
                    {
                        response.Stop.Cancel();
                        await response.Task;
                        response.Stop.Dispose();
                    }
                    continue;
                }
                var item = data?["item"];
                if (TryRouteChildActivity(threadId!, Text(e, "method"), data, receive))
                {
                    continue;
                }
                if (Text(item, "type") == "fileChange" && item?["changes"] is JsonArray filesChanged)
                {
                    var key = (tidKey, Text(item, "id"));
                    if (Text(e, "method") == "item/started")
                        changes[key] = string.Join('\n', filesChanged.Select(file => Text(file, "path")));
                    else if (Text(e, "method") == "item/completed") changes.Remove(key);
                }
                if (ReadAgentActivity(threadId!, Text(e, "method"), data) is { } activity)
                {
                    receive(activity);
                    continue;
                }
                switch (Text(e, "method"))
                {
                    case "error" when (data?["willRetry"]?.GetValue<bool>() != true &&
                        (data?["turnId"] == null || Text(data, "turnId") == turnId)):
                        terminalError = data?["error"];
                        break;
                    case "mcpServer/startupStatus/updated":
                        receive(new("tool", "MCP · " + Text(data, "name") + " · " + Text(data, "status"))); break;
                    case "item/agentMessage/delta": receive(new("delta", Text(data, "delta"))); break;
                    case "item/commandExecution/outputDelta": receive(new("output", Text(data, "delta"))); break;
                    case "item/started" when Text(item, "type") == "commandExecution": receive(new("command", Text(item, "command"))); break;
                    case "item/completed" when Text(item, "type") == "fileChange":
                        foreach (var change in item!["changes"]!.AsArray()) receive(new("file", Text(change, "path")));
                        break;
                    case "item/completed" when Text(item, "type") == "commandExecution":
                        receive(new("exit", Text(item, "status") + " " + Text(item, "exitCode"))); break;
                    case "item/completed" when Text(item, "type") == "agentMessage": receive(new("message", Text(item, "text"))); break;
                    case "thread/tokenUsage/updated": receive(new("tokens", Text(data?["tokenUsage"]?["total"], "totalTokens"))); break;
                    case "turn/completed" when Text(data?["turn"], "id") == turnId:
                        turnId = null;
                        if (Text(data?["turn"], "status") != "completed")
                            throw RequestFailure(data?["turn"]?["error"] ?? terminalError ?? new JsonObject());
                        return;
                }
            }
        }
        finally
        {
            foreach (var p in pending.Values) p.Stop.Cancel();
            await Task.WhenAll(pending.Values.Select(p => p.Task));
            foreach (var p in pending.Values) p.Stop.Dispose();
            if (turnId != null)
            {
                using var timeout = new CancellationTokenSource(2500);
                try { await Call("turn/interrupt", new { threadId, turnId }, timeout.Token); } catch { }
            }
        }
    }

    internal static bool TryRouteChildActivity(string primaryThreadId, string method, JsonNode? data,
        Action<AgentEvent> receive)
    {
        var eventThreadId = Text(data, "threadId");
        if (eventThreadId.Length == 0 || eventThreadId == primaryThreadId) return false;
        if (ReadAgentActivity(primaryThreadId, method, data) is { } activity) receive(activity);
        return true;
    }
    public async ValueTask DisposeAsync()
    {
        if (child == null) return;
        try
        {
            child.StandardInput.Close();
            if (!child.HasExited)
            {
                try { await child.WaitForExitAsync().WaitAsync(TimeSpan.FromSeconds(2)); }
                catch (TimeoutException) { child.Kill(true); await child.WaitForExitAsync().WaitAsync(TimeSpan.FromSeconds(5)); }
            }
            // A plugin helper may keep the inherited pipe open after app-server exits.
            readerStop.Cancel();
            if (pump != null) await Task.WhenAny(pump, Task.Delay(500));
        }
        finally { child.Dispose(); child = null; readerStop.Dispose(); lease?.Dispose(); }
    }
}
