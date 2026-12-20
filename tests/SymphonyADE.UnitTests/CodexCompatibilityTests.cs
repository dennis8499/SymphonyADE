using System.Text.Json;
using System.Text.Json.Nodes;

namespace SymphonyADE.Tests;

public class CodexCompatibilityTests
{
    static JsonNode Json(string text) => JsonNode.Parse(text)!;
    static JsonObject Resolve(string rules, string? text = null, PermissionChoice[]? profiles = null)
        => CodexPolicy.Resolve(new RunSettings("", new(text ?? RunSettings.Development)).Effective(),
            Json(rules), null, profiles, new(), []);

    [Theory]
    [InlineData("free")]
    [InlineData("go")]
    [InlineData("plus")]
    [InlineData("pro")]
    [InlineData("business")]
    [InlineData("enterprise")]
    [InlineData("future-plan")]
    public void ChatGptUsesBothStableIdsAndNeverSerializesPrivateDetails(string plan)
    {
        var data = Json("""
            {"account":{"type":"chatgpt","email":"dennis@example.org","workspaceName":"Engineering"},
             "userId":"person-secret","workspaceRouting":{"chatgptAccountId":"workspace-secret"}}
            """);
        data["account"]!["planType"] = plan;
        var account = CodexSession.Identify(data, "openai", null, out _);
        Assert.Equal(plan, account.Plan);
        Assert.True(account.CanResume);
        Assert.Equal("d***@example.org", account.Email);
        var view = JsonSerializer.Serialize(new CodexReadiness(CodexState.Ready, "", account)
            { Effective = Json("""{"private":"never-serialize"}""").AsObject() });
        Assert.DoesNotContain("secret", view);
        Assert.DoesNotContain("dennis", view);
        Assert.DoesNotContain("never-serialize", view);
        Assert.DoesNotContain(account.Fingerprint, view);
        data["account"]!["planType"] = "plus";
        Assert.Equal(account.Fingerprint, CodexSession.Identify(data, "openai", null, out _).Fingerprint);
        data["workspaceRouting"]!["chatgptAccountId"] = "other";
        Assert.NotEqual(account.Fingerprint, CodexSession.Identify(data, "openai", null, out _).Fingerprint);
        data["workspaceRouting"] = null;
        Assert.False(CodexSession.Identify(data, "openai", null, out _).CanResume);
        var active = Json("""{"selectedWorkspaceAccountId":"workspace-secret"}""");
        Assert.Equal(account.Fingerprint, CodexSession.Identify(data, "openai", active, out _).Fingerprint);
        data["userId"] = "different";
        Assert.NotEqual(account.Fingerprint, CodexSession.Identify(data, "openai", active, out _).Fingerprint);
    }

    [Fact]
    public void MissingChatGptDoesNotBlockIndependentProviders()
    {
        var response = Json("""{"requiresOpenaiAuth":true,"account":null}""");
        Assert.Equal(CodexState.LoginRequired, Assert.Throws<CodexBlockedException>(() =>
            CodexSession.Identify(response, "openai", null, out _)).State);
        response["requiresOpenaiAuth"] = false;
        Assert.Equal("provider", CodexSession.Identify(response, "internal", null, out _).Method);
        response["account"] = Json("""{"type":"apiKey"}""");
        Assert.Equal("apiKey", CodexSession.Identify(response, "openai", null, out _).Method);
    }

    [Fact]
    public void ForcedWorkspaceAndLoginRequirementsAcceptOnlyTheSelectedCliIdentity()
    {
        var identity = new CodexIdentity("chatgpt", "enterprise", null, "Acme", "fixture", true);
        var config = Json("""{"forced_login_method":"chatgpt","forced_chatgpt_workspace_id":["a","b"]}""");
        var rules = Json("""{"allowedLoginMethods":["chatgpt"]}""");
        CodexPolicy.VerifyLogin(identity, "a", config, rules);
        CodexPolicy.VerifyLogin(identity, "b", config, rules);
        Assert.Throws<InvalidDataException>(() => CodexPolicy.VerifyLogin(identity, "c", config, rules));
        Assert.Throws<InvalidDataException>(() => CodexPolicy.VerifyLogin(identity, null, config, rules));
        Assert.Throws<InvalidDataException>(() => CodexPolicy.VerifyLogin(identity with { Method = "apiKey" }, null, config, rules));
        config["forced_chatgpt_workspace_id"] = "c";
        CodexPolicy.VerifyLogin(identity, "c", config, rules);
    }

    [Fact]
    public void LoginSettingsStayWithCliAndDiagnosticsRemoveProxySecrets()
    {
        Assert.Throws<InvalidDataException>(() => new RunSettings("", new("forced_login_method='api'")).Effective());
        Assert.Equal("https://[已遮蔽]@proxy.test", RunSettings.Redact("https://user:pw@proxy.test"));
    }

    [Fact]
    public void PolicyOnlyNarrowsTheExecutionCopy()
    {
        var requested = RunSettings.Parse(RunSettings.Development);
        var result = CodexPolicy.Resolve(requested, Json("""
            {"allowedWebSearchModes":["disabled"],"featureRequirements":{"apps":false,"plugins":false,"multi_agent":false},
             "network":{"enabled":false}}
            """), null, null, new(), []);
        Assert.Equal("disabled", result["web_search"]!.ToString());
        Assert.All(new[] { "apps", "plugins", "multi_agent" }, f => Assert.False(result["features"]![f]!.GetValue<bool>()));
        Assert.False(result["sandbox_workspace_write"]!["network_access"]!.GetValue<bool>());
        Assert.True(JsonNode.DeepEquals(requested, RunSettings.Parse(RunSettings.Development)));
    }

    [Theory]
    [InlineData("""{"allowLocal":false}""")]
    [InlineData("""{"allowedLoginMethods":[]}""")]
    [InlineData("""{"allowedApprovalPolicies":["never"]}""")]
    [InlineData("""{"allowedApprovalsReviewers":["auto_review"]}""")]
    [InlineData("""{"allowedSandboxModes":["read-only"]}""")]
    [InlineData("""{"allowedModelProviders":["corp-only"]}""")]
    [InlineData("""{"modelProvider":"private"}""")]
    [InlineData("""{"allowedPermissionProfiles":{":read-only":true},"defaultPermissions":":read-only"}""")]
    [InlineData("""{"featureRequirements":{"multi_agent_v2":true}}""")]
    public void UnresolvableConflictStopsBeforeExecution(string rules)
        => Assert.Throws<InvalidDataException>(() => Resolve(rules));

    [Fact]
    public void NamedProfileUsesOnlyAllowedIdAndSuppressesLegacyArguments()
    {
        const string rules = """{"allowedPermissionProfiles":{"team":true},"defaultPermissions":"team"}""";
        const string text = "default_permissions='team'";
        Assert.Throws<InvalidDataException>(() => Resolve(rules, text));
        Assert.Throws<InvalidDataException>(() => Resolve(rules, text, [new("team", false)]));
        var config = Resolve(rules, text, [new("team", true)]);
        var start = new System.Diagnostics.ProcessStartInfo();
        new RunSettings("", new(text)).Configure(start, config);
        Assert.DoesNotContain(start.ArgumentList, s => s.StartsWith("sandbox_"));
        Assert.Contains(start.ArgumentList, s => s.StartsWith("default_permissions="));
        var session = Json("""
            {"thread":{"id":"123"},"approvalPolicy":"on-request","activePermissionProfile":{"id":"team"},"sandbox":{"type":"workspaceWrite"}}
            """);
        session["cwd"] = Path.GetTempPath();
        CodexSession.Verify(session, Path.GetTempPath(), config);
        session["activePermissionProfile"]!["id"] = ":danger-full-access";
        Assert.Throws<InvalidOperationException>(() => CodexSession.Verify(session, Path.GetTempPath(), config));
        var legacy = Json("""{"default_permissions":null}""");
        Assert.False(CodexPolicy.CanRunHooks(Json(rules), legacy));
        Assert.False(CodexPolicy.CanRunHooks(Json("""{"allowedSandboxModes":["read-only"]}"""), legacy));
        Assert.False(CodexPolicy.CanRunHooks(null, Json("""{"default_permissions":":danger-full-access"}""")));
        Assert.False(CodexPolicy.CanRunHooks(null, Json("""{"default_permissions":":workspace"}""")));
        Assert.True(CodexPolicy.CanRunHooks(null, legacy));
        Assert.False(CodexPolicy.CanRunHooks(null, Json("""{}""")));
        Assert.False(CodexPolicy.CanRunHooks(null, null));
    }

    [Fact]
    public void UsageIncludesMultipleBucketsButNeverInfersAvailabilityFromPercentage()
    {
        var response = Json("""
          {"rateLimitsByLimitId":{"codex":{"primary":{"usedPercent":100,"windowDurationMins":300,"resetsAt":1790000000},
          "secondary":{"usedPercent":85,"windowDurationMins":10080},"credits":{"balance":"42"},
          "individualLimit":{"used":"10","limit":"100","unit":"usd"}},
          "other":{"primary":{"usedPercent":90},"rateLimitReachedType":"rateLimitReached"}}}
          """);
        var report = CodexUsageMonitor.Read(response);
        Assert.Null(report.Available);
        Assert.Equal(3, report.Windows.Length);
        Assert.Equal("42", report.Balance);
        Assert.Equal("10 / 100 usd", report.Budget);
        Assert.False(CodexUsageMonitor.Read(response, "other").Available);
        Assert.Equal("other", CodexUsageMonitor.Read(response, "other").LimitedModel);
        response["ordinaryUsageAllowed"] = false;
        report = CodexUsageMonitor.Read(response);
        Assert.False(report.Available);
        Assert.Equal(DateTimeOffset.FromUnixTimeSeconds(1790000000), report.Reset);
        response["ordinaryUsageAllowed"] = true;
        Assert.True(CodexUsageMonitor.Read(response).Available);
        response["rateLimitsByLimitId"]!["codex"]!["spendControlReached"] = true;
        Assert.False(CodexUsageMonitor.Read(response).Available);
        Assert.Null(CodexUsageMonitor.Read(Json("{}")).Available);
    }

    [Fact]
    public void AModelOnlyNotificationDoesNotExhaustOtherModelsOrTheAccount()
    {
        var update = Json("""
            {"rateLimits":{"limitId":"special","normalModelSlug":"model-x","rateLimitReachedType":"rate_limit_reached",
             "primary":{"usedPercent":100,"resetsAt":1790000000}}}
            """);
        Assert.Null(CodexUsageMonitor.Read(update).Available);
        Assert.Null(CodexUsageMonitor.Read(update, "model-y").Available);
        var usage = CodexUsageMonitor.Read(update, "model-x");
        Assert.False(usage.Available);
        Assert.Equal("model-x", usage.LimitedModel);
        Assert.Equal("special", Assert.Single(usage.Windows).Bucket);
        Assert.Equal(DateTimeOffset.FromUnixTimeSeconds(1790000000), usage.Reset);
    }

    [Theory]
    [InlineData("workspace_owner_credits_depleted", "工作區點數已用完")]
    [InlineData("workspace_member_credits_depleted", "工作區點數已用完")]
    [InlineData("workspace_owner_usage_limit_reached", "已達工作區使用上限")]
    [InlineData("workspace_member_usage_limit_reached", "已達工作區使用上限")]
    public void WorkspaceQuotaUsesTheBackendReason(string code, string message)
    {
        var data = Json("""{"rateLimits":{"limitId":"codex"}}""");
        data["rateLimits"]!["rateLimitReachedType"] = code;
        var usage = CodexUsageMonitor.Read(data, "model-x");
        Assert.False(usage.Available);
        Assert.Null(usage.LimitedModel);
        Assert.Equal(message, usage.Reason);
    }

    [Fact]
    public void PolicyErrorsAndFailedUsageReadsDoNotLookLikeAccountDepletion()
    {
        foreach (string code in new[] { "inferenceHookDenied", "modelNotFound", "organizationSpendLimitExceeded" })
        {
            var failure = CodexSession.RequestFailure(new JsonObject { ["data"] = new JsonObject { ["codexErrorInfo"] = code } });
            Assert.Equal(CodexState.PolicyBlocked, Assert.IsType<CodexBlockedException>(failure).State);
        }
        Assert.IsNotType<CodexBlockedException>(CodexSession.RequestFailure(Json("""{"message":"unable to read usage limits"}""")));
    }

    [Fact]
    public void NetworkCheckDoesNotPublishProxyCredentialsPathsOrRawErrors()
    {
        var details = CodexEnvironmentService.Network(key => key switch
        {
            "HTTPS_PROXY" => "https://someone:private@example.test",
            "CODEX_CA_CERTIFICATE" => @"Z:\private\missing.pem",
            "SSL_CERT_FILE" => typeof(CodexSession).Assembly.Location,
            _ => null
        });
        Assert.Equal("已設定", details["HTTPS_PROXY"]);
        Assert.Equal("未設定", details["NO_PROXY"]);
        Assert.Equal("可讀取", details["SSL_CERT_FILE"]);
        Assert.Equal("不存在或無法讀取", details["CODEX_CA_CERTIFICATE"]);
        Assert.DoesNotContain("private", JsonSerializer.Serialize(details));
        Assert.Contains("TLS", CodexEnvironmentService.Describe(new Exception("TLS private")));
        Assert.DoesNotContain("private", CodexEnvironmentService.Describe(new Exception("proxy private")));
        Assert.Contains("逾時", CodexEnvironmentService.Describe(new TimeoutException()));
        Assert.Equal(CodexState.Exhausted, Assert.IsType<CodexBlockedException>(CodexSession.RequestFailure(
            Json("""{"codexErrorInfo":"usageLimitExceeded"}"""))).State);
        Assert.Equal(CodexState.LoginRequired, Assert.IsType<CodexBlockedException>(CodexSession.RequestFailure(
            Json("""{"codexErrorInfo":"unauthorized"}"""))).State);
    }
}
