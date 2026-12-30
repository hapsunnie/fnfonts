#!/usr/bin/env python
# -*- coding: utf-8 -*-
# =============================================================================
#  fnfontd · 「文档字体」页面服务
#  访问模型：飞牛统一网关（fnOS 校验登录态后转发到 $TRIM_APPDEST/app.sock）
#           同时监听 127.0.0.1:8791，便于本机 curl 自检
#  边界：本进程只读状态文件、只往队列写请求；投送字体/调 trim.docs/重启服务
#        由 root 侧 fnfonts-action.service 执行
# =============================================================================
from __future__ import print_function
import os, sys, json, socket, select, threading, time, random

try:
    from urllib.parse import unquote
except ImportError:
    from urllib import unquote

MAX_BODY = 120 * 1024 * 1024
FONT_EXT = ('.ttf', '.otf', '.ttc', '.otc', '.tte', '.ote', '.woff', '.woff2')
VERBS = ('rebuild', 'resync', 'probe', 'clearall', 'fontdel', 'clearrejects')

CFG = {'sock': '', 'tcp': '', 'ui': '', 'state': '', 'q': '', 'log': '', 'fonts': '', 'deploy': ''}


def log(msg):
    try:
        with open(CFG['log'], 'a') as f:
            f.write('%s %s\n' % (time.strftime('%Y-%m-%d %H:%M:%S'), msg))
    except Exception:
        pass


def read_text(path):
    try:
        f = open(path, 'rb')
        try:
            return f.read().decode('utf-8', 'replace')
        finally:
            f.close()
    except Exception:
        return ''


def read_kv(path):
    d = {}
    for line in read_text(path).splitlines():
        if '\t' in line:
            k, v = line.split('\t', 1)
            d[k] = v
    return d


def read_fonts(path):
    out = []
    for line in read_text(path).splitlines():
        parts = line.split('\t')
        if len(parts) < 4 or not parts[0]:
            continue
        try:
            size = int(parts[2])
        except Exception:
            size = 0
        zh = 1 if (len(parts) > 4 and parts[4].strip() == '1') else 0
        full = os.path.join(CFG['fonts'], parts[0]) if CFG['fonts'] else ''
        style = parts[5].strip() if len(parts) > 5 else ''
        out.append({'name': parts[0], 'family': parts[1], 'size': size,
                    'mtime': parts[3], 'zh': zh, 'path': full, 'style': style})
    return out


def read_sysfonts(path):
    out = []
    for line in read_text(path).splitlines():
        parts = line.split('\t')
        if len(parts) < 3 or not parts[0]:
            continue
        zh = 1 if (len(parts) > 4 and parts[4].strip() == '1') else 0
        style = parts[5].strip() if len(parts) > 5 else ''
        out.append({'name': parts[0], 'family': parts[1], 'source': parts[2],
                    'path': parts[3] if len(parts) > 3 else '', 'zh': zh,
                    'style': style})
    return out


def read_rejects(path, limit=10):
    out = []
    for line in read_text(path).splitlines():
        parts = line.split('\t')
        if len(parts) < 3:
            continue
        out.append({'time': parts[0], 'name': parts[1], 'reason': parts[2]})
    return out[-limit:]


def num(d, k):
    try:
        return int(d.get(k) or 0)
    except Exception:
        return 0


def send(conn, code, ctype, body):
    if not isinstance(body, bytes):
        body = body.encode('utf-8')
    head = ('HTTP/1.1 %s\r\nContent-Type: %s\r\nContent-Length: %d\r\n'
            'Cache-Control: no-store\r\nConnection: close\r\n\r\n' % (code, ctype, len(body)))
    try:
        conn.sendall(head.encode('latin-1') + body)
    except Exception:
        pass


def json_out(conn, obj):
    send(conn, '200 OK', 'application/json; charset=utf-8',
         json.dumps(obj, ensure_ascii=False))


def read_request(conn):
    buf = b''
    while b'\r\n\r\n' not in buf:
        chunk = conn.recv(4096)
        if not chunk:
            return None
        buf += chunk
        if len(buf) > 65536:
            return None
    head, rest = buf.split(b'\r\n\r\n', 1)
    lines = head.decode('latin-1').split('\r\n')
    parts = lines[0].split()
    if len(parts) < 2:
        return None
    headers = {}
    for ln in lines[1:]:
        if ':' in ln:
            k, v = ln.split(':', 1)
            headers[k.strip().lower()] = v.strip()
    return parts[0], parts[1], headers, rest


def body_len(headers):
    try:
        n = int(headers.get('content-length') or 0)
    except Exception:
        n = 0
    return n if n >= 0 else 0


def write_req(verb, a1=''):
    try:
        name = '%d-%d-%d.req' % (int(time.time()), os.getpid(), random.randint(1000, 9999))
        f = open(os.path.join(CFG['q'], name), 'wb')
        try:
            f.write(('%s\n%s\n\n' % (verb, a1)).encode('utf-8'))
        finally:
            f.close()
        return True
    except Exception:
        log('write_req failed: %r' % (verb,))
        return False


def ext_ok(name):
    low = name.lower()
    for e in FONT_EXT:
        if low.endswith(e):
            return True
    return False


def do_state(conn):
    ui = read_kv(os.path.join(CFG['state'], 'ui.tsv'))
    reb = read_text(os.path.join(CFG['state'], 'rebuild.tsv')).rstrip('\n').split('\t')
    while len(reb) < 3:
        reb.append('')
    json_out(conn, {
        'probe': num(ui, 'probe'),
        'appname': ui.get('appname', ''),
        'appdir': ui.get('appdir', ''),
        'appver': ui.get('appver', ''),
        'action': ui.get('action', ''),
        'services': ui.get('services', ''),
        'fontdir': ui.get('fontdir', ''),
        'deploydir': ui.get('deploydir', ''),
        'deploy_exists': num(ui, 'deploy_exists'),
        'fcscan': num(ui, 'fcscan'),
        'memmb': num(ui, 'memmb'),
        'arch': ui.get('arch', ''),
        'appver_changed': num(ui, 'appver_changed'),
        'pending_fonts': num(ui, 'pending_fonts'),
        'queued': num(ui, 'queued'),
        'ts': ui.get('ts', ''),
        'rebuild': {'state': reb[0], 'time': reb[1], 'note': reb[2]},
        'fonts': read_fonts(os.path.join(CFG['state'], 'fonts.tsv')),
        'system_fonts': read_sysfonts(os.path.join(CFG['state'], 'sys.tsv')),
        'rejects': read_rejects(os.path.join(CFG['state'], 'rejects.tsv')),
    })


def do_log(conn):
    lines = read_text(os.path.join(CFG['state'], 'rebuild.log')).splitlines()
    send(conn, '200 OK', 'text/plain; charset=utf-8', '\n'.join(lines[-60:]) or '暂无日志')


def do_upload(conn, headers, rest):
    n = body_len(headers)
    if n <= 0 or n > MAX_BODY:
        return json_out(conn, {'ok': False, 'msg': '文件为空或超过 120MB'})
    name = unquote(headers.get('x-font-name') or '').replace('\\', '/').split('/')[-1].strip()
    if not name or not ext_ok(name):
        return json_out(conn, {'ok': False, 'msg': '不支持的字体扩展名'})
    tmp = '%d-%d-%d.font' % (int(time.time()), os.getpid(), random.randint(1000, 9999))
    path = os.path.join(CFG['q'], tmp)
    got = 0
    try:
        f = open(path, 'wb')
        try:
            if rest:
                seg = rest[:n]
                f.write(seg)
                got = len(seg)
            while got < n:
                chunk = conn.recv(min(65536, n - got))
                if not chunk:
                    break
                f.write(chunk)
                got += len(chunk)
        finally:
            f.close()
    except Exception as e:
        log('upload failed: %r' % (e,))
        try:
            os.unlink(path)
        except Exception:
            pass
        return json_out(conn, {'ok': False, 'msg': '写入失败（队列目录不可写）'})
    if got != n:
        try:
            os.unlink(path)
        except Exception:
            pass
        return json_out(conn, {'ok': False, 'msg': '上传中断，请重试'})
    if not write_req('fontadd', tmp + '\n' + name):
        try:
            os.unlink(path)
        except Exception:
            pass
        return json_out(conn, {'ok': False, 'msg': '队列不可写'})
    log('upload queued: %s (%d bytes)' % (name, n))
    return json_out(conn, {'ok': True, 'msg': '已提交，列表会自动刷新'})


def do_req(conn, rest):
    raw = rest.decode('utf-8', 'replace')
    verb, a1 = '', ''
    for pair in raw.split('&'):
        if not pair:
            continue
        k, _, v = pair.partition('=')
        if k == 'verb':
            verb = unquote(v)
        elif k == 'a1':
            a1 = unquote(v)
    if verb not in VERBS:
        return json_out(conn, {'ok': False, 'msg': '请求不合法'})
    if verb == 'fontdel':
        base = a1.replace('\\', '/').split('/')[-1]
        if not base or '..' in a1 or not ext_ok(base):
            return json_out(conn, {'ok': False, 'msg': '请求不合法'})
        a1 = base
    if not write_req(verb, a1):
        return json_out(conn, {'ok': False, 'msg': '队列不可写'})
    log('req queued: %s %s' % (verb, a1))
    return json_out(conn, {'ok': True, 'msg': '已提交'})


FONT_CTYPE = {'.ttf': 'font/ttf', '.otf': 'font/otf', '.ttc': 'font/collection',
              '.otc': 'font/collection', '.tte': 'font/ttf', '.ote': 'font/otf',
              '.woff': 'font/woff', '.woff2': 'font/woff2'}


def font_ctype(path):
    low = path.lower()
    for e, t in FONT_CTYPE.items():
        if low.endswith(e):
            return t
    return 'application/octet-stream'


def parse_query(target):
    q = {}
    if '?' not in target:
        return q
    raw = target.split('?', 1)[1]
    for pair in raw.split('&'):
        if not pair:
            continue
        k, _, v = pair.partition('=')
        q[k] = unquote(v.replace('+', ' '))
    return q


def font_allowed(path):
    if not path or '..' in path or not ext_ok(path):
        return False
    d = os.path.dirname(path)
    for root in (CFG['fonts'], CFG['deploy']):
        if root and d == root.rstrip('/'):
            return True
    # 系统字体只放行 sys.tsv 里出现过的路径
    for line in read_text(os.path.join(CFG['state'], 'sys.tsv')).splitlines():
        parts = line.split('\t')
        if len(parts) >= 4 and parts[3] == path:
            return True
    return False


def do_font(conn, query):
    path = query.get('p', '')
    if not font_allowed(path):
        return send(conn, '404 Not Found', 'text/plain; charset=utf-8', '字体不在允许的目录内')
    try:
        f = open(path, 'rb')
        try:
            data = f.read()
        finally:
            f.close()
    except Exception as e:
        log('font read failed: %r' % (e,))
        return send(conn, '404 Not Found', 'text/plain; charset=utf-8', '读不到字体文件')
    return send(conn, '200 OK', font_ctype(path), data)


def do_index(conn):
    page = os.path.join(CFG['ui'], 'index.html')
    try:
        f = open(page, 'rb')
        try:
            data = f.read()
        finally:
            f.close()
    except Exception:
        return send(conn, '500 Internal Server Error', 'text/plain; charset=utf-8',
                    '页面文件缺失：%s' % page)
    return send(conn, '200 OK', 'text/html; charset=utf-8', data)


def handle(conn):
    try:
        conn.settimeout(60)
        req = read_request(conn)
        if not req:
            return
        method, target, headers, rest = req
        query = parse_query(target)
        path = target.split('?')[0]
        p = path.rstrip('/')
        if p.endswith('/api/font'):
            return do_font(conn, query)
        if method == 'POST' and p.endswith('/api/upload'):
            return do_upload(conn, headers, rest)
        if method == 'POST' and p.endswith('/api/req'):
            return do_req(conn, rest)
        if p.endswith('/api/state'):
            return do_state(conn)
        if p.endswith('/api/log'):
            return do_log(conn)
        return do_index(conn)
    except Exception as e:
        log('handle error: %r' % (e,))
    finally:
        try:
            conn.shutdown(socket.SHUT_RDWR)
        except Exception:
            pass
        try:
            conn.close()
        except Exception:
            pass


def main(argv):
    i = 1
    while i < len(argv):
        k = argv[i]
        v = argv[i + 1] if i + 1 < len(argv) else ''
        if k == '--sock':
            CFG['sock'] = v
        elif k == '--tcp':
            CFG['tcp'] = v
        elif k == '--ui':
            CFG['ui'] = v
        elif k == '--state':
            CFG['state'] = v
        elif k == '--q':
            CFG['q'] = v
        elif k == '--log':
            CFG['log'] = v
        elif k == '--fonts':
            CFG['fonts'] = v
        elif k == '--deploy':
            CFG['deploy'] = v
        i += 2
    if not CFG['log']:
        CFG['log'] = os.path.join(CFG['state'], 'fnfontd.log')
    for d in (CFG['state'], CFG['q']):
        if d and not os.path.isdir(d):
            try:
                os.makedirs(d)
            except Exception:
                pass
    listeners = []
    if CFG['sock']:
        try:
            if os.path.exists(CFG['sock']):
                os.unlink(CFG['sock'])
        except Exception:
            pass
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            s.bind(CFG['sock'])
            os.chmod(CFG['sock'], 0o666)
            s.listen(16)
            listeners.append(s)
            log('unix socket ready: %s' % CFG['sock'])
        except Exception as e:
            log('bind unix socket failed: %r' % (e,))
            s.close()
    if CFG['tcp']:
        host, _, port = CFG['tcp'].rpartition(':')
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind((host or '127.0.0.1', int(port)))
            s.listen(16)
            listeners.append(s)
            log('tcp ready: %s' % CFG['tcp'])
        except Exception as e:
            log('bind tcp failed: %r' % (e,))
            s.close()
    if not listeners:
        log('no listener, exit')
        return 1
    log('serving, engine=%s' % sys.version.split()[0])
    while True:
        try:
            r, _, _ = select.select(listeners, [], [], 5)
        except Exception:
            continue
        for s in r:
            try:
                conn, _a = s.accept()
            except Exception:
                continue
            t = threading.Thread(target=handle, args=(conn,))
            t.daemon = True
            t.start()
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
