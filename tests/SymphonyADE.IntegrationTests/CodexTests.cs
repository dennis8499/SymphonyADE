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
    public async Task LiveCliCanStreamAndResumeUsingOnlyLocalModel()
    {
        using var deadline = new CancellationTokenSource(TimeSpan.FromSeconds(100));
        var ct = deadline.Token;
        string folder = Directory.CreateDirectory(Path.Combine(Path.GetTempPath(), "ade-codex-" + Guid.NewGuid().ToString("N"))).FullName;
        using var server = new TcpListener(IPAddress.Loopback, 0);
        server.Start();
        int port = ((IPEndPoint)server.LocalEndpoint).Port;
        async Task Reply(int n)
        {
            using var client = await server.AcceptTcpClientAsync(ct);
            await using var stream = client.GetStream();
            using var reader = new StreamReader(stream, Encoding.Latin1, false, leaveOpen: true);
            int length = 0;
            while (await reader.ReadLineAsync(ct) is { Length: > 0 } header)
                if (header.StartsWith("Content-Length:", StringComparison.OrdinalIgnoreCase)) length = int.Parse(header[15..]);
            Assert.True(length > 0);
            Assert.Equal(length, await reader.ReadBlockAsync(new char[length].AsMemory(), ct));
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
        }
        try
        {
            string? thread = null;
            for (int i = 1; i <= 2; i++)
            {
                var reply = Reply(i);
                await using var session = new CodexSession("", new Uri($"http://127.0.0.1:{port}/v1"));
                var events = new List<AgentEvent>();
                await session.Run(folder, thread, "回覆 ok", events.Add, (_, _) => throw new Exception(), ct);
                await reply;
                var id = events.Single(e => e.Kind == "thread").Text;
                if (thread != null) Assert.Equal(thread, id);
                thread = id;
                Assert.Contains(events, e => e is { Kind: "message", Text: "ok" });
            }
        }
        finally
        {
            if (!Directory.EnumerateFileSystemEntries(folder).Any()) Directory.Delete(folder);
        }
    }
}
