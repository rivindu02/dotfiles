"""Keep PDF.js 6 compatible with qutebrowser's viewer and QtWebEngine."""

import base64
import functools
import hashlib
from pathlib import Path
import re

from qutebrowser.browser import downloads, pdfjs
from qutebrowser.qt.core import QUrl, QUrlQuery
from qutebrowser.utils import javascript, log, objreg, urlutils


# qutebrowser 3.7 supplies Map upsert methods, but PDF.js 6.5 also uses
# WeakMap upsert methods and Math.sumPrecise, missing in QtWebEngine 6.11.
# Extend the shared polyfills so both the viewer and PDF worker receive them.
_original_polyfills = getattr(
    pdfjs._get_polyfills, "_qute_original", pdfjs._get_polyfills
)


def get_polyfills():
    math_polyfill = Path(__file__).resolve().with_name("pdf-math-polyfill.js").read_text(encoding="ascii")
    return _original_polyfills() + math_polyfill + """
;(function() {
    if (typeof WeakMap.prototype.getOrInsert === "undefined") {
        Object.defineProperty(WeakMap.prototype, "getOrInsert", {
            configurable: true,
            writable: true,
            value: function(key, defaultValue) {
                if (!this.has(key)) {
                    this.set(key, defaultValue);
                }
                return this.get(key);
            }
        });
    }
    if (typeof WeakMap.prototype.getOrInsertComputed === "undefined") {
        Object.defineProperty(WeakMap.prototype, "getOrInsertComputed", {
            configurable: true,
            writable: true,
            value: function(key, callbackFunction) {
                if (typeof callbackFunction !== "function") {
                    throw new TypeError("Expected a callback function");
                }
                if (!this.has(key)) {
                    this.set(key, callbackFunction(key));
                }
                return this.get(key);
            }
        });
    }
})();
"""


get_polyfills._qute_original = _original_polyfills
pdfjs._get_polyfills = get_polyfills


# PDF.js 6 restricts inline JavaScript, including qutebrowser's own viewer
# startup/polyfill script. Authorize that exact script by hash, keeping the
# rest of the viewer's Content Security Policy intact.
_original = getattr(pdfjs.generate_pdfjs_page, "_qute_original", pdfjs.generate_pdfjs_page)
_policy_meta = re.compile(
    r'''(<meta\b(?=[^>]*\bhttp-equiv\s*=\s*["']Content-Security-Policy["'])[^>]*\bcontent\s*=\s*")([^"]*)(")''',
    re.IGNORECASE,
)


def generate_pdfjs_page(filename, url):
    html = _original(filename, url)
    script = re.search(r"</body><script>(.*?)</script>", html, re.DOTALL)
    if script is None:
        return html
    digest = base64.b64encode(hashlib.sha256(script[1].encode("utf-8")).digest()).decode("ascii")
    allowed_hash = "'sha256-" + digest + "'"

    def allow_startup(match):
        directives = match[2].split(";")
        for index, directive in enumerate(directives):
            tokens = directive.split()
            if tokens and tokens[0].lower() == "script-src":
                if "'unsafe-inline'" not in tokens and allowed_hash not in tokens:
                    directives[index] = directive + " " + allowed_hash
                break
        return match[1] + ";".join(directives) + match[3]

    return _policy_meta.sub(allow_startup, html)


# :config-source must replace the wrapper rather than nest wrappers on reload.
generate_pdfjs_page._qute_original = _original
pdfjs.generate_pdfjs_page = generate_pdfjs_page


# qutebrowser saves each PDF as tmpXXXXXXXX_<name>.pdf and PDF.js titles the
# tab from that path. Give PDF.js the original name as its display URL; the
# viewer still loads the temporary file.
_original_script = getattr(pdfjs._generate_pdfjs_script, "_qute_original", pdfjs._generate_pdfjs_script)
_temp_prefix = re.compile(r"^tmp[a-z0-9_]{8}_")


def _pdfjs_file_url(filename):
    url = QUrl("qute://pdfjs/file")
    query = QUrlQuery()
    query.addQueryItem("filename", filename)
    url.setQuery(query)
    return javascript.to_js(url.toString(urlutils.FormatOption.ENCODED))


def generate_pdfjs_script(filename):
    script = _original_script(filename)
    display_name = _temp_prefix.sub("", filename)
    if display_name == filename:
        return script
    return script.replace(
        "originalUrl: " + _pdfjs_file_url(filename),
        "originalUrl: " + _pdfjs_file_url(display_name),
    )


generate_pdfjs_script._qute_original = _original_script
pdfjs._generate_pdfjs_script = generate_pdfjs_script


# A PDF link opened in a new tab leaves that tab blank: the navigation becomes
# a download, and qutebrowser opens PDF.js in another tab. Reuse the blank tab
# that requested the PDF; otherwise open a new tab as before. Sites such as
# Moodle redirect to the file, so the requested URL may not be the PDF URL:
# then reuse the current blank tab, or else the last blank tab.
# _on_pdfjs_requested is a Qt slot: PyQt keeps calling the original even if the
# class attribute is replaced, so rewire each download's signal instead.
_original_init_item = getattr(
    downloads.AbstractDownloadManager._init_item, "_qute_original",
    downloads.AbstractDownloadManager._init_item,
)


def _on_pdfjs_requested(self, filename, original_url):
    tabbed_browser = objreg.get("tabbed-browser", scope="window", window="last-focused")
    # An aborted navigation can leave the link in url(), but no history entry
    # with a valid URL. Session saving skips such entries the same way.
    blank = [
        tab for tab in tabbed_browser.widgets()
        if not any(item.url().isValid() for item in tab.history)
        or tab.url().isEmpty() or tab.url().toString() == "about:blank"
    ]
    matching = [tab for tab in blank if tab.url(requested=True) == original_url]
    current = tabbed_browser.widget.currentWidget()
    if matching:
        target = matching[0]
    elif current in blank:
        target = current
    elif blank:
        target = blank[-1]
    else:
        self._on_pdfjs_requested(filename, original_url)
        return
    log.downloads.debug(f"Opening PDF.js in blank tab {target.tab_id} for {original_url.toDisplayString()}")
    target.load_url(pdfjs.get_main_url(filename, original_url))
    tabbed_browser.widget.setCurrentWidget(target)


def _init_item(self, download, *args, **kwargs):
    _original_init_item(self, download, *args, **kwargs)
    download.pdfjs_requested.disconnect()
    download.pdfjs_requested.connect(functools.partial(_on_pdfjs_requested, self))


_init_item._qute_original = _original_init_item
downloads.AbstractDownloadManager._init_item = _init_item
