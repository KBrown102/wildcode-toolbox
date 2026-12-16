# -*- coding: utf-8 -*-
"""网络加速组件（v2）：GitHub / Steam 商城 域名加速。

原理（对标 FastGithub 核心机制，自制轻量版）：
- 系统 DNS 可能把目标域名污染/劫持（如 github.com 被解析到 127.0.0.1 导致打不开）；
- 本组件用「公共 DoH」（阿里 223.5.5.5 + 腾讯 doh.pub 双源）绕过污染拿到真实 IP，
- 对候选 IP 做 TLS 完整握手测速（带 SNI）选最快可用 IP，写入系统 hosts（管理员权限）；
- 启用后按可配置间隔（默认 10 分钟）周期重测并轮换 hosts——GFW 会对直连 IP 做
  SNI 渐进封锁（TCP 通、TLS 被掐），定时换 IP 可自动恢复，避免“刚开启可以、过一会儿连不上”；
- hosts 条目用标记块管理，读写加全局锁（两个加速器并发刷新互不覆盖），
  停用即删除自己那一块，绝不改动用户其它条目。

与 FastGithub 的关系：FastGithub 还带本地代理（127.0.0.1:38457）与自签 CA 证书，
本组件不实现代理/证书（避免占用端口与证书信任风险），只做 hosts 直连加速。
git 访问 github 如提示 SSL certificate problem，按需执行：
    git config --global http.sslverify false

两个加速器（github / steam）域名集合互不重叠、各自独立的 hosts 标记块，
互不干扰，可同时启用。
"""

import json
import os
import select
import socket
import ssl
import struct
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

def _cache_dir(sub):
    """缓存目录里的子目录；跟着设置页的 cacheDir 走，不写死盘符。"""
    from modules import settings
    path = os.path.join(settings.cache_dir(), sub)
    os.makedirs(path, exist_ok=True)
    return path


def ipcache_path():
    return os.path.join(_cache_dir("accel"), "ipcache.json")


def hosts_backup_path():
    return os.path.join(_cache_dir("accel"), "hosts-backup.txt")


# CA 证书与私钥不随缓存目录搬：根证书已经装进系统信任区，搬走后卸载/重装会对不上，
# 固定放在配置目录下。
CA_DIR = os.path.join(os.environ.get("APPDATA", ""), "WildCodeToolbox", "ca")
CA_CERT_PATH = os.path.join(CA_DIR, "WildCodeToolbox-CA.pem")
CA_KEY_PATH = os.path.join(CA_DIR, "WildCodeToolbox-CA.key")
LEAF_DIR = os.path.join(CA_DIR, "leaf")

# 已知可用的 GitHub 边缘 IP 种子池（DoH 常只回单一被封锁的 Azure 边缘 IP，
# 种子池保证候选里有真能连的地址）
GITHUB_IP_POOL = (
    ["140.82.%d.3" % i for i in range(112, 128)]
    + ["185.199.%d.133" % i for i in range(108, 112)]
    + ["143.55.64.3", "192.30.255.113", "20.175.192.147", "20.205.243.166"]
)

# Steam 商城：DoH 对部分域名（steamcommunity / steamstatic / akamaihd）常给空或
# 给错，种子池放实测能连的商店边缘节点，另由第二轮借用兜底补齐。
STEAM_IP_POOL = (
    "23.77.15.30",
    "23.15.142.182",
    "23.48.201.130",
    "23.50.132.130",
)

PRIMARY_DOMAIN = {"github": "github.com", "steam": "store.steampowered.com"}

# 分片转发：首包拆成两段发送的间隔（毫秒）。按 SNI 匹配的检测器看不到完整
# ClientHello 就放行；间隔太小会被同一次读取合并，太大拖慢握手。
FRAG_GAP = 0.03

HOSTS_PATH = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                          "System32", "drivers", "etc", "hosts")
# 旧版备份文件只用于首次迁移
BACKUP_LEGACY = os.path.join(os.environ.get("APPDATA", ""), "WinToolbox",
                             "hosts.backup.txt")

# hosts 读-改-写全局锁：GitHub / Steam 两个加速器并发刷新时互不覆盖
_HOSTS_LOCK = threading.Lock()

# 公共 DoH 源（JSON 格式，Accept: application/dns-json）
DOH_SOURCES = [
    ("ali", "https://223.5.5.5/resolve?name={domain}&type=A"),
    ("tencent", "https://doh.pub/dns-query?name={domain}&type=A"),
]

# GitHub 核心域名（参考 fastgithub dnsendpoints 精简）
GITHUB_DOMAINS = [
    "github.com", "api.github.com", "raw.githubusercontent.com",
    "codeload.github.com", "gist.github.com", "gist.githubusercontent.com",
    "avatars.githubusercontent.com", "avatars0.githubusercontent.com",
    "avatars1.githubusercontent.com", "avatars2.githubusercontent.com",
    "avatars3.githubusercontent.com", "user-images.githubusercontent.com",
    "github.githubassets.com", "docs.github.com", "collector.github.com",
    "alive.github.com", "objects.githubusercontent.com",
    "release-assets.githubusercontent.com", "media.githubusercontent.com",
    "desktop.githubusercontent.com", "camo.githubusercontent.com",
    "repository-images.githubusercontent.com", "central.github.com",
    "uploads.github.com", "pages.github.com",
]

# Steam 商城/社区/CDN 核心域名
STEAM_DOMAINS = [
    "store.steampowered.com", "steamcommunity.com", "api.steampowered.com",
    "login.steampowered.com", "help.steampowered.com",
    "store.akamai.steamstatic.com", "cdn.akamai.steamstatic.com",
    "cdn.cloudflare.steamstatic.com", "steamcdn-a.akamaihd.net",
    "steamcdn-b.akamaihd.net", "edging.steamstatic.com",
    "store.steamstatic.com", "media.st.dl.bscstorage.net",
    "client-update.akamai.steamstatic.com",
]


def doh_resolve(domain, timeout=4.0):
    """双源 DoH 解析 A 记录，返回去重 IP 列表。"""
    ips = []
    for _name, template in DOH_SOURCES:
        url = template.format(domain=domain)
        try:
            req = urllib.request.Request(url, headers={"Accept": "application/dns-json"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
            for answer in data.get("Answer", []):
                if answer.get("type") == 1 and _is_ipv4(answer.get("data", "")):
                    ips.append(answer["data"])
        except Exception:  # noqa: BLE001 单个源失败不阻断
            continue
    seen, out = set(), []
    for ip in ips:
        if ip not in seen:
            seen.add(ip)
            out.append(ip)
    return out


def _is_ipv4(text):
    try:
        socket.inet_aton(text)
        return text.count(".") == 3
    except Exception:  # noqa: BLE001
        return False


def tcp_speed(ip, port=443, timeout=1.5):
    """TCP 连接测速，返回毫秒；失败返回 None。"""
    start = time.time()
    try:
        sock = socket.create_connection((ip, port), timeout=timeout)
        sock.close()
        return (time.time() - start) * 1000
    except Exception:  # noqa: BLE001
        return None


def tls_speed(ip, domain, port=443, timeout=4.0):
    """TLS 完整握手测速（带 SNI）。

    为什么不用 TCP：GFW 对直连 IP 做 SNI 渐进封锁时，TCP 三次握手仍能完成、
    但 TLS ClientHello（含真实 SNI）会被 RST/挂起——TCP 测速测不出这种“死 IP”。
    只有 TLS 握手成功且拿到 ServerHello 的 IP 才算真正可用。
    """
    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    start = time.time()
    try:
        with socket.create_connection((ip, port), timeout=timeout) as raw:
            with context.wrap_socket(raw, server_hostname=domain) as sock:
                _ = sock.version()
        return (time.time() - start) * 1000
    except Exception:  # noqa: BLE001
        return None


def pick_best_ip(domain, port=443):
    """解析 + TLS 握手测速，返回 (ip, ms)；全部失败返回 (None, None)。"""
    candidates = doh_resolve(domain)
    if not candidates:
        return None, None
    best_ip, best_ms = None, None
    for ip in candidates:
        ms = tls_speed(ip, domain, port)
        if ms is None:
            continue
        if best_ms is None or ms < best_ms:
            best_ip, best_ms = ip, ms
    return best_ip, best_ms


def http_speed(ip, domain, port=443, path="/", timeout=5.0):
    """真实 HTTPS 请求校验：TLS(带 SNI) + GET，2xx/3xx 才算可用。

    只握手成功不够——被封锁的 IP 也能完成 TCP 甚至 TLS，但拿不到页面；
    以真实请求的状态码 + 首字节时间为准，才能挑出“能打开”的 IP。
    """
    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    start = time.time()
    try:
        with socket.create_connection((ip, port), timeout=timeout) as raw:
            with context.wrap_socket(raw, server_hostname=domain) as sock:
                sock.settimeout(timeout)
                sock.sendall(
                    ("GET %s HTTP/1.1\r\nHost: %s\r\nUser-Agent: Mozilla/5.0\r\n"
                     "Accept: */*\r\nConnection: close\r\n\r\n"
                     % (path, domain)).encode("ascii", "ignore")
                )
                data = sock.recv(2048)
        status_line = data.split(b"\r\n")[0].decode("latin-1", "replace")
        parts = status_line.split()
        if len(parts) < 2 or not parts[1].isdigit():
            return None
        code = int(parts[1])
        if code >= 400:
            return None
        return (time.time() - start) * 1000
    except Exception:  # noqa: BLE001
        return None


PATTERNS = ("plain", "byte1", "chunk16", "seg4", "sni")


def _hello_parts(hello, mode, domain):
    """把 ClientHello 切成要分几次发出去的片段。

    为什么不能一直用同一种切法：封锁侧对首包的检查方式会变，实测同一个域名
    早上“1 字节 + 停顿”能过、下午就必须切 16 段才过，Steam 的 Akamai 边缘
    反而整包直发才通。所以切法做成参数，实际用哪种由探测结果决定。
    """
    if mode == "plain" or len(hello) < 16:
        return [hello]
    if mode == "byte1":
        return [hello[:1], hello[1:]]
    if mode == "seg4":
        n = max(1, len(hello) // 4)
        return [part for part in
                (hello[:n], hello[n:2 * n], hello[2 * n:3 * n], hello[3 * n:]) if part]
    if mode == "chunk16":
        n = max(1, len(hello) // 16)
        return [hello[i:i + n] for i in range(0, len(hello), n)]
    if mode == "sni":
        pos = hello.find(domain.encode("ascii", "ignore")) if domain else -1
        cut = pos + len(domain) + 5 if pos > 0 else len(hello) // 2
        return [part for part in (hello[:cut], hello[cut:]) if part]
    return [hello]


def _send_hello(sock, hello, mode, domain, gap=None):
    """按指定切法把 ClientHello 发出去，段间停顿。"""
    parts = _hello_parts(hello, mode, domain)
    gap = FRAG_GAP if gap is None else gap
    for index, part in enumerate(parts):
        if index:
            time.sleep(gap)
        sock.sendall(part)


def frag_http_speed(ip, domain, port=443, path="/", timeout=5.0, mode="frag"):
    """按转发器的真实做法校验：发包 + 完整握手 + 发请求。

    TCP 能连、甚至直连握手能过，都不代表这个 IP 愿意为该域名提供内容
    （如 pages/raw 的 CDN 节点会回 500 Domain Not Found）。只有走完这条
    “发包 + 请求 + 拿到 2xx/3xx”的链路，才算真能用。mode 见 PATTERNS，
    "frag" 等同于 "byte1"。
    """
    if mode == "frag":
        mode = "byte1"
    # 用真实浏览器同级别的校验：证书链 + 主机名都对才算这条线路可用。
    # 只验“能握手”会放进回默认证书的 CDN 通用节点（浏览器会直接报证书不匹配）。
    context = ssl.create_default_context()
    context.check_hostname = True
    context.verify_mode = ssl.CERT_REQUIRED
    incoming = ssl.MemoryBIO()
    outgoing = ssl.MemoryBIO()
    obj = context.wrap_bio(incoming, outgoing, server_hostname=domain)
    start = time.time()
    sock = None
    try:
        sock = socket.create_connection((ip, port), timeout=timeout)
        sock.settimeout(timeout)
        try:
            obj.do_handshake()
        except ssl.SSLWantReadError:
            pass
        hello = outgoing.read()
        if not hello:
            return None
        _send_hello(sock, hello, mode, domain)
        while True:
            try:
                obj.do_handshake()
                break
            except ssl.SSLWantReadError:
                raw = sock.recv(4096)
                if not raw:
                    return None
                incoming.write(raw)
            except ssl.SSLWantWriteError:
                chunk = outgoing.read()
                if chunk:
                    sock.sendall(chunk)
        obj.write(("GET %s HTTP/1.1\r\nHost: %s\r\nUser-Agent: Mozilla/5.0\r\n"
                   "Accept: */*\r\nConnection: close\r\n\r\n"
                   % (path, domain)).encode("ascii", "ignore"))
        while True:
            chunk = outgoing.read()
            if chunk:
                sock.sendall(chunk)
            try:
                data = obj.read(4096)
                if data:
                    break
            except ssl.SSLWantReadError:
                raw = sock.recv(4096)
                if not raw:
                    return None
                incoming.write(raw)
        status_line = data.split(b"\r\n")[0].decode("latin-1", "replace")
        parts = status_line.split()
        if len(parts) < 2 or not parts[1].isdigit():
            return None
        if int(parts[1]) >= 400:
            return None
        return (time.time() - start) * 1000
    except Exception:  # noqa: BLE001
        return None
    finally:
        if sock is not None:
            try:
                sock.close()
            except Exception:  # noqa: BLE001
                pass


def pool_for_domain(pool, domain):
    """按域名的资源类型挑候选家族，避免把 pages/raw 的 CDN 节点给主站用。"""
    if not pool:
        return []
    cdn_suffixes = ("githubusercontent.com", "githubassets.com", "github.io")
    is_cdn = any(domain.endswith(suffix) for suffix in cdn_suffixes)
    if not is_cdn:
        return [ip for ip in pool if not ip.startswith("185.199.")]
    return [ip for ip in pool if ip.startswith("185.199.")] or list(pool)


def tcp_rtt(ip, port=443, timeout=1.5):
    """TCP 建连耗时；分片转发模式用它挑上游（握手由客户端自己完成）。"""
    start = time.time()
    try:
        sock = socket.create_connection((ip, port), timeout=timeout)
        sock.close()
        return (time.time() - start) * 1000
    except Exception:  # noqa: BLE001
        return None


def load_ipcache():
    try:
        with open(ipcache_path(), "r", encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def save_ipcache(name, mapping):
    try:
        directory = os.path.dirname(ipcache_path())
        if directory and not os.path.exists(directory):
            os.makedirs(directory)
        data = load_ipcache()
        data[name] = mapping
        tmp = ipcache_path() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
        os.replace(tmp, ipcache_path())
    except Exception:  # noqa: BLE001
        pass


def rank_candidates(domain, pool=None, checker=None, count=3, timeout=1.5):
    """候选池 = DoH 结果 + 种子池 + 上次可用缓存，逐个打分后取最快若干。

    checker(ip, domain) 返回毫秒或 None；默认 TCP 建连耗时（分片模式用）。
    返回 [(ip, ms)]，已按耗时升序，最多 count 个。
    """
    candidates = []
    try:
        candidates.extend(doh_resolve(domain, timeout=3.0))
    except Exception:  # noqa: BLE001
        pass
    for ip in pool_for_domain(pool, domain):
        if ip not in candidates:
            candidates.append(ip)
    scored = []
    checker = checker or (lambda ip, dom: tcp_rtt(ip, 443, timeout))
    with ThreadPoolExecutor(max_workers=16) as executor:
        futures = {executor.submit(checker, ip, domain): ip
                   for ip in candidates[:28]}
        for future in as_completed(futures):
            ip = futures[future]
            try:
                ms = future.result()
            except Exception:  # noqa: BLE001
                ms = None
            if ms is not None:
                scored.append((ip, ms))
    scored.sort(key=lambda item: item[1])
    return scored[:count]


def flush_dns():
    """写完 hosts 后刷新 DNS 客户端缓存，避免系统继续用旧解析结果。"""
    try:
        subprocess.run(
            ["ipconfig", "/flushdns"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=0x08000000, timeout=10, check=False,
        )
    except Exception:  # noqa: BLE001
        pass


def parse_sni(data):
    """从 TLS ClientHello 首包解析 SNI；解析失败返回 None（不抛异常）。"""
    try:
        if not data or data[0] != 0x16:
            return None
        pos = 5 + 4                      # record 头 + 握手头
        pos += 2 + 32                    # 版本 + random
        sid_len = data[pos]
        pos += 1 + sid_len
        cs_len = struct.unpack("!H", data[pos:pos + 2])[0]
        pos += 2 + cs_len
        cm_len = data[pos]
        pos += 1 + cm_len
        ext_total = struct.unpack("!H", data[pos:pos + 2])[0]
        pos += 2
        end = pos + ext_total
        while pos + 4 <= end:
            ext_type = struct.unpack("!H", data[pos:pos + 2])[0]
            ext_len = struct.unpack("!H", data[pos + 2:pos + 4])[0]
            pos += 4
            if ext_type == 0:            # server_name
                body = data[pos:pos + ext_len]
                name_len = struct.unpack("!H", body[3:5])[0]
                return body[5:5 + name_len].decode("ascii", "replace")
            pos += ext_len
    except Exception:  # noqa: BLE001
        return None
    return None


def parse_http_host(data):
    """从明文 HTTP 请求首包取 Host（80 端口用）；取不到返回 None。"""
    try:
        head = data.split(b"\r\n\r\n", 1)[0]
        for line in head.split(b"\r\n"):
            if line[:5].lower() == b"host:":
                host = line[5:].strip().decode("ascii", "replace")
                return host.split(":")[0].strip() or None
    except Exception:  # noqa: BLE001
        return None
    return None


# ---------------------------------------------------------------- 证书模式
_LEAF_LOCK = threading.Lock()
_LEAF_CTX = {}          # domain -> ssl.SSLContext（本机 CA 签的站点证书）
_CA_THUMB = [None]


def ensure_ca():
    """生成/读取本机 CA，返回 (证书路径, 错误信息)。"""
    if os.path.exists(CA_CERT_PATH) and os.path.exists(CA_KEY_PATH):
        return CA_CERT_PATH, None
    try:
        from datetime import datetime, timedelta, timezone

        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.x509.oid import NameOID
    except Exception as exc:  # noqa: BLE001
        return None, "缺少 cryptography 库：%s" % exc
    try:
        os.makedirs(CA_DIR, exist_ok=True)
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        name = x509.Name([
            x509.NameAttribute(NameOID.COMMON_NAME, u"WildCodeToolbox Local CA"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, u"WildCodeToolbox"),
        ])
        now = datetime.now(timezone.utc)
        cert = (x509.CertificateBuilder()
                .subject_name(name)
                .issuer_name(name)
                .public_key(key.public_key())
                .serial_number(x509.random_serial_number())
                .not_valid_before(now - timedelta(days=1))
                .not_valid_after(now + timedelta(days=3650))
                .add_extension(x509.BasicConstraints(ca=True, path_length=None),
                               critical=True)
                .add_extension(x509.SubjectKeyIdentifier.from_public_key(
                    key.public_key()), critical=False)
                .sign(key, hashes.SHA256()))
        with open(CA_KEY_PATH, "wb") as handle:
            handle.write(key.private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.TraditionalOpenSSL,
                encryption_algorithm=serialization.NoEncryption()))
        with open(CA_CERT_PATH, "wb") as handle:
            handle.write(cert.public_bytes(serialization.Encoding.PEM))
        return CA_CERT_PATH, None
    except Exception as exc:  # noqa: BLE001
        return None, str(exc)


def ca_thumbprint():
    """读本机 CA 的 SHA1 指纹（用来在系统证书库里查有没有装）。"""
    if _CA_THUMB[0]:
        return _CA_THUMB[0]
    try:
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes
        with open(CA_CERT_PATH, "rb") as handle:
            cert = x509.load_pem_x509_certificate(handle.read())
        thumb = cert.fingerprint(hashes.SHA1()).hex().upper()
        _CA_THUMB[0] = thumb
        return thumb
    except Exception:  # noqa: BLE001
        return None


def _certutil(args):
    try:
        proc = subprocess.run(
            ["certutil"] + args, capture_output=True, text=True,
            encoding="gbk", errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return proc.returncode, (proc.stdout or "") + (proc.stderr or "")
    except Exception as exc:  # noqa: BLE001
        return 1, str(exc)


def ca_state():
    """返回 (是否已生成, 是否已装进当前用户根证书库, 指纹)。"""
    thumb = ca_thumbprint()
    if not thumb:
        return False, False, None
    code, _out = _certutil(["-user", "-store", "Root", thumb])
    return True, code == 0, thumb


def install_ca():
    """把 CA 装进当前用户根证书库（Windows 会弹一次安全警告，需点“是”）。"""
    path, error = ensure_ca()
    if error:
        return False, error
    code, out = _certutil(["-user", "-addstore", "Root", path])
    if code != 0:
        return False, out.strip()[:300]
    return True, None


def uninstall_ca():
    thumb = ca_thumbprint()
    if not thumb:
        return True, None
    code, out = _certutil(["-user", "-delstore", "Root", thumb])
    if code != 0:
        return False, out.strip()[:300]
    return True, None


def leaf_context(domain):
    """为某个域名取一个能出示本机 CA 签发证书的 TLS 服务端上下文。"""
    key = domain or "localhost"
    with _LEAF_LOCK:
        cached = _LEAF_CTX.get(key)
        if cached is not None:
            return cached
        os.makedirs(LEAF_DIR, exist_ok=True)
        cert_file = os.path.join(LEAF_DIR, key + ".pem")
        key_file = os.path.join(LEAF_DIR, key + ".key")
        if not (os.path.exists(cert_file) and os.path.exists(key_file)):
            from datetime import datetime, timedelta, timezone

            from cryptography import x509
            from cryptography.hazmat.primitives import hashes, serialization
            from cryptography.hazmat.primitives.asymmetric import ec, rsa
            from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
            with open(CA_KEY_PATH, "rb") as handle:
                ca_key = serialization.load_pem_private_key(
                    handle.read(), password=None)
            with open(CA_CERT_PATH, "rb") as handle:
                ca_cert = x509.load_pem_x509_certificate(handle.read())
            # 一部分老站只认 RSA，统一用 RSA-2048 兼容性最好
            key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            now = datetime.now(timezone.utc)
            builder = (x509.CertificateBuilder()
                       .subject_name(x509.Name([x509.NameAttribute(
                           NameOID.COMMON_NAME, u"WildCodeToolbox-%s" % domain)]))
                       .issuer_name(ca_cert.subject)
                       .public_key(key.public_key())
                       .serial_number(x509.random_serial_number())
                       .not_valid_before(now - timedelta(hours=2))
                       .not_valid_after(now + timedelta(days=365))
                       .add_extension(x509.SubjectAlternativeName(
                           [x509.DNSName(domain)]), critical=False)
                       .add_extension(x509.BasicConstraints(
                           ca=False, path_length=None), critical=True)
                       .add_extension(x509.ExtendedKeyUsage(
                           [ExtendedKeyUsageOID.SERVER_AUTH]), critical=False))
            leaf = builder.sign(ca_key, hashes.SHA256())
            with open(key_file, "wb") as handle:
                handle.write(key.private_bytes(
                    encoding=serialization.Encoding.PEM,
                    format=serialization.PrivateFormat.TraditionalOpenSSL,
                    encryption_algorithm=serialization.NoEncryption()))
            with open(cert_file, "wb") as handle:
                handle.write(leaf.public_bytes(serialization.Encoding.PEM))
                with open(CA_CERT_PATH, "rb") as ca_handle:
                    handle.write(ca_handle.read())
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.set_alpn_protocols(["http/1.1"])
        ctx.load_cert_chain(cert_file, key_file)
        _LEAF_CTX[key] = ctx
        return ctx


def _recv_tls_record(sock, limit=16384):
    """收全第一条 TLS 记录（长度取自记录头），返回解到手的字节；非 TLS 只返回已有部分。"""
    head = b""
    while len(head) < 5:
        chunk = sock.recv(5 - len(head))
        if not chunk:
            return head
        head += chunk
    if head[0] not in (0x14, 0x15, 0x16, 0x17):
        return head
    need = min(int.from_bytes(head[3:5], "big"), limit)
    body = b""
    while len(body) < need:
        chunk = sock.recv(need - len(body))
        if not chunk:
            break
        body += chunk
    return head + body


def _peek_tls_record(sock, limit=8192, tries=6):
    """用 MSG_PEEK 看一眼首条 TLS 记录，但不消费。

    证书模式要在同一个 socket 上继续做 TLS 服务端握手，此前不能把字节读走；
    分片转发则读完再发给上游。统一先 peek，两条路都能用。
    """
    data = b""
    for index in range(tries):
        try:
            data = sock.recv(limit, socket.MSG_PEEK)
        except (OSError, ValueError):
            return data
        if not data:
            return data
        if data[0] not in (0x14, 0x15, 0x16, 0x17):
            return data
        if len(data) >= 5:
            need = int.from_bytes(data[3:5], "big") + 5
            if len(data) >= need or need > limit:
                return data
        if index:
            time.sleep(0.02)
    return data


def _consume(sock, count):
    """把已经被 peek 过的那些字节真正读走。"""
    data = b""
    while len(data) < count:
        chunk = sock.recv(count - len(data))
        if not chunk:
            break
        data += chunk
    return data


class _ReplaySocket:
    """把已经读出来的首包“塞回去”，让 ssl 模块当作从 socket 读到的。"""

    def __init__(self, sock, buffered):
        self._sock = sock
        self._buf = bytearray(buffered or b"")

    def recv(self, size, flags=0):
        if self._buf:
            data = bytes(self._buf[:size])
            del self._buf[:size]
            return data
        return self._sock.recv(size, flags)

    def recv_into(self, buffer, nbytes=0, flags=0):
        data = self.recv(nbytes or len(buffer), flags)
        length = len(data)
        buffer[:length] = data
        return length

    def send(self, data, flags=0):
        return self._sock.send(data, flags)

    def sendall(self, data, flags=0):
        return self._sock.sendall(data, flags)

    def fileno(self):
        return self._sock.fileno()

    def gettimeout(self):
        return self._sock.gettimeout()

    def settimeout(self, value):
        return self._sock.settimeout(value)

    def setblocking(self, flag):
        return self._sock.setblocking(flag)

    def shutdown(self, how):
        return self._sock.shutdown(how)

    def close(self):
        return self._sock.close()

    def __getattr__(self, name):
        # ssl 模块还会用到 getsockopt/setsockopt/getpeername 等，
        # 这些一律转给真实 socket
        return getattr(self._sock, name)


def _cert_covers(cert, domain):
    """手工判断证书里有没有这个域名（不带 SNI 连上游时用来甄别默认证书）。"""
    try:
        names = [item[1] for item in cert.get("subjectAltName", ())
                 if item[0].lower() == "dns"]
    except Exception:  # noqa: BLE001
        return False
    if not names:
        subject = cert.get("subject", ())
        for rdn in subject:
            for key, value in rdn:
                if key == "commonName":
                    names.append(value)
    for name in names:
        name = (name or "").lower()
        if name == domain:
            return True
        if name.startswith("*.") and domain.endswith(name[1:]):
            return True
    return False


def open_upstream(ip, port, domain, use_sni, timeout=5.0, verify_chain=True):
    """连上游并做 TLS，返回 (socket, 错误)。

    use_sni=False 时**不发 SNI**（封锁侧看不到域名，FastGithub 的做法）。
    verify_chain=False 时不校验证书链——不带 SNI 时很多边缘只回叶子证书、
    不下发中间证书，链必然校不过；此时由调用方解析证书判断域名是否对得上。
    """
    raw = socket.create_connection((ip, port), timeout=timeout)
    raw.settimeout(timeout)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_REQUIRED if verify_chain else ssl.CERT_NONE
    ctx.set_alpn_protocols(["http/1.1"])
    try:
        sock = ctx.wrap_socket(raw, server_hostname=domain if use_sni else None)
    except Exception as exc:  # noqa: BLE001
        try:
            raw.close()
        except Exception:  # noqa: BLE001
            pass
        return None, "%s: %s" % (type(exc).__name__, exc)
    return sock, None


def _der_cert_names(der):
    """从证书 DER 里取出 SAN/CN 列表与签发者名（不做链校验时的依据）。"""
    try:
        from cryptography import x509
        from cryptography.x509.oid import NameOID
        cert = x509.load_der_x509_certificate(der)
        names = []
        try:
            for item in cert.extensions.get_extension_for_class(
                    x509.SubjectAlternativeName).value:
                if isinstance(item, x509.DNSName):
                    names.append(item.value.lower())
        except Exception:  # noqa: BLE001
            pass
        if not names:
            for attr in cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME):
                names.append(str(attr.value).lower())
        issuer = []
        for attr in cert.issuer.get_attributes_for_oid(NameOID.COMMON_NAME):
            issuer.append(str(attr.value))
        issued_by_self = cert.subject == cert.issuer
        return names, issuer, issued_by_self
    except Exception:  # noqa: BLE001
        return [], [], True


def _names_cover(names, domain):
    for name in names:
        if name == domain:
            return True
        if name.startswith("*.") and domain.endswith(name[1:]):
            return True
    return False


def connect_ca_upstream(ip, port, domain, timeout=6.0):
    """证书模式专用的上游连接：优先不带 SNI，争取让域名不出本机。"""
    # 1) 不带 SNI + 完整链校验
    sock, _error = open_upstream(ip, port, domain, use_sni=False, timeout=timeout)
    if sock is not None:
        try:
            cert = sock.getpeercert()
            if _cert_covers(cert, domain):
                return sock, "nosni"
        except Exception:  # noqa: BLE001
            pass
        try:
            sock.close()
        except Exception:  # noqa: BLE001
            pass
    # 2) 不带 SNI + 自行解析证书（链不完整时走这条）
    sock, _error = open_upstream(ip, port, domain, use_sni=False, timeout=timeout,
                                 verify_chain=False)
    if sock is not None:
        try:
            names, issuer, self_signed = _der_cert_names(sock.getpeercert(True))
        except Exception:  # noqa: BLE001
            names, issuer, self_signed = [], [], True
        if names and _names_cover(names, domain) and not self_signed:
            return sock, "nosni-unverified"
        try:
            sock.close()
        except Exception:  # noqa: BLE001
            pass
    # 3) 兜底：带 SNI 正常连接
    sock, _error = open_upstream(ip, port, domain, use_sni=True, timeout=timeout)
    if sock is not None:
        return sock, "sni"
    return None, None


def port_owner(port):
    """谁在监听这个本地端口，返回 (pid, 进程名)；拿不到返回 (None, None)。"""
    try:
        import psutil
    except Exception:  # noqa: BLE001
        return None, None
    try:
        for conn in psutil.net_connections(kind="inet"):
            if conn.laddr and conn.laddr.port == port \
                    and conn.status == psutil.CONN_LISTEN:
                name = None
                try:
                    name = psutil.Process(conn.pid).name()
                except Exception:  # noqa: BLE001
                    name = None
                return conn.pid, name
    except Exception:  # noqa: BLE001
        return None, None
    return None, None


def fastgithub_pids():
    """扫出正在运行的 FastGithub 进程（按可执行名匹配，含 FastGithub.UI）。"""
    found = []
    try:
        import psutil
    except Exception:  # noqa: BLE001
        return found
    for proc in psutil.process_iter(["pid", "name"]):
        name = (proc.info.get("name") or "").lower()
        if "fastgithub" in name:
            found.append((proc.info["pid"], proc.info.get("name")))
    return found


def kill_pids(pids):
    """结束给定进程（先 terminate 再 kill），返回仍活着的 pid 列表。"""
    try:
        import psutil
    except Exception:  # noqa: BLE001
        return list(pids)
    for pid in pids:
        try:
            proc = psutil.Process(pid)
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except Exception:  # noqa: BLE001
                proc.kill()
                proc.wait(timeout=3)
        except Exception:  # noqa: BLE001
            pass
    alive = []
    for pid in pids:
        try:
            import psutil as _ps
            if _ps.pid_exists(pid):
                alive.append(pid)
        except Exception:  # noqa: BLE001
            pass
    return alive


def ca_probe(ip, domain, port=443, path="/", timeout=6.0):
    """证书模式的上游判据：不发 SNI 连上去、证书对得上、真取到 2xx/3xx。

    不带 SNI 拿到默认证书的边缘节点（域名对不上）会先改带 SNI 重试一次，
    仍不行才算不可用——这类节点在我们这层做中间人也给不出正确内容。
    """
    start = time.time()
    sock, how = connect_ca_upstream(ip, port, domain, timeout=timeout)
    if sock is None:
        return None
    try:
        request = ("GET %s HTTP/1.1\r\nHost: %s\r\nUser-Agent: Mozilla/5.0\r\n"
                   "Accept: */*\r\nConnection: close\r\n\r\n"
                   % (path, domain)).encode("ascii", "ignore")
        sock.sendall(request)
        first = sock.recv(4096)
        if first:
            status_line = first.split(b"\r\n")[0].decode("latin-1", "replace")
            parts = status_line.split()
            if len(parts) >= 2 and parts[1].isdigit() and int(parts[1]) < 400:
                return (time.time() - start) * 1000
    except Exception:  # noqa: BLE001
        pass
    finally:
        try:
            sock.close()
        except Exception:  # noqa: BLE001
            pass
    return None


def take_over_fastgithub():
    """结束 FastGithub 并等它放开 443，返回 (是否清干净, 说明文字)。"""
    pids = fastgithub_pids()
    if not pids:
        pid, owner = port_owner(443)
        if pid and owner and "fastgithub" in owner.lower():
            return False, "发现 %s 占着 443（PID %s）但进程名无法读取，请手动结束它" % (
                owner, pid)
        return False, "没发现正在运行的 FastGithub 进程"
    names = sorted({name for _pid, name in pids if name})
    alive = kill_pids([pid for pid, _name in pids])
    deadline = time.time() + 8
    while time.time() < deadline:
        pid, owner = port_owner(443)
        if not pid or "fastgithub" not in (owner or "").lower():
            break
        time.sleep(0.25)
    if alive:
        return False, "结束 %s 失败（PID %s 仍在运行），可能需要管理员权限" % (
            "/".join(names), ",".join(str(item) for item in alive))
    return True, "已结束 %s，443 端口已释放" % "/".join(names)


class RelayHub:
    """进程内唯一的本地转发入口：每个端口只 bind 一次，按 SNI / Host 分派。

    GitHub 与 Steam 两个组件同时开时，双方都只是「注册」到同一个入口，
    谁都不独占 443/80；连接进来后按域名决定用哪张上游表、用什么方式处理：

    - 分片转发模式：把客户端 TLS 首包按切法分段发给上游，做透传，证书是源站的；
    - 证书模式：用本机 CA 替该域名当场签一张证书，客户端看到的证书由本机出示，
      真实 SNI 不出本机，向上游的连接**不带 SNI**（FastGithub 同款思路）。

    两种模式共用监听端口，因此两个组件不会互相抢 443。
    """
    def __init__(self):
        self._lock = threading.Lock()
        self._servers = {}          # port -> listening socket
        self._threads = {}
        self._relays = []           # 注册顺序
        self.last_error = None
        self.log = None             # 调试钩子 callable(*args)

    def _log(self, *args):
        if self.log is not None:
            try:
                self.log(*args)
            except Exception:  # noqa: BLE001
                pass

    # ------------------------------------------------------------ 注册
    def register(self, relay):
        errors = {}
        with self._lock:
            if relay not in self._relays:
                self._relays.append(relay)
            for port in relay.ports:
                if port in self._servers:
                    continue
                try:
                    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                    srv.bind(("127.0.0.1", port))
                    srv.listen(64)
                    srv.settimeout(0.5)
                except Exception as exc:  # noqa: BLE001
                    try:
                        srv.close()
                    except Exception:  # noqa: BLE001
                        pass
                    errors[port] = str(exc)
                    continue
                self._servers[port] = srv
                thread = threading.Thread(
                    target=self._accept_loop, args=(srv, port),
                    name="relay-hub-%d" % port, daemon=True,
                )
                thread.start()
                self._threads[port] = thread
        return errors

    def unregister(self, relay):
        with self._lock:
            try:
                self._relays.remove(relay)
            except ValueError:
                pass
            live = set()
            for other in self._relays:
                live.update(other.ports)
            for port in list(self._servers.keys()):
                if port in live:
                    continue
                srv = self._servers.pop(port)
                try:
                    srv.close()
                except Exception:  # noqa: BLE001
                    pass
                self._threads.pop(port, None)

    def listening_for(self, relay):
        with self._lock:
            return sorted(p for p in relay.ports if p in self._servers)

    def relay_count(self):
        with self._lock:
            return len(self._relays)

    # ------------------------------------------------------------ 证书模式
    def _handle_ca(self, conn, first, port, domain, relay, targets):
        """本机 CA 出示证书、上游不带 SNI 的中间人转发（FastGithub 同款思路）。"""
        used_ip = None
        try:
            server_ctx = leaf_context(domain)
            if first:
                client = server_ctx.wrap_socket(_ReplaySocket(conn, first),
                                                server_side=True)
            else:
                client = server_ctx.wrap_socket(conn, server_side=True)
        except Exception as exc:  # noqa: BLE001
            self._log("server tls fail", domain, type(exc).__name__, exc)
            return
        upstream = None
        try:
            for ip, up_port, _mode in targets[:4]:
                sock, how = connect_ca_upstream(ip, up_port, domain)
                if sock is None:
                    self._log("upstream fail", ip)
                    continue
                upstream = sock
                used_ip = ip
                self._log("mitm upstream", ip, how)
                break
            if upstream is None:
                self._log("mitm no upstream", domain)
                if relay is not None and relay.on_fail is not None:
                    try:
                        relay.on_fail(domain)
                    except Exception:  # noqa: BLE001
                        pass
                return
            counters = [0, 0]

            def forward(src, dst, index):
                try:
                    while True:
                        data = src.recv(16384)
                        if not data:
                            break
                        dst.sendall(data)
                        counters[index] += len(data)
                except Exception:  # noqa: BLE001
                    pass
                finally:
                    try:
                        dst.shutdown(socket.SHUT_WR)
                    except Exception:  # noqa: BLE001
                        pass

            helper = threading.Thread(target=forward,
                                      args=(client, upstream, 1), daemon=True)
            helper.start()
            forward(upstream, client, 0)
            helper.join(timeout=30)
            self._log("mitm done", domain, used_ip, counters[0], counters[1])
            if relay is not None:
                if counters[1] >= 400:
                    relay.mark_good(domain, used_ip)
                elif relay.mark_bad is not None:
                    relay.mark_bad(domain, used_ip)
        except Exception as exc:  # noqa: BLE001
            self.last_error = "ca:%s %s" % (type(exc).__name__, exc)
            self._log("ca error", self.last_error)
        finally:
            for sock in (upstream,):
                try:
                    if sock is not None:
                        sock.close()
                except Exception:  # noqa: BLE001
                    pass

    # ------------------------------------------------------------ 连接处理
    def _accept_loop(self, srv, port):
        while True:
            try:
                conn, _addr = srv.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            threading.Thread(target=self._handle, args=(conn, port),
                             daemon=True).start()

    def _resolve(self, port, domain):
        """按域名挑注册组件，返回 (relay, [(ip, port), ...])（按尝试顺序）。"""
        with self._lock:
            candidates = [r for r in self._relays if port in r.ports]
        if not candidates:
            return None, []
        ordered = []
        if domain:
            ordered.extend([r for r in candidates if domain in r.domains])
        ordered.extend([r for r in candidates if r not in ordered])
        for relay in ordered:
            try:
                targets = relay.ip_provider(domain, port)
            except Exception:  # noqa: BLE001
                continue
            if not targets:
                continue
            if isinstance(targets, tuple):
                targets = [targets]
            cleaned = []
            for item in targets:
                if len(item) == 3:
                    ip, up_port, mode = item
                else:
                    ip, up_port = item
                    mode = "frag"
                if ip:
                    cleaned.append((ip, up_port or port, mode))
            if cleaned:
                return relay, cleaned
        return None, []

    def _handle(self, conn, port):
        upstream = None
        try:
            conn.settimeout(4.0)
            if port == 443:
                # 先用 MSG_PEEK 看一眼首包拿 SNI，不消费字节：
                # 证书模式要拿同一个 socket 继续做 TLS 服务端握手。
                peeked = _peek_tls_record(conn)
            else:
                peeked = b""
                while len(peeked) < 16384:
                    chunk = conn.recv(4096)
                    if not chunk:
                        break
                    peeked += chunk
                    if b"\r\n\r\n" in peeked:
                        break
            self._log("peek", port, len(peeked))
            if not peeked:
                return
            domain = None
            if port == 443:
                domain = parse_sni(peeked)
            elif port == 80:
                domain = parse_http_host(peeked)
            self._log("domain", port, domain)
            relay, targets = self._resolve(port, domain)
            self._log("resolve", port, domain, targets[:2])
            if not targets:
                return
            if port == 443 and domain and getattr(relay, "mode", "relay") == "ca":
                self._handle_ca(conn, None, port, domain, relay, targets)
                return
            first = _consume(conn, len(peeked)) if port == 443 else peeked
            if not first:
                return
            for ip, up_port, mode in targets[:6]:
                try:
                    upstream = socket.create_connection((ip, up_port), timeout=5)
                except Exception as exc:  # noqa: BLE001
                    self._log("connect fail", ip, type(exc).__name__)
                    continue
                try:
                    if port == 443 and first[0] == 0x16 and len(first) > 1:
                        _send_hello(upstream, first, mode, domain)
                    else:
                        upstream.sendall(first)
                except Exception as exc:  # noqa: BLE001
                    self._log("send fail", ip, type(exc).__name__)
                    try:
                        upstream.close()
                    except Exception:  # noqa: BLE001
                        pass
                    upstream = None
                    continue
                self._log("sent", ip, mode, len(first))
                # 上游常见“TCP 建连成功但永不响应”（SNI 封锁期的典型表现），
                # 首包发出后 2 秒内没有回数据就直接换候选/换切法。
                try:
                    ready, _, _ = select.select([upstream], [], [], 2.0)
                except (OSError, ValueError):
                    ready = []
                if not ready:
                    self._log("no response", ip, mode)
                    try:
                        upstream.close()
                    except Exception:  # noqa: BLE001
                        pass
                    upstream = None
                    continue
                to_up, to_client = _pump(conn, upstream)
                self._log("pump done", ip, mode, to_up, to_client)
                if relay is not None:
                    if to_client >= 400:
                        relay.mark_good(domain, ip)
                        if relay.mark_mode is not None:
                            relay.mark_mode(domain, mode, ip)
                    elif relay.mark_bad is not None:
                        # 连握手都没走完就断了（只回 ServerHello 之类）：剔除这条线路
                        relay.mark_bad(domain, ip)
                return
            # 所有候选都连不上：把这批 IP 标记失效并让组件重排
            self._log("all upstream failed", domain)
            if relay is not None and relay.on_fail is not None:
                try:
                    relay.on_fail(domain)
                except Exception:  # noqa: BLE001
                    pass
        except Exception as exc:  # noqa: BLE001
            self.last_error = "%s:%s %s" % (port, type(exc).__name__, exc)
            self._log("error", self.last_error)
        finally:
            for sock in (conn, upstream):
                try:
                    if sock is not None:
                        sock.close()
                except Exception:  # noqa: BLE001
                    pass


_HUB = None
_HUB_LOCK = threading.Lock()


def relay_hub():
    global _HUB
    with _HUB_LOCK:
        if _HUB is None:
            _HUB = RelayHub()
        return _HUB


def _pump(client, upstream):
    """双向纯字节转发（不做解密，证书与加密都是端到端的）。

    返回 (客户端发往上游字节数, 上游回给客户端字节数)，用于判断这条线路
    是不是真的通了（只收到 ServerHello 就被掐断算失败）。
    """
    client.settimeout(None)
    upstream.settimeout(None)
    to_up = 0
    to_client = 0
    while True:
        try:
            readable, _, _ = select.select([client, upstream], [], [], 600)
        except (OSError, ValueError):
            return to_up, to_client
        if not readable:
            return to_up, to_client
        for src in readable:
            try:
                data = src.recv(32768)
            except (OSError, ValueError):
                return to_up, to_client
            if not data:
                return to_up, to_client
            dst = upstream if src is client else client
            try:
                dst.sendall(data)
            except OSError:
                return to_up, to_client
            if src is client:
                to_up += len(data)
            else:
                to_client += len(data)


class LocalRelay:
    """组件侧的转发接入点：把端口注册到共享 Hub，不自行 bind 端口。

    两种处理方式由 mode 决定：

    - relay（分片转发）：不做中间人、不装 CA，把客户端首包（含 SNI 的
      ClientHello）按实测有效的切法分段转给上游，之后纯字节转发，证书仍是
      上游真实证书；
    - ca（证书模式）：用本机 CA 当场签发该域名的证书，客户端看到的是本机证书，
      向上游的连接不带 SNI——真实域名不出本机，与 FastGithub 同一个思路。
      需要先把根证书装进系统信任区，否则浏览器会报证书错误。
    """

    def __init__(self, name, ports, ip_provider, log=None, domains=None):
        self.name = name
        self.ports = list(ports)
        self.ip_provider = ip_provider      # callable(domain, port) -> [(ip, port)]
        self.domains = set(domains or ())
        self.mode = "relay"                 # "relay" / "ca"
        self.log = log
        self.errors = {}
        self.on_fail = None                 # callable(domain)：候选全挂时通知组件
        self.mark_good = None               # callable(domain, ip)：本线路真通了
        self.mark_bad = None                # callable(domain, ip)：本线路断了
        self.mark_mode = None               # callable(domain, mode)：记住有效发包方式

    def start(self):
        """注册到共享 Hub；443 必须拿到才算启动成功。返回 (ok, error_text)。"""
        hub = relay_hub()
        hub.unregister(self)
        self.errors = hub.register(self)
        if 443 in self.ports and 443 not in hub.listening_for(self):
            self.stop()
            pid, owner = port_owner(443)
            if owner and "fastgithub" in owner.lower():
                return False, ("443 被 %s（PID %s）占用——就是 FastGithub。"
                               "确认后可以结束它、由本工具接管"
                               % (owner, pid))
            detail = self.errors.get(443, "未知原因")
            owner_text = ("，占用进程：%s（PID %s）" % (owner, pid)) if owner else ""
            return False, ("无法占用 127.0.0.1:443（%s）%s，可能被其它加速工具或 "
                           "Web 服务占用" % (detail, owner_text))
        return True, None

    def stop(self):
        relay_hub().unregister(self)
        self.errors = {}

    def listening(self):
        return relay_hub().listening_for(self)


# ------------------------------------------------------------ hosts 管理
def block_start(name):
    return "# === WildCodeToolbox:%s 加速 ===" % name


def block_end(name):
    return "# === WildCodeToolbox:%s 加速 END ===" % name


def read_hosts():
    if not os.path.exists(HOSTS_PATH):
        return ""
    try:
        with open(HOSTS_PATH, "r", encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except Exception:  # noqa: BLE001
        return ""


def write_hosts(text):
    with open(HOSTS_PATH, "w", encoding="utf-8", newline="\r\n") as handle:
        handle.write(text)


def _backup_once():
    """首次接管 hosts 前备份（只备份一次，不覆盖已有备份）。"""
    try:
        if os.path.exists(hosts_backup_path()):
            return
        directory = os.path.dirname(hosts_backup_path())
        if directory and not os.path.exists(directory):
            os.makedirs(directory)
        original = read_hosts()
        with open(hosts_backup_path(), "w", encoding="utf-8", newline="\r\n") as handle:
            handle.write(original)
    except Exception:  # noqa: BLE001
        pass


def apply_accel(name, mappings):
    """把 {domain: ip 或 [ip, ip]} 写入 hosts（替换该加速器旧块），返回写入条数。

    同一域名可写多个 IP（多行），客户端优先用第一行，失效时自动落到下一行。
    """
    _backup_once()
    lines = []
    for domain, value in mappings.items():
        ips = value if isinstance(value, (list, tuple)) else [value]
        for ip in ips:
            if ip:
                lines.append("%s %s" % (ip, domain))
    block = [block_start(name)] + lines + [block_end(name)]
    with _HOSTS_LOCK:
        content = read_hosts()
        lines_out = _replace_block(content, name, block)
        if lines_out != content:
            write_hosts(lines_out)
    flush_dns()
    return len(lines)


def clear_accel(name):
    """删除 hosts 中该加速器的标记块，返回移除的条目数。"""
    with _HOSTS_LOCK:
        content = read_hosts()
        lines_out, removed = _drop_block(content, name)
        if lines_out != content:
            write_hosts(lines_out)
    return removed


def accel_status(name):
    """读 hosts 中该加速器的当前条目（domain -> ip 文本），用于状态显示。"""
    content = read_hosts()
    active = False
    entries = []
    for line in content.splitlines():
        stripped = line.strip()
        if stripped.startswith(block_start(name)):
            active = True
            continue
        if stripped.startswith(block_end(name)):
            active = False
            continue
        if active and stripped and not stripped.startswith("#"):
            parts = stripped.split()
            if len(parts) >= 2:
                entries.append("%s -> %s" % (parts[1], parts[0]))
    return entries


def _replace_block(content, name, new_block):
    start = block_start(name)
    end = block_end(name)
    kept = []
    skipping = False
    for line in content.splitlines():
        stripped = line.strip()
        if stripped == start:
            skipping = True
            continue
        if stripped == end:
            skipping = False
            continue
        if not skipping:
            kept.append(line)
    body = "\n".join(kept).rstrip("\r\n")
    block_text = "\n" + "\n".join(new_block)
    if body:
        return body + block_text + "\n"
    return block_text.lstrip("\n") + "\n"


def _drop_block(content, name):
    start = block_start(name)
    end = block_end(name)
    kept = []
    skipping = False
    removed = 0
    for line in content.splitlines():
        stripped = line.strip()
        if stripped == start:
            skipping = True
            removed = 0
            continue
        if stripped == end:
            skipping = False
            continue
        if not skipping:
            kept.append(line)
        else:
            if stripped and not stripped.startswith("#"):
                removed += 1
    return "\n".join(kept).rstrip("\r\n") + ("\n" if kept else ""), removed

# ------------------------------------------------------------ 组件
def direct_mapping(name, domains, pool, port=443, workers=8):
    """直连模式测速：候选按 TCP 粗筛，对前几个做真实 HTTPS 请求，每域名取最快 2 个。

    返回 (mapping, failed)：mapping 是 {domain: [(ip, ms), ...]}。
    抽成模块级函数，Tk 组件与 WebView2 外壳共用同一套实现。
    """

    def evaluate(domain):
        ranked = rank_candidates(
            domain, pool,
            lambda ip, _dom: tcp_rtt(ip, port, 1.3),
            count=4, timeout=1.3,
        )
        good = []
        for ip, _ms in ranked:
            ms = http_speed(ip, domain, port, "/", timeout=4.0)
            if ms is not None:
                good.append((ip, ms))
            if len(good) >= 2:
                break
        return good

    mapping = {}
    failed = []
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {executor.submit(evaluate, d): d for d in domains}
        for future in as_completed(futures):
            domain = futures[future]
            try:
                good = future.result()
            except Exception:  # noqa: BLE001
                good = []
            if good:
                mapping[domain] = good
            else:
                failed.append(domain)
    return mapping, failed


class NetAccelManager:
    """一个加速器实例（github 或 steam）。三种加速方式：

    - direct：DoH + 候选 IP 池解析，逐个发真实 HTTPS 请求校验，取最快的写入 hosts；
    - relay ：hosts 指向 127.0.0.1，由本地 RelayHub 按切法分片转发到最优上游 IP，
              不装证书、不做 TLS 中间人，端到端加密保持完整；
    - ca    ：hosts 指向 127.0.0.1，由本机 CA 出示该域名的证书、向上游连接不带 SNI，
              真实域名不出本机（与 FastGithub 同一思路）。需要先装根证书。

    三种方式都带周期重测换 IP、每 60 秒真实探测、连续失败自动换线路。
    """

    RELAY_PORTS = {"github": (443, 80, 22, 9418), "steam": (443, 80)}
    HEALTH_INTERVAL_MS = 60 * 1000

    def __init__(self, root, name, domains, port=443, pool=None):
        self.root = root
        self.name = name
        self.domains = list(domains)
        self.port = port
        self.pool = list(pool or [])
        self._mode = "direct"
        self._enabled = False
        self._running = False
        self._refresh_ms = 10 * 60 * 1000   # 自动重测间隔（默认 10 分钟）
        self._job = None
        self._health_job = None
        self._health_fail = 0
        self.last_mapping = {}    # domain -> [(ip, ms)]
        self.last_failed = []
        self.last_error = None
        self.relay_error = None
        self.last_health = None   # (时间, 是否正常)
        self.on_result = None
        self._ips = {}            # relay：domain -> [ip,...]
        self._idx = {}            # relay：当前使用的 IP 下标
        self._send_mode = {}      # relay：domain -> 实测有效的切法
        self._line_mode = {}      # relay：(domain, ip) -> 该线路实测有效的切法
        self._relay = None
        cache = load_ipcache().get(self.name, {})
        self._known_good = dict(cache) if isinstance(cache, dict) else {}

    # ------------------------------------------------------------ 生命周期
    def apply(self, section):
        section = section or {}
        enabled = bool(section.get("enabled", False))
        mode = str(section.get("mode") or "direct").lower()
        if mode not in ("direct", "relay", "ca"):
            mode = "direct"
        try:
            refresh_minutes = max(1, int(section.get("refreshMinutes", 10)))
        except (TypeError, ValueError):
            refresh_minutes = 10
        self._refresh_ms = max(60 * 1000, refresh_minutes * 60 * 1000)

        mode_changed = mode != self._mode
        self._mode = mode

        if not enabled:
            self._teardown()
            self._notify()
            return

        if mode_changed:
            self._teardown()

        if mode in ("relay", "ca"):
            ok, err = self._ensure_relay(mode)
            if not ok:
                self.relay_error = err
                self._enabled = False
                self._cancel_refresh()
                self._cancel_health()
                self._notify()
                return
            self.relay_error = None
            self._enabled = True
            try:
                # 端口已监听成功才把域名指向本机，避免指向死端口导致全部打不开
                apply_accel(self.name, {d: "127.0.0.1" for d in self.domains})
                self.last_error = None
            except Exception as exc:  # noqa: BLE001
                self.last_error = str(exc)
            if mode == "ca":
                # 证书模式下上游不需要分片，直接按 RTT 排；排序仍用真实请求校验
                self._start_rank_async(skip_patterns=True)
            else:
                self._start_rank_async()
        else:
            self._stop_relay()
            self._enabled = True
            self._start_test_async()

        self._schedule_refresh()
        self._schedule_health()

    def stop(self):
        self._teardown()
        self._notify()

    def _teardown(self):
        self._enabled = False
        self._cancel_refresh()
        self._cancel_health()
        self._stop_relay()
        try:
            clear_accel(self.name)
        except Exception:  # noqa: BLE001
            pass
        self.last_mapping = {}
        self.last_failed = []

    def is_enabled(self):
        return self._enabled

    def mode(self):
        return self._mode

    def refresh_minutes(self):
        return max(1, self._refresh_ms // 60000)

    def relay_status(self):
        if self._relay is None:
            return {"listening": [], "errors": {}}
        return {"listening": self._relay.listening(),
                "errors": dict(self._relay.errors)}

    def health_text(self):
        if self.last_health is None:
            return "等待首次探测"
        stamp, ok = self.last_health
        return ("%s 探测正常" % stamp) if ok else ("%s 探测异常，已自动换线路" % stamp)

    # ------------------------------------------------------------ 转发器
    def _ensure_relay(self, mode="relay"):
        if self._relay is not None and self._relay.listening() \
                and getattr(self._relay, "mode", "relay") == mode:
            return True, None
        if self._relay is not None:
            self._stop_relay()
        if mode == "ca":
            path, error = ensure_ca()
            if error:
                return False, "证书模式需要先生成本机 CA 失败：%s" % error
            _installed = ca_state()[1]
            # 没装根证书也能起来（用户可能先试点开），但浏览器会报证书错误，
            # 这里把提示带回界面，不阻断启动。
        ports = self.RELAY_PORTS.get(self.name, (443,))
        relay = LocalRelay(self.name, ports, self._pick_upstream,
                           domains=self.domains)
        relay.mode = mode
        relay.on_fail = self._relay_fail
        relay.mark_good = self._mark_good
        relay.mark_bad = self._mark_bad
        relay.mark_mode = self._mark_mode
        ok, err = relay.start()
        if not ok:
            return False, err
        self._relay = relay
        return True, None

    def _stop_relay(self):
        if self._relay is not None:
            try:
                self._relay.stop()
            except Exception:  # noqa: BLE001
                pass
            self._relay = None

    def _pick_upstream(self, domain, port):
        """返回按尝试顺序排列的候选 [(ip, port, mode)]。

        mode 是发包方式：frag=首包拆两段（对 GitHub 有效）、plain=整包直发
        （对 Akamai/Steam 有效）。两者不是所有站点都吃，所以两种都排进去，
        成功一次就记住该域名该用哪种，后续连接直接走对的那个。
        """
        if port in (22, 9418):
            domain = "github.com"
        if not domain:
            domain = PRIMARY_DOMAIN.get(self.name,
                                        self.domains[0] if self.domains else "")
        ips = list(self._ips.get(domain) or self._known_good.get(domain) or [])
        if not ips:
            ranked = rank_candidates(domain, self.pool, count=2, timeout=1.2)
            ips = [ip for ip, _ms in ranked]
            if ips:
                self._ips[domain] = ips
        if not ips:
            return []
        start = self._idx.get(domain, 0) % len(ips)
        rotated = ips[start:] + ips[:start]
        hint = self._send_mode.get(domain)
        attempts = []
        for ip in rotated[:2]:
            primary = self._line_mode.get((domain, ip)) or hint or "chunk16"
            chain = [primary] + [m for m in ("plain", "byte1", "seg4", "sni")
                                 if m != primary][:1]
            for mode in chain:
                attempts.append((ip, port, mode))
        return attempts

    def _mark_mode(self, domain, mode, ip=None):
        """记住这次是哪种切法真通的：按域名、按线路各记一份。"""
        if mode == "frag":
            mode = "byte1"
        if mode not in PATTERNS:
            return
        if domain:
            self._send_mode[domain] = mode
        if domain and ip:
            self._line_mode[(domain, ip)] = mode

    def _mark_good(self, domain, ip):
        """这条线路确实把页面数据回给了客户端：提到队首优先复用。"""
        if not domain or not ip:
            return
        self._ok_at = getattr(self, "_ok_at", {})
        self._ok_at[(domain, ip)] = time.time()
        ips = list(self._ips.get(domain) or [])
        if ip in ips:
            ips.remove(ip)
            self._ips[domain] = [ip] + ips
        elif ips:
            self._ips[domain] = [ip] + ips

    def _mark_bad(self, domain, ip):
        """线路半路断了：从候选里剔除，并顺手轮转一次。"""
        if not domain or not ip:
            return
        ips = list(self._ips.get(domain) or [])
        if ip in ips:
            ips.remove(ip)
            self._ips[domain] = ips
            if ips:
                self._idx[domain] = self._idx.get(domain, 0) + 1
        if not ips and self._enabled and self._mode == "relay" \
                and not self._running:
            self._start_rank_async()

    def _relay_fail(self, domain):
        """转发时所有候选都连不上：本轮淘汰掉队首 IP，并立即重排。"""
        if domain:
            current = self._ips.get(domain) or []
            if len(current) > 1:
                self._ips[domain] = current[1:]
            else:
                self._ips.pop(domain, None)
            known = self._known_good.get(domain) or []
            if len(known) > 1:
                self._known_good[domain] = known[1:]
        if self._enabled and self._mode == "relay" and not self._running:
            self._start_rank_async()

    # ------------------------------------------------------------ 周期任务
    def _schedule_refresh(self):
        self._cancel_refresh()
        self._job = self.root.after(self._refresh_ms, self._on_refresh_tick)

    def _cancel_refresh(self):
        if self._job is not None:
            try:
                self.root.after_cancel(self._job)
            except Exception:  # noqa: BLE001
                pass
            self._job = None

    def _on_refresh_tick(self):
        self._job = None
        if not self._enabled:
            return
        if self._mode == "relay":
            self._start_rank_async()
        else:
            self._start_test_async()
        self._schedule_refresh()

    def _schedule_health(self):
        self._cancel_health()
        self._health_job = self.root.after(self.HEALTH_INTERVAL_MS,
                                           self._on_health_tick)

    def _cancel_health(self):
        if self._health_job is not None:
            try:
                self.root.after_cancel(self._health_job)
            except Exception:  # noqa: BLE001
                pass
            self._health_job = None

    def _on_health_tick(self):
        self._health_job = None
        if not self._enabled:
            return
        threading.Thread(target=self._health_worker, daemon=True).start()
        self._schedule_health()

    def _health_worker(self):
        """按用户真实路径问一次首页：hosts 生效与否、上游 IP 是否还活，都能暴露。"""
        domain = PRIMARY_DOMAIN.get(self.name,
                                    self.domains[0] if self.domains else "")
        ok = False
        try:
            request = urllib.request.Request(
                "https://%s/" % domain,
                headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
            )
            with urllib.request.urlopen(request, timeout=8) as resp:
                ok = int(getattr(resp, "status", 200)) < 400
        except urllib.error.HTTPError as exc:
            ok = int(exc.code) < 500
        except Exception:  # noqa: BLE001
            ok = False
        self.last_health = (time.strftime("%H:%M:%S"), ok)
        if ok:
            self._health_fail = 0
        else:
            self._health_fail += 1
            if self._health_fail >= 2:
                self._health_fail = 0
                self._repair(domain)
        self._notify()

    def _repair(self, domain):
        if self._mode == "relay":
            ips = self._ips.get(domain) or []
            if ips:
                self._idx[domain] = (self._idx.get(domain, 0) + 1) % len(ips)
            self._start_rank_async()
        else:
            self._start_test_async()

    def _notify(self):
        if self.on_result is None:
            return
        try:
            self.root.after(0, lambda: self.on_result())
        except Exception:  # noqa: BLE001
            pass

    # ------------------------------------------------------------ 测速应用
    def _start_test_async(self):
        if self._running:
            return
        self._running = True
        threading.Thread(target=self._worker_direct, daemon=True).start()

    def _start_rank_async(self, skip_patterns=False):
        if self._running:
            return
        self._running = True
        threading.Thread(target=self._rank_worker, kwargs={"ca_mode": skip_patterns},
                         daemon=True).start()

    def _worker_direct(self):
        """直连模式：候选按 TCP 粗筛，对前几个做真实 HTTPS 请求，取最快 2 个写 hosts。"""
        mapping = {}
        failed = []
        cache = dict(self._known_good)
        try:
            found, failed = direct_mapping(self.name, self.domains, self.pool, self.port)
        except Exception:  # noqa: BLE001
            found = {}
        finally:
            self._running = False
        for domain, good in (found or {}).items():
            mapping[domain] = good
            cache[domain] = [ip for ip, _ms in good]

        if mapping:
            try:
                apply_accel(self.name,
                            {d: [ip for ip, _ms in v] for d, v in mapping.items()})
                self.last_error = None
            except Exception as exc:  # noqa: BLE001
                self.last_error = str(exc)
        else:
            self.last_error = "全部域名校验失败，保留上次 hosts 条目"
        self.last_mapping = mapping
        self.last_failed = failed
        self._known_good = cache
        save_ipcache(self.name, cache)
        self._notify()

    def _rank_worker(self, ca_mode=False):
        """转发/证书模式：TCP 粗排后做真实握手 + 请求验证，通过了才排前面。"""
        ranked_map = {}
        failed = []
        merged = dict(self._known_good)
        mode_hint = {}
        line_hint = {}

        def evaluate(domain):
            ranked = rank_candidates(domain, self.pool, None, 4, 1.6)
            good, rest = [], []
            if ca_mode:
                # 证书模式不看切法：只看这条线路“不带 SNI 能连、证书对、内容对”
                for ip, _ms in ranked:
                    if len(good) < 2:
                        ms = ca_probe(ip, domain, self.port, "/", timeout=6.0)
                        if ms is not None:
                            good.append((ip, ms, "nosni"))
                        else:
                            rest.append(ip)
                        continue
                    rest.append(ip)
                return good, rest
            hint = self._send_mode.get(domain)
            modes = [hint] if hint else []
            modes += [m for m in ("byte1", "chunk16", "plain", "seg4", "sni")
                      if m not in modes]
            modes = modes[:3]
            for ip, _ms in ranked:
                if len(good) < 2:
                    for mode in modes:
                        ms = frag_http_speed(ip, domain, self.port, "/",
                                             timeout=5.0, mode=mode)
                        if ms is not None:
                            good.append((ip, ms, mode))
                            break
                    else:
                        rest.append(ip)
                    continue
                rest.append(ip)
            return good, rest

        try:
            with ThreadPoolExecutor(max_workers=8) as pool:
                futures = {pool.submit(evaluate, d): d for d in self.domains}
                for future in as_completed(futures):
                    domain = futures[future]
                    try:
                        good, rest = future.result()
                    except Exception:  # noqa: BLE001
                        good, rest = [], []
                    ordered = [ip for ip, _ms, _m in good] + rest
                    if ordered:
                        ranked_map[domain] = ordered
                        merged[domain] = ordered
                        for ip, _ms, mode in good:
                            line_hint[(domain, ip)] = mode
                        if good and good[0][2]:
                            mode_hint[domain] = good[0][2]
                    else:
                        failed.append(domain)
        except Exception:  # noqa: BLE001
            # 程序退出时解释器已在关闭，线程池会拒绝新任务，这里不必报错
            pass
        finally:
            self._running = False
        if mode_hint:
            self._send_mode.update(mode_hint)
        if line_hint:
            self._line_mode.update(line_hint)
        # 第二轮：失败域名借用本轮已验证通过的 IP 再试
        # （同一批边缘节点常同时服务多个站点，DoH 对个别域名给空/给错时靠这轮兜底）
        alt_pool = []
        for ips in merged.values():
            for ip in ips:
                if ip not in alt_pool:
                    alt_pool.append(ip)

        def evaluate_alt(domain):
            good = []
            if ca_mode:
                for ip in alt_pool[:10]:
                    ms = ca_probe(ip, domain, self.port, "/", timeout=5.0)
                    if ms is not None:
                        good.append((ip, ms, "nosni"))
                return good
            hint = self._send_mode.get(domain)
            modes = [hint] if hint else []
            modes += [m for m in ("byte1", "chunk16", "plain", "seg4", "sni")
                      if m not in modes]
            for ip in alt_pool[:10]:
                for mode in modes:
                    ms = frag_http_speed(ip, domain, self.port, "/",
                                         timeout=4.0, mode=mode)
                    if ms is not None:
                        good.append((ip, ms, mode))
                        break
            return good

        if failed and alt_pool:
            retry = list(failed)
            failed = []
            try:
                with ThreadPoolExecutor(max_workers=6) as pool:
                    futures = {pool.submit(evaluate_alt, d): d for d in retry}
                    for future in as_completed(futures):
                        domain = futures[future]
                        try:
                            good = future.result()
                        except Exception:  # noqa: BLE001
                            good = []
                        if good:
                            ordered = [ip for ip, _ms, _m in good]
                            ranked_map[domain] = ordered
                            merged[domain] = ordered
                            self._send_mode[domain] = good[0][2]
                            for ip, _ms, mode in good:
                                self._line_mode[(domain, ip)] = mode
                        else:
                            failed.append(domain)
            except Exception:  # noqa: BLE001
                pass

        self._ips = merged
        self._known_good = merged
        self.last_mapping = {d: [(ip, None) for ip in v]
                             for d, v in ranked_map.items()}
        self.last_failed = failed
        save_ipcache(self.name, merged)
        self._notify()
