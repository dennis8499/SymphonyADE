"""Extract local requirements as data. Keep reproducible locations without embedding files."""
from __future__ import annotations

from html.parser import HTMLParser
from io import BytesIO
import json
import re
import subprocess
import sys
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

from reconcile import read_json, require, text
from report import digest, file_hash

LIMIT = 32 * 1024 * 1024
FORM = {"input", "select", "textarea", "option", "button", "form"}
ATTRS = ("id", "name", "type", "placeholder", "aria-label", "required", "maxlength",
         "minlength", "min", "max", "step", "pattern", "readonly", "disabled", "multiple",
         "checked", "selected", "for", "method", "action")
EMAIL_DOMAIN = re.compile(r"[\w.-]+\.[a-zA-Z]{2,}")


def mask_email(value):
    """Find email candidates in linear time, including Unicode word characters."""
    parts, cursor, search = [], 0, 0
    while (at := value.find("@", search)) != -1:
        start = at
        while start > cursor and (value[start - 1].isalnum() or value[start - 1] in "_.+-"):
            start -= 1
        domain = EMAIL_DOMAIN.match(value, at + 1)
        if start < at and domain:
            parts.extend((value[cursor:start], "〔電子郵件〕"))
            cursor = domain.end()
            search = cursor
        else:
            search = at + 1
    parts.append(value[cursor:])
    return "".join(parts)


def clean(value):
    """Conservative masking of common literal values. The agent must still check context."""
    value = mask_email(value)
    value = re.sub(r"(?<!\d)09\d{2}[- ]?\d{3}[- ]?\d{3}(?!\d)", "〔手機〕", value)
    return re.sub(r"(?i)\b(password|token|api[_-]?key|密碼)([=:：]\s*)[^\s,，]+",
                  r"\1\2〔已隱去〕", value)


class StaticHTML(HTMLParser):
    blocks = {"p", "li", "br", "div", "section", "article", "tr", "ul", "ol", "label",
              "h1", "h2", "h3", "h4", "h5", "h6", "table", "header", "footer", "title"} | FORM
    ignored = {"script", "style", "template", "noscript", "iframe", "object", "svg"}

    def __init__(self):
        super().__init__()
        self.lines, self.parts, self.skip = [], [], []
        self.line = 1
        self.table = self.row = 0
        self.cells = None
        self.heading = ""
        self.in_heading = False

    def flush(self):
        value = " ".join("".join(self.parts).split())
        if value:
            if self.cells is not None and self.cells:
                self.cells[-1].append(value)
            else:
                if self.in_heading:
                    self.heading = clean(value)[:80]
                self.lines.append((f"L{self.line}", value))
        self.parts.clear()

    def finish_row(self):
        if self.cells is None:
            return
        self.flush()
        values = [" ".join(cell) for cell in self.cells]
        if any(values):
            where = f"L{self.row_line} 表{self.table}列{self.row}欄1–{len(values)}"
            self.lines.append((where + (" " + self.heading if self.heading else ""), " | ".join(values)))
        self.cells = None

    def handle_starttag(self, tag, attrs):
        if tag in self.ignored:
            self.skip.append(tag)
        if self.skip:
            return
        if tag in self.blocks:
            self.flush()
        if tag in ("table", "tr"):
            self.finish_row()
            if tag == "table":
                self.table += 1
                self.row = 0
            else:
                self.row += 1
                self.row_line = self.getpos()[0]
                self.cells = []
        elif tag in ("td", "th") and self.cells is not None:
            self.flush()
            self.cells.append([])
        elif tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self.in_heading = True
        if tag in FORM or tag == "label":
            a = dict(attrs)
            if tag == "input" and (a.get("type") or "").lower() == "hidden":
                return
            names = ATTRS + (("value",) if tag in ("option", "button") or
                             a.get("type") in ("submit", "radio", "checkbox") else ())
            props = [k if a[k] is None else f"{k}={a[k]}" for k in names if k in a]
            self.line = self.getpos()[0]
            self.parts.append("[" + " ".join([tag, *props]) + "] ")

    def handle_endtag(self, tag):
        if self.skip:
            if self.skip[-1] == tag:
                self.skip.pop()
        elif tag in self.blocks:
            self.flush()
            if tag in ("tr", "table"):
                self.finish_row()
            elif tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
                self.in_heading = False

    def handle_data(self, value):
        if not self.skip:
            if not self.parts:
                self.line = self.getpos()[0]
            self.parts.append(value)


def word(raw):
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with ZipFile(BytesIO(raw)) as archive:
        info = archive.getinfo("word/document.xml")
        require(info.file_size <= LIMIT, "DOCX 本文過大")
        xml = archive.read(info)
    require(b"<!DOCTYPE" not in xml.upper(), "DOCX 不支援 DTD")
    body = ElementTree.fromstring(xml).find(ns + "body")
    require(body is not None, "DOCX 缺少本文")
    def paragraph(node):
        return "".join((t.text or "") if t.tag == ns+"t" else " " for t in node.iter()
                       if t.tag in (ns+"t", ns+"tab", ns+"br")).strip()
    for index, node in enumerate(body, 1):
        if node.tag == ns+"p":
            yield f"段{index}", paragraph(node)
        elif node.tag == ns+"tbl":
            for row, tr in enumerate(node.findall(ns+"tr"), 1):
                cells = [" ".join(paragraph(p) for p in cell.iter(ns+"p")) for cell in tr.findall(ns+"tc")]
                if any(cells):
                    yield f"表{index}列{row}", " | ".join(cells)


def pdf(raw, root):
    # Use the same locked interpreter for CLI imports, installed skills and the VSIX.
    from bootstrap import prepare, PY_FLAGS
    python = prepare(root)
    program = """
from io import BytesIO
import json, sys
from pypdf import PdfReader
doc = PdfReader(BytesIO(sys.stdin.buffer.read()))
if doc.is_encrypted:
    sys.exit(3)
json.dump([p.extract_text() for p in doc.pages], sys.stdout)
"""
    proc = subprocess.run([python, *PY_FLAGS, "-c", program], input=raw, capture_output=True, timeout=60)
    require(proc.returncode != 3, "請提供未加密 PDF")
    require(proc.returncode == 0, "PDF 無法解析")
    for n, content in enumerate(json.loads(proc.stdout), 1):
        require(text(content), f"PDF 第 {n} 頁無文字層，請提供可擷取的文字")
        for line, value in enumerate(content.splitlines(), 1):
            yield f"頁{n}行{line}", value


def extract(raw, kind, root):
    if kind == "docx":
        return list(word(raw))
    if kind == "pdf":
        return list(pdf(raw, root))
    require(kind in ("text", "txt", "md", "markdown", "html", "htm"), f"不支援的檔案格式 {kind}")
    value = raw.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    require("\0" not in value, "請使用 UTF-8 文字")
    if kind in ("html", "htm"):
        parser = StaticHTML()
        parser.feed(value)
        parser.close()
        parser.flush()
        parser.finish_row()
        return parser.lines
    return [(f"L{n}", line) for n, line in enumerate(value.split("\n"), 1)]


def collect(root, message, paths, context_files=()):
    sources, chunks = [], []
    cursor = raw_cursor = 0
    def add(raw, kind, name, local=None):
        nonlocal cursor, raw_cursor
        try:
            parts = extract(raw, kind, root)
        except (ValueError, KeyError, BadZipFile, RuntimeError, ElementTree.ParseError, UnicodeError,
                NotImplementedError, subprocess.TimeoutExpired) as exc:
            raise ValueError(f"{name} 解析失敗，{exc}") from exc
        require(any(text(v) for _, v in parts), f"{name} 無可用的需求內容")
        spans = []
        for position, part in parts:
            raw_cursor += len(part) + bool(chunks)
            require(raw_cursor <= 500_000, "合併需求過長，請拆分工作")
            part = clean(part)
            if chunks:
                cursor += 1
            chunks.append(part)
            if part:
                spans.append(dict(at=position, start=cursor, end=cursor+len(part)))
            cursor += len(part)
            require(cursor <= 500_000, "合併需求過長，請拆分工作")
        source = dict(name=clean(name), kind=kind, sha256=digest(raw), spans=spans)
        if local:
            source["path"] = local
        sources.append(source)

    if text(message):
        add(message.encode(), "text", "輸入文字")
    references = []
    for filename, context in [(p, False) for p in paths] + [(p, True) for p in context_files]:
        path = (root / filename).resolve(strict=True)
        require(path.is_file() and path.stat().st_size <= LIMIT, f"{path.name} 須為 32 MiB 以內的檔案")
        relative = path.relative_to(root).as_posix() if path.is_relative_to(root) else None
        kind = path.suffix.lower()[1:]
        if context or kind in ("sql", "xlsx"):
            require(relative and kind in ("sql", "xlsx"), "參考資料須為工作區內的 SQL 或 XLSX")
            require(path.stat().st_size, f"{path.name} 參考資料不可空白")
            ref = dict(kind=kind, path=relative, name=clean(path.name), sha256=file_hash(path))
            if ref not in references:
                references.append(ref)
        else:
            add(path.read_bytes(), kind, path.name, relative)
    require(sources, "請輸入需求文字或選取檔案")
    result = dict(request="\n".join(chunks), sources=sources)
    if references:
        result["references"] = references
    return result


def validate(request, plan, root):
    require(plan["request"] == request["request"], "需求與匯入快照不符")
    for ref in request.get("references", []):
        from workspace import child
        path = child(root, ref["path"])
        require(path.is_file() and file_hash(path) == ref["sha256"],
                f"參考資料 {ref['name']} 已變動，請重新匯入")
    previous = 0
    for source in request["sources"]:
        require(text(source["name"]) and re.fullmatch("[0-9a-f]{64}", source["sha256"])
                and source["spans"], "需求來源缺少位置或版本")
        if "path" in source:
            from workspace import child
            path = child(root, source["path"])
            require(path.is_file() and file_hash(path) == source["sha256"],
                    f"需求來源 {source['name']} 已變動，請重新匯入")
        for span in source["spans"]:
            start, end = span["start"], span["end"]
            require(text(span["at"]) and previous <= start < end <= len(plan["request"])
                    and not plan["request"][previous:start].strip(), "需求來源定位有缺漏")
            previous = end
    require(previous and not plan["request"][previous:].strip(), "需求來源不完整")


def implementation_instruction(work, source, quote):
    """Check a direct instruction, never the contents of an imported attachment."""
    if source == "request":
        require(quote is None, "原始指示由 request.json 讀取")
        request = read_json(work / "request.json")
        spans = [span for item in request["sources"] if item["kind"] == "text"
                 and item["name"] == "輸入文字" and "path" not in item
                 for span in item["spans"]]
        quote = "\n".join(request["request"][s["start"]:s["end"]] for s in spans)
    else:
        require(source == "reply" and text(quote), "請引用使用者明確的實作指示及來源")
    quote = clean(quote.strip())
    # Conservative language guard. The CLI cannot authenticate the speaker.
    polite = r"請(?:先|直接|繼續|接著|立即|現在|幫我|協助|開始|進行)*"
    action = r"(?:實作|實現|修正|修好|修復|重構|開工|修改程式)"
    direct = re.match(
        rf"(?:\$harness\s+)?(?:{polite}(?:(?:依|按|照|根據)[^，。！？\n]{{1,80}})?{action}|"
        r"請把[^，。！？\n]{1,80}修好|please\s+(?:implement|fix|refactor)\b)", quote, re.I)
    # Match a complete skill token before the command. Keep the original
    # quote for the veto below and for the authorization journal.
    if not direct:
        path = r"@skills[\\/]harness[\\/]?(?:[ \t]*[，,][ \t]*|[ \t]+)"
        topic = r"(?:(?:依|按|照|根據|針對)[\w \t-]{0,76}(?:計畫書?|規格|建議|需求|問題)(?:進行)?)?"
        direct = re.match(
            rf"(?:{polite}使用[ \t]*{path}(?:{polite})?|{path}{polite}){topic}{action}",
            quote, re.I)
        if direct:
            # Distinguish 「實作前的評估」 from objects such as 「前端」 and 「前四項」.
            tail = quote[direct.end():].lstrip()
            purpose = re.match(r"之?前(?:的|先|[，,]|準備|評估|分析|規劃)|"
                               r"的?(?:計[畫劃]|規劃|評估|可行性|分析)|"
                               r"[^，,。！？\n]{0,80}前(?:置|的)?(?:進行|做)?(?:風險|可行性)?(?:評估|分析|規劃)", tail)
            hold = re.search(r"請問|是否|能否|可否|[嗎呢][。！]?$|暫緩|暫不|先不|先別|不要|不必|"
                             r"前[，, \t]*(?:請)?(?:先|評估|分析|檢查|確認|規劃)|"
                             rf"(?:勿|別|不|不用|無須|不得|未)(?:進行)?{action}", quote)
            direct = not (purpose or hold)
    deferred = re.search(r"[?？]|等我|待確認|先確認|是否實作|實作前先|實作計畫(?:書)?[。！]?$|"
                         r"(?:修正|修好|修改|重構)(?:本版|這份)?(?:計畫|規格|草稿)|"
                         r"先不要|不要實作|請勿|(?:僅|只)(?:做|要|交付)?(?:規劃|計畫)|do not|plan only", quote, re.I)
    require(direct and not deferred, "缺少明確實作指示。需求、選項回覆和計畫通過均維持規劃終點")
    return quote


def locate(request, mapping):
    """Match split or combined quotes to every intersecting paragraph in source order."""
    spans = iter((span, f"{n} · {s['name']} {span['at']}") for n, s in enumerate(request["sources"], 1)
                 for span in s["spans"])
    item = next(spans, None)
    offset = 0
    for entry in mapping:
        end = offset + len(entry["quote"])
        labels = []
        while item and item[0]["start"] < end:
            if item[0]["end"] > offset:
                labels.append(item[1])
            if item[0]["end"] > end:
                break
            item = next(spans, None)
        yield "、".join(dict.fromkeys(labels))
        offset = end
