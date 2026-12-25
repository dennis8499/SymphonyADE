using System.Net;
using System.Net.Sockets;
using System.Text;
using System.Text.Json;
namespace SymphonyADE.Tests;

public sealed class LocalCodexAttribute : FactAttribute
{
    public LocalCodexAttribute()
    {
        if (Environment.GetEnvironmentVariable("ADE_TEST_CODEX") != "1") Skip = "需設定 ADE_TEST_CODEX=1 並安裝本機 CLI。";
    }
}
public class CodexTests
{
    [LocalCodex]
    public async Task WorkflowSandboxDoesNotReceiveUnapprovedEnvironment()
    {
        var dir = Directory.CreateTempSubdirectory("ade-hook-env-");
        try
        {
            var shell = await PowerShellHost.Current;
            var info = new System.Diagnostics.ProcessStartInfo(CodexBinary.Find(""))
            {
                WorkingDirectory = dir.FullName, UseShellExecute = false, CreateNoWindow = true,
                RedirectStandardOutput = true, RedirectStandardError = true
            };
            info.Environment["ADE_PROBE_DATABASE_URL"] = "synthetic";
            info.Environment["ADE_PROBE_TOKEN"] = "synthetic";
            CodexBinary.Isolate(info);
            foreach (var arg in new[] { "sandbox", "--", shell.Executable, "-NoProfile", "-NonInteractive", "-Command",
                "if ((Test-Path Env:ADE_PROBE_DATABASE_URL) -or (Test-Path Env:ADE_PROBE_TOKEN)) { exit 11 }; " +
                "if (!(Test-Path Env:SystemRoot)) { exit 12 }; exit 0" }) info.ArgumentList.Add(arg);
            using var process = System.Diagnostics.Process.Start(info)!;
            using var limit = new CancellationTokenSource(TimeSpan.FromSeconds(60));
            using var cancel = limit.Token.Register(() => { try { if (!process.HasExited) process.Kill(true); } catch (InvalidOperationException) { } });
            var output = process.StandardOutput.BaseStream.CopyToAsync(Stream.Null);
            var error = process.StandardError.BaseStream.CopyToAsync(Stream.Null);
            try { await Task.WhenAll(output, error, process.WaitForExitAsync(limit.Token)); }
            finally { if (!process.HasExited) process.Kill(true); }
            Assert.Equal(0, process.ExitCode);
        }
        finally { dir.Delete(recursive: true); }
    }

    [LocalCodex]
    public async Task OfflineWorkflowHookReadsAndWritesChineseInTheSandbox()
    {
        var dir = Directory.CreateTempSubdirectory("ade-hook-");
        var input = Path.Combine(dir.FullName, "輸入.txt");
        var output = Path.Combine(dir.FullName, "輸出.txt");
        try
        {
            await File.WriteAllTextAsync(input, "繁體中文與日本語");
            var flow = new Workflow("test", new() { ["before_run"] = """
                $value = Get-Content -LiteralPath '輸入.txt' -Raw
                Set-Content -LiteralPath '輸出.txt' -Value ($value + '已讀取') -NoNewline
                """ });
            var loader = new WorkflowLoader(() => "", (_, _, _) => Task.CompletedTask);
            await loader.Hook("before_run", new("", dir.FullName, "", "", "", ""), flow, default);
            var saved = TextFileCodec.Decode(await File.ReadAllBytesAsync(output));
            Assert.Equal("UTF-8", saved.Format.Name);
            Assert.Equal("繁體中文與日本語已讀取", saved.Text);
        }
        finally
        {
            File.Delete(input);
            File.Delete(output);
            if (!dir.EnumerateFileSystemInfos().Any()) dir.Delete();
        }
    }

    [LocalCodex]
    public async Task InstalledCliListsModelsWithoutApplyingDraftOverrides()
    {
        using var limit = new CancellationTokenSource(TimeSpan.FromSeconds(35));
        await using var session = new CodexSession(new RunSettings("", new("model='ade-draft-only'")));
        var catalog = await session.ListModels(Path.GetTempPath(), limit.Token);
        Assert.NotEqual("ade-draft-only", catalog.LocalModel);
        Assert.NotEmpty(catalog.Models);
        Assert.Distinct(catalog.Models.Select(m => m.Model));
        Assert.All(catalog.Models, m =>
        {
            Assert.False(string.IsNullOrWhiteSpace(m.Model));
            if (m.Efforts.Length > 0 && m.DefaultEffort != null) Assert.Contains(m.DefaultEffort, m.Efforts);
        });
    }

    [LocalCodex]
    public async Task InstalledCliValidatesPresetsAndV2OverridesAndRejectsUnknownOptions()
    {
        using var limit = new CancellationTokenSource(TimeSpan.FromSeconds(60));
        string cwd = Path.GetTempPath();
        await CodexSession.Validate(cwd, new(""), limit.Token);
        await CodexSession.Validate(cwd, new("", new(RunSettings.Development)), limit.Token);
        await CodexSession.Validate(cwd, new("", new("""
            [features]
            multi_agent_v2 = true
            """)), limit.Token);
        await CodexSession.Validate(cwd, new("", new("""
            [features]
            multi_agent = false
            multi_agent_v2 = true
            [agents]
            max_concurrent_threads_per_session = 2
            """)), limit.Token);
        await CodexSession.Validate(cwd, new("", new("""
            [features]
            multi_agent_v2 = false
            [agents]
            max_concurrent_threads_per_session = 2
            """)), limit.Token);
        var rejected = await Assert.ThrowsAsync<InvalidDataException>(() =>
            CodexSession.Validate(cwd, new("", new("unknown_ade_option=true")), limit.Token));
        Assert.Contains("Codex CLI", rejected.Message);
        Assert.Contains("unknown_ade_option", rejected.Message);
    }

    [LocalCodex]
    public Task LiveCliCanStreamAndResumeUsingOnlyLocalModel() => Simulate(new(""));

    [LocalCodex]
    public Task LiveCliInjectsTemporarySkillsAndResumes() => Simulate(new RunSettings("")
    {
        Skills = [new("ade-fixture-skill", "library", "---\nname: ade-fixture-skill\ndescription: Test task\n---\nVerify ADE_SKILL_EVIDENCE_7924.\n")]
    });

    [LocalCodex]
    public Task LiveCliResumesReadOnly() => Simulate(new("", new("sandbox_mode='read-only'")));

    [LocalCodex]
    public Task LiveCliResumesNamedProfile() => Simulate(new("", new("default_permissions=':read-only'")));

    [LocalCodex]
    public async Task ReadinessUsesSelectedIndependentProviderInsteadOfChatGptQuota()
    {
        var settings = new RunSettings("", new("""
            model_provider = "ade_local"
            [model_providers.ade_local]
            name = "Local test"
            base_url = "http://127.0.0.1:1/v1"
            wire_api = "responses"
            requires_openai_auth = false
            """));
        var result = await new CodexEnvironmentService().Check(Path.GetTempPath(), settings, default);
        Assert.Equal("ade_local", result.Provider);
        Assert.True(result.CanRun, result.Message);
        Assert.Null(result.Usage);
    }

    [LocalCodex]
    public Task LiveCliResumesGranularApprovalRules() =>
        Simulate(new("", new("""
            [approval_policy.granular]
            sandbox_approval = true
            mcp_elicitations = false
            rules = true
            """)));

    [LocalCodex]
    public Task LiveCliKeepsCustomHttpMcpDisabledWhenRestricted() =>
        Simulate(new("", new("""
            [mcp_servers.ade_inactive]
            url = "http://127.0.0.1:1/mcp"
            required = true
            """)));

    [LocalCodex]
    public Task LiveCliAcceptsNetworkSearchAndHumanReviewOnResume() =>
        Simulate(new("", new(RunSettings.Development), new("""
            [features]
            hooks = false
            apps = false
            plugins = false
            [symphony]
            mcp = false
            """)));

    [LocalCodex]
    public async Task LiveCliLoadsLocalMcpWithoutCallingExternalTools()
    {
        using var limit = new CancellationTokenSource(TimeSpan.FromSeconds(50));
        await using var inspector = new CodexSession("");
        var info = JsonSerializer.SerializeToNode(await inspector.Inspect(Path.GetTempPath(), limit.Token))!;
        Assert.NotEmpty(info["version"]!.ToString());
        Assert.NotNull(info["skills"]);
        Assert.NotNull(info["plugins"]);
        string disabled = string.Join("\n", info["mcp"]!.AsArray().Select(m => $"mcp_servers.{RunSettings.Literal(m)}.enabled=false"));
        const string server = """
            while ($line = [Console]::ReadLine()) {
              $msg = ConvertFrom-Json $line
              if ($null -eq $msg.id) { continue }
              $reply = switch($msg.method) {
                'initialize' { @{protocolVersion=$msg.params.protocolVersion;capabilities=@{tools=@{}};serverInfo=@{name='ade';version='1.0'}} }
                'tools/list' { @{tools=@(@{name='fixture';description='inert fixture';inputSchema=@{type='object';properties=@{}};annotations=@{readOnlyHint=$true}})} }
                default { @{} }
              }
              [Console]::WriteLine((ConvertTo-Json -InputObject @{id=$msg.id;jsonrpc='2.0';result=$reply} -Compress -Depth 10))
            }
            """;
        var local = disabled + "\n" + """
            [features]
            hooks=false
            apps=false
            plugins=false
            [mcp_servers.ade_probe]
            command="powershell.exe"
            required=true
            args=["-NoProfile","-NonInteractive","-Command",
            """ + RunSettings.Literal(server) + "]";
        var cfg = new RunSettings("", new(RunSettings.Development), new(local));
        await CodexSession.Validate(Path.GetTempPath(), cfg, limit.Token);
        await Simulate(cfg, true);
    }

    static async Task Simulate(RunSettings settings, bool mcp = false)
    {
        using var deadline = new CancellationTokenSource(TimeSpan.FromSeconds(100));
        var ct = deadline.Token;
        string folder = Directory.CreateDirectory(Path.Combine(Path.GetTempPath(), "ade-codex-" + Guid.NewGuid().ToString("N"))).FullName;
        using var server = new TcpListener(IPAddress.Loopback, 0);
        server.Start();
        int port = ((IPEndPoint)server.LocalEndpoint).Port;
        async Task Reply(int n)
        {
            while (!await HandleRequest(n)) ct.ThrowIfCancellationRequested();
        }
        async Task<bool> HandleRequest(int n)
        {
            using var client = await server.AcceptTcpClientAsync(ct);
            await using var stream = client.GetStream();
            using var reader = new StreamReader(stream, Encoding.Latin1, false, leaveOpen: true);
            var method = (await reader.ReadLineAsync(ct))?.Split(' ')[0];
            int length = 0;
            while (await reader.ReadLineAsync(ct) is { Length: > 0 } header)
                if (header.StartsWith("Content-Length:", StringComparison.OrdinalIgnoreCase)) length = int.Parse(header[15..]);
            if (method == "GET")
            {
                // CLI startup can probe the provider before it sends a model request.
                try { await stream.WriteAsync("HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"u8.ToArray(), ct); }
                catch (IOException) { /* The preflight process may have already exited. */ }
                return false;
            }
            Assert.Equal("POST", method);
            Assert.True(length > 0);
            var payload = new char[length];
            Assert.Equal(length, await reader.ReadBlockAsync(payload.AsMemory(), ct));
            if (settings.Skills.Length > 0) Assert.True(new string(payload).Contains("ADE_SKILL_EVIDENCE_7924"), "Missing skill instructions");
            var metadata = new { id = "resp_" + n, @object = "response", created_at = 1 };
            var item = new
            {
                id = "msg_" + n,
                type = "message",
                role = "assistant",
                status = "completed",
                content = new[] { new { type = "output_text", text = "ok", annotations = Array.Empty<string>() } }
            };
            string Event(string type, object body)
            {
                var data = JsonSerializer.SerializeToNode(body)!;
                data["type"] = type;
                return $"event: {type}\ndata: {data.ToJsonString()}\n\n";
            }
            string body = Event("response.created", new { response = new { metadata.id, metadata.@object, metadata.created_at, status = "in_progress", output = Array.Empty<string>() } }) +
                Event("response.output_item.added", new { output_index = 0, item = new { item.id, item.type, item.role, status = "in_progress", content = Array.Empty<string>() } }) +
                Event("response.output_text.delta", new { item_id = item.id, output_index = 0, content_index = 0, delta = "ok" }) +
                Event("response.output_item.done", new { output_index = 0, item }) +
                Event("response.completed", new
                {
                    response = new
                    {
                        metadata.id,
                        metadata.@object,
                        metadata.created_at,
                        status = "completed",
                        output = new[] { item },
                        usage = new { input_tokens = 1, output_tokens = 1, total_tokens = 2 }
                    }
                });
            await stream.WriteAsync(Encoding.UTF8.GetBytes("HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nContent-Length: " +
                Encoding.UTF8.GetByteCount(body) + "\r\nConnection: close\r\n\r\n" + body), ct);
            client.Client.Shutdown(SocketShutdown.Send);
            return true;
        }
        try
        {
            // Exercise the same provider selection and verification as a deployed client.
            settings = settings with { Workspace = new($"""
                model = "gpt-5.4"
                model_provider = "ade_fixture"
                {settings.Workspace?.Toml}
                [model_providers.ade_fixture]
                name = "Local test"
                base_url = "http://127.0.0.1:{port}/v1"
                wire_api = "responses"
                requires_openai_auth = false
                """) };
            var ready = await new CodexEnvironmentService().Check(folder, settings, ct);
            Assert.True(ready.CanRun, ready.Message);
            Assert.Equal("ade_fixture", ready.Provider);
            Assert.Null(ready.Usage);
            string? thread = null;
            for (int i = 1; i <= 2; i++)
            {
                var reply = Reply(i);
                await using var session = new CodexSession(settings)
                {
                    ExecutionPolicy = ready.Effective,
                    EnvironmentChecked = report =>
                    {
                        Assert.True(report.CanRun, report.Message);
                        Assert.Equal("ade_fixture", report.Provider);
                        Assert.True(report.Identity?.Fingerprint == ready.Identity!.Fingerprint);
                    }
                };
                var events = new List<AgentEvent>();
                var run = session.Run(folder, thread, settings.Skills.Length > 0 ? "$ade-fixture-skill 回覆 ok" : "回覆 ok", events.Add, (_, _) => throw new Exception(), ct);
                var first = await Task.WhenAny(run, reply);
                if (first.IsFaulted) await deadline.CancelAsync();
                await Task.WhenAll(run, reply);
                var id = events.Single(e => e.Kind == "thread").Text;
                if (thread != null) Assert.Equal(thread, id);
                thread = id;
                Assert.Contains(events, e => e is { Kind: "message", Text: "ok" });
                if (mcp) Assert.Contains(events, e => e.Kind == "tool" && e.Text.Contains("ade_probe") && e.Text.Contains("connected"));
            }
        }
        finally
        {
            // A CLI helper can retain its working directory briefly after app-server exits.
            for (int i = 0; !Directory.EnumerateFileSystemEntries(folder).Any(); i++)
            {
                try { Directory.Delete(folder); break; }
                catch (IOException) when (i < 20) { await Task.Delay(100); }
            }
        }
    }
}
