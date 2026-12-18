import calendar
import html
import json
import re
import threading
import time
from collections import OrderedDict
from concurrent.futures import Future
from datetime import date, datetime, timezone
from decimal import Decimal as D
from decimal import InvalidOperation
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener, urlopen
from zoneinfo import ZoneInfo

SH = ZoneInfo("Asia/Shanghai")
BASE = "https://fund.eastmoney.com/"
F10 = "https://fundf10.eastmoney.com/"
CODE = r"[0-9]{6}"


def now():
    return datetime.now(timezone.utc).isoformat()


def today():
    return datetime.now(SH).date()


def months(d, n):
    y, m = divmod(d.year * 12 + d.month - 1 - n, 12)
    end = calendar.monthrange(y, m + 1)[1]
    return date(
        y,
        m + 1,
        end if d.day == calendar.monthrange(d.year, d.month)[1] else min(end, d.day),
    )


class Problem(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def require(valid, message="参数无效", status=400):
    if not valid:
        raise Problem(message, status)


def upstream(valid, message="天天基金返回的数据格式异常"):
    require(valid, message, 502)


def code_ok(c):
    return isinstance(c, str) and re.fullmatch(CODE, c)


def decimal(v):
    try:
        x = D(str(v).replace("%", "").replace(",", "").strip())
        if x.is_finite():
            return x
    except InvalidOperation:
        pass


def num(v):
    x = decimal(v)
    if x is not None:
        return format(x, "f")


def plain(s):
    return html.unescape(
        re.sub("<[^>]*>", " ", re.sub("<!--.*?-->", "", s, flags=re.S))
    ).strip()


def decode(data):
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("gb18030")


def fetch(url, params=None, referer=BASE, timeout=12, direct=False, meta=None):
    if params:
        url += "?" + urlencode(params)
    op = build_opener(ProxyHandler({})).open if direct else urlopen
    try:
        with op(
            Request(url, headers={"User-Agent": "Mozilla/5.0", "Referer": referer}),
            timeout=timeout,
        ) as resp:
            if meta is not None:
                meta.update(
                    url=url,
                    fetched_at_utc=now(),
                    proxy_mode="direct" if direct else "system",
                )
                try:
                    meta["endpoint"] = resp.fp.raw._sock.getpeername()
                except AttributeError:
                    pass
            data = resp.read(8388609)
        upstream(len(data) <= 8388608, "上游响应超过 8 MiB")
        return decode(data)
    except Problem:
        raise
    except Exception as e:
        raise Problem("暂时无法取得天天基金数据，请稍后重试", 502) from e


def literal(text, key=None, default=None):
    if key:
        m = re.search(r"\bvar\s+" + re.escape(key) + r"\s*=\s*", text)
        if not m:
            return default
        result, end = json.JSONDecoder(parse_float=D).raw_decode(text, m.end())
        upstream(text[end:].lstrip().startswith(";") or not text[end:].strip())
        return result
    text = re.sub(r"^\s*(?:var\s+)?[a-zA-Z_]\w*\s*=\s*", "", text.lstrip("\ufeff"))
    return json.loads(text.strip().rstrip(";"), parse_float=D)


class Cache:
    def __init__(self, ttl=300):
        self.ttl = ttl
        self.lock = threading.Lock()
        self.slots = threading.BoundedSemaphore(4)
        self.active = {}
        self.saved = OrderedDict()

    def get(self, key, fn, refresh=False):
        with self.lock:
            hit = self.saved.get(key)
            if hit and hit[0] > time.monotonic() and not refresh:
                self.saved.move_to_end(key)
                return hit[1].result()
            own = key not in self.active
            f = self.active.setdefault(key, Future())
        if own:
            ttl = 86400 if key in ("catalog", "options") else self.ttl
            try:
                with self.slots:
                    f.set_result(fn())
            except Exception as exc:
                ttl = min(ttl, 30)
                f.set_exception(
                    exc
                    if isinstance(exc, Problem)
                    else Problem("上游数据格式异常，请稍后重试", 502)
                )
            with self.lock:
                self.active.pop(key)
                self.saved[key] = (time.monotonic() + ttl, f)
                self.saved.move_to_end(key)
                while len(self.saved) > 256:
                    self.saved.pop(next(k for k in self.saved if k != "catalog"))
        return f.result()


cache = Cache()
