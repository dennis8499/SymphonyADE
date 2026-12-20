using System.Text.Json.Nodes;

namespace SymphonyADE;

internal static class CodexPolicy
{
    static bool Allowed(JsonNode? choices, string value) =>
        choices is not JsonArray values || values.Any(v => v?.ToString() == value);

    internal static void VerifyLogin(CodexIdentity identity, string? workspace, JsonNode? config, JsonNode? rules)
    {
        var method = identity.Method == "chatgpt" ? "chatgpt" : "api";
        if (!Allowed(rules?["allowedLoginMethods"], method) ||
            config?["forced_login_method"] is { } forced && forced.ToString() != method)
            throw new InvalidDataException("目前登入方式不符合管理政策。");
        if (method == "chatgpt" && config?["forced_chatgpt_workspace_id"] is { } restriction &&
            (workspace == null || (restriction is JsonArray ids ? !Allowed(ids, workspace) : restriction.ToString() != workspace)))
            throw new InvalidDataException("無法確認目前帳號符合 CLI 指定的 ChatGPT 工作區，請在 CLI 核對登入身分。");
    }

    public static JsonObject Resolve(JsonObject requested, JsonNode? rules, JsonNode? local,
        PermissionChoice[]? profiles, Dictionary<string, string> restrictions, List<string> warnings)
    {
        var result = requested.DeepClone().AsObject();
        if (rules?["allowLocal"]?.GetValue<bool>() == false)
            throw new InvalidDataException("組織禁止使用 Codex Local，請向管理員確認角色權限。");
        if (rules?["allowedLoginMethods"] is JsonArray { Count: 0 })
            throw new InvalidDataException("管理政策不允許使用目前的登入方式。");

        var provider = result["model_provider"]?.ToString() ?? local?["model_provider"]?.ToString() ?? "openai";
        if (rules?["modelProvider"] is { } required && required.ToString() != provider ||
            !Allowed(rules?["allowedModelProviders"], provider))
            throw new InvalidDataException("模型供應商與管理政策不符，請核對 CLI 和專案設定。");

        var named = result["default_permissions"]?.GetValue<string>();
        if (named == null && (rules?["allowedPermissionProfiles"] != null || rules?["defaultPermissions"] != null))
        {
            named = rules["defaultPermissions"]?.ToString() ?? local?["default_permissions"]?.ToString();
            var corresponding = result["sandbox_mode"]?.ToString() switch
            {
                "workspace-write" => ":workspace",
                "read-only" => ":read-only",
                _ => ":danger-full-access"
            };
            if (string.IsNullOrEmpty(named) && profiles?.Any(p => p.Allowed && p.Id == corresponding) == true)
                named = corresponding;
            if (named != corresponding)
                throw new InvalidDataException("企業權限預設與原沙箱不同，請在執行環境明確選擇允許的權限設定檔。");
            result["default_permissions"] = named;
            warnings.Add("採用企業權限設定檔 " + named);
        }
        if (named != null)
        {
            if (profiles == null)
                throw new InvalidDataException("無法讀取權限設定檔，請更新 Codex CLI 或重新檢查政策。");
            if (!profiles.Any(p => p.Id == named && p.Allowed) ||
                rules?["allowedPermissionProfiles"] is JsonObject permitted && permitted[named]?.GetValue<bool>() != true)
                throw new InvalidDataException("權限設定檔不存在或已受限制，請改選允許的設定檔。");
            restrictions["sandbox_mode"] = "由權限設定檔 " + named + " 控制";
            restrictions["sandbox_workspace_write.network_access"] = restrictions["sandbox_mode"];
        }
        if (rules?["allowedWebSearchModes"] is JsonArray search)
        {
            if (!Allowed(search, result["web_search"]!.ToString()) && Allowed(search, "disabled"))
            {
                result["web_search"] = "disabled";
                warnings.Add("管理政策已停用網頁搜尋");
            }
            if (search.Count == 1) restrictions["web_search"] = "管理政策 · " + search[0];
        }
        if (rules?["featureRequirements"] is JsonObject pinned)
            foreach (var (name, value) in pinned)
            {
                restrictions["features." + name] = "管理政策 · " + value;
                if (value?.GetValue<bool>() == false && result["features"]?[name]?.GetValue<bool>() == true)
                {
                    result["features"]![name] = false;
                    warnings.Add("管理政策已停用 " + name);
                }
            }
        if (rules?["allowedApprovalPolicies"] is JsonArray { Count: 1 } approvals)
            restrictions["approval_policy"] = "管理政策 · " + approvals[0];
        if (rules?["allowedApprovalsReviewers"] is JsonArray { Count: 1 } reviewers)
            restrictions["approvals_reviewer"] = "管理政策 · " + reviewers[0];
        if (named == null && rules?["allowedSandboxModes"] is JsonArray { Count: 1 } modes)
            restrictions["sandbox_mode"] = "管理政策 · " + modes[0];

        if (rules?["network"]?["enabled"]?.GetValue<bool>() == false &&
            result["sandbox_workspace_write"]?["network_access"]?.GetValue<bool>() == true)
        {
            result["sandbox_workspace_write"]!["network_access"] = false;
            restrictions["sandbox_workspace_write.network_access"] = "管理政策禁止命令連網";
            warnings.Add("管理政策已停用命令連網");
        }

        CodexSession.CheckRequirements(result, rules);
        return result;
    }

    // The separate workflow scripts always require the original offline, worktree-only boundary.
    public static bool CanRunHooks(JsonNode? rules, JsonNode? local) =>
        local is JsonObject config && config.ContainsKey("default_permissions") && config["default_permissions"] == null &&
        rules?["allowLocal"]?.GetValue<bool>() != false &&
        rules?["allowedPermissionProfiles"] == null && rules?["defaultPermissions"] == null &&
        Allowed(rules?["allowedSandboxModes"], "workspace-write") &&
        Allowed(rules?["allowedWebSearchModes"], "disabled") &&
        rules?["allowManagedHooksOnly"]?.GetValue<bool>() != true;
}
