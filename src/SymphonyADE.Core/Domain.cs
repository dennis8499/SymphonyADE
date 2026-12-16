using System.Text.Json.Serialization;

namespace SymphonyADE;

public record Account(long Id, string Username, string Name, string Email);
public record Group(long Id, string Path);
public record Project(long Id, long GroupId, string Path, string DefaultBranch, string Remote);
public record Overrides(string Toml = "", string Workflow = "");
public sealed record SelectedSkill(string Name, string Source, string? Markdown = null, int Version = 0);
public sealed record WorkflowSelection(string Id, string Title, int Version, string Reason, string Markdown, SelectedSkill[] Skills);
public interface ITemplateSource
{
    WorkflowSelection? SelectWorkflow(Issue issue);
}
public record ProjectSetting(long Id, bool Auto = false, string Target = "", Overrides? Custom = null, bool Big5First = false);
public record Connection(string Url, string CaFile = "");
public record Settings(string Root, Connection Server, Account User, Group Group, ProjectSetting[] Projects,
    int PollSeconds = 30, bool Sync = true, int RetentionDays = 7, bool AutoClean = true,
    int MaxAgents = 3, int PerProject = 1, string CodexPath = "", bool Dark = true, Overrides? Custom = null)
{
    public RunSettings Resolve(long project)
    {
        var item = Projects.SingleOrDefault(p => p.Id == project);
        return new(CodexPath, Custom, item?.Custom, item?.Big5First == true);
    }
    [JsonIgnore] public string Identity => FormattableString.Invariant($"{Server.Url.TrimEnd('/')}|{User.Id}|{Group.Id}");
    public void Validate()
    {
        if (!Path.IsPathFullyQualified(Root) || User.Id <= 0 || Group.Id <= 0 ||
            Projects.Length == 0 || Projects.DistinctBy(p => p.Id).Count() != Projects.Length)
            throw new InvalidOperationException("請選擇工作區、群組和專案。");
        if (PollSeconds is < 1 or > 86400 || RetentionDays is < 0 or > 3650 ||
            MaxAgents is < 1 or > 32 || PerProject is < 1 or > 32)
            throw new InvalidOperationException("同步間隔須為 1 至 86400 秒，保留天數 0 至 3650，並行數 1 至 32。");
    }
}

public record Issue(long ProjectId, long Iid, string Title, string Description, string State,
    long[] Assignees, string[] Labels, string Url, DateTimeOffset Created, DateTimeOffset? Updated = null)
{
    public string Key => FormattableString.Invariant($"{ProjectId}:{Iid}");
}

public static class Eligibility
{
    public const string Label = "symphony:ready";
    public static bool Accept(Issue issue, long userId, long projectId) =>
        issue.ProjectId == projectId && projectId > 0 && issue.Iid > 0 && userId > 0 &&
        issue.State == "opened" && issue.Assignees.Contains(userId) &&
        issue.Labels.Contains(Label, StringComparer.Ordinal);
    public static string Branch(long userId, long iid) => FormattableString.Invariant($"symphony/{userId}/{iid}");
}

public record Checkout(string Repository, string Path, string Branch, string Target, string Base, string Id);
public record Change(string Path, string Type);
public record Review(string Sha, string Tree, string Parent, Change[] Files, string Message);
public record Merge(long Iid, long ProjectId, string Source, string Target, string Sha,
    string State, bool Draft, DateTimeOffset? MergedAt, string Url)
{
    public bool Matches(Job job) => ProjectId == job.Issue.ProjectId && Source == job.Work?.Branch &&
        Target == job.Work.Target && job.Review?.Sha == Sha && Iid > 0;
}

[JsonConverter(typeof(JsonStringEnumConverter))]
public enum Phase
{
    Queued, Running, Waiting, Editing, Retry, Failed, Paused, NoChanges, Review,
    Publishing, Uncertain, Published, Merged, Ineligible
}
public record Activity(DateTimeOffset Time, string Kind, string Text);
public sealed class Job(Issue issue, Project project, string target)
{
    public Issue Issue { get; set; } = issue;
    public Project Project { get; set; } = project;
    public string Target { get; set; } = target;
    public Phase Phase { get; set; } = Phase.Queued;
    public Checkout? Work { get; set; }
    public Review? Review { get; set; }
    public List<Review> History { get; set; } = [];
    public Merge? Mr { get; set; }
    public string? Thread { get; set; }
    public Guid? ThreadGeneration { get; set; }
    public string? ThreadProvider { get; set; }
    public int Attempts { get; set; }
    public DateTimeOffset? RetryAt { get; set; }
    public DateTimeOffset? PublishAfter { get; set; }
    public DateTimeOffset? CleanedAt { get; set; }
    public bool Restored { get; set; }
    public bool CreateHookPending { get; set; }
    public WorkflowSelection? Selection { get; set; }
    public bool Automatic { get; set; }
    public DateTimeOffset? StartedAt { get; set; }
    public string Note { get; set; } = "";
    public string Prompt { get; set; } = "";
    public string TestSummary { get; set; } = "";
    public long Tokens { get; set; }
    public bool Pushed { get; set; }
    public bool PostPending { get; set; }
    public bool Removing { get; set; }
    public bool DeletePending { get; set; }
    [JsonIgnore] public bool Deleting { get; set; }
    [JsonIgnore] public bool Unpublished => !Pushed && !PostPending && Mr == null &&
        Phase is not (Phase.Publishing or Phase.Uncertain or Phase.Published or Phase.Merged);
    public string CleanupWarning { get; set; } = "";
    [JsonIgnore] public string? ReviewedTarget { get; set; }
    [JsonIgnore] public string Key => Issue.Key;
    [JsonIgnore] public bool Busy => Phase is Phase.Running or Phase.Waiting or Phase.Publishing or Phase.Editing;
    public void Recover()
    {
        if (DeletePending)
        {
            Phase = Phase.Paused;
            Note = "上次刪除未完成，請重試刪除本機任務。";
        }
        else if (PostPending) Phase = Phase.Uncertain;
        else if (Phase is Phase.Publishing && Review != null) Phase = Phase.Review;
        else if (Busy || Phase is Phase.Queued or Phase.Retry)
        {
            Phase = Phase.Paused;
            Note = "上次作業已中斷，請檢查工作目錄後手動繼續。";
        }
    }
}

public sealed class AccessLostException(string message) : Exception(message);
public sealed class ServiceException(string message, int status, TimeSpan? retry = null) : Exception(message)
{
    public int Status { get; } = status;
    public TimeSpan? RetryAfter { get; } = retry;
    public bool Transient => Status is 408 or 429 or >= 500;
}

public record Inspection(long Bytes, string? Blocker = null, string[]? Extra = null)
{
    public bool Safe => Blocker == null && Extra is not { Length: > 0 };
}

public static class CleanupPolicy
{
    public static DateTimeOffset? Due(Job job, int days) =>
        job.Mr is { State: "merged", MergedAt: { } at } mr && mr.Matches(job) ? at.AddDays(days) : null;

    public static string? Block(Job job, Settings settings, DateTimeOffset now, bool automatic, bool inUse)
    {
        if (job.Deleting || job.DeletePending) return "本機任務刪除中或待重試";
        if (job.Work == null || job.CleanedAt != null) return "沒有工作目錄";
        if (inUse || job.Busy || job.Removing) return "使用中";
        if (job.PostPending || job.Phase == Phase.Uncertain) return "發佈待核對";
        if (job.Review != null && job.Mr?.Matches(job) != true) return "有未發佈成果";
        if (job.Phase is Phase.Retry or Phase.Queued or Phase.Review) return "待執行或審查";
        if (!automatic) return null;
        if (job.Restored) return "已手動重建，僅手動清理";
        if (!settings.AutoClean) return "自動清理已關閉";
        if (Due(job, settings.RetentionDays) is not { } due) return "等待確認合併";
        return now < due ? "保留期內" : null;
    }
}
