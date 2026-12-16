using System.Text;

namespace SymphonyADE;

public sealed record TextFormat(string Name, bool Bom = false, string Eol = "無",
    bool NeedsConfirmation = false, bool Ascii = false, bool Supported = true)
{
    public string Label => Name + (Bom ? " BOM" : "");
}

public sealed record DecodedText(string Text, TextFormat Format);
public sealed record FileDiff(string Before, string After, TextFormat? BeforeFormat, TextFormat? AfterFormat)
{
    public FileDiff(DecodedText? original, DecodedText? modified)
        : this(original?.Text ?? "", modified?.Text ?? "", original?.Format, modified?.Format) { }
}
public sealed record EncodingNotice(string Path, string Message, bool Unchecked = false);

public static class TextFileCodec
{
    public const int Limit = 4 * 1024 * 1024;
    public const string Utf8 = "UTF-8", Big5 = "Big5", Little = "UTF-16 LE", Big = "UTF-16 BE";
    static readonly Encoding Utf = new UTF8Encoding(true, true);
    static readonly Encoding Le = new UnicodeEncoding(false, true, true);
    static readonly Encoding Be = new UnicodeEncoding(true, true, true);
    static readonly Encoding Legacy = CodePagesEncodingProvider.Instance.GetEncoding(950,
        EncoderFallback.ExceptionFallback, DecoderFallback.ExceptionFallback)!;

    static Encoding Codec(string name) => name switch
    {
        Utf8 => Utf, Big5 => Legacy, Little => Le, Big => Be,
        _ => throw new InvalidDataException("不支援的文字編碼。")
    };
    public static DecodedText Summary(string reason, long size) =>
        new($"[{reason}，{size} bytes]", new(reason, Supported: false));

    static string LineEndings(ReadOnlySpan<char> text)
    {
        string? eol = null;
        int i;
        while ((i = text.IndexOfAny('\r', '\n')) >= 0)
        {
            text = text[i..];
            var next = text[0] == '\n' ? "LF" : text.StartsWith("\r\n") ? "CRLF" : "CR";
            if (eol != null && eol != next) return "混合";
            eol = next;
            text = text[(next == "CRLF" ? 2 : 1)..];
        }
        return eol ?? "無";
    }

    // A failed legacy round trip could silently change even an untouched character.
    static DecodedText? TryDecode(ReadOnlySpan<byte> bytes, string name, bool bom, bool confirm = false)
    {
        var codec = Codec(name);
        try
        {
            var text = codec.GetString(bytes);
            if (name == Big5 && !bytes.SequenceEqual(codec.GetBytes(text))) return null;
            if (text.Any(c => char.IsControl(c) && c is not ('\t' or '\n' or '\r' or '\f')))
                return Summary("二進位檔案", bytes.Length);
            return new(text, new(name, bom, LineEndings(text), confirm, text.All(char.IsAscii)));
        }
        catch (ArgumentException e) when (e is DecoderFallbackException or EncoderFallbackException) { return null; }
    }

    public static DecodedText Decode(ReadOnlySpan<byte> bytes, bool big5First = false, string? requested = null)
    {
        if (bytes.Length > Limit) return Summary("檔案過大", bytes.Length);
        if (bytes.StartsWith(Encoding.UTF32.Preamble) || bytes.StartsWith((ReadOnlySpan<byte>)[0, 0, 0xfe, 0xff]))
            return Summary("不支援 UTF-32", bytes.Length);
        var marked = bytes.StartsWith(Utf.Preamble) ? Utf8 : bytes.StartsWith(Le.Preamble) ? Little :
            bytes.StartsWith(Be.Preamble) ? Big : null;
        if (marked != null)
        {
            if (!string.IsNullOrEmpty(requested) && requested != marked)
                throw new InvalidDataException("選擇的編碼與檔案 BOM 不符。");
            return TryDecode(bytes[Codec(marked).Preamble.Length..], marked, true)
                ?? Summary("無法解碼的 " + marked, bytes.Length);
        }
        if (!string.IsNullOrEmpty(requested))
            return TryDecode(bytes, requested, false) ?? throw new InvalidDataException($"無法使用 {requested} 完整解碼。");
        if (bytes.Contains((byte)0)) return Summary("二進位檔案", bytes.Length);
        if (big5First && !bytes.IsEmpty && TryDecode(bytes, Big5, false) is { } legacy) return legacy;
        return TryDecode(bytes, Utf8, false) ?? TryDecode(bytes, Big5, false, true)
            ?? Summary("無法辨識編碼", bytes.Length);
    }

    // Monaco exposes one line ending per model. Retain the original delimiter of
    // each line when the edited buffer has the same number of line breaks.
    static string RestoreMixed(string original, string edited, bool normalize)
    {
        var lines = Normalize(edited, "\n");
        var output = new StringBuilder(original.Length);
        var rest = original.AsSpan();
        int start = 0, next;
        while ((next = lines.IndexOf('\n', start)) >= 0)
        {
            int index = rest.IndexOfAny('\r', '\n');
            if (index < 0) break;
            rest = rest[index..];
            int length = rest.StartsWith("\r\n") ? 2 : 1;
            output.Append(lines, start, next - start).Append(rest[..length]);
            rest = rest[length..];
            start = next + 1;
        }
        if (next < 0 && rest.IndexOfAny('\r', '\n') < 0)
            return output.Append(lines.AsSpan(start)).ToString();
        if (!normalize) throw new InvalidDataException("檔案含混合換行，請確認是否統一為 CRLF。");
        return lines.Replace("\n", "\r\n");
    }

    public static byte[] Encode(DecodedText original, string text, string? convert = null,
        bool confirmed = false, bool normalize = false)
    {
        var format = original.Format;
        if (!format.Supported || format.NeedsConfirmation && !confirmed)
            throw new InvalidDataException("請先確認檔案編碼。");
        string name = format.Name;
        bool bom = format.Bom;
        if (!string.IsNullOrEmpty(convert))
        {
            if (convert is not (Utf8 or "UTF-8 BOM")) throw new InvalidDataException("不支援此轉換。");
            name = Utf8;
            bom = convert == "UTF-8 BOM";
        }
        if (text != original.Text)
            text = format.Eol == "混合" ? RestoreMixed(original.Text, text, normalize) :
                Normalize(text, format.Eol switch { "LF" => "\n", "CR" => "\r", _ => "\r\n" });
        var codec = Codec(name);
        try
        {
            var content = codec.GetBytes(text);
            if (content.Length + (bom ? codec.Preamble.Length : 0) > Limit)
                throw new InvalidDataException("儲存後超過內建編輯器的 4 MiB 上限。");
            if (name == Big5 && codec.GetString(content) != text)
                throw new InvalidDataException("Big5 無法完整保留文字，請選擇轉為 UTF-8 儲存。");
            return bom ? [.. codec.Preamble, .. content] : content;
        }
        catch (EncoderFallbackException e)
        {
            var prefix = Normalize(text[..Math.Clamp(e.Index, 0, text.Length)], "\n");
            throw new InvalidDataException($"第 {prefix.Count(c => c == '\n') + 1} 行、第 {prefix.Length - prefix.LastIndexOf('\n')} 欄的字元無法用 {name} 儲存，請修改字元或轉為 UTF-8。", e);
        }
    }

    static string Normalize(string text, string eol) =>
        text.Replace("\r\n", "\n").Replace('\r', '\n').Replace("\n", eol);

    public static EncodingNotice? Compare(string path, FileDiff diff)
    {
        var before = diff.BeforeFormat;
        var after = diff.AfterFormat;
        if (before is { Supported: false } || after is { Supported: false })
        {
            var reason = string.Join(" → ", before?.Label ?? "新增", after?.Label ?? "刪除");
            // A previously readable file becoming unreadable needs explicit review.
            return new(path, reason, Unchecked: before?.Supported != true || after == null || after.Name == "檔案過大");
        }
        if (after == null) return null;
        List<string> issues = [];
        if (before != null)
        {
            bool change = before.Name != after.Name && !(before.Ascii && !before.Bom || after.Ascii && !after.Bom);
            if (change || before.Bom != after.Bom)
                issues.Add(before.Label + " → " + after.Label);
            if (before.Eol != after.Eol && before.Eol != "無" && after.Eol != "無")
                issues.Add(before.Eol + " → " + after.Eol);
        }
        int added = diff.After.Count(c => c == '\uFFFD') - diff.Before.Count(c => c == '\uFFFD');
        if (added > 0) issues.Add($"新增 {added} 個替代字元（�）");
        if (after.NeedsConfirmation) issues.Add("疑似 Big5，請確認文字內容");
        return issues.Count == 0 ? null : new(path, string.Join("、", issues));
    }
}
