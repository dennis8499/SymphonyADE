using System.Globalization;
using System.Text;

namespace SymphonyADE;

// Use one cat-file process for the entire review. Only the header is ASCII.
// Reading the blob through a StreamReader would discard the BOM and corrupt legacy bytes.
internal sealed class GitBlobs(StreamWriter input, Stream output, CancellationToken ct)
{
    readonly BufferedStream stream = new(output);
    readonly byte[] header = new byte[128];

    async Task<(string Hash, string Type, long Size)> Request(string verb, string obj)
    {
        if (obj.AsSpan().ContainsAny('\r', '\n', '\0')) throw new InvalidDataException("無效的 Git 路徑。");
        await input.WriteAsync($"{verb} {obj}\n".AsMemory(), ct).ConfigureAwait(false);
        await input.FlushAsync(ct).ConfigureAwait(false);
        for (int i = 0; i < header.Length; i++)
        {
            await stream.ReadExactlyAsync(header.AsMemory(i, 1), ct).ConfigureAwait(false);
            if (header[i] != '\n') continue;
            var parts = Encoding.ASCII.GetString(header, 0, i).Split(' ');
            if (parts.Length == 3 && long.TryParse(parts[2], NumberStyles.None, CultureInfo.InvariantCulture, out long size))
                return (parts[0], parts[1], size);
            break;
        }
        throw new InvalidDataException("無法讀取 Git 物件，請確認版本及 Git 是否支援 cat-file --batch-command。");
    }

    public async Task<DecodedText> Read(string obj, bool big5First, string? requested)
    {
        var info = await Request("info", obj).ConfigureAwait(false);
        if (info.Type != "blob") return TextFileCodec.Summary("非一般檔案", info.Size);
        if (info.Size > TextFileCodec.Limit) return TextFileCodec.Summary("檔案過大", info.Size);
        if (await Request("contents", info.Hash).ConfigureAwait(false) != info)
            throw new InvalidDataException("Git 物件內容已變更。");
        var bytes = new byte[info.Size];
        await stream.ReadExactlyAsync(bytes, ct).ConfigureAwait(false);
        await stream.ReadExactlyAsync(header.AsMemory(0, 1), ct).ConfigureAwait(false);
        if (header[0] != '\n') throw new InvalidDataException("Git 物件長度錯誤。");
        return TextFileCodec.Decode(bytes, big5First, requested);
    }

    public async Task<FileDiff> Diff(Review review, Change file, bool big5First,
        string? originalEncoding = null, string? modifiedEncoding = null)
    {
        var before = file.Type == "A" ? null :
            await Read(review.Parent + ":" + file.Path, big5First, originalEncoding).ConfigureAwait(false);
        var after = file.Type == "D" ? null :
            await Read(review.Sha + ":" + file.Path, big5First, modifiedEncoding).ConfigureAwait(false);
        return new(before, after);
    }
}
