namespace SymphonyADE;

public interface IIssueTracker : IDisposable
{
    Task<Account> Authenticate(CancellationToken ct);
    Task<Group[]> Groups(CancellationToken ct);
    Task<Project[]> Projects(long group, CancellationToken ct);
    Task<Issue[]> Issues(Project project, long userId, CancellationToken ct);
    Task<Issue> Verify(Settings settings, Project project, long iid, CancellationToken ct);
    Task<string[]> Branches(long projectId, CancellationToken ct);
    Task<string?> Head(long projectId, string branch, CancellationToken ct);
    Task<Merge[]> Related(long projectId, string source, string target, CancellationToken ct);
    Task<Merge> ReadMr(long projectId, long iid, CancellationToken ct);
    Task<Merge> Draft(Job job, string title, string description, CancellationToken ct);
}

public interface IWorkspaceManager
{
    Task<Checkout> Prepare(Job job, CancellationToken ct);
    Task Check(Checkout work, CancellationToken ct);
    Task Restore(Checkout work, CancellationToken ct);
    Task<Inspection> Inspect(Job job, CancellationToken ct);
    Task Remove(Job job, string[] approvedExtras, CancellationToken ct);
    Task Discard(Job job, Func<Task> beforeRemove, Action beginRemoval, CancellationToken ct);
}
public interface IReviewService
{
    Task<Review?> Snapshot(Job job, CancellationToken ct);
    Task<FileDiff> Diff(Job job, string file, CancellationToken ct, bool big5First = false,
        string? originalEncoding = null, string? modifiedEncoding = null);
    Task<EncodingNotice[]> CheckEncodings(Job job, bool big5First, CancellationToken ct);
    Task Validate(Job job, CancellationToken ct);
    Task CheckTarget(Job job, string head, CancellationToken ct);
    Task Push(Job job, CancellationToken ct);
    Task Align(Job job, CancellationToken ct);
}
public interface IMergeRequestPublisher
{
    Task Publish(Job job, string title, string description, CancellationToken ct);
    Task Reconcile(Job job, CancellationToken ct);
}
public interface IStateStore : IDisposable
{
    void Save(Job job);
    Job[] Jobs();
    void DeleteJob(string key);
    string[] ManualOnly();
    void Log(string key, Activity activity);
    Activity[] Read(string key, int limit = 300);
}
public interface IWorkflowLoader
{
    Workflow Load(string path, Job job, RunSettings settings);
    Task Hook(string name, Checkout work, Workflow flow, CancellationToken ct, Action<string>? notice = null);
}
public record Workflow(string Prompt, Dictionary<string, string> Hooks, int TimeoutMs = 60000, int Turns = 20,
    string? Executable = null, RunSettings? Settings = null, SelectedSkill[]? Skills = null, string? Source = null);
public record Question(string Id, string Text, string[] Options, string Type = "string", bool Required = true, bool Secret = false);
public record Request(string Id, string Kind, string Text, Question[] Questions, string? Url = null);
public record Answer(Dictionary<string, string> Responses, bool Accept = false);
public record AgentEvent(string Kind, string Text);
public interface IAgentSession : IAsyncDisposable
{
    Task Run(string cwd, string? thread, string prompt, Action<AgentEvent> receive,
        Func<Request, CancellationToken, Task<Answer>> ask, CancellationToken ct);
    Task Steer(string text, CancellationToken ct);
}
public interface IWorktreeCleanupService
{
    Task<Inspection> Inspect(Job job, CancellationToken ct);
    Task Remove(Job job, bool automatic, string[] allowed, CancellationToken ct);
}
public interface IPollingScheduler
{
    DateTimeOffset? Next { get; }
    DateTimeOffset? Last { get; }
    void Configure(int seconds, bool enabled);
    Task Refresh(CancellationToken ct);
}
