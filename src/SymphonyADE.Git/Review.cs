using System.Text;

namespace SymphonyADE;

public sealed partial class Worktrees
{
    // A separate index freezes the complete worktree without modifying the user's staged version.
    async Task<string> Tree(Checkout work, CancellationToken ct)
    {
        await Check(work, ct);
        string cwd = work.Path;
        Require(await Read(cwd, ct, "ls-files", "--unmerged") == "", "請先處理衝突。");
        var idx = Path.Combine(work.Repository, $"symphony-{Guid.NewGuid():N}.index");
        try
        {
            await git.Run(cwd, ct, ["read-tree", work.Base], index: idx);
            await git.Run(cwd, ct, ["add", "--all", "--", "."], index: idx);
            var staged = (await git.Run(cwd, ct, ["diff", "--cached", "--name-only", "--no-renames", "--diff-filter=A", "-z", work.Base]))
                .Split('\0', StringSplitOptions.RemoveEmptyEntries).Where(p => File.Exists(Path.Combine(cwd, p))).ToArray();
            if (staged.Length != 0)
                await git.Run(cwd, ct, ["add", "-f", "--pathspec-from-file=-", "--pathspec-file-nul"], index: idx, input: string.Join('\0', staged) + "\0");
            var changed = await git.Run(cwd, ct, ["diff", "--cached", "--name-only", "-z", work.Base], index: idx);
            if (changed.Length > 0)
            {
                var attrs = await git.Run(cwd, ct, ["check-attr", "--cached", "-z", "--stdin", "filter"], index: idx, input: changed);
                Require(!attrs.Contains("\0filter\0lfs\0"), "含 LFS 檔案，請先人工處理。");
            }
            return (await git.Run(cwd, ct, ["write-tree"], index: idx)).Trim();
        }
        finally { File.Delete(idx); }
    }
    public async Task<Review?> Snapshot(Job job, CancellationToken ct)
    {
        var w = job.Work!;
        string tree = await Tree(w, ct);
        if (tree == await Read(w.Path, ct, "rev-parse", w.Base + "^{tree}")) return null;
        var message = $"#{job.Issue.Iid} {job.Issue.Title.ReplaceLineEndings(" ").Trim()}";
        string sha = (await git.Run(w.Path, ct, ["commit-tree", tree, "-p", w.Base, "-F", "-"], input: message + "\n")).Trim();
        await Read(w.Repository, ct, "update-ref", Ref(w, sha), sha);
        var parts = (await git.Run(w.Repository, ct, ["diff", "--no-renames", "--name-status", "-z", w.Base, sha]))
            .Split('\0', StringSplitOptions.RemoveEmptyEntries);
        List<Change> files = [];
        for (int i = 0; i < parts.Length; i += 2) files.Add(new(parts[i + 1], parts[i]));
        return new(sha, tree, w.Base, [.. files], message);
    }
    public Task<FileDiff> Diff(Job job, string file, CancellationToken ct, bool big5First = false,
        string? originalEncoding = null, string? modifiedEncoding = null)
    {
        Review r = job.Review!;
        var item = r.Files.Single(x => x.Path == file);
        return git.Blobs(job.Work!.Repository, ct, blobs =>
            blobs.Diff(r, item, big5First, originalEncoding, modifiedEncoding));
    }
    public Task<EncodingNotice[]> CheckEncodings(Job job, bool big5First, CancellationToken ct)
    {
        var review = job.Review!;
        return git.Blobs(job.Work!.Repository, ct, async blobs =>
        {
            List<EncodingNotice> notices = [];
            foreach (var file in review.Files)
            {
                var diff = await blobs.Diff(review, file, big5First).ConfigureAwait(false);
                if (TextFileCodec.Compare(file.Path, diff) is { } notice) notices.Add(notice);
            }
            return notices.ToArray();
        });
    }
    public async Task Validate(Job job, CancellationToken ct)
    {
        Checkout w = job.Work!;
        Review r = job.Review!;
        Require(w.Target == job.Target && r.Parent == w.Base && w.Branch == Eligibility.Branch(settings.User.Id, job.Issue.Iid));
        Require(await Read(w.Repository, ct, "show", "-s", "--format=%H %T %P", Ref(w, r.Sha)) == $"{r.Sha} {r.Tree} {r.Parent}");
        var head = await Read(w.Path, ct, "rev-parse", "HEAD");
        Require((head == w.Base || head == r.Sha) && await Tree(w, ct) == r.Tree, "檔案或版本已變動，請重新建立審查。");
    }
    public async Task CheckTarget(Job job, string head, CancellationToken ct)
    {
        var work = job.Work!;
        if (head == work.Base) return;
        // An advancing target still has the same three-dot diff if the original base is an ancestor.
        await git.Run(work.Repository, ct, ["fetch","--no-tags","--no-recurse-submodules",job.Project.Remote,
            "refs/heads/"+job.Target], auth: true);
        Require(await Read(work.Repository, ct, "merge-base", head, job.Review!.Sha) == work.Base,
            "目標分支的共同基底已改變，請先人工核對。");
    }
    public async Task Push(Job job, CancellationToken ct)
    {
        var w = job.Work!;
        // The empty expected remote value requires a new branch. Never replace an existing ref.
        string branch = "refs/heads/" + w.Branch;
        await git.Run(w.Repository, ct, ["push","--no-verify","--force-with-lease="+branch+":",
            job.Project.Remote,job.Review!.Sha+":"+branch], auth: true);
    }
    public async Task Align(Job job, CancellationToken ct)
    {
        var w = job.Work!;
        await Validate(job, ct);
        if (await Read(w.Path, ct, "diff", "--cached", "--name-only", "HEAD") != "")
            throw new IOException("已保留人工暫存區。清理前請先核對。");
        // Advance only the task branch and index. Never overwrite working files.
        await Read(w.Path, ct, "reset", "--mixed", job.Review!.Sha);
    }
}
