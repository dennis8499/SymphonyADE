namespace SymphonyADE.Tests;

// Separate opt-in. Neither ADE_TEST_CODEX nor scripts/test-gitlab.ps1 enables billable model calls.
public sealed class LiveChatGptAttribute : FactAttribute
{
    public LiveChatGptAttribute()
    {
        if (Environment.GetEnvironmentVariable("ADE_TEST_LIVE_CHATGPT") is not ("personal" or "business" or "enterprise"))
            Skip = "需明確選擇 personal、business 或 enterprise 才會使用真實模型額度。";
    }
}

public class LiveChatGptTests
{
    [LiveChatGpt]
    public async Task SelectedChatGptPlanEditsSyntheticFileAndResumesForTwoTurns()
    {
        var selected = Environment.GetEnvironmentVariable("ADE_TEST_LIVE_CHATGPT");
        var folder = Directory.CreateTempSubdirectory("ade-live-");
        var marker = Path.Combine(folder.FullName, "marker.txt");
        try
        {
            using var deadline = new CancellationTokenSource(TimeSpan.FromMinutes(4));
            var ct = deadline.Token;
            var settings = new RunSettings("");
            var ready = await new CodexEnvironmentService().Check(folder.FullName, settings, ct);
            Assert.True(ready.CanRun, ready.Message);
            Assert.Equal("chatgpt", ready.Identity?.Method);
            Assert.True(ready.Identity!.CanResume);
            Assert.Equal("openai", ready.Provider);
            string group = ready.Identity.Plan switch
            {
                "free" or "go" or "plus" or "pro" or "prolite" or "promax" => "personal",
                "team" or "business" or "self_serve_business_prolite" or "self_serve_business_usage_based" => "business",
                "enterprise" or "ent26" or "enterprise_cbp_automation" or "enterprise_cbp_usage_based" => "enterprise",
                _ => "unknown"
            };
            Assert.Equal(selected, group);
            await using (var reader = new CodexSession(settings))
                Assert.NotEmpty((await reader.ListModels(folder.FullName, ct)).Models);

            await File.WriteAllTextAsync(marker, "ALPHA\n", ct);
            var nonce = Guid.NewGuid().ToString("N")[..10];
            string? thread = null;
            string[] requests = [
                $"Synthetic test in an isolated empty directory. Remember the code {nonce} for the next turn. Do not use tools yet. Ask for permission to edit marker.txt by replying exactly [QUESTION] Change ALPHA to BETA?",
                "Approved. Use apply_patch to change only marker.txt from ALPHA to BETA. It contains a single ALPHA line. Do not run commands, inspect other files, use the network, or start subagents. Reply with only the code I gave you in the first turn."
            ];
            for (int i = 0; i < requests.Length; i++)
            {
                await using var session = new CodexSession(settings)
                {
                    ExecutionPolicy = ready.Effective,
                    EnvironmentChecked = report =>
                    {
                        Assert.True(report.CanRun, report.Message);
                        Assert.True(report.Identity?.Fingerprint == ready.Identity.Fingerprint);
                    }
                };
                var events = new List<AgentEvent>();
                await session.Run(folder.FullName, thread, requests[i], events.Add,
                    (_, _) => Task.FromResult(new Answer(new(), false)), ct);
                var id = Assert.Single(events, e => e.Kind == "thread").Text;
                var answer = events.Last(e => e.Kind == "message").Text;
                if (i == 0)
                {
                    Assert.StartsWith("[QUESTION]", answer.Trim());
                    Assert.Equal("ALPHA", (await File.ReadAllTextAsync(marker, ct)).Trim());
                    thread = id;
                }
                else
                {
                    Assert.Equal(thread, id);
                    Assert.Contains(nonce, answer);
                    Assert.Equal("BETA", (await File.ReadAllTextAsync(marker, ct)).Trim());
                }
            }
        }
        finally
        {
            File.Delete(marker);
            if (!folder.EnumerateFileSystemInfos().Any()) folder.Delete();
        }
    }
}
