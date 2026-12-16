using System.Text.Json.Nodes;

namespace SymphonyADE;

public static class CodexUsageMonitor
{
    static DateTimeOffset? Reset(JsonNode? value) =>
        long.TryParse(value?.ToString(), out var n) && n is > 0 and <= 253402300799
            ? DateTimeOffset.FromUnixTimeSeconds(n) : null;

    // An update is sparse. Only a fresh, complete backend read can release a blocked queue.
    public static CodexUsage Read(JsonNode data, string? model = null)
    {
        var buckets = (data["rateLimitsByLimitId"] as JsonObject ?? []).ToDictionary();
        // A notification can concern just one model. Its snapshot is not necessarily the account bucket.
        if (data["rateLimits"] is { } single)
            buckets.TryAdd(single["limitId"]?.ToString() ?? "codex", single);
        var main = buckets.GetValueOrDefault("codex");
        List<CodexWindow> windows = [];
        foreach (var (key, bucket) in buckets)
            foreach (var name in new[] { "primary", "secondary" })
                if (bucket?[name] is { } value && value["usedPercent"] is JsonValue percent &&
                    percent.TryGetValue<double>(out var used))
                    windows.Add(new(key, value["windowDurationMins"]?.GetValue<int>(), Math.Clamp(used, 0, 100), Reset(value["resetsAt"])));

        var specific = model == null ? null : buckets.GetValueOrDefault(model) ?? buckets.Values
            .FirstOrDefault(b => b?["normalModelSlug"]?.ToString() == model);
        var blocked = new[] { main, specific }.FirstOrDefault(b =>
            b?["spendControlReached"]?.GetValue<bool>() == true || b?["rateLimitReachedType"] != null);
        bool? available = blocked != null ? false : data["ordinaryUsageAllowed"]?.GetValue<bool>();
        string? reason = blocked?["rateLimitReachedType"]?.ToString() switch
        {
            "workspace_owner_credits_depleted" or "workspace_member_credits_depleted" or
                "workspaceOwnerCreditsDepleted" or "workspaceMemberCreditsDepleted" => "工作區點數已用完",
            "workspace_owner_usage_limit_reached" or "workspace_member_usage_limit_reached" or
                "workspaceOwnerUsageLimitReached" or "workspaceMemberUsageLimitReached" => "已達工作區使用上限",
            _ when blocked?["spendControlReached"]?.GetValue<bool>() == true => "已達支出上限",
            _ when available == false => "Codex 可用額度已用完",
            _ => null
        };
        var source = blocked ?? main;
        var spend = source?["individualLimit"];
        var budget = spend == null ? null : $"{spend["used"]} / {spend["limit"]} {spend["unit"]}";
        var credits = main?["credits"];
        var balance = credits?["unlimited"]?.GetValue<bool>() == true ? "不限" : credits?["balance"]?.ToString();
        DateTimeOffset? reset = null;
        if (available == false)
        {
            if (source?["spendControlReached"]?.GetValue<bool>() == true) reset = Reset(spend?["resetsAt"]);
            reset ??= new[] { "primary", "secondary" }.Select(n => source?[n])
                .Where(w => w?["usedPercent"]?.GetValue<double>() >= 100)
                .Select(w => Reset(w?["resetsAt"])).Max();
        }
        var limitedModel = blocked != null && blocked != main && data["ordinaryUsageAllowed"]?.GetValue<bool>() != false
            ? model : null;
        return new([.. windows], available, reset, balance, reason, budget, limitedModel);
    }
}
