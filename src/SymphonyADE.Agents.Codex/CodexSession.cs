using System.Collections.Concurrent;
using System.Diagnostics;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Threading.Channels;

namespace SymphonyADE;

public sealed class CodexSession(string executable, Uri? loopbackFixture = null) : IAgentSession
{
    readonly ConcurrentDictionary<int, TaskCompletionSource<JsonNode>> calls = new();
    readonly Channel<JsonNode> events = Channel.CreateUnbounded<JsonNode>();
    readonly SemaphoreSlim writer = new(1);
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
            while (await p.StandardOutput.ReadLineAsync() is { } json)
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

    async Task Start(string cwd, string? thread, CancellationToken ct)
    {
        var start = new ProcessStartInfo(CodexBinary.Find(executable))
        {
            WorkingDirectory = cwd,
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardInput = true,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            StandardInputEncoding = new UTF8Encoding(false),
            StandardOutputEncoding = Encoding.UTF8
        };
        CodexBinary.Isolate(start);
        start.ArgumentList.Add("app-server");
        start.ArgumentList.Add("--stdio");
        if (loopbackFixture != null) start.Environment["ADE_FIXTURE_KEY"] = "fixture";
        child = Process.Start(start)!;
        _ = child.StandardError.BaseStream.CopyToAsync(Stream.Null);
        pump = Read(child);
        await Call("initialize", new
        {
            clientInfo = new { name = "symphonyade", title = "SymphonyADE", version = "1.0.0" },
            capabilities = new { experimentalApi = true }
        }, ct);
        await Send(new { method = "initialized" }, ct);
        var readiness = await Call("windowsSandbox/readiness", null, ct);
        if (Text(readiness, "status") != "ready") throw new InvalidOperationException("請先在 Codex CLI 設定 Windows 沙箱。");
        var config = (await Call("config/read", new { cwd, includeLayers = false }, ct))["config"];
        var mcp = config?["mcp_servers"]?.AsObject().ToDictionary(k => k.Key, k => new { enabled = false, command = "__disabled__" });
        var plugins = config?["plugins"]?.AsObject().ToDictionary(k => k.Key, k => new { enabled = false });
        var options = new Dictionary<string, object>
        {
            ["mcp_servers"] = mcp ?? [],
            ["plugins"] = plugins ?? [],
            ["web_search"] = "disabled",
            ["features"] = new { hooks = false, apps = false, plugins = false, multi_agent = false, multi_agent_v2 = false, request_permissions_tool = false }
        };
        var parameters = new Dictionary<string, object>
        {
            ["cwd"] = cwd,
            ["sandbox"] = "workspace-write",
            ["approvalPolicy"] = "on-request",
            ["config"] = options
        };
        if (thread != null) parameters["threadId"] = thread;
        if (loopbackFixture != null)
        {
            if (!loopbackFixture.IsLoopback) throw new ArgumentException("測試用模型僅限本機。");
            parameters["model"] = "gpt-5.4";
            parameters["modelProvider"] = "ade_fixture";
            options["model_providers"] = new
            {
                ade_fixture = new
                {
                    name = "Fixture",
                    base_url = loopbackFixture.AbsoluteUri.TrimEnd('/'),
                    wire_api = "responses",
                    env_key = "ADE_FIXTURE_KEY",
                    requires_openai_auth = false
                }
            };
        }
        var session = await Call(thread == null ? "thread/start" : "thread/resume", parameters, ct);
        threadId = Text(session["thread"], "id");
        var sandbox = session["sandbox"];
        if (threadId.Length == 0 || !Paths.Same(Text(session, "cwd"), cwd) ||
            Text(session, "approvalPolicy") != "on-request" || Text(sandbox, "type") != "workspaceWrite" ||
            sandbox!["networkAccess"]?.GetValue<bool>() == true || sandbox["excludeTmpdirEnvVar"]?.GetValue<bool>() != true ||
            sandbox["excludeSlashTmp"]?.GetValue<bool>() != true ||
            sandbox["writableRoots"]?.AsArray().Any(v => !Paths.Same(v!.ToString(), cwd)) == true)
            throw new InvalidOperationException("Codex 未套用指定的工作目錄與沙箱。");
        var servers = await Call("mcpServerStatus/list", new { threadId }, ct);
        if (servers["nextCursor"] != null || servers["data"]!.AsArray().Any(s => Text(s, "runtimeStatus") != "disabled" ||
            s!["tools"]?.AsObject().Count > 0 || s["resources"]?.AsArray().Count > 0))
            throw new InvalidOperationException("本工作階段需要停用外部 MCP 工具。");
    }

    async Task Respond(JsonNode msg, Func<Request, CancellationToken, Task<Answer>> ask, CancellationToken ct)
    {
        var args = msg["params"];
        var method = Text(msg, "method");
        var id = msg["id"]!;
        if (method == "item/tool/requestUserInput")
        {
            var questions = args!["questions"]!.AsArray().Select(q => new Question(Text(q, "id"), Text(q, "question"),
                q!["options"]?.AsArray().Select(o => Text(o, "label")).ToArray() ?? [])).ToArray();
            var answer = await ask(new(id.ToString(), "input", "Codex 等待回答", questions), ct);
            await Send(new { id, result = new { answers = answer.Responses.ToDictionary(e => e.Key, e => new { answers = new[] { e.Value } }) } }, ct);
        }
        else if (method is "item/commandExecution/requestApproval" or "item/fileChange/requestApproval")
        {
            var accept = false;
            if (args?["additionalPermissions"] == null && args?["networkApprovalContext"] == null &&
                (args?["grantRoot"] == null || Paths.Same(Text(args, "grantRoot"), child!.StartInfo.WorkingDirectory)))
            {
                string message = string.Join("\n", new[] { Text(args, "command"), Text(args, "reason"), Text(args, "cwd") }.Where(s => s != ""));
                if (message != "") accept = (await ask(new(id.ToString(), "approval", message, []), ct)).Accept;
            }
            await Send(new { id, result = new { decision = accept ? "accept" : "decline" } }, ct);
        }
        else await Send(new { id, error = new { code = -32601, message = "Unsupported operation" } }, ct);
    }

    public async Task Run(string cwd, string? thread, string prompt, Action<AgentEvent> receive,
        Func<Request, CancellationToken, Task<Answer>> ask, CancellationToken ct)
    {
        await Start(cwd, thread, ct);
        receive(new("thread", threadId!));
        var started = await Call("turn/start", new
        {
            threadId,
            cwd,
            approvalPolicy = "on-request",
            input = Input(prompt),
            sandboxPolicy = new { type = "workspaceWrite", writableRoots = new[] { cwd }, networkAccess = false, excludeTmpdirEnvVar = true, excludeSlashTmp = true }
        }, ct);
        turnId = Text(started["turn"], "id");
        if (turnId == "") throw new InvalidDataException("Codex 沒有回傳回合識別碼。");
        try
        {
            while (true)
            {
                var e = await events.Reader.ReadAsync(ct).AsTask().WaitAsync(TimeSpan.FromMinutes(5), ct);
                if (e["id"] != null) { await Respond(e, ask, ct); continue; }
                var data = e["params"];
                if (data?["threadId"] is { } tid && tid.ToString() != threadId) continue;
                var item = data?["item"];
                switch (Text(e, "method"))
                {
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
            if (pump != null) await pump.WaitAsync(TimeSpan.FromSeconds(5));
        }
        finally { child.Dispose(); child = null; }
    }
}
