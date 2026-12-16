using System.Text.Json.Nodes;
using System.Text.Json.Serialization;

namespace SymphonyADE;

[JsonConverter(typeof(JsonStringEnumConverter))]
public enum CodexState { Checking, Ready, Restricted, LoginRequired, Changed, PolicyBlocked, Exhausted, Unavailable }

public sealed record CodexIdentity(string Method, string? Plan, string? Email, string? Workspace,
    [property: JsonIgnore] string Fingerprint, bool CanResume);

public sealed record CodexWindow(string Bucket, int? Minutes, double Used, DateTimeOffset? Reset);
public sealed record CodexUsage(CodexWindow[] Windows, bool? Available, DateTimeOffset? Reset,
    string? Balance = null, string? Reason = null, string? Budget = null, string? LimitedModel = null);
public sealed record PermissionChoice(string Id, bool Allowed, string? Description = null);

public sealed record CodexReadiness(CodexState State, string Message, CodexIdentity? Identity = null,
    string? Version = null, string? Provider = null, CodexUsage? Usage = null,
    PermissionChoice[]? Profiles = null, string[]? Warnings = null,
    Dictionary<string, string>? Restrictions = null, bool HooksAllowed = true)
{
    public bool CanRun => State is CodexState.Ready or CodexState.Restricted;
    [JsonIgnore] public JsonObject? Effective { get; init; }
    public string? Profile => Effective?["default_permissions"]?.ToString();
    public string? Search => Effective?["web_search"]?.ToString();
    public string? Sandbox => Effective?["sandbox_mode"]?.ToString();
    public bool? Network => Effective?["sandbox_workspace_write"]?["network_access"]?.GetValue<bool>();
    public string? Approval => Effective?["approval_policy"]?.ToString();
    [JsonIgnore] public string? InheritedModel { get; init; }
    public string? Model => Effective?["model"]?.ToString() ?? InheritedModel;
}

public sealed class CodexBlockedException(CodexState state, string message) : Exception(message)
{
    public CodexState State { get; } = state;
}

public interface ICodexEnvironmentService
{
    Task<CodexReadiness> Check(string cwd, RunSettings settings, CancellationToken ct);
}

// The dispatcher validates the identity again on the actual transport used for a turn.
public interface ICheckedCodexSession
{
    Action<CodexReadiness>? EnvironmentChecked { get; set; }
    JsonObject? ExecutionPolicy { get; set; }
}

// A generation is local to this workspace. Jobs never need an account identifier.
public sealed record CodexOwner(string Fingerprint, Guid Generation);
public interface ICodexOwnerStore
{
    CodexOwner? ReadOwner();
    void SaveOwner(CodexOwner value);
}
