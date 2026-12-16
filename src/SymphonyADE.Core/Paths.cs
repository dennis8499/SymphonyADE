namespace SymphonyADE;

public static class Paths
{
    public static bool Same(string path, string other) =>
        string.Equals(Path.TrimEndingDirectorySeparator(Path.GetFullPath(path)), Path.TrimEndingDirectorySeparator(Path.GetFullPath(other)), StringComparison.OrdinalIgnoreCase);

    // Never walk through junctions, even when the final path is lexically inside the root.
    public static string Inside(string root, string relative, bool allowGit = false)
    {
        if (!Path.IsPathFullyQualified(root) || Path.IsPathRooted(relative) || relative.Contains(':'))
            throw new IOException("無效的工作目錄。");
        string current = Path.TrimEndingDirectorySeparator(Path.GetFullPath(root));
        NoLink(current);
        foreach (var segment in relative.Split(['\\', '/'], StringSplitOptions.RemoveEmptyEntries))
        {
            if (segment is "." or ".." || segment.EndsWith('.') || segment.EndsWith(' ') ||
                !allowGit && string.Equals(segment, ".git", StringComparison.OrdinalIgnoreCase))
                throw new IOException("禁止存取此路徑。");
            current = Path.Combine(current, segment);
            NoLink(current);
        }
        return current;
    }
    public static void NoLink(string path)
    {
        try
        {
            if (File.GetAttributes(path).HasFlag(FileAttributes.ReparsePoint))
                throw new IOException("工作路徑含連結，已停止操作。");
        }
        catch (FileNotFoundException) { }
        catch (DirectoryNotFoundException) { }
    }
}
