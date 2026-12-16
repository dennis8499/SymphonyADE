using System.Collections.Concurrent;
using System.Diagnostics;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Threading.Channels;

namespace SymphonyADE;

public sealed partial class CodexSession(RunSettings settings, Uri? loopbackFixture = null) : IAgentSession
{
    public CodexSession(string executable, Uri? fixture = null) : this(new RunSettings(executable), fixture) { }
    readonly ConcurrentDictionary<int, TaskCompletionSource<JsonNode>> calls = new();
    readonly Channel<JsonNode> events = Channel.CreateUnbounded<JsonNode>();
    readonly SemaphoreSlim writer = new(1);
    readonly CancellationTokenSource readerStop = new();
    Process? child;
    Task? pump;
    int serial;
    string? threadId, turnId;
    static string Text(JsonNode? n, string key) => n?[key]?.ToString() ?? "";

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
                    if (msg["error"] != null) call.TrySetException(new InvalidOperationException("Codex 拒絕請求。" + Text(msg["error"], "message")));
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
    static object[] Input(string text) => [new { type = "text", text, text_elements = Array.Empty<string>() }];
    public async Task Steer(string text, CancellationToken ct)
    {
        if (turnId == null) throw new InvalidOperationException("請等候 Codex 開始執行。");
        await Call("turn/steer", new { threadId, expectedTurnId = turnId, input = Input(text) }, ct);
    }

    async Task<JsonNode> Start(string cwd, string? thread, Action<AgentEvent> receive, CancellationToken ct)
    {
        policy = settings.Effective();
        await Connect(cwd, ct);
        if (Text(policy, "sandbox_mode") != "danger-full-access" &&
            Text(await Call("windowsSandbox/readiness", null, ct), "status") != "ready")
            throw new InvalidOperationException("請先在 Codex CLI 設定 Windows 沙箱。");
        CheckRequirements(policy, (await Call("configRequirements/read", null, ct))["requirements"]);
        var config = (await Call("config/read", new { cwd, includeLayers = false }, ct))["config"]!;
        var options = await Options(config, ct);
        var parameters = new Dictionary<string, object>
        {
            ["cwd"] = cwd,
            ["sandbox"] = policy["sandbox_mode"]!,
            ["approvalPolicy"] = policy["approval_policy"]!,
            ["config"] = options
        };
        if (policy["approvals_reviewer"] != null) parameters["approvalsReviewer"] = policy["approvals_reviewer"]!;
        if (policy["model"] != null) parameters["model"] = policy["model"]!;
        if (thread != null) parameters["threadId"] = thread;
        if (loopbackFixture != null)
        {
            if (!loopbackFixture.IsLoopback) throw new ArgumentException("測試用模型僅限本機。");
            parameters["model"] = "gpt-5.4";
            parameters["modelProvider"] = "ade_fixture";
            options["model_providers"] = JsonSerializer.SerializeToNode(new
            {
                ade_fixture = new
                {
                    name = "Fixture",
                    base_url = loopbackFixture.AbsoluteUri.TrimEnd('/'),
                    wire_api = "responses",
                    env_key = "ADE_FIXTURE_KEY",
                    requires_openai_auth = false
                }
            });
        }
        var session = await Call(thread == null ? "thread/start" : "thread/resume", parameters, ct);
        threadId = Text(session["thread"], "id");
        Verify(session, cwd, policy);
        var servers = await Servers(threadId, ct);
        if (!Mcp && servers.Any(s => (Text(s, "runtimeStatus") != "disabled" ||
                s["tools"] is JsonObject { Count: > 0 } || s["resources"] is JsonArray { Count: > 0 }) &&
                !(Enabled("apps") && Text(s, "name") == "codex_apps")))
            throw new InvalidOperationException("本工作階段需要停用外部 MCP 工具。");
        foreach (var server in servers.Where(s => Text(s, "runtimeStatus") != "disabled"))
            receive(new("tool", $"MCP · {Text(server, "name")} · {Text(server, "runtimeStatus")} · {server["tools"]?.AsObject().Count ?? 0} 項工具"));
        receive(new("status", $"{Text(session, "model")} · {Text(session, "reasoningEffort")} · {Text(policy, "sandbox_mode")}"));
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
            ["input"] = Input(prompt),
            ["approvalPolicy"] = policy["approval_policy"]!,
            ["sandboxPolicy"] = sandbox
        };
        if (policy["approvals_reviewer"] != null) turn["approvalsReviewer"] = policy["approvals_reviewer"]!;
        if (policy["model_reasoning_effort"] != null && loopbackFixture == null) turn["effort"] = policy["model_reasoning_effort"]!;
        var started = await Call("turn/start", turn, ct);
        turnId = Text(started["turn"], "id");
        if (turnId == "") throw new InvalidDataException("Codex 沒有回傳回合識別碼。");
        var pending = new Dictionary<(string Thread, string Id), (Task Task, CancellationTokenSource Stop)>();
        var changes = new Dictionary<(string Thread, string Item), string>();
        try
        {
            while (true)
            {
                var read = events.Reader.ReadAsync(ct).AsTask();
                var e = pending.Values.Any(p => !p.Task.IsCompleted) ? await read : await read.WaitAsync(TimeSpan.FromMinutes(5), ct);
                var data = e["params"];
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
                if (Text(item, "type") == "fileChange" && item?["changes"] is JsonArray filesChanged)
                {
                    var key = (tidKey, Text(item, "id"));
                    if (Text(e, "method") == "item/started")
                        changes[key] = string.Join('\n', filesChanged.Select(file => Text(file, "path")));
                    else if (Text(e, "method") == "item/completed") changes.Remove(key);
                }
                if (data?["threadId"] is { } tid && tid.ToString() != threadId) continue;
                switch (Text(e, "method"))
                {
                    case "item/started" or "item/completed" when Text(item, "type") is "webSearch" or "mcpToolCall" or "collabAgentToolCall" or "subAgentActivity":
                        var label = Text(item, "type") switch
                        {
                            "webSearch" => "網頁搜尋",
                            "mcpToolCall" => Text(item, "server") + " / " + Text(item, "tool"),
                            _ => "子 Agent · " + Text(item, "tool") + Text(item, "kind")
                        };
                        receive(new("tool", label + " · " + (Text(e, "method") == "item/started" ? "執行中" :
                            item?["status"]?.ToString() ?? "完成")));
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
                            throw new InvalidOperationException("Codex 回合未完成。" + Text(data?["turn"]?["error"], "message"));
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
        finally { child.Dispose(); child = null; readerStop.Dispose(); }
    }
}
