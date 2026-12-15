# -*- coding: utf-8 -*-

"""
KinoFlux — HTTP Client (Python 3.12+ / Kodi 19–22)
- Persistent HTTP/1.1 Keep-Alive connection pooling via requests + urllib3 PoolManager
- Thread-safe shared TLS adapters with cached SSLContext (ALPN & browser cipher suite)
- Fast TCP connect timeout + short TTL dead-host circuit breaker for offline scrapers
- Stale Keep-Alive socket transparent retry for idempotent requests
- Opt-in allow_insecure TLS fallback (no silent MITM downgrade on auth/API calls)
- Case-insensitive response headers dict on output="extended" / "headers"
- Automatic str/dict POST encoding, HEAD support, response close guarantees, api_key log masking
"""

import gzip
import html
import http.client
import http.cookiejar
import io
import platform
import random
import re
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.response
import zlib

from resources.lib.modules import dom_parser, log_utils

try:
    import requests
    from requests.adapters import HTTPAdapter

    _HAS_REQUESTS = True
except Exception:
    requests = None
    HTTPAdapter = object
    _HAS_REQUESTS = False

try:
    import certifi
except Exception:
    certifi = None

_BROWSER_CIPHERS = (
    "ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-RSA-AES128-GCM-SHA256:"
    "ECDHE-ECDSA-CHACHA20-POLY1305:ECDHE-RSA-CHACHA20-POLY1305:"
    "ECDHE-ECDSA-AES256-GCM-SHA384:ECDHE-RSA-AES256-GCM-SHA384:"
    "ECDHE-ECDSA-AES128-SHA:ECDHE-RSA-AES128-SHA:"
    "ECDHE-ECDSA-AES256-SHA:ECDHE-RSA-AES256-SHA:"
    "AES128-GCM-SHA256:AES256-GCM-SHA384:AES128-SHA:AES256-SHA"
)

_SSL_CONTEXTS = {}
_SSL_LOCK = threading.Lock()

_ADAPTERS = {}
_ADAPTER_LOCK = threading.Lock()
_THREAD_LOCAL = threading.local()

_DEAD_HOSTS = {}
_DEAD_HOSTS_LOCK = threading.Lock()
_DEAD_HOST_TTL = 45.0
_CONNECT_TIMEOUT_CAP = 8.0
_MAX_RESPONSE_BYTES = 5242880

_UA_CACHE = {"value": None, "expires": 0.0}
_UA_LOCK = threading.Lock()

_API_KEY_RE = re.compile(r"([?&](?:api_key|apikey|key|token|passkey)=)[^&\s]+", re.I)
_MISSING_SEMI_RE = re.compile(r"(&#[0-9]+)([^;0-9]+)")

_TEXT_CONTENT_TYPES = (
    "text/html",
    "text/plain",
    "text/javascript",
    "text/xml",
    "text/vtt",
    "application/json",
    "application/graphql+json",
    "application/javascript",
    "application/x-javascript",
    "application/xml",
    "application/vnd.apple.mpegurl",
    "application/x-mpegurl",
)


class _CaseInsensitiveDict(dict):
    """dict subclass supporting case-insensitive key lookups while staying JSON/dict compatible."""

    def __init__(self, data=None):
        super().__init__()
        self._lower = {}
        if data:
            items = data.items() if hasattr(data, "items") else data
            for k, v in items:
                self[k] = v

    def __setitem__(self, key, value):
        lk = key.lower() if isinstance(key, str) else key
        if lk in self._lower and self._lower[lk] != key:
            super().pop(self._lower[lk], None)
        self._lower[lk] = key
        super().__setitem__(key, value)

    def __getitem__(self, key):
        if super().__contains__(key):
            return super().__getitem__(key)
        lk = key.lower() if isinstance(key, str) else key
        if lk in self._lower:
            return super().__getitem__(self._lower[lk])
        raise KeyError(key)

    def __contains__(self, key):
        if super().__contains__(key):
            return True
        lk = key.lower() if isinstance(key, str) else key
        return lk in self._lower

    def get(self, key, default=None):
        try:
            return self[key]
        except KeyError:
            return default


def _mask_url(url):
    try:
        return _API_KEY_RE.sub(r"\1***", str(url))
    except Exception:
        return str(url)


def _ssl_context(alpn=True, verify=True):
    cache_key = (bool(alpn), bool(verify))
    with _SSL_LOCK:
        ctx = _SSL_CONTEXTS.get(cache_key)
        if ctx is not None:
            return ctx
        try:
            if not verify:
                context = ssl._create_unverified_context()
            else:
                context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
                context.load_default_certs()
                if certifi is not None:
                    try:
                        context.load_verify_locations(cafile=certifi.where())
                    except Exception:
                        pass
            try:
                context.set_ciphers(_BROWSER_CIPHERS)
            except Exception:
                pass
            context.minimum_version = ssl.TLSVersion.TLSv1_2
            if alpn:
                try:
                    context.set_alpn_protocols(["http/1.1"])
                except Exception:
                    pass
            elif platform.system() != "Windows":
                context.options |= getattr(ssl, "OP_NO_TICKET", 0x4000)
            context.options |= ssl.OP_NO_COMPRESSION
        except Exception:
            context = ssl._create_unverified_context() if not verify else ssl.create_default_context()
        _SSL_CONTEXTS[cache_key] = context
        return context


def _cached_random_agent():
    now = time.monotonic()
    with _UA_LOCK:
        if _UA_CACHE["value"] and now < _UA_CACHE["expires"]:
            return _UA_CACHE["value"]
        ua = randomagent()
        _UA_CACHE["value"] = ua
        _UA_CACHE["expires"] = now + 3600.0
        return ua


def _is_dead_host(host_key):
    if not host_key:
        return False
    now = time.monotonic()
    with _DEAD_HOSTS_LOCK:
        expires = _DEAD_HOSTS.get(host_key)
        if expires is None:
            return False
        if now < expires:
            return True
        _DEAD_HOSTS.pop(host_key, None)
        return False


def _mark_dead_host(host_key):
    if not host_key:
        return
    with _DEAD_HOSTS_LOCK:
        _DEAD_HOSTS[host_key] = time.monotonic() + _DEAD_HOST_TTL


def _clear_dead_host(host_key):
    if not host_key:
        return
    with _DEAD_HOSTS_LOCK:
        _DEAD_HOSTS.pop(host_key, None)


def _iter_exc_chain(exc):
    seen = set()
    cur = exc
    while cur is not None and id(cur) not in seen:
        seen.add(id(cur))
        yield cur
        nxt = getattr(cur, "reason", None)
        if isinstance(nxt, BaseException):
            cur = nxt
            continue
        if cur.__cause__ is not None:
            cur = cur.__cause__
            continue
        if cur.__context__ is not None:
            cur = cur.__context__
            continue
        if getattr(cur, "args", None) and isinstance(cur.args[0], BaseException):
            cur = cur.args[0]
            continue
        break


def _is_stale_keepalive_error(exc):
    for item in _iter_exc_chain(exc):
        name = type(item).__name__
        if name in ("RemoteDisconnected", "BadStatusLine", "ConnectionAbortedError", "BrokenPipeError"):
            return True
        msg = str(item).lower()
        if "remote end closed connection" in msg or "connection aborted" in msg:
            return True
    return False


def _is_connect_failure(exc):
    for item in _iter_exc_chain(exc):
        name = type(item).__name__
        if name in (
            "ConnectTimeout",
            "ConnectTimeoutError",
            "NewConnectionError",
            "NameResolutionError",
            "ConnectionRefusedError",
            "gaierror",
        ):
            return True
        msg = str(item).lower()
        if (
            "failed to establish a new connection" in msg
            or "failed to resolve" in msg
            or "name or service not known" in msg
            or "getaddrinfo failed" in msg
            or "connection refused" in msg
            or "network is unreachable" in msg
            or "host is unreachable" in msg
        ):
            return True
    return False


if _HAS_REQUESTS:

    class _BrowserTLSAdapter(HTTPAdapter):
        """HTTPAdapter sharing a persistent urllib3 PoolManager with our browser-like SSLContext."""

        def __init__(self, ssl_context, **kwargs):
            self._ssl_context = ssl_context
            super().__init__(**kwargs)

        def init_poolmanager(self, connections, maxsize, block=False, **pool_kwargs):
            pool_kwargs["ssl_context"] = self._ssl_context
            return super().init_poolmanager(connections, maxsize, block=block, **pool_kwargs)

        def proxy_manager_for(self, proxy, **proxy_kwargs):
            proxy_kwargs["ssl_context"] = self._ssl_context
            return super().proxy_manager_for(proxy, **proxy_kwargs)

        def cert_verify(self, conn, url, verify, cert):
            # Certificate verification and hostname checking are already enforced by self._ssl_context.
            if cert:
                super().cert_verify(conn, url, verify, cert)


def _get_adapter(alpn=True, verify=True):
    key = (bool(alpn), bool(verify))
    with _ADAPTER_LOCK:
        adapter = _ADAPTERS.get(key)
        if adapter is None:
            adapter = _BrowserTLSAdapter(
                _ssl_context(alpn=alpn, verify=verify),
                pool_connections=32,
                pool_maxsize=32,
                max_retries=0,
            )
            _ADAPTERS[key] = adapter
        return adapter


def _get_thread_session(alpn=True, verify=True):
    """Per-thread requests.Session sharing the global Keep-Alive connection pool adapter."""
    key = (bool(alpn), bool(verify))
    sessions = getattr(_THREAD_LOCAL, "sessions", None)
    if sessions is None:
        sessions = {}
        _THREAD_LOCAL.sessions = sessions
    sess = sessions.get(key)
    if sess is None:
        sess = requests.Session()
        sess.headers.clear()
        sess.headers["Accept"] = "*/*"
        sess.headers["Connection"] = "keep-alive"
        adapter = _get_adapter(alpn=alpn, verify=verify)
        sess.mount("http://", adapter)
        sess.mount("https://", adapter)
        sessions[key] = sess
    sess.cookies.clear()
    return sess


def _read_stream_bytes(raw_stream, max_bytes):
    buf = bytearray()
    remaining = max_bytes
    chunk_size = 65536 if max_bytes > 65536 else max_bytes
    try:
        if hasattr(raw_stream, "stream"):
            for chunk in raw_stream.stream(chunk_size, decode_content=False):
                if not chunk:
                    continue
                if len(chunk) >= remaining:
                    buf.extend(chunk[:remaining])
                    break
                buf.extend(chunk)
                remaining -= len(chunk)
        else:
            while remaining > 0:
                step = 65536 if remaining > 65536 else remaining
                chunk = raw_stream.read(step, decode_content=False)
                if not chunk:
                    break
                buf.extend(chunk)
                remaining -= len(chunk)
    except http.client.IncompleteRead as e:
        if e.partial:
            buf.extend(e.partial[:remaining])
    except Exception as e:
        if not buf:
            raise
        log_utils.log("Partial stream read (%s)" % e, log_utils.LOGDEBUG)
    return bytes(buf)


def _build_headers_and_post(
    url,
    headers,
    mobile,
    XHR,
    limit,
    referer,
    cookie,
    compression,
    output,
    redirect,
    post,
    for_requests=True,
):
    _headers = {}
    if isinstance(headers, dict):
        for k, v in headers.items():
            if v is not None:
                _headers[k] = str(v)

    header_keys_lower = {k.lower() for k in _headers}
    if "user-agent" not in header_keys_lower:
        if not mobile:
            _headers["User-Agent"] = _cached_random_agent()
        else:
            _headers["User-Agent"] = (
                "Mozilla/5.0 (iPhone; CPU iPhone OS 26_1 like Mac OS X) "
                "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.1 Mobile/15E148 Safari/604.1"
            )
    if "referer" not in header_keys_lower and referer is not None:
        _headers["Referer"] = str(referer)
    if "accept-language" not in header_keys_lower:
        _headers["Accept-Language"] = "hu-HU,hu;q=0.9,en-US;q=0.8,en;q=0.7"
    if "x-requested-with" not in header_keys_lower and XHR:
        _headers["X-Requested-With"] = "XMLHttpRequest"
    if "cookie" not in header_keys_lower and cookie is not None:
        _headers["Cookie"] = str(cookie)

    want_compression = bool(compression and limit is None and output != "file_size")
    if "accept-encoding" not in header_keys_lower:
        if want_compression:
            _headers["Accept-Encoding"] = "gzip, deflate"
        elif for_requests:
            _headers["Accept-Encoding"] = "identity"
    elif not compression:
        for k in list(_headers.keys()):
            if k.lower() == "accept-encoding":
                del _headers[k]
        if for_requests:
            _headers["Accept-Encoding"] = "identity"

    if not redirect and referer is None and "referer" not in header_keys_lower:
        for k in list(_headers.keys()):
            if k.lower() == "referer":
                del _headers[k]
    elif for_requests and not any(k.lower() == "referer" for k in _headers):
        parsed = urllib.parse.urlsplit(url)
        if parsed.scheme and parsed.netloc:
            _headers["Referer"] = "%s://%s" % (parsed.scheme, parsed.netloc)

    post_data = post
    if isinstance(post_data, dict):
        post_data = urllib.parse.urlencode(post_data).encode("utf-8")
    elif isinstance(post_data, str):
        post_data = post_data.encode("utf-8")

    if for_requests and post_data is not None:
        if not any(k.lower() == "content-type" for k in _headers):
            _headers["Content-Type"] = "application/x-www-form-urlencoded"

    return _headers, post_data


def _decompress_payload(result, encoding, url, retry_fn, _gzip_retry):
    if encoding == "gzip" and isinstance(result, bytes) and result:
        try:
            return gzip.GzipFile(fileobj=io.BytesIO(result)).read(), False
        except (IOError, EOFError, zlib.error) as e:
            if not _gzip_retry:
                log_utils.log(
                    "Gzip-Error (%s), retrying without compression: %s" % (e, _mask_url(url)),
                    log_utils.LOGDEBUG,
                )
                return retry_fn(), True
            raise
    elif encoding == "deflate" and isinstance(result, bytes) and result:
        try:
            return zlib.decompress(result), False
        except zlib.error:
            try:
                return zlib.decompress(result, -zlib.MAX_WBITS), False
            except zlib.error:
                return result, False
    return result, False


def _request_via_requests(
    url,
    close,
    redirect,
    error,
    proxy,
    post,
    headers,
    mobile,
    XHR,
    limit,
    referer,
    cookie,
    compression,
    output,
    timeout,
    decode,
    charset,
    alpn,
    allow_insecure,
    method,
    _gzip_retry,
    _ka_retry,
):
    resp = None
    sess = None
    parsed = urllib.parse.urlsplit(url)
    host_key = (parsed.netloc or "").lower()

    if proxy is None and _is_dead_host(host_key):
        log_utils.log("Dead-Host fast-fail: %s" % _mask_url(url), log_utils.LOGDEBUG)
        return None

    try:
        timeout_val = max(1.0, float(timeout))
        connect_timeout = min(_CONNECT_TIMEOUT_CAP, timeout_val)
        req_timeout = (connect_timeout, timeout_val)

        _headers, post_data = _build_headers_and_post(
            url=url,
            headers=headers,
            mobile=mobile,
            XHR=XHR,
            limit=limit,
            referer=referer,
            cookie=cookie,
            compression=compression,
            output=output,
            redirect=redirect,
            post=post,
            for_requests=True,
        )

        req_method = method
        if req_method is None:
            if post_data is not None:
                req_method = "POST"
            elif output == "file_size":
                req_method = "HEAD"
            else:
                req_method = "GET"

        proxies = {"http": str(proxy), "https": str(proxy)} if proxy is not None else None

        sess = _get_thread_session(alpn=alpn, verify=True)
        try:
            resp = sess.request(
                method=req_method,
                url=url,
                data=post_data,
                headers=_headers,
                allow_redirects=bool(redirect),
                timeout=req_timeout,
                proxies=proxies,
                stream=True,
            )
        except requests.exceptions.SSLError:
            if allow_insecure:
                sess.cookies.clear()
                sess = _get_thread_session(alpn=alpn, verify=False)
                resp = sess.request(
                    method=req_method,
                    url=url,
                    data=post_data,
                    headers=_headers,
                    allow_redirects=bool(redirect),
                    timeout=req_timeout,
                    proxies=proxies,
                    stream=True,
                )
            else:
                raise
        except requests.exceptions.ConnectTimeout:
            if proxy is None:
                _mark_dead_host(host_key)
                log_utils.log(
                    "Dead-Host cached (%ss, connect timeout): %s"
                    % (int(_DEAD_HOST_TTL), host_key),
                    log_utils.LOGDEBUG,
                )
            raise
        except requests.exceptions.ConnectionError as conn_err:
            if (
                not _ka_retry
                and req_method in ("GET", "HEAD")
                and _is_stale_keepalive_error(conn_err)
            ):
                log_utils.log(
                    "Keep-Alive stale socket retry: %s" % _mask_url(url),
                    log_utils.LOGDEBUG,
                )
                return _request_via_requests(
                    url,
                    close,
                    redirect,
                    error,
                    proxy,
                    post,
                    headers,
                    mobile,
                    XHR,
                    limit,
                    referer,
                    cookie,
                    compression,
                    output,
                    timeout,
                    decode,
                    charset,
                    alpn,
                    allow_insecure,
                    method,
                    _gzip_retry,
                    True,
                )
            if proxy is None and _is_connect_failure(conn_err):
                _mark_dead_host(host_key)
                log_utils.log(
                    "Dead-Host cached (%ss, connect error): %s"
                    % (int(_DEAD_HOST_TTL), host_key),
                    log_utils.LOGDEBUG,
                )
            raise

        if proxy is None:
            _clear_dead_host(host_key)

        if resp.status_code >= 400:
            log_utils.log(
                "Request-Error (%s): %s" % (str(resp.status_code), _mask_url(url)),
                log_utils.LOGDEBUG,
            )
            if not error:
                return None

        if output == "cookie":
            cookie_map = {c.name: c.value for c in sess.cookies}
            return "; ".join("%s=%s" % (k, v) for k, v in cookie_map.items())

        if output == "geturl":
            return resp.url

        if output == "headers":
            return _CaseInsensitiveDict(resp.headers.items())

        if output == "chunk":
            try:
                content_len = int(resp.headers.get("Content-Length", 0))
            except Exception:
                content_len = 2049 * 1024
            if content_len and content_len < (2048 * 1024):
                return None
            return _read_stream_bytes(resp.raw, 16 * 1024)

        if output == "file_size":
            try:
                return int(resp.headers.get("Content-Length", 0))
            except Exception:
                return 0

        if limit == "0":
            max_bytes = 224 * 1024
        elif limit is not None:
            max_bytes = max(1, int(limit) * 1024)
        else:
            max_bytes = _MAX_RESPONSE_BYTES

        result = _read_stream_bytes(resp.raw, max_bytes)
        encoding = (resp.headers.get("Content-Encoding") or "").strip().lower()

        def _retry_no_compression():
            try:
                resp.close()
            except Exception:
                pass
            retry_headers = dict(headers) if isinstance(headers, dict) else None
            if retry_headers:
                for k in list(retry_headers.keys()):
                    if k.lower() == "accept-encoding":
                        del retry_headers[k]
            return request(
                url,
                close=close,
                redirect=redirect,
                error=error,
                proxy=proxy,
                post=post,
                headers=retry_headers,
                mobile=mobile,
                XHR=XHR,
                limit=limit,
                referer=referer,
                cookie=cookie,
                compression=False,
                output=output,
                timeout=timeout,
                decode=decode,
                charset=charset,
                alpn=alpn,
                allow_insecure=allow_insecure,
                method=method,
                _gzip_retry=True,
                use_pool=False,
            )

        result, retried = _decompress_payload(result, encoding, url, _retry_no_compression, _gzip_retry)
        if retried:
            return result

        if isinstance(result, bytes):
            if output == "bytes":
                return result
            response_content_type = (resp.headers.get("Content-Type") or "").lower()
            if decode or any(ct in response_content_type for ct in _TEXT_CONTENT_TYPES):
                result = result.decode(charset, errors="ignore")

        if output == "extended":
            response_headers = _CaseInsensitiveDict(resp.headers.items())
            response_code = str(resp.status_code)
            cookie_map = {c.name: c.value for c in sess.cookies}
            cookie_out = "; ".join("%s=%s" % (k, v) for k, v in cookie_map.items())
            return (result, response_code, response_headers, _headers, cookie_out)

        return result
    except Exception as e:
        log_utils.log(
            "Request-Error: (%s) => %s" % (e, _mask_url(url)),
            log_utils.LOGDEBUG,
        )
        return None
    finally:
        if resp is not None:
            try:
                resp.close()
            except Exception:
                pass
        if sess is not None:
            try:
                sess.cookies.clear()
            except Exception:
                pass


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def http_error_302(self, req, fp, code, msg, headers):
        return urllib.response.addinfourl(fp, headers, req.get_full_url(), code)

    http_error_300 = http_error_302
    http_error_301 = http_error_302
    http_error_303 = http_error_302
    http_error_307 = http_error_302
    http_error_308 = http_error_302


def _request_via_urllib(
    url,
    close,
    redirect,
    error,
    proxy,
    post,
    headers,
    mobile,
    XHR,
    limit,
    referer,
    cookie,
    compression,
    output,
    timeout,
    decode,
    charset,
    alpn,
    allow_insecure,
    method,
    _gzip_retry,
):
    response = None
    parsed = urllib.parse.urlsplit(url)
    host_key = (parsed.netloc or "").lower()

    if proxy is None and _is_dead_host(host_key):
        log_utils.log("Dead-Host fast-fail: %s" % _mask_url(url), log_utils.LOGDEBUG)
        return None

    try:
        timeout_val = max(1, int(float(timeout)))
        ssl_ctx = _ssl_context(alpn=alpn, verify=True)

        handlers = []
        cookies = None
        if proxy is not None:
            handlers.append(urllib.request.ProxyHandler({"http": str(proxy), "https": str(proxy)}))
        if output in ("cookie", "extended") or not close:
            cookies = http.cookiejar.LWPCookieJar()
            handlers.append(urllib.request.HTTPCookieProcessor(cookies))
        if not redirect:
            handlers.append(_NoRedirectHandler())

        handlers.append(urllib.request.HTTPHandler())
        handlers.append(urllib.request.HTTPSHandler(context=ssl_ctx))
        opener = urllib.request.build_opener(*handlers)

        _headers, post_data = _build_headers_and_post(
            url=url,
            headers=headers,
            mobile=mobile,
            XHR=XHR,
            limit=limit,
            referer=referer,
            cookie=cookie,
            compression=compression,
            output=output,
            redirect=redirect,
            post=post,
            for_requests=False,
        )

        req_method = method
        if req_method is None and output == "file_size" and post_data is None:
            req_method = "HEAD"

        req_obj = urllib.request.Request(url, data=post_data, method=req_method)
        _add_request_header(req_obj, _headers, suppress_auto_referer=(not redirect and referer is None))

        try:
            try:
                response = opener.open(req_obj, timeout=timeout_val)
            except urllib.error.HTTPError:
                raise
            except urllib.error.URLError as e:
                if allow_insecure and isinstance(e.reason, ssl.SSLError):
                    unverified_ctx = _ssl_context(alpn=alpn, verify=False)
                    fallback_handlers = [
                        h for h in handlers if not isinstance(h, urllib.request.HTTPSHandler)
                    ]
                    fallback_handlers.append(urllib.request.HTTPSHandler(context=unverified_ctx))
                    response = urllib.request.build_opener(*fallback_handlers).open(
                        req_obj, timeout=timeout_val
                    )
                else:
                    if proxy is None and _is_connect_failure(e):
                        _mark_dead_host(host_key)
                        log_utils.log(
                            "Dead-Host cached (%ss, connect error): %s"
                            % (int(_DEAD_HOST_TTL), host_key),
                            log_utils.LOGDEBUG,
                        )
                    raise
        except urllib.error.HTTPError as resp:
            response = resp
            if proxy is None:
                _clear_dead_host(host_key)
            log_utils.log(
                "Request-Error (%s): %s" % (str(response.code), _mask_url(url)),
                log_utils.LOGDEBUG,
            )
            if not error:
                return None

        if proxy is None:
            _clear_dead_host(host_key)

        if output == "cookie":
            if cookies is None:
                return ""
            return "; ".join("%s=%s" % (i.name, i.value) for i in cookies)

        if output == "geturl":
            return response.geturl()

        if output == "headers":
            return _CaseInsensitiveDict(response.headers.items())

        if output == "chunk":
            try:
                content_len = int(response.headers.get("Content-Length", 0))
            except Exception:
                content_len = 2049 * 1024
            if content_len and content_len < (2048 * 1024):
                return None
            return response.read(16 * 1024)

        if output == "file_size":
            try:
                return int(response.headers.get("Content-Length", 0))
            except Exception:
                return 0

        if limit == "0":
            result = response.read(224 * 1024)
        elif limit is not None:
            result = response.read(int(limit) * 1024)
        else:
            try:
                result = response.read(_MAX_RESPONSE_BYTES)
            except http.client.IncompleteRead as e:
                result = e.partial

        encoding = (response.headers.get("Content-Encoding") or "").strip().lower()

        def _retry_no_compression():
            try:
                response.close()
            except Exception:
                pass
            retry_headers = dict(headers) if isinstance(headers, dict) else None
            if retry_headers:
                for k in list(retry_headers.keys()):
                    if k.lower() == "accept-encoding":
                        del retry_headers[k]
            return request(
                url,
                close=close,
                redirect=redirect,
                error=error,
                proxy=proxy,
                post=post,
                headers=retry_headers,
                mobile=mobile,
                XHR=XHR,
                limit=limit,
                referer=referer,
                cookie=cookie,
                compression=False,
                output=output,
                timeout=timeout,
                decode=decode,
                charset=charset,
                alpn=alpn,
                allow_insecure=allow_insecure,
                method=method,
                _gzip_retry=True,
                use_pool=False,
            )

        result, retried = _decompress_payload(result, encoding, url, _retry_no_compression, _gzip_retry)
        if retried:
            return result

        if isinstance(result, bytes):
            if output == "bytes":
                return result
            response_content_type = (response.headers.get("Content-Type") or "").lower()
            if decode or any(ct in response_content_type for ct in _TEXT_CONTENT_TYPES):
                result = result.decode(charset, errors="ignore")

        if output == "extended":
            response_headers = _CaseInsensitiveDict(response.headers.items())
            response_code = str(response.code)
            cookie_out = (
                "; ".join("%s=%s" % (i.name, i.value) for i in cookies)
                if cookies is not None
                else ""
            )
            return (result, response_code, response_headers, _headers, cookie_out)

        return result
    except Exception as e:
        log_utils.log(
            "Request-Error: (%s) => %s" % (e, _mask_url(url)),
            log_utils.LOGDEBUG,
        )
        return None
    finally:
        if close and response is not None:
            try:
                response.close()
            except Exception:
                pass


def request(
    url,
    close=True,
    redirect=True,
    error=False,
    proxy=None,
    post=None,
    headers=None,
    mobile=False,
    XHR=False,
    limit=None,
    referer=None,
    cookie=None,
    compression=True,
    output="",
    timeout="30",
    decode=False,
    charset="utf-8",
    alpn=True,
    allow_insecure=False,
    method=None,
    _gzip_retry=False,
    use_pool=False,
):
    if not url:
        return None

    url = str(url)
    if url.startswith("//"):
        url = "https:" + url

    if _HAS_REQUESTS and use_pool and cookie is None and output != "cookie":
        return _request_via_requests(
            url=url,
            close=close,
            redirect=redirect,
            error=error,
            proxy=proxy,
            post=post,
            headers=headers,
            mobile=mobile,
            XHR=XHR,
            limit=limit,
            referer=referer,
            cookie=cookie,
            compression=compression,
            output=output,
            timeout=timeout,
            decode=decode,
            charset=charset,
            alpn=alpn,
            allow_insecure=allow_insecure,
            method=method,
            _gzip_retry=_gzip_retry,
            _ka_retry=False,
        )

    return _request_via_urllib(
        url=url,
        close=close,
        redirect=redirect,
        error=error,
        proxy=proxy,
        post=post,
        headers=headers,
        mobile=mobile,
        XHR=XHR,
        limit=limit,
        referer=referer,
        cookie=cookie,
        compression=compression,
        output=output,
        timeout=timeout,
        decode=decode,
        charset=charset,
        alpn=alpn,
        allow_insecure=allow_insecure,
        method=method,
        _gzip_retry=_gzip_retry,
    )


def _add_request_header(_request, headers, suppress_auto_referer=False):
    if not headers:
        headers = {}
    try:
        scheme = getattr(_request, "type", "https") or "https"
        host = getattr(_request, "host", "")
        if host:
            _request.add_unredirected_header("Host", host)
        has_referer = any(k.lower() == "referer" for k in headers)
        if not has_referer and not suppress_auto_referer and host:
            _request.add_unredirected_header("Referer", "%s://%s" % (scheme, host))
        for key, val in headers.items():
            if val is not None:
                _request.add_header(key, str(val))
    except Exception:
        return


def parseDOM(html_doc, name="", attrs=None, ret=False):
    if attrs:
        attrs = {
            key: re.compile(value + ("$" if value else ""))
            for key, value in attrs.items()
        }
    results = dom_parser.parse_dom(html_doc, name, attrs, ret)
    if ret:
        return [result.attrs[ret.lower()] for result in results]
    return [result.content for result in results]


def replaceHTMLCodes(txt):
    if txt is None:
        return ""
    txt = _MISSING_SEMI_RE.sub(r"\1;\2", str(txt))
    txt = html.unescape(txt)
    txt = txt.replace("&quot;", '"').replace("&amp;", "&")
    return txt.strip()


def randomagent():
    uas = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:161.0) Gecko/20100101 Firefox/161.0",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:162.0) Gecko/20100101 Firefox/162.0",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36 Edg/159.0.0.0",
    )
    return random.choice(uas)


def agent():
    return "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:162.0) Gecko/20100101 Firefox/162.0"
