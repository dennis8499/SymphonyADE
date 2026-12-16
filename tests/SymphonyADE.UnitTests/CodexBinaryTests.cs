namespace SymphonyADE.Tests;

public sealed class CodexBinaryTests : IDisposable
{
    readonly DirectoryInfo root = Directory.CreateTempSubdirectory("ade-codex-path-");
    const string Vendor = @"codex-win32-x64\vendor\x86_64-pc-windows-msvc\bin\codex.exe";

    string CreateFile(string relative)
    {
        var path = Path.Combine(root.FullName, relative);
        Directory.CreateDirectory(Path.GetDirectoryName(path)!);
        File.WriteAllText(path, "");
        return path;
    }

    [Theory]
    [InlineData(@"node_modules\@openai\" + Vendor)]
    [InlineData(@"node_modules\@openai\codex\node_modules\@openai\" + Vendor)]
    public void DetectsNativeNpmBinaryWithAndWithoutNpmOnPath(string relative)
    {
        string npm = Path.Combine(root.FullName, "npm");
        string expected = CreateFile(Path.Combine("npm", relative));
        Assert.Equal(expected, CodexBinary.Detect(npm, null));
        Assert.Equal(expected, CodexBinary.Detect(null, root.FullName));
    }

    [Fact]
    public void UsesPathOrderBeforeAppDataAndDetectsChanges()
    {
        string first = CreateFile(@"Custom CLI\codex.exe");
        string second = CreateFile(@"tools\codex.exe");
        string fallback = CreateFile(@"npm\node_modules\@openai\" + Vendor);
        string path = $" \"{Path.GetDirectoryName(first)}\" ;{Path.GetDirectoryName(second)}";
        Assert.Equal(first, CodexBinary.Detect(path, root.FullName));
        File.Delete(first);
        Assert.Equal(second, CodexBinary.Detect(path, root.FullName));
        File.Delete(second);
        Assert.Equal(fallback, CodexBinary.Detect(path, root.FullName));
    }

    [Fact]
    public void IgnoresShellLaunchersAndReturnsNullWhenNoBinaryExists()
    {
        CreateFile(@"npm\codex.cmd");
        CreateFile(@"npm\codex.ps1");
        Assert.Null(CodexBinary.Detect(";.;;", root.FullName));
    }

    [Fact]
    public void ExplicitPathMustBeAnExistingAbsoluteExecutable()
    {
        string path = CreateFile(@"custom\codex.exe");
        Assert.Equal(path, CodexBinary.Find(path));
        Assert.Throws<FileNotFoundException>(() => CodexBinary.Find("codex.exe"));
        string cmd = CreateFile(@"custom\codex.cmd");
        Assert.Throws<FileNotFoundException>(() => CodexBinary.Find(cmd));
        File.Delete(path);
        Assert.Throws<FileNotFoundException>(() => CodexBinary.Find(path));
    }

    public void Dispose() => root.Delete(recursive: true);
}
